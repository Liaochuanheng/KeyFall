import pytest

from keyfall.model import Hand, Note, Score, TimeSignature


def test_add_assigns_unique_uids():
    score = Score()
    first = score.add(Note(60, 0, 480, Hand.RIGHT))
    second = score.add(Note(62, 480, 480, Hand.RIGHT))
    assert first.uid > 0
    assert second.uid > first.uid


def test_constructor_assigns_uids():
    score = Score(notes=[Note(60, 0, 480, Hand.RIGHT), Note(62, 480, 480, Hand.LEFT)])
    assert len({note.uid for note in score.notes}) == 2
    assert all(note.uid > 0 for note in score.notes)


def test_end_tick(sample_score: Score):
    assert sample_score.end_tick == 3840


def test_measures_use_time_signature(sample_score: Score):
    measures = sample_score.measures()
    assert [(m.number, m.start, m.end) for m in measures] == [(1, 0, 1920), (2, 1920, 3840)]


def test_measures_follow_time_signature_change():
    score = Score(divisions=480)
    score.time_signatures.append(TimeSignature(0, 3, 4))
    score.time_signatures.append(TimeSignature(1440, 4, 4))
    score.add(Note(60, 0, 2880, Hand.RIGHT))
    assert [(m.start, m.end, m.numerator) for m in score.measures()] == [
        (0, 1440, 3),
        (1440, 3360, 4),
    ]


def test_empty_score_has_no_measures():
    assert Score().measures() == []


def test_time_signature_defaults_to_four_four():
    assert Score().time_signature_at(0) == TimeSignature(0, 4, 4)


def test_measure_length_rejects_empty_measure():
    with pytest.raises(ValueError):
        Score().measure_length(TimeSignature(0, 0, 4))


def test_notes_of_filters_by_hand(sample_score: Score):
    assert len(sample_score.notes_of(Hand.RIGHT)) == 3
    assert len(sample_score.notes_of(Hand.LEFT)) == 2
