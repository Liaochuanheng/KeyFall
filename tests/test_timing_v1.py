"""Timing regressions built from small, synthetic scores and recordings."""

from pathlib import Path

import mido
import numpy as np
import pytest

from keyfall.io import load_midi, load_musicxml, save_musicxml
from keyfall.model import Hand, Note, Score, Tempo, TimeSignature
from keyfall.omr.base import Recognition
from keyfall.omr.rhythm import join_pages, read_score
from keyfall.playback.align import RATE, calibrated_tempos, match_attacks
from keyfall.playback.timeline import Timeline
from keyfall.validate import validate


def test_midi_keeps_retriggers_program_pedal_and_tempo(tmp_path):
    midi = mido.MidiFile(ticks_per_beat=960)
    part = midi.add_track()
    part.extend(
        [
            mido.Message("program_change", program=1),
            mido.Message("note_on", note=60, time=0),
            mido.Message("control_change", control=64, value=127, time=240),
            mido.Message("note_on", note=60, time=240),
            mido.Message("note_off", note=60, time=480),
            mido.MetaMessage("set_tempo", tempo=1_000_000),
            mido.Message("note_on", note=60, velocity=0, time=960),
        ]
    )
    path = tmp_path / "a.mid"
    midi.save(str(path))
    s = load_midi(path)
    assert [(n.start, n.end) for n in s.notes] == [(0, 960), (480, 1920)]
    assert Timeline(s).duration == pytest.approx(1.5)


def _note(length, beam="", pitch="C"):
    return (
        f"<note><pitch><step>{pitch}</step><octave>4</octave></pitch>"
        f"<duration>{length}</duration><voice>1</voice><staff>1</staff>"
        f"<beam>{beam}</beam><!-- imgpos: 20, 40 --></note>"
    )


def _sample(tmp_path: Path):
    head = (
        "<score-partwise><part><measure><attributes><divisions>12</divisions>"
        "<time><beats>4</beats><beat-type>4</beat-type></time></attributes>"
    )
    run = "".join(_note(3, b) for b in ["begin", "continue", "continue", "continue", "end"])
    bars = [_note(12), _note(12) + run * 2 + _note(12), _note(48)]
    path = tmp_path / "a.musicxml"
    path.write_text(head + "</measure><measure>".join(bars) + "</measure></part></score-partwise>")
    return path


def test_pickup_beams_and_bar_recovery(tmp_path):
    s = read_score(_sample(tmp_path))
    assert s.pickup == 480
    assert s.repairs == [480]
    assert [m.start for m in s.measures()] == [0, 480, 2400]
    assert [n.start for n in s.notes[2:12]] == list(range(960, 1920, 96))
    assert s.notes[-1].start == 2400
    assert s.notes[-1].imgpos == (20, 40)
    assert s.end_tick == 4320
    assert any(i.kind == "repair" for i in validate(s))


def test_a_short_following_page_is_not_a_second_pickup(tmp_path):
    xml = _sample(tmp_path)
    p = Recognition(read_score(xml), tmp_path / "1.png")
    q = Recognition(read_score(xml, first_page=False), tmp_path / "2.png")
    a = join_pages([p, q])
    assert a.pages == (p.image, q.image)
    assert a.score.notes[len(p.score.notes)].start == 4320
    assert a.score.notes[-1].page == 1
    assert len({n.uid for n in a.score.notes}) == len(a.score.notes)
    assert a.score.end_tick == 4320 + 5760


def test_xml_polyphony_pickup_ties_and_tempo(tmp_path):
    s = Score(
        pickup=480,
        time_signatures=[TimeSignature(0, 4, 4)],
        tempos=[Tempo(0, 70), Tempo(720, 133.7)],
    )
    for pitch, start, dur, hand in [
        (60, 0, 480, Hand.RIGHT),
        (64, 480, 2400, Hand.RIGHT),
        (69, 480, 2400, Hand.RIGHT),
        (76, 720, 1680, Hand.RIGHT),
        (40, 480, 1920, Hand.LEFT),
        (47, 480, 1920, Hand.LEFT),
        (52, 480, 1920, Hand.LEFT),
        (40, 2400, 480, Hand.LEFT),
    ]:
        s.add(Note(pitch, start, dur, hand))
    path = tmp_path / "poly.musicxml"
    save_musicxml(s, path)
    out = load_musicxml(path)

    def fp(score):
        return sorted((n.start, n.end, n.pitch, n.hand.value) for n in score.notes if not n.is_rest)

    assert fp(s) == fp(out)
    assert out.pickup == s.pickup
    assert Timeline(out).duration == pytest.approx(Timeline(s).duration)


def test_alignment_known_recording_with_intro_and_change_of_tempo():
    score = Score(tempos=[Tempo(0, 120)])
    notes = [60, 67, 71, 62, 74, 65, 69, 63, 70, 66, 76, 68, 72, 65, 67, 70]
    samples = np.zeros(RATE * 10, dtype="f")
    origin = 0.87
    starts = []
    for i, pitch in enumerate(notes):
        score.add(Note(pitch, 480 * i, 300, Hand.RIGHT))
        t = origin + min(i, 7) * 0.46 + max(i - 7, 0) * 0.58
        starts.append(t)
        pos = round(t * RATE)
        x = np.arange(int(0.32 * RATE)) / RATE
        samples[pos : pos + len(x)] += np.sin(
            2 * np.pi * x * 440 * 2 ** ((pitch - 69) / 12)
        ) * np.exp(-x * 8)
    result = match_attacks(score, samples)
    assert result.offset == pytest.approx(origin, abs=0.035)
    score.tempos = calibrated_tempos(score, result.anchors)
    tl = Timeline(score)
    errors = [abs(tl.tick_to_seconds(i * 480) + result.offset - t) for i, t in enumerate(starts)]
    assert max(errors) < 0.075


def test_two_marks_preserve_tempo_ratio_within_each_segment():
    score = Score(tempos=[Tempo(0, 120), Tempo(480, 60)])
    score.tempos = calibrated_tempos(score, [(960, 3), (1440, 3.5)])
    tl = Timeline(score)
    assert [tl.tick_to_seconds(i * 480) for i in range(4)] == pytest.approx([0, 1, 3, 3.5])
    with pytest.raises(ValueError):
        calibrated_tempos(score, [(960, 2), (1440, 1)])
    for t in range(1800):
        assert tl.seconds_to_tick(tl.tick_to_seconds(t)) == t


def test_silent_reference_is_rejected():
    score = Score(notes=[Note(60, k * 480, 480, Hand.RIGHT) for k in range(10)])
    with pytest.raises(ValueError, match="没有声音"):
        match_attacks(score, np.zeros(RATE * 5))


def test_off_grid_rest_and_missing_tail_do_not_crash_validation():
    s = Score(notes=[Note(None, 0, 160, Hand.LEFT), Note(65, 160, 320, Hand.RIGHT)])
    assert validate(s)
