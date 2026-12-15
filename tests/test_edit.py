import pytest

from keyfall.model import Hand, Note, Score
from keyfall.model.edit import MIN_DURATION, Edit, Editor, NoteState


def _editor() -> Editor:
    score = Score(divisions=480)
    score.add(Note(60, 0, 480, Hand.RIGHT))
    score.add(Note(48, 0, 1920, Hand.LEFT))
    return Editor(score)


def test_add_then_undo_then_redo():
    editor = _editor()

    note = editor.add_note(72, 480, 480, Hand.RIGHT)
    uid = note.uid
    assert len(editor.score.notes) == 3

    assert editor.undo() is True
    assert len(editor.score.notes) == 2

    assert editor.redo() is True
    restored = [n for n in editor.score.notes if n.uid == uid]
    assert len(restored) == 1
    assert restored[0] == note


def test_remove_then_undo_restores_same_note():
    editor = _editor()
    target = editor.score.notes[0]
    uid = target.uid

    editor.remove_notes([target])
    assert len(editor.score.notes) == 1

    editor.undo()
    restored = [n for n in editor.score.notes if n.uid == uid]
    assert len(restored) == 1
    assert restored[0] is target


def test_remove_uses_identity_not_equality():
    score = Score(divisions=480)
    first = score.add(Note(60, 0, 480, Hand.RIGHT))
    second = score.add(Note(60, 0, 480, Hand.RIGHT))
    editor = Editor(score)

    editor.remove_notes([second])

    assert len(score.notes) == 1
    assert score.notes[0] is first


def test_remove_rejects_foreign_note():
    score = Score(divisions=480)
    with pytest.raises(ValueError):
        score.remove(Note(60, 0, 480, Hand.RIGHT))


def test_move_then_undo():
    editor = _editor()
    target = editor.score.notes[0]

    editor.move_notes([target], delta_tick=240, delta_pitch=2)

    assert (target.start, target.pitch) == (240, 62)
    editor.undo()
    assert (target.start, target.pitch) == (0, 60)


def test_move_clamps_start_at_zero():
    editor = _editor()
    target = editor.score.notes[0]

    editor.move_notes([target], delta_tick=-480, delta_pitch=0)

    assert target.start == 0


def test_move_keeps_rests_resting():
    score = Score(divisions=480)
    rest = score.add(Note(None, 0, 480, Hand.RIGHT))
    editor = Editor(score)

    editor.move_notes([rest], delta_tick=0, delta_pitch=5)

    assert rest.pitch is None


def test_move_applies_to_every_note():
    editor = _editor()

    editor.move_notes(editor.score.notes, delta_tick=120, delta_pitch=1)

    assert [(n.start, n.pitch) for n in editor.score.notes] == [(120, 61), (120, 49)]


def test_resize_clamps_to_minimum():
    editor = _editor()
    target = editor.score.notes[0]

    editor.resize_notes([target], delta_ticks=-10_000)

    assert target.duration == MIN_DURATION


def test_set_hand_then_undo():
    editor = _editor()
    target = editor.score.notes[0]

    editor.set_hand([target], Hand.LEFT)
    assert target.hand is Hand.LEFT

    editor.undo()
    assert target.hand is Hand.RIGHT


def test_no_op_edit_does_not_touch_undo_stack():
    editor = _editor()

    editor.move_notes(editor.score.notes, delta_tick=0, delta_pitch=0)

    assert editor.can_undo is False


def test_new_edit_clears_redo_stack():
    editor = _editor()
    editor.move_notes(editor.score.notes, delta_tick=120, delta_pitch=0)
    editor.undo()
    assert editor.can_redo is True

    editor.set_hand(editor.score.notes, Hand.LEFT)

    assert editor.can_redo is False


def test_undo_and_redo_on_empty_stack():
    editor = _editor()
    assert editor.undo() is False
    assert editor.redo() is False


def test_commit_is_idempotent_after_live_preview():
    editor = _editor()
    target = editor.score.notes[0]
    before = [(target, NoteState.of(target))]

    target.start = 240
    target.pitch = 62

    editor.commit(Edit(before=before, after=[(target, NoteState.of(target))]))

    assert len(editor.score.notes) == 2
    editor.undo()
    assert (target.start, target.pitch) == (0, 60)
