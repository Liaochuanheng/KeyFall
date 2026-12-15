"""原图视图测试：标记画在哪、点选、缩放、滚动。"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QPoint, QPointF, Qt
from PySide6.QtGui import QColor, QImage, QMouseEvent, QWheelEvent
from PySide6.QtWidgets import QApplication

from keyfall.gui.image_view import ScoreImageView
from keyfall.model import Hand, Note
from keyfall.palette import BACKGROUND, HAND_COLORS, SELECTION

PAPER = "#e9e2d0"
SHEET_WIDTH = 400
SHEET_HEIGHT = 1200
_DOT_ALPHA = 110
_RING_ALPHA = 90


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


def _sheet(tmp_path: Path) -> Path:
    image = QImage(SHEET_WIDTH, SHEET_HEIGHT, QImage.Format.Format_RGB32)
    image.fill(QColor(PAPER))
    path = tmp_path / "sheet.png"
    assert image.save(str(path))
    return path


@pytest.fixture
def view(app, tmp_path):
    widget = ScoreImageView()
    widget.resize(400, 300)
    widget.show()
    QApplication.processEvents()
    widget.set_image(_sheet(tmp_path))
    QApplication.processEvents()
    return widget


def _press(widget: ScoreImageView, point: QPoint) -> None:
    event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(point),
        QPointF(point),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(widget.viewport(), event)


def _wheel(widget: ScoreImageView, point: QPoint, *, control: bool) -> None:
    modifiers = Qt.KeyboardModifier.ControlModifier if control else Qt.KeyboardModifier.NoModifier
    event = QWheelEvent(
        QPointF(point),
        QPointF(point),
        QPoint(),
        QPoint(0, 120),
        Qt.MouseButton.NoButton,
        modifiers,
        Qt.ScrollPhase.NoScrollPhase,
        False,
    )
    QApplication.sendEvent(widget.viewport(), event)


def _assert_blend(actual: QColor, colour: str, alpha: int) -> None:
    paper, overlay = QColor(PAPER), QColor(colour)
    ratio = alpha / 255
    for channel in ("red", "green", "blue"):
        expected = getattr(paper, channel)() * (1 - ratio) + getattr(overlay, channel)() * ratio
        assert getattr(actual, channel)() == pytest.approx(expected, abs=2)


def test_without_an_image_it_shows_a_hint(app):
    widget = ScoreImageView()
    widget.resize(320, 200)
    widget.show()
    QApplication.processEvents()

    image = widget.viewport().grab().toImage()
    assert image.pixelColor(2, 2).name() == BACKGROUND
    colours = {
        image.pixelColor(x, y).name()
        for x in range(0, image.width(), 2)
        for y in range(0, image.height(), 2)
    }
    assert "#8a8d93" in colours


def test_marker_lands_on_the_scaled_image_position(view):
    note = Note(60, 0, 480, Hand.RIGHT, imgpos=(200.0, 150.0))
    view.set_notes([note])
    QApplication.processEvents()

    # 谱图按窗格宽度铺满，又不能宽到多出一条横向滚动条
    assert view.horizontalScrollBar().maximum() == 0
    assert int(SHEET_WIDTH * view._zoom) == pytest.approx(view.viewport().width(), abs=2)
    centre = QPoint(
        round(200 * view._zoom) - view.horizontalScrollBar().value(),
        round(150 * view._zoom) - view.verticalScrollBar().value(),
    )
    image = view.viewport().grab().toImage()
    _assert_blend(image.pixelColor(centre), HAND_COLORS[Hand.RIGHT], _DOT_ALPHA)


def test_notes_without_a_position_are_ignored(view):
    positioned = Note(60, 0, 480, Hand.RIGHT, imgpos=(100.0, 100.0))
    loose = Note(62, 0, 480, Hand.RIGHT)

    view.set_notes([positioned, loose])

    assert view._notes == [positioned]


def test_selected_note_gets_a_white_ring(view):
    note = Note(60, 0, 480, Hand.LEFT, imgpos=(200.0, 150.0))
    view.set_notes([note])
    view.set_selection([note])
    QApplication.processEvents()

    centre = view._to_viewport(note.imgpos)
    image = view.viewport().grab().toImage()
    ring = [image.pixelColor(centre.x(), centre.y() - offset).name() for offset in (11, 12, 13)]
    assert SELECTION in ring
    _assert_blend(image.pixelColor(centre), HAND_COLORS[Hand.LEFT], _RING_ALPHA)


def test_click_picks_the_nearest_note(view):
    first = Note(60, 0, 480, Hand.RIGHT, imgpos=(120.0, 120.0))
    second = Note(62, 0, 480, Hand.LEFT, imgpos=(220.0, 120.0))
    view.set_notes([first, second])
    picked: list[Note] = []
    view.notePicked.connect(picked.append)

    _press(view, view._to_viewport(first.imgpos) + QPoint(4, 3))
    _press(view, QPoint(5, 5))

    assert picked == [first]


def test_ctrl_wheel_zooms_and_keeps_the_point_under_the_cursor(view):
    before = view._zoom
    position = QPoint(100, 80)
    image_x = (position.x() + view.horizontalScrollBar().value()) / before
    image_y = (position.y() + view.verticalScrollBar().value()) / before

    _wheel(view, position, control=True)

    assert view._zoom == pytest.approx(before * 1.15)
    assert view.horizontalScrollBar().value() == pytest.approx(
        int(image_x * view._zoom - position.x()), abs=1
    )
    assert view.verticalScrollBar().value() == pytest.approx(
        int(image_y * view._zoom - position.y()), abs=1
    )


def test_plain_wheel_scrolls_instead_of_zooming(view):
    before = view._zoom

    _wheel(view, QPoint(100, 80), control=False)

    assert view._zoom == before


def test_reveal_scrolls_a_far_note_into_view(view):
    note = Note(60, 0, 480, Hand.RIGHT, imgpos=(200.0, 1000.0))
    view.set_notes([note])
    assert view.verticalScrollBar().value() == 0

    view.reveal(note)

    point = view._to_viewport(note.imgpos)
    assert 12 <= point.y() <= view.viewport().height() - 12


def test_reveal_ignores_a_note_without_a_position(view):
    view.reveal(Note(60, 0, 480, Hand.RIGHT))

    assert view.verticalScrollBar().value() == 0
