"""原图视图：显示谱图，并把卷帘里选中的音符标回图片上。

位置来自 OMR 引擎写在 MusicXML 里的 ``imgpos`` 注释，是粗略位置，够用来在原图上定位。
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path

from PySide6.QtCore import QPoint, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import QAbstractScrollArea, QWidget

from keyfall.model.score import Note
from keyfall.palette import BACKGROUND, HAND_COLORS, SELECTION, SUSPECT

_MARKER_RADIUS = 12
_DOT_RADIUS = 4
_PICK_RADIUS = 14
_SUSPECT_RADIUS = 9
_MIN_ZOOM = 0.1
_MAX_ZOOM = 8.0
_ZOOM_STEP = 1.15
_HINT = "文件 → 打开谱图…\n识别出的音符会标在原图上"

_BACKGROUND = QColor(BACKGROUND)
_HINT_COLOR = QColor("#8a8d93")
_RING_PEN = QPen(QColor(SELECTION), 2)
_SUSPECT_PEN = QPen(QColor(SUSPECT), 2)
_HAND_COLORS = {hand: QColor(code) for hand, code in HAND_COLORS.items()}


class ScoreImageView(QAbstractScrollArea):
    notePicked = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumWidth(240)
        self._pixmap = QPixmap()
        self._notes: list[Note] = []
        self.colors = dict(_HAND_COLORS)
        self._selected: list[Note] = []
        self._suspects: list[Note] = []
        self._zoom = 1.0
        self._fit_pending = False

    def set_image(self, path: Path | None) -> None:
        self._pixmap = QPixmap(str(path)) if path is not None else QPixmap()
        self._notes = []
        self._selected = []
        self._suspects = []
        self._fit_pending = not self._pixmap.isNull()
        if self._fit_pending:
            self._fit()
        self._update_scrollbars()
        self.viewport().update()

    def fit_image(self):
        self._fit_pending = not self._pixmap.isNull()
        if self._fit_pending:
            self._fit()
            self._update_scrollbars()
            self.viewport().update()

    def set_notes(self, notes: Iterable[Note]) -> None:
        self._notes = [note for note in notes if note.imgpos is not None]
        self.viewport().update()

    def set_selection(self, notes: Iterable[Note]) -> None:
        self._selected = [note for note in notes if note.imgpos is not None]
        self.viewport().update()

    def set_suspects(self, notes: Iterable[Note]) -> None:
        """把校验认为可疑的音符圈出来。"""
        self._suspects = [note for note in notes if note.imgpos is not None]
        self.viewport().update()

    def reveal(self, note: Note) -> None:
        """把某个音符的位置滚进可视区域。"""
        if note.imgpos is None or self._pixmap.isNull():
            return
        point = self._to_viewport(note.imgpos)
        margin = _MARKER_RADIUS
        if (
            margin <= point.x() <= self.viewport().width() - margin
            and margin <= point.y() <= self.viewport().height() - margin
        ):
            return
        self.horizontalScrollBar().setValue(
            int(note.imgpos[0] * self._zoom - self.viewport().width() / 2)
        )
        self.verticalScrollBar().setValue(
            int(note.imgpos[1] * self._zoom - self.viewport().height() / 2)
        )

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._fit_pending:
            self._fit()
        self._update_scrollbars()

    def paintEvent(self, event) -> None:
        painter = QPainter(self.viewport())
        painter.fillRect(event.rect(), _BACKGROUND)
        if self._pixmap.isNull():
            painter.setPen(_HINT_COLOR)
            painter.drawText(self.viewport().rect(), Qt.AlignmentFlag.AlignCenter, _HINT)
            return
        painter.save()
        painter.translate(-self.horizontalScrollBar().value(), -self.verticalScrollBar().value())
        painter.scale(self._zoom, self._zoom)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        painter.drawPixmap(0, 0, self._pixmap)
        painter.restore()
        self._draw_markers(painter)

    def _draw_markers(self, painter: QPainter) -> None:
        view = self.viewport().rect()
        painter.setPen(Qt.PenStyle.NoPen)
        for note in self._notes:
            if note in self._selected:
                continue
            centre = self._to_viewport(note.imgpos)
            if not view.contains(centre):
                continue
            color = QColor(self.colors[note.hand])
            color.setAlpha(110)
            painter.setBrush(color)
            painter.drawEllipse(centre, _DOT_RADIUS, _DOT_RADIUS)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(_SUSPECT_PEN)
        for note in self._suspects:
            centre = self._to_viewport(note.imgpos)
            if view.contains(centre):
                painter.drawEllipse(centre, _SUSPECT_RADIUS, _SUSPECT_RADIUS)
        painter.setPen(Qt.PenStyle.NoPen)
        for note in self._selected:
            centre = self._to_viewport(note.imgpos)
            if not view.contains(centre):
                continue
            color = QColor(_HAND_COLORS[note.hand])
            color.setAlpha(90)
            painter.setBrush(color)
            painter.setPen(_RING_PEN)
            painter.drawEllipse(centre, _MARKER_RADIUS, _MARKER_RADIUS)
            painter.setPen(Qt.PenStyle.NoPen)

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton or self._pixmap.isNull():
            return
        point = event.position().toPoint()
        picked: Note | None = None
        nearest = _PICK_RADIUS * _PICK_RADIUS
        for note in self._notes:
            centre = self._to_viewport(note.imgpos)
            distance = (centre.x() - point.x()) ** 2 + (centre.y() - point.y()) ** 2
            if distance <= nearest:
                picked, nearest = note, distance
        if picked is not None:
            self.notePicked.emit(picked)

    def wheelEvent(self, event) -> None:
        if not event.modifiers() & Qt.KeyboardModifier.ControlModifier:
            super().wheelEvent(event)
            return
        steps = event.angleDelta().y() / 120
        if steps == 0 or self._pixmap.isNull():
            return
        position = event.position().toPoint()
        image_x = (position.x() + self.horizontalScrollBar().value()) / self._zoom
        image_y = (position.y() + self.verticalScrollBar().value()) / self._zoom
        self._zoom = min(max(self._zoom * _ZOOM_STEP**steps, _MIN_ZOOM), _MAX_ZOOM)
        self._fit_pending = False
        self._update_scrollbars()
        self.horizontalScrollBar().setValue(int(image_x * self._zoom - position.x()))
        self.verticalScrollBar().setValue(int(image_y * self._zoom - position.y()))
        self.viewport().update()
        event.accept()

    def _to_viewport(self, imgpos: tuple[float, float]) -> QPoint:
        return QPoint(
            round(imgpos[0] * self._zoom) - self.horizontalScrollBar().value(),
            round(imgpos[1] * self._zoom) - self.verticalScrollBar().value(),
        )

    def _fit(self) -> None:
        if self._pixmap.isNull():
            return
        # 竖向滚动条出现后视口会变窄，照着缩放前的视口宽度算会多出一条横向滚动条，
        # 所以这里按去掉边框和竖向滚动条之后的宽度来缩放。
        width = self.width() - 2 * self.frameWidth()
        height = self.height() - 2 * self.frameWidth()
        if width <= 0 or height <= 0:
            return
        zoom = width / self._pixmap.width()
        if self._pixmap.height() * zoom > height:
            width -= self.verticalScrollBar().sizeHint().width()
            zoom = width / self._pixmap.width()
        self._zoom = min(max(zoom, _MIN_ZOOM), _MAX_ZOOM)
        self._fit_pending = False

    def _update_scrollbars(self) -> None:
        horizontal = self.horizontalScrollBar()
        vertical = self.verticalScrollBar()
        horizontal.setRange(
            0, max(int(self._pixmap.width() * self._zoom) - self.viewport().width(), 0)
        )
        vertical.setRange(
            0, max(int(self._pixmap.height() * self._zoom) - self.viewport().height(), 0)
        )
        horizontal.setPageStep(self.viewport().width())
        vertical.setPageStep(self.viewport().height())
        horizontal.setSingleStep(40)
        vertical.setSingleStep(40)
