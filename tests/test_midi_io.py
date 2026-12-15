from pathlib import Path

from keyfall.io import load_midi, save_midi
from keyfall.model import Hand, KeySignature, Note, Score, Tempo, TimeSignature


def _fingerprint(score: Score) -> list[tuple[int | None, int, int, Hand]]:
    return sorted(
        (note.pitch, note.start, note.duration, note.hand)
        for note in score.notes
        if note.pitch is not None
    )


def test_round_trip_preserves_notes_and_metadata(sample_score: Score, tmp_path: Path):
    path = tmp_path / "sample.mid"
    save_midi(sample_score, path)

    loaded = load_midi(path)

    assert _fingerprint(loaded) == _fingerprint(sample_score)
    assert loaded.divisions == sample_score.divisions
    assert loaded.time_signatures == [TimeSignature(0, 4, 4)]
    assert loaded.key_signatures == [KeySignature(0, 0)]
    assert loaded.tempos == [Tempo(0, 120.0)]


def test_rests_are_not_written(sample_score: Score, tmp_path: Path):
    path = tmp_path / "sample.mid"
    save_midi(sample_score, path)

    loaded = load_midi(path)

    assert all(note.pitch is not None for note in loaded.notes)


def test_single_track_splits_hands_by_pitch(tmp_path: Path):
    score = Score(divisions=480)
    score.add(Note(72, 0, 480, Hand.RIGHT))
    score.add(Note(48, 0, 480, Hand.RIGHT))
    path = tmp_path / "single.mid"
    save_midi(score, path)

    loaded = load_midi(path)

    assert {note.pitch: note.hand for note in loaded.notes} == {72: Hand.RIGHT, 48: Hand.LEFT}


def test_two_tracks_keep_hand_assignment(sample_score: Score, tmp_path: Path):
    path = tmp_path / "sample.mid"
    save_midi(sample_score, path)

    loaded = load_midi(path)

    assert {note.hand for note in loaded.notes_of(Hand.LEFT)} == {Hand.LEFT}
    assert 48 in {note.pitch for note in loaded.notes_of(Hand.LEFT)}
