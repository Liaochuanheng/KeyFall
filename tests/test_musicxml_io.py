from pathlib import Path

from music21 import meter, stream
from music21 import note as m21note
from music21.tie import Tie

from keyfall.io import load_musicxml, save_musicxml
from keyfall.model import Hand, Score, TimeSignature


def _fingerprint(score: Score) -> list[tuple[int | None, int, int, Hand]]:
    return sorted(
        (note.pitch, note.start, note.duration, note.hand)
        for note in score.notes
        if note.pitch is not None
    )


def test_round_trip_preserves_notes(sample_score: Score, tmp_path: Path):
    path = tmp_path / "sample.musicxml"
    save_musicxml(sample_score, path)

    loaded = load_musicxml(path)

    assert _fingerprint(loaded) == _fingerprint(sample_score)
    assert loaded.title == "Sample"
    assert loaded.composer == "keyfall"
    assert loaded.time_signatures == [TimeSignature(0, 4, 4)]


def test_round_trip_preserves_rests(sample_score: Score, tmp_path: Path):
    path = tmp_path / "sample.musicxml"
    save_musicxml(sample_score, path)

    loaded = load_musicxml(path)

    left_rests = [note for note in loaded.notes_of(Hand.LEFT) if note.pitch is None]
    assert [(note.start, note.duration) for note in left_rests] == [(1920, 1920)]


def test_tied_notes_are_merged(tmp_path: Path):
    score = stream.Score()
    part = stream.Part()
    part.insert(0, meter.TimeSignature("4/4"))
    first = m21note.Note(60, quarterLength=1.0)
    first.tie = Tie("start")
    second = m21note.Note(60, quarterLength=1.0)
    second.tie = Tie("stop")
    part.insert(0, first)
    part.insert(1, second)
    score.insert(0, part)
    path = tmp_path / "tie.musicxml"
    score.write("musicxml", fp=str(path))

    loaded = load_musicxml(path)

    notes = [note for note in loaded.notes if note.pitch == 60]
    assert len(notes) == 1
    assert (notes[0].start, notes[0].duration) == (0, 960)


def test_two_time_signatures_are_kept_in_order(tmp_path: Path):
    """大谱表的两行谱表各带一份拍号，去重后要按位置排序而不是按对象比较。"""
    score = stream.Score()
    part = stream.Part()
    part.insert(0, meter.TimeSignature("4/4"))
    part.insert(4, meter.TimeSignature("3/4"))
    part.insert(0, m21note.Note(60, quarterLength=4.0))
    part.insert(4, m21note.Note(62, quarterLength=3.0))
    score.insert(0, part)
    path = tmp_path / "meters.musicxml"
    score.write("musicxml", fp=str(path))

    loaded = load_musicxml(path)

    assert loaded.time_signatures == [TimeSignature(0, 4, 4), TimeSignature(1920, 3, 4)]
