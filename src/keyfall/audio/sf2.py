"""SoundFont 2 解析器。

只解析合成钢琴音色所需的生成器；调制器、效果器发送量与滤波包络一律忽略。
"""

from __future__ import annotations

import struct
from dataclasses import dataclass
from pathlib import Path

import numpy as np

MONO_SAMPLE = 1
RIGHT_SAMPLE = 2
LEFT_SAMPLE = 4

_PRESET_HEADER = struct.Struct("<20sHHHIII")
_SAMPLE_HEADER = struct.Struct("<20sIIIIIBbHH")
_BAG = struct.Struct("<HH")
_GENERATOR = struct.Struct("<Hh")

_START_OFFSET = 0
_END_OFFSET = 1
_START_LOOP_OFFSET = 2
_END_LOOP_OFFSET = 3
_START_COARSE = 4
_INITIAL_FILTER_FC = 8
_INITIAL_FILTER_Q = 9
_END_COARSE = 12
_PAN = 17
_DELAY_VOL = 33
_ATTACK_VOL = 34
_HOLD_VOL = 35
_DECAY_VOL = 36
_SUSTAIN_VOL = 37
_RELEASE_VOL = 38
_KEY_TO_HOLD = 39
_KEY_TO_DECAY = 40
_INSTRUMENT = 41
_KEY_RANGE = 43
_VEL_RANGE = 44
_START_LOOP_COARSE = 45
_INITIAL_ATTENUATION = 48
_END_LOOP_COARSE = 50
_COARSE_TUNE = 51
_FINE_TUNE = 52
_SAMPLE_ID = 53
_SAMPLE_MODES = 54
_SCALE_TUNING = 56
_OVERRIDING_ROOT_KEY = 58
_KEY_TO_ATTACK = 62

_COARSE = 32768
_FULL_RANGE = 0x7F00
_MIN_TIMECENTS = -12000.0
_MAX_FC_CENTS = 13500.0
# SF2 的"绝对音分"以 8.176 Hz 为零点，13500 音分对应 20 kHz。
_CENTS_BASE_HZ = 8.176

# 未出现在分区里的生成器取这些默认值。
_DEFAULTS: dict[int, int] = {
    _START_OFFSET: 0,
    _END_OFFSET: 0,
    _START_LOOP_OFFSET: 0,
    _END_LOOP_OFFSET: 0,
    _START_COARSE: 0,
    _END_COARSE: 0,
    _START_LOOP_COARSE: 0,
    _END_LOOP_COARSE: 0,
    _INITIAL_FILTER_FC: 13500,
    _INITIAL_FILTER_Q: 0,
    _PAN: 0,
    _DELAY_VOL: -12000,
    _ATTACK_VOL: -12000,
    _HOLD_VOL: -12000,
    _DECAY_VOL: -12000,
    _SUSTAIN_VOL: 0,
    _RELEASE_VOL: -12000,
    _KEY_TO_HOLD: 0,
    _KEY_TO_DECAY: 0,
    _KEY_TO_ATTACK: 0,
    _INITIAL_ATTENUATION: 0,
    _COARSE_TUNE: 0,
    _FINE_TUNE: 0,
    _SCALE_TUNING: 100,
    _SAMPLE_MODES: 0,
    _OVERRIDING_ROOT_KEY: -1,
}

# 预设分区里不允许出现的生成器；出现也必须忽略。
_INVALID_IN_PRESET = frozenset(
    {
        _KEY_RANGE,
        _VEL_RANGE,
        _SAMPLE_ID,
        _START_OFFSET,
        _END_OFFSET,
        _START_LOOP_OFFSET,
        _END_LOOP_OFFSET,
        _START_COARSE,
        _END_COARSE,
        _START_LOOP_COARSE,
        _END_LOOP_COARSE,
    }
)


@dataclass(frozen=True)
class SampleHeader:
    name: str
    start: int
    end: int
    loop_start: int
    loop_end: int
    sample_rate: int
    original_pitch: int
    pitch_correction: int
    link: int
    sample_type: int

    @property
    def is_stereo_side(self) -> bool:
        return self.sample_type in (LEFT_SAMPLE, RIGHT_SAMPLE)


@dataclass(frozen=True)
class Zone:
    """一个可以直接拿去发声的分区：预设层与乐器层的生成器已经合并。"""

    key_low: int
    key_high: int
    vel_low: int
    vel_high: int
    sample: SampleHeader
    loop_mode: int
    root_key: int
    tune_cents: float
    scale_tuning: int
    attenuation: float
    pan: float
    delay: float
    attack: float
    hold: float
    decay: float
    sustain: float
    release: float
    key_to_hold: float
    key_to_decay: float
    key_to_attack: float
    filter_cutoff: float
    filter_resonance: float

    def matches(self, pitch: int, velocity: int) -> bool:
        return self.key_low <= pitch <= self.key_high and self.vel_low <= velocity <= self.vel_high


@dataclass(frozen=True)
class Preset:
    name: str
    bank: int
    number: int
    zones: tuple[Zone, ...]

    def zones_for(self, pitch: int, velocity: int) -> list[Zone]:
        return [zone for zone in self.zones if zone.matches(pitch, velocity)]


def _seconds(timecents: int) -> float:
    return 2.0 ** (max(timecents, _MIN_TIMECENTS) / 1200.0)


def _riff_chunks(data: bytes, start: int, end: int):
    position = start
    while position + 8 <= end:
        chunk_id = data[position : position + 4]
        size = struct.unpack_from("<I", data, position + 4)[0]
        yield chunk_id, position + 8, size
        position += 8 + size + (size & 1)


def _sub_chunks(data: bytes, start: int, size: int) -> dict[bytes, memoryview]:
    found: dict[bytes, memoryview] = {}
    view = memoryview(data)
    for chunk_id, offset, length in _riff_chunks(data, start, start + size):
        found[chunk_id] = view[offset : offset + length]
    return found


def _records(buffer: memoryview, layout: struct.Struct) -> list[tuple]:
    count = len(buffer) // layout.size
    return [layout.unpack_from(buffer, index * layout.size) for index in range(count)]


def _zone_generators(
    bags: list[tuple[int, int]], gens: list[tuple[int, int]], marker: int
) -> list[dict[int, int]]:
    """把 bag 表展开成每个分区的生成器表，并抽出全局分区。"""
    zones: list[dict[int, int]] = []
    for index in range(len(bags) - 1):
        first, last = bags[index][0], bags[index + 1][0]
        zones.append({gens[i][0]: gens[i][1] for i in range(first, last)})

    global_zone: dict[int, int] = {}
    if zones and marker not in zones[0]:
        global_zone = zones.pop(0)
    return [global_zone, *zones]


class SoundFont:
    def __init__(self, path: str | Path) -> None:
        data = Path(path).read_bytes()
        if data[:4] != b"RIFF" or data[8:12] != b"sfbk":
            raise ValueError(f"{path} 不是 SoundFont 2 文件")

        chunks: dict[bytes, memoryview] = {}
        for chunk_id, offset, size in _riff_chunks(data, 12, len(data)):
            if chunk_id == b"LIST":
                chunks.update(_sub_chunks(data, offset + 4, size - 4))
        self._data = np.frombuffer(chunks[b"smpl"], dtype="<i2")
        self.samples = self._read_samples(chunks[b"shdr"])
        self.presets = self._read_presets(chunks)

    # ---- 读取 ----

    def _read_samples(self, buffer: memoryview) -> list[SampleHeader]:
        headers = []
        for record in _records(buffer, _SAMPLE_HEADER)[:-1]:
            name, start, end, loop_start, loop_end, rate, pitch, correction, link, kind = record
            headers.append(
                SampleHeader(
                    name=name.rstrip(b"\0").decode("latin-1"),
                    start=start,
                    end=end,
                    loop_start=loop_start,
                    loop_end=loop_end,
                    sample_rate=rate,
                    original_pitch=pitch,
                    pitch_correction=correction,
                    link=link,
                    sample_type=kind,
                )
            )
        return headers

    def _read_presets(self, chunks: dict[bytes, memoryview]) -> list[Preset]:
        presets: list[Preset] = []
        headers = _records(chunks[b"phdr"], _PRESET_HEADER)
        bags = _records(chunks[b"pbag"], _BAG)
        gens = _records(chunks[b"pgen"], _GENERATOR)
        instrument_names = _records(chunks[b"inst"], struct.Struct("<20sH"))
        instrument_bags = _records(chunks[b"ibag"], _BAG)
        instrument_gens = _records(chunks[b"igen"], _GENERATOR)

        for index in range(len(headers) - 1):
            name, bank, number, _ = headers[index][:4]
            first, last = bags[index][0], bags[index + 1][0]
            preset_zones = [{gens[i][0]: gens[i][1]} for i in range(first, last)]
            presets.append(
                Preset(
                    name=name.rstrip(b"\0").decode("latin-1"),
                    bank=bank,
                    number=number,
                    zones=self._build_zones(
                        preset_zones, instrument_names, instrument_bags, instrument_gens
                    ),
                )
            )
        return presets

    def _build_zones(
        self,
        preset_zones: list[dict[int, int]],
        instrument_names: list[tuple],
        instrument_bags: list[tuple[int, int]],
        instrument_gens: list[tuple[int, int]],
    ) -> tuple[Zone, ...]:
        built: list[Zone] = []
        for preset_zone in preset_zones:
            preset_global = {k: v for k, v in preset_zone.items() if k not in _INVALID_IN_PRESET}
            instrument_index = preset_zone.get(_INSTRUMENT)
            if instrument_index is None or instrument_index >= len(instrument_names) - 1:
                continue
            instrument_global, *instrument_zones = _zone_generators(
                instrument_bags, instrument_gens, _SAMPLE_ID
            )
            for instrument_zone in instrument_zones:
                zone = self._resolve({**preset_global, **instrument_zone}, instrument_global)
                if zone is not None:
                    built.append(zone)
        return tuple(built)

    def _resolve(self, generators: dict[int, int], defaults: dict[int, int]) -> Zone | None:
        if _SAMPLE_ID not in generators:
            return None
        merged = {**_DEFAULTS, **defaults, **generators}
        sample = self.samples[generators[_SAMPLE_ID]]

        start = sample.start + merged[_START_OFFSET] + _COARSE * merged[_START_COARSE]
        end = sample.end + merged[_END_OFFSET] + _COARSE * merged[_END_COARSE]
        loop_start = (
            sample.loop_start + merged[_START_LOOP_OFFSET] + _COARSE * merged[_START_LOOP_COARSE]
        )
        loop_end = sample.loop_end + merged[_END_LOOP_OFFSET] + _COARSE * merged[_END_LOOP_COARSE]
        patched = SampleHeader(
            name=sample.name,
            start=max(start, 0),
            end=min(end, len(self._data)),
            loop_start=loop_start,
            loop_end=loop_end,
            sample_rate=sample.sample_rate,
            original_pitch=sample.original_pitch,
            pitch_correction=sample.pitch_correction,
            link=sample.link,
            sample_type=sample.sample_type,
        )
        if patched.end <= patched.start:
            return None

        root = merged[_OVERRIDING_ROOT_KEY]
        key_range = generators.get(_KEY_RANGE, _FULL_RANGE)
        vel_range = generators.get(_VEL_RANGE, _FULL_RANGE)
        return Zone(
            key_low=key_range & 0xFF,
            key_high=(key_range >> 8) & 0xFF,
            vel_low=vel_range & 0xFF,
            vel_high=(vel_range >> 8) & 0xFF,
            sample=patched,
            loop_mode=merged[_SAMPLE_MODES] & 0x03,
            root_key=root if root >= 0 else patched.original_pitch,
            tune_cents=100.0 * merged[_COARSE_TUNE] + merged[_FINE_TUNE] + patched.pitch_correction,
            scale_tuning=merged[_SCALE_TUNING],
            attenuation=10.0 ** (-merged[_INITIAL_ATTENUATION] / 200.0),
            pan=max(min(merged[_PAN] / 500.0, 1.0), -1.0),
            delay=_seconds(merged[_DELAY_VOL]),
            attack=_seconds(merged[_ATTACK_VOL]),
            hold=_seconds(merged[_HOLD_VOL]),
            decay=_seconds(merged[_DECAY_VOL]),
            sustain=10.0 ** (-merged[_SUSTAIN_VOL] / 200.0),
            release=_seconds(merged[_RELEASE_VOL]),
            key_to_hold=float(merged[_KEY_TO_HOLD]),
            key_to_decay=float(merged[_KEY_TO_DECAY]),
            key_to_attack=float(merged[_KEY_TO_ATTACK]),
            filter_cutoff=_CENTS_BASE_HZ
            * 2.0 ** (min(merged[_INITIAL_FILTER_FC], _MAX_FC_CENTS) / 1200.0),
            filter_resonance=10.0 ** (merged[_INITIAL_FILTER_Q] / 200.0),
        )

    # ---- 查询 ----

    @property
    def data(self) -> np.ndarray:
        """全部采样数据，int16，索引与 ``SampleHeader`` 的起止一致。"""
        return self._data

    def sample_audio(self, header: SampleHeader) -> np.ndarray:
        return self._data[header.start : header.end]

    def preset(self, bank: int = 0, number: int = 0) -> Preset:
        for candidate in self.presets:
            if candidate.bank == bank and candidate.number == number:
                return candidate
        if not self.presets:
            raise ValueError("这个音色库里没有可用的预设")
        return self.presets[0]
