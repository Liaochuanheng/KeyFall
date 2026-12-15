"""乐理校验规则测试。"""

from __future__ import annotations

from keyfall.model import Hand, Note, Score, TimeSignature
from keyfall.validate import check_clashes, check_measures, check_range, check_rhythm, validate


def _score(*notes: Note) -> Score:
    score = Score(divisions=480)
    score.time_signatures.append(TimeSignature(0, 4, 4))
    for note in notes:
        score.add(note)
    score.sort()
    return score


def test_pitch_outside_88_keys_is_an_error():
    low = Note(20, 0, 480, Hand.LEFT)
    high = Note(109, 480, 480, Hand.RIGHT)
    score = _score(low, high, Note(60, 960, 480, Hand.RIGHT), Note(None, 0, 480, Hand.LEFT))

    issues = check_range(score)

    assert [(issue.tick, issue.notes) for issue in issues] == [(0, (low,)), (480, (high,))]
    assert all(issue.severity == "error" for issue in issues)


def test_pitches_at_the_edges_of_88_keys_are_fine():
    score = _score(Note(21, 0, 480, Hand.LEFT), Note(108, 0, 480, Hand.RIGHT))

    assert check_range(score) == []


def test_overlapping_notes_of_one_hand_clash():
    first = Note(60, 0, 960, Hand.RIGHT)
    second = Note(60, 480, 480, Hand.RIGHT)
    score = _score(first, second, Note(60, 0, 960, Hand.LEFT))

    issues = check_clashes(score)

    assert len(issues) == 1
    assert issues[0].notes == (first, second)
    assert issues[0].tick == 480


def test_notes_that_only_touch_do_not_clash():
    score = _score(Note(60, 0, 480, Hand.RIGHT), Note(60, 480, 480, Hand.RIGHT))

    assert check_clashes(score) == []


def test_off_grid_rhythm_is_a_warning():
    first = Note(60, 0, 320, Hand.RIGHT)
    second = Note(62, 320, 480, Hand.RIGHT)
    score = _score(first, second)

    issues = check_rhythm(score)

    assert [issue.notes for issue in issues] == [(first,), (second,)]
    assert all(issue.severity == "warning" for issue in issues)


def test_sixteenth_grid_is_clean():
    score = _score(Note(60, 0, 120, Hand.RIGHT), Note(62, 120, 480, Hand.RIGHT))

    assert check_rhythm(score) == []


def test_gap_in_a_measure_is_reported_at_the_gap():
    score = _score(
        Note(60, 0, 960, Hand.RIGHT),
        Note(None, 0, 1920, Hand.LEFT),
    )

    issues = check_measures(score)

    assert len(issues) == 1
    assert issues[0].tick == 960
    assert issues[0].message == "第 1 小节右手缺 2 拍"


def test_full_measures_and_rests_close_the_bar():
    score = _score(
        Note(60, 0, 960, Hand.RIGHT),
        Note(62, 960, 960, Hand.RIGHT),
        Note(None, 0, 1920, Hand.LEFT),
    )

    assert check_measures(score) == []


def test_overlapping_notes_still_close_the_bar():
    score = _score(
        Note(60, 0, 1920, Hand.RIGHT),
        Note(64, 480, 480, Hand.RIGHT),
        Note(48, 0, 1920, Hand.LEFT),
    )

    assert check_measures(score) == []


def test_validate_sorts_by_position():
    score = _score(
        Note(60, 0, 320, Hand.RIGHT),
        Note(20, 960, 960, Hand.LEFT),
        Note(48, 0, 1920, Hand.LEFT),
    )

    issues = validate(score)

    assert [issue.tick for issue in issues] == sorted(issue.tick for issue in issues)
    assert {issue.kind for issue in issues} == {"range", "rhythm", "measure"}
