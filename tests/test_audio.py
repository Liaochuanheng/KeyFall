"""音频合成测试。

音色库在测试里现造：一个 440 Hz 的正弦波，根音 69。这样每个断言都能算得准，
不依赖外部下载的素材。
"""

from __future__ import annotations

import struct

import numpy as np
import pytest

from keyfall.audio import Sampler, SoundFont, read_wav, render_score, write_wav
from keyfall.model import Hand, Note, Score, Tempo
from keyfall.playback import Timeline

RATE = 44100
ROOT = 69
SOURCE_HZ = 440.0

_KEY_RANGE = 43
_VEL_RANGE = 44
_INSTRUMENT = 41
_SAMPLE_ID = 53
_SAMPLE_MODES = 54


def _chunk(chunk_id: bytes, payload: bytes) -> bytes:
    return chunk_id + struct.pack("<I", len(payload)) + payload + b"\0" * (len(payload) & 1)


def _list(form: bytes, payload: bytes) -> bytes:
    return _chunk(b"LIST", form + payload)


def _name(text: str) -> bytes:
    return text.encode("latin-1").ljust(20, b"\0")


def _generator(oper: int, amount: int) -> bytes:
    return struct.pack("<Hh", oper, amount)


def build_sf2(
    pcm: np.ndarray,
    *,
    rate: int = RATE,
    root: int = ROOT,
    loop: tuple[int, int] = (0, 0),
    loop_mode: int = 0,
    key_range: tuple[int, int] = (0, 127),
) -> bytes:
    """拼一个只有单个预设、单个乐器、单个采样的最小 SoundFont 2。"""
    pcm = np.asarray(pcm, dtype="<i2")
    low, high = key_range
    range_value = low | (high << 8)

    phdr = struct.pack("<20sHHHIII", _name("test"), 0, 0, 0, 0, 0, 0)
    phdr += struct.pack("<20sHHHIII", _name("EOP"), 0, 0, 1, 0, 0, 0)
    pbag = struct.pack("<HH", 0, 0) + struct.pack("<HH", 2, 0)
    pgen = _generator(_KEY_RANGE, range_value) + _generator(_INSTRUMENT, 0) + _generator(0, 0)
    inst = struct.pack("<20sH", _name("test"), 0) + struct.pack("<20sH", _name("EOI"), 1)
    ibag = struct.pack("<HH", 0, 0) + struct.pack("<HH", 4, 0)
    imod = b"\0" * 10
    igen = (
        _generator(_KEY_RANGE, range_value)
        + _generator(_VEL_RANGE, 0x7F00)
        + _generator(_SAMPLE_ID, 0)
        + _generator(_SAMPLE_MODES, loop_mode)
        + _generator(0, 0)
    )
    shdr = struct.pack(
        "<20sIIIIIBbHH", _name("test"), 0, len(pcm), loop[0], loop[1], rate, root, 0, 0, 1
    )
    shdr += struct.pack("<20sIIIIIBbHH", _name("EOS"), 0, 0, 0, 0, 0, 0, 0, 0, 0)

    pdta = b"".join(
        _chunk(chunk_id, payload)
        for chunk_id, payload in (
            (b"phdr", phdr),
            (b"pbag", pbag),
            (b"pgen", pgen),
            (b"inst", inst),
            (b"ibag", ibag),
            (b"imod", imod),
            (b"igen", igen),
            (b"shdr", shdr),
        )
    )
    body = _list(b"INFO", _chunk(b"ifil", struct.pack("<HH", 2, 1)))
    body += _list(b"sdta", _chunk(b"smpl", pcm.tobytes()))
    body += _list(b"pdta", pdta)
    return b"RIFF" + struct.pack("<I", 4 + len(body)) + b"sfbk" + body


def sine(seconds: float, hz: float = SOURCE_HZ) -> np.ndarray:
    time = np.arange(int(seconds * RATE)) / RATE
    return np.round(np.sin(2 * np.pi * hz * time) * 30000).astype(np.int16)


def frequency(mono: np.ndarray, lo: float, hi: float) -> float:
    size = 1 << 20
    spectrum = np.abs(np.fft.rfft(mono * np.hanning(len(mono)), size))
    axis = np.fft.rfftfreq(size, 1.0 / RATE)
    index = np.flatnonzero((axis >= lo) & (axis <= hi))
    peak = index[np.argmax(spectrum[index])]
    left, middle, right = spectrum[peak - 1], spectrum[peak], spectrum[peak + 1]
    curve = left - 2 * middle + right
    shift = 0.5 * (left - right) / curve if curve else 0.0
    return axis[peak] + shift * (axis[1] - axis[0])


@pytest.fixture
def font(tmp_path):
    path = tmp_path / "test.sf2"
    path.write_bytes(build_sf2(sine(2.0)))
    return SoundFont(path)


@pytest.fixture
def sampler(font):
    return Sampler(font)


def _score(notes: list[tuple[int, int, int]], bpm: float = 120.0) -> Score:
    score = Score(divisions=480)
    score.tempos.append(Tempo(0, bpm))
    for pitch, start, duration in notes:
        score.add(Note(pitch, start, duration, Hand.RIGHT))
    return score


# ---- 解析 ----


def test_parses_single_preset_and_zone(font):
    preset = font.preset()
    assert (preset.name, preset.bank, preset.number) == ("test", 0, 0)
    assert len(preset.zones) == 1
    zone = preset.zones[0]
    assert (zone.key_low, zone.key_high) == (0, 127)
    assert (zone.vel_low, zone.vel_high) == (0, 127)
    assert zone.root_key == ROOT
    assert zone.sample.sample_rate == RATE


def test_key_range_limits_which_pitches_sound(tmp_path):
    path = tmp_path / "narrow.sf2"
    path.write_bytes(build_sf2(sine(1.0), key_range=(60, 64)))
    sampler = Sampler(SoundFont(path))
    assert sampler.render(62, 100, 0.2, RATE).any()
    assert not sampler.render(40, 100, 0.2, RATE).any()


def test_rejects_non_soundfont_file(tmp_path):
    path = tmp_path / "bogus.sf2"
    path.write_bytes(b"RIFF\x00\x00\x00\x00WAVEjunk")
    with pytest.raises(ValueError):
        SoundFont(path)


# ---- 重采样 ----


@pytest.mark.parametrize("semitones", [-9, -5, -2, -1, 1, 2, 5, 9])
def test_pitch_shift_hits_the_exact_frequency(sampler, semitones):
    audio = sampler.render(ROOT + semitones, 127, 1.0, RATE).mean(axis=1)
    wanted = SOURCE_HZ * 2 ** (semitones / 12)
    measured = frequency(audio, wanted * 0.8, wanted * 1.2)
    assert measured == pytest.approx(wanted, rel=1e-4)


def test_root_pitch_passes_the_sample_through(sampler):
    audio = sampler.render(ROOT, 127, 0.5, RATE).mean(axis=1)
    assert frequency(audio, SOURCE_HZ * 0.8, SOURCE_HZ * 1.2) == pytest.approx(SOURCE_HZ, rel=1e-4)


def test_outside_the_sample_is_silent(sampler):
    # 2 秒的采样，按住 4 秒：2 秒之后必须无声，而不是把起音重放一遍。
    audio = sampler.render(ROOT, 127, 4.0, RATE).mean(axis=1)
    assert np.abs(audio[: int(1.0 * RATE)]).max() > 0.1
    assert np.abs(audio[int(2.5 * RATE) :]).max() < 1e-6


def test_whole_sample_loop_is_ignored(tmp_path):
    path = tmp_path / "whole.sf2"
    pcm = sine(0.2)
    path.write_bytes(build_sf2(pcm, loop=(0, len(pcm)), loop_mode=1))
    audio = Sampler(SoundFont(path)).render(ROOT, 127, 1.0, RATE).mean(axis=1)
    assert np.abs(audio[: int(0.1 * RATE)]).max() > 0.1
    assert np.abs(audio[int(0.4 * RATE) :]).max() < 1e-6


def test_sustain_loop_keeps_ringing(tmp_path):
    # 441 Hz 的周期恰好是 100 个样本，循环区取整 40 个周期才能首尾相接。
    path = tmp_path / "sustain.sf2"
    pcm = sine(0.2, 441.0)
    path.write_bytes(build_sf2(pcm, loop=(4410, 8410), loop_mode=1))
    audio = Sampler(SoundFont(path)).render(ROOT, 127, 1.0, RATE).mean(axis=1)
    tail = audio[int(0.5 * RATE) : int(0.9 * RATE)]
    assert np.abs(tail).max() > 0.1
    assert frequency(tail, 441.0 * 0.8, 441.0 * 1.2) == pytest.approx(441.0, rel=1e-3)


def test_note_stops_after_release(sampler):
    audio = sampler.render(ROOT, 127, 0.2, RATE).mean(axis=1)
    assert np.abs(audio).max() > 0.1
    assert len(audio) == pytest.approx((0.2 + sampler.tail_seconds) * RATE, abs=2)
    assert np.abs(audio[-8:]).max() < 1e-4


def test_velocity_scales_loudness(sampler):
    soft = np.abs(sampler.render(ROOT, 40, 0.3, RATE)).max()
    loud = np.abs(sampler.render(ROOT, 127, 0.3, RATE)).max()
    assert soft < loud


# ---- 乐谱渲染 ----


def test_onset_lands_on_the_tempo_grid(sampler):
    score = _score([(ROOT, 960, 480)])
    audio = render_score(score, Timeline(score), sampler, RATE)
    onset = int(np.argmax(np.abs(audio).max(axis=1) > 1e-4)) / RATE
    assert onset == pytest.approx(1.0, abs=0.005)


def test_slow_motion_scales_time_without_detuning(sampler):
    score = _score([(ROOT, 0, 1920)])
    lengths = {}
    for speed in (0.5, 1.0, 2.0):
        timeline = Timeline(score, speed=speed)
        audio = render_score(score, timeline, sampler, RATE)
        lengths[speed] = len(audio) / RATE
        body = audio[int(0.05 * RATE) : int(0.45 * RATE)].mean(axis=1)
        assert frequency(body, SOURCE_HZ * 0.8, SOURCE_HZ * 1.2) == pytest.approx(
            SOURCE_HZ, rel=1e-3
        )
    assert lengths[0.5] > lengths[1.0] > lengths[2.0]
    assert lengths[0.5] - lengths[2.0] == pytest.approx(3.0, abs=0.05)


def test_segment_keeps_a_note_that_is_already_sounding(sampler):
    score = _score([(ROOT, 0, 1920)])
    audio = render_score(score, Timeline(score), sampler, RATE, start_tick=960, end_tick=1920)
    assert audio[: int(0.5 * RATE)].any()


def test_rests_render_as_silence(sampler):
    score = Score(divisions=480)
    score.tempos.append(Tempo(0, 120.0))
    score.add(Note(None, 0, 960, Hand.RIGHT))
    audio = render_score(score, Timeline(score), sampler, RATE)
    assert not audio.any()


def test_render_is_normalised_below_full_scale(sampler):
    score = _score([(ROOT, 0, 480), (ROOT + 7, 0, 480), (ROOT + 12, 0, 480)])
    audio = render_score(score, Timeline(score), sampler, RATE)
    assert np.abs(audio).max() == pytest.approx(0.89, abs=1e-6)


def test_empty_score_renders_silence(sampler):
    score = Score(divisions=480)
    audio = render_score(score, Timeline(score), sampler, RATE)
    assert not audio.any()


# ---- WAV ----


def test_wav_round_trip(tmp_path, sampler):
    score = _score([(ROOT, 0, 960)])
    audio = render_score(score, Timeline(score), sampler, RATE)
    path = tmp_path / "out.wav"
    write_wav(path, audio, RATE)
    restored, rate = read_wav(path)
    assert rate == RATE
    assert restored.shape == audio.shape
    assert np.abs(restored - audio).max() < 1e-4
