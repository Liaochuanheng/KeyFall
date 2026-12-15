import pytest

from keyfall.model import Hand, Note, Score, Tempo
from keyfall.playback import Segment, Timeline


def _score(tempos: list[Tempo], end_tick: int = 1920) -> Score:
    score = Score(divisions=480)
    score.tempos.extend(tempos)
    score.add(Note(60, 0, end_tick, Hand.RIGHT))
    return score


def test_duration_at_120_bpm():
    timeline = Timeline(_score([Tempo(0, 120.0)]))
    assert timeline.duration == pytest.approx(2.0)


def test_duration_defaults_to_120_bpm_when_no_tempo():
    timeline = Timeline(_score([]))
    assert timeline.duration == pytest.approx(2.0)


def test_speed_halves_duration():
    timeline = Timeline(_score([Tempo(0, 120.0)]), speed=2.0)
    assert timeline.duration == pytest.approx(1.0)


def test_speed_scales_a_running_position():
    timeline = Timeline(_score([Tempo(0, 120.0)]))
    assert timeline.tick_to_seconds(960) == pytest.approx(1.0)
    timeline.set_speed(2.0)
    assert timeline.tick_to_seconds(960) == pytest.approx(0.5)


def test_seconds_to_tick_round_trips():
    timeline = Timeline(_score([Tempo(0, 90.0)]))
    for tick in (0, 240, 960, 1920):
        assert timeline.seconds_to_tick(timeline.tick_to_seconds(tick)) == tick


def test_tempo_change_applies_from_its_tick():
    score = _score([Tempo(0, 120.0), Tempo(960, 60.0)])
    timeline = Timeline(score)
    # 前半段 2 拍 120bpm = 1 秒；后半段 2 拍 60bpm = 2 秒
    assert timeline.tick_to_seconds(960) == pytest.approx(1.0)
    assert timeline.tick_to_seconds(1920) == pytest.approx(3.0)


def test_tempo_after_start_uses_default_before_it():
    score = _score([Tempo(960, 60.0)])
    timeline = Timeline(score)
    assert timeline.tick_to_seconds(960) == pytest.approx(1.0)


def test_advance_moves_forward():
    timeline = Timeline(_score([Tempo(0, 120.0)]))
    assert timeline.advance(0, 0.5) == 480


def test_advance_clamps_at_score_end():
    timeline = Timeline(_score([Tempo(0, 120.0)]))
    assert timeline.advance(1920, 5.0) == 1920


def test_advance_wraps_inside_loop():
    timeline = Timeline(_score([Tempo(0, 120.0)]))
    timeline.loop = Segment(480, 960)

    assert timeline.advance(480, 0.25) == 720
    assert timeline.advance(900, 0.5) == 480


def test_loop_rejects_empty_segment():
    with pytest.raises(ValueError):
        Segment(960, 960)


def test_speed_must_be_positive():
    with pytest.raises(ValueError):
        Timeline(_score([]), speed=0.0)
