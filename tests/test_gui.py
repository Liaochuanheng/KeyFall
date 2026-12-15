"""卷帘交互测试：用真实的鼠标和键盘事件驱动 widget。"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QKeyEvent, QMouseEvent
from PySide6.QtWidgets import QApplication

from keyfall.gui.piano_roll import (
    DEFAULT_PX_PER_TICK,
    KEYBOARD_WIDTH,
    MAX_PITCH,
    ROW_HEIGHT,
    PianoRoll,
)
from keyfall.model import Hand, Note, Score
from keyfall.model.edit import Editor
from keyfall.palette import HAND_COLORS, PLAYHEAD


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def roll(app):
    score = Score(divisions=480)
    score.add(Note(60, 0, 480, Hand.RIGHT))
    score.add(Note(62, 960, 480, Hand.RIGHT))
    editor = Editor(score)
    widget = PianoRoll(editor)
    widget.resize(900, 320)
    widget.show()
    QApplication.processEvents()
    widget.horizontalScrollBar().setValue(0)
    widget.verticalScrollBar().setValue(max((MAX_PITCH - 61) * ROW_HEIGHT - 120, 0))
    return widget, editor


def _to_viewport(widget: PianoRoll, content: QPoint) -> QPoint:
    return QPoint(
        content.x() + KEYBOARD_WIDTH - widget.horizontalScrollBar().value(),
        content.y() - widget.verticalScrollBar().value(),
    )


def _centre(widget: PianoRoll, note: Note) -> QPoint:
    return _to_viewport(widget, widget._note_rect(note).center())


def _edge(widget: PianoRoll, note: Note) -> QPoint:
    rect = widget._note_rect(note)
    return _to_viewport(widget, QPoint(rect.right() - 2, rect.center().y()))


LEFT = Qt.MouseButton.LeftButton
NONE = Qt.MouseButton.NoButton


def _mouse(widget, event_type, point, button, buttons):
    event = QMouseEvent(
        event_type, QPointF(point), QPointF(point), button, buttons, Qt.KeyboardModifier.NoModifier
    )
    QApplication.sendEvent(widget.viewport(), event)


def _press(widget, point):
    _mouse(widget, QEvent.Type.MouseButtonPress, point, LEFT, LEFT)


def _move(widget, point):
    _mouse(widget, QEvent.Type.MouseMove, point, NONE, LEFT)


def _release(widget, point):
    _mouse(widget, QEvent.Type.MouseButtonRelease, point, LEFT, NONE)


def _key(widget, key, modifiers=Qt.KeyboardModifier.NoModifier):
    event = QKeyEvent(QEvent.Type.KeyPress, key, modifiers)
    QApplication.sendEvent(widget, event)


def test_drag_moves_note_and_undo_restores(roll):
    widget, editor = roll
    note = editor.score.notes[0]
    origin = _centre(widget, note)
    target = origin + QPoint(200, 0)

    _press(widget, origin)
    _move(widget, target)
    _release(widget, target)

    assert note.start > 0
    widget.undo()
    assert note.start == 0


def test_drag_changes_pitch(roll):
    widget, editor = roll
    note = editor.score.notes[0]
    origin = _centre(widget, note)
    target = origin + QPoint(0, -ROW_HEIGHT)

    _press(widget, origin)
    _move(widget, target)
    _release(widget, target)

    assert note.pitch == 61


def test_dragging_right_edge_resizes(roll):
    widget, editor = roll
    note = editor.score.notes[0]
    origin = _edge(widget, note)
    target = origin + QPoint(120, 0)

    _press(widget, origin)
    _move(widget, target)
    _release(widget, target)

    assert note.duration > 480
    assert note.start == 0


def test_double_click_adds_note(roll):
    widget, editor = roll
    empty = QPoint(600, 40)

    _mouse(
        widget,
        QEvent.Type.MouseButtonDblClick,
        empty,
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
    )

    assert len(editor.score.notes) == 3
    assert widget.selected_notes


def test_delete_removes_selected_note(roll):
    widget, editor = roll
    note = editor.score.notes[0]
    point = _centre(widget, note)

    _press(widget, point)
    _release(widget, point)
    _key(widget, Qt.Key.Key_Delete)

    assert note not in editor.score.notes
    assert len(editor.score.notes) == 1


def test_arrow_key_nudges_pitch(roll):
    widget, editor = roll
    note = editor.score.notes[0]
    point = _centre(widget, note)

    _press(widget, point)
    _release(widget, point)
    _key(widget, Qt.Key.Key_Up)

    assert note.pitch == 61


def test_rubber_band_selects_both_notes(roll):
    widget, editor = roll
    top_left = QPoint(KEYBOARD_WIDTH + 2, 2)
    bottom_right = QPoint(700, 300)

    _press(widget, top_left)
    _move(widget, bottom_right)
    _release(widget, bottom_right)

    assert len(widget.selected_notes) == 2


def test_rendered_notes_use_palette_colors(app):
    """右手蓝、左手绿这条约定要钉死：卷帘实际画出来的像素必须来自调色板。"""
    score = Score(divisions=480)
    right = score.add(Note(60, 0, 480, Hand.RIGHT))
    left = score.add(Note(48, 0, 480, Hand.LEFT))
    widget = PianoRoll(Editor(score))
    widget.resize(900, 700)
    widget.show()
    QApplication.processEvents()
    widget.verticalScrollBar().setValue(max((MAX_PITCH - 55) * ROW_HEIGHT - 300, 0))
    QApplication.processEvents()

    image = widget.viewport().grab().toImage()
    scroll_x = widget.horizontalScrollBar().value()
    scroll_y = widget.verticalScrollBar().value()

    for note in (right, left):
        rect = widget._note_rect(note)
        x = rect.center().x() + KEYBOARD_WIDTH - scroll_x
        y = rect.center().y() - scroll_y
        assert image.pixelColor(x, y).name() == HAND_COLORS[note.hand]


def test_playhead_is_drawn_at_the_right_tick(roll):
    widget, _ = roll
    for tick in (0, 480):
        widget.set_playhead(tick)
        QApplication.processEvents()
        image = widget.viewport().grab().toImage()
        x = int(tick * DEFAULT_PX_PER_TICK) + KEYBOARD_WIDTH - widget.horizontalScrollBar().value()
        assert image.pixelColor(x, 200).name() == PLAYHEAD

    widget.set_playhead(None)
    QApplication.processEvents()
    assert widget.viewport().grab().toImage().pixelColor(200, 200).name() != PLAYHEAD
