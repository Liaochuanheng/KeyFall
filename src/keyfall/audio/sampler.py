"""把 SoundFont 的分区渲染成一段可以直接叠加的立体声。

重采样用加窗 sinc，音量包络按 SF2 的分段定义实现。调制器一律忽略。
"""

from __future__ import annotations

from collections import OrderedDict
from threading import RLock

import numpy as np

from keyfall.audio.sf2 import LEFT_SAMPLE, RIGHT_SAMPLE, SoundFont, Zone

_SINC_TAPS = 8
_KAISER_BETA = 8.6
_CHUNK = 1 << 15
_SILENCE_DB = -96.0
_NYQUIST_LIMIT = 20000.0
# 循环点必须躲开起音：覆盖整段采样的循环会把起音反复重放出来。
_MIN_LOOP_START = 0.1
_VELOCITY_CURVE = 2.0


def _kaiser(x: np.ndarray) -> np.ndarray:
    return np.i0(_KAISER_BETA * np.sqrt(np.clip(1.0 - x * x, 0.0, 1.0))) / np.i0(_KAISER_BETA)


def _has_sustain_loop(zone: Zone) -> bool:
    header = zone.sample
    if not zone.loop_mode:
        return False
    span = header.end - header.start
    return (
        header.loop_end > header.loop_start
        and (header.loop_start - header.start) >= _MIN_LOOP_START * span
    )


def _wrap_positions(positions: np.ndarray, loop_start: int, loop_end: int) -> np.ndarray:
    length = loop_end - loop_start
    return np.where(
        positions >= loop_start,
        loop_start + np.mod(positions - loop_start, length),
        positions,
    )


_KERNEL_TABLES: dict[float, np.ndarray] = {}
# 步长 1/512，整数点恰好落在格点上，所以增量 1.0 时核仍然只在中心非零。
_TABLE_POINTS = 8193


def _kernel_table(cutoff: float) -> np.ndarray:
    """加窗 sinc 核在 [-_SINC_TAPS, _SINC_TAPS] 上的查找表。

    逐样本算 np.i0 要占掉四分之三的合成时间，查表就省下来了。
    """
    table = _KERNEL_TABLES.get(cutoff)
    if table is None:
        grid = np.linspace(-_SINC_TAPS, _SINC_TAPS, _TABLE_POINTS)
        table = cutoff * np.sinc(cutoff * grid) * _kaiser(grid / _SINC_TAPS)
        _KERNEL_TABLES[cutoff] = table
    return table


def _interpolate(
    source: np.ndarray, positions: np.ndarray, cutoff: float, loop: tuple[int, int] | None
) -> np.ndarray:
    total = len(source)
    table = _kernel_table(cutoff)
    scale = (len(table) - 1) / (2.0 * _SINC_TAPS)
    last = len(table) - 1
    offsets = np.arange(-_SINC_TAPS + 1, _SINC_TAPS + 1)
    output = np.empty(len(positions))
    for start in range(0, len(positions), _CHUNK):
        pos = positions[start : start + _CHUNK]
        centre = np.floor(pos)
        index = centre.astype(np.int64)[:, None] + offsets[None, :]
        slot = (pos[:, None] - index + _SINC_TAPS) * scale
        low = np.floor(slot).astype(np.int64)
        weight = slot - low
        kernel = table[low] + (table[np.minimum(low + 1, last)] - table[low]) * weight
        if loop is not None:
            begin, end = loop
            index = np.where(index >= begin, begin + np.mod(index - begin, end - begin), index)
        valid = (index >= 0) & (index < total)
        gathered = np.where(valid, source[np.clip(index, 0, total - 1)], 0.0)
        output[start : start + _CHUNK] = (gathered * kernel).sum(axis=1)
    return output


def _lowpass(audio: np.ndarray, cutoff_hz: float, sample_rate: int) -> np.ndarray:
    """二阶低通的幅频响应，直接在频域施加。"""
    spectrum = np.fft.rfft(audio)
    frequency = np.fft.rfftfreq(len(audio), 1.0 / sample_rate)
    return np.fft.irfft(spectrum / np.sqrt(1.0 + (frequency / cutoff_hz) ** 4), len(audio))


def _envelope(zone: Zone, pitch: int, duration: float, sample_rate: int, total: int) -> np.ndarray:
    time = np.arange(total) / sample_rate
    key = pitch - 60
    attack = zone.attack * 2.0 ** (zone.key_to_attack * key / 1200.0)
    hold = zone.hold * 2.0 ** (zone.key_to_hold * key / 1200.0)
    decay = zone.decay * 2.0 ** (zone.key_to_decay * key / 1200.0)
    sustain_db = 20.0 * np.log10(max(zone.sustain, 1e-9))

    gain = np.ones(total)
    if attack > 0.0:
        gain *= np.clip((time - zone.delay) / attack, 0.0, 1.0)
    else:
        gain *= time >= zone.delay

    hold_end = zone.delay + attack + hold
    fallen = np.clip((time - hold_end) / max(decay, 1e-9), 0.0, 1.0)
    gain *= 10.0 ** (-(fallen * -sustain_db) / 20.0)

    level_db = 20.0 * np.log10(np.maximum(gain, 1e-9))
    released = time > duration
    if released.any() and zone.release > 0.0:
        anchor = min(int(round(duration * sample_rate)), total - 1)
        start_db = level_db[anchor]
        ramp = np.clip((time[released] - duration) / zone.release, 0.0, 1.0)
        level_db[released] = start_db + (_SILENCE_DB - start_db) * ramp
        gain = 10.0 ** (level_db / 20.0)
    gain[released & (zone.release <= 0.0)] = 0.0
    return gain


def _pan_gains(zone: Zone) -> tuple[float, float]:
    if zone.sample.sample_type == LEFT_SAMPLE:
        return 1.0, 0.0
    if zone.sample.sample_type == RIGHT_SAMPLE:
        return 0.0, 1.0
    angle = (zone.pan + 1.0) * np.pi / 4.0
    return float(np.cos(angle)), float(np.sin(angle))


class Sampler:
    """按音高、力度、时值渲染单个音符。"""

    def __init__(
        self, font: SoundFont, *, bank: int = 0, preset: int = 0, cache_size: int = 256
    ) -> None:
        self._font = font
        self._preset = font.preset(bank, preset)
        self._cache: OrderedDict[tuple[int, int, int, int], np.ndarray] = OrderedDict()
        self._cache_size = cache_size
        self._lock = RLock()
        self._waves = OrderedDict()

    @property
    def preset_name(self) -> str:
        return self._preset.name

    @property
    def tail_seconds(self) -> float:
        """所有分区里最长的释音时间，混音时要在末尾留出这段。"""
        return max((zone.release for zone in self._preset.zones), default=0.0)

    def render(self, pitch: int, velocity: int, duration: float, sample_rate: int) -> np.ndarray:
        """返回 ``(采样数, 2)`` 的立体声，长度已含释音尾巴。"""
        velocity = min(max(int(velocity), 1), 127)
        key = (pitch, velocity, int(round(duration * sample_rate)), sample_rate)
        with self._lock:
            cached = self._cache.get(key)
            if cached is not None:
                self._cache.move_to_end(key)
                return cached

        zones = self._preset.zones_for(pitch, velocity)
        tail = max((zone.release for zone in zones), default=0.0)
        total = max(int(round((duration + tail) * sample_rate)), 1)
        mix = np.zeros((total, 2))
        for zone in zones:
            mix += self._render_zone(zone, pitch, velocity, duration, sample_rate, total)

        with self._lock:
            if total <= sample_rate * 4:
                self._cache[key] = mix
                if len(self._cache) > self._cache_size:
                    self._cache.popitem(last=False)
        return mix

    def _render_zone(
        self, zone: Zone, pitch: int, velocity: int, duration: float, sample_rate: int, total: int
    ) -> np.ndarray:
        # A rubato recording can give every note a unique length. Cache the
        # resampled PCM before applying the note-specific release envelope.
        key = (id(zone), pitch, sample_rate)
        with self._lock:
            wave = self._waves.get(key)
            if wave is not None:
                self._waves.move_to_end(key)
        if wave is None or len(wave) < total:
            wave = self._wave(zone, pitch, sample_rate, max(total, 2 * sample_rate))
            with self._lock:
                if len(wave) <= sample_rate * 6:
                    self._waves[key] = wave
                    if len(self._waves) > 192:
                        self._waves.popitem(last=False)
        audio = wave[:total] * _envelope(zone, pitch, duration, sample_rate, total)
        audio *= (velocity / 127.0) ** _VELOCITY_CURVE * zone.attenuation
        left, right = _pan_gains(zone)
        output = np.empty((total, 2))
        output[:, 0] = audio * left
        output[:, 1] = audio * right
        return output

    def _wave(self, zone: Zone, pitch: int, sample_rate: int, total: int):
        header = zone.sample
        source = self._font.sample_audio(header).astype(np.float64) / 32768.0
        if source.size == 0:
            return np.zeros(total)

        cents = pitch * zone.scale_tuning - zone.root_key * 100.0 - zone.tune_cents
        increment = 2.0 ** (cents / 1200.0) * header.sample_rate / sample_rate
        positions = np.arange(total) * increment

        loop: tuple[int, int] | None = None
        if _has_sustain_loop(zone):
            loop = (header.loop_start - header.start, header.loop_end - header.start)
            positions = _wrap_positions(positions, *loop)

        audio = _interpolate(source, positions, min(1.0, 1.0 / increment), loop)
        if zone.filter_cutoff < _NYQUIST_LIMIT and zone.filter_cutoff < sample_rate / 2:
            audio = _lowpass(audio, zone.filter_cutoff, sample_rate)
        return audio
