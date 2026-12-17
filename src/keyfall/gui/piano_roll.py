"""钢琴卷帘编辑器。

横向是时间（tick），纵向是音高（越高越靠上）。音符直接画成矩形，
所以改音高、时值、位置都是拖拽。左侧固定一条键盘，方便对照音高。

拖拽时直接改音符做实时预览，松手后提交一个可撤销的 ``Edit``。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace

from PySide6.QtCore import QPoint, QRect, Qt, Signal
from PySide6.QtGui import QColor, QKeySequence, QPainter, QPen
from PySide6.QtWidgets import QAbstractScrollArea, QMenu, QWidget

from keyfall.model.edit import MIN_DURATION, Edit, Editor, NoteState
from keyfall.model.score import Hand, Note
from keyfall.palette import (
    BACKGROUND,
    BEAT_LINE,
    BLACK_KEY_ROW,
    HAND_COLORS,
    MEASURE_LINE,
    PLAYHEAD,
    SELECTION,
    WHITE_KEY_ROW,
)

ROW_HEIGHT = 16
KEYBOARD_WIDTH = 46
DEFAULT_PX_PER_TICK = 0.25
RESIZE_GRIP = 6
MIN_PITCH = 21
MAX_PITCH = 108
BLACK_PITCH_CLASSES = frozenset({1, 3, 6, 8, 10})

_BACKGROUND = QColor(BACKGROUND)
_WHITE_ROW = QColor(WHITE_KEY_ROW)
_BLACK_ROW = QColor(BLACK_KEY_ROW)
_BEAT_LINE = QColor(BEAT_LINE)
_MEASURE_LINE = QColor(MEASURE_LINE)
_HAND_COLORS = {hand: QColor(code) for hand, code in HAND_COLORS.items()}
_SELECTED_PEN = QPen(QColor(SELECTION), 2)
_BAND_PEN = QPen(QColor(SELECTION), 1)
_PLAYHEAD_PEN = QPen(QColor(PLAYHEAD), 2)
_BAND_FILL = QColor(255, 255, 255, 40)


@dataclass
class _Drag:
    mode: str
    origin: QPoint
    before: list[tuple[Note, NoteState]] = field(default_factory=list)
    current: QPoint | None = None


class PianoRoll(QAbstractScrollArea):
    selectionChanged = Signal()
    scoreChanged = Signal()

    def __init__(self, editor: Editor, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._editor = editor
        self._selection: list[Note] = []
        self.colors = dict(_HAND_COLORS)
        self._px_per_tick = DEFAULT_PX_PER_TICK
        self._snap = max(editor.score.divisions // 4, 1)
        self._drag: _Drag | None = None
        self._playhead: int | None = None
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.viewport().setMouseTracking(True)
        self._update_scrollbars()

    @property
    def editor(self) -> Editor:
        return self._editor

    @property
    def selected_notes(self) -> list[Note]:
        return list(self._selection)

    def set_editor(self, editor: Editor) -> None:
        self._editor = editor
        self._px_per_tick = 120 / editor.score.divisions
        self._selection = []
        self._drag = None
        self._playhead = None
        self._snap = max(editor.score.divisions // 4, 1)
        self._update_scrollbars()
        self.horizontalScrollBar().setValue(0)
        self.selectionChanged.emit()
        self.viewport().update()

    # ---- 坐标换算 ----

    def _content_width(self) -> int:
        score = self._editor.score
        return int((score.end_tick + 4 * score.divisions) * self._px_per_tick)

    def _content_height(self) -> int:
        return (MAX_PITCH - MIN_PITCH + 1) * ROW_HEIGHT

    def _note_rect(self, note: Note) -> QRect:
        x = int(note.start * self._px_per_tick)
        y = (MAX_PITCH - note.pitch) * ROW_HEIGHT
        width = max(int(note.duration * self._px_per_tick), 3)
        return QRect(x, y, width, ROW_HEIGHT - 1)

    def _to_content(self, point: QPoint) -> QPoint:
        return QPoint(
            point.x() - KEYBOARD_WIDTH + self.horizontalScrollBar().value(),
            point.y() + self.verticalScrollBar().value(),
        )

    def _snap_to(self, tick: int) -> int:
        return round(tick / self._snap) * self._snap

    def _update_scrollbars(self) -> None:
        horizontal = self.horizontalScrollBar()
        vertical = self.verticalScrollBar()
        spare = self._content_width() - self.viewport().width() + KEYBOARD_WIDTH
        horizontal.setRange(0, max(spare, 0))
        horizontal.setPageStep(self.viewport().width())
        vertical.setRange(0, max(self._content_height() - self.viewport().height(), 0))
        vertical.setPageStep(self.viewport().height())

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._update_scrollbars()

    # ---- 绘制 ----

    def paintEvent(self, event) -> None:
        painter = QPainter(self.viewport())
        painter.fillRect(event.rect(), _BACKGROUND)

        scroll_x = self.horizontalScrollBar().value()
        scroll_y = self.verticalScrollBar().value()
        painter.save()
        painter.translate(KEYBOARD_WIDTH - scroll_x, -scroll_y)
        visible = QRect(
            scroll_x, scroll_y, self.viewport().width() - KEYBOARD_WIDTH, self.viewport().height()
        )
        painter.setClipRect(visible)
        self._draw_rows(painter, visible)
        self._draw_grid(painter, visible)
        self._draw_notes(painter, visible)
        self._draw_playhead(painter, visible)
        self._draw_band(painter)
        painter.restore()

        self._draw_keyboard(painter, scroll_y)

    def _draw_rows(self, painter: QPainter, visible: QRect) -> None:
        top = max(visible.top() // ROW_HEIGHT, 0)
        bottom = min(visible.bottom() // ROW_HEIGHT + 1, MAX_PITCH - MIN_PITCH + 1)
        for row in range(top, bottom):
            pitch = MAX_PITCH - row
            color = _BLACK_ROW if pitch % 12 in BLACK_PITCH_CLASSES else _WHITE_ROW
            painter.fillRect(
                QRect(visible.left(), row * ROW_HEIGHT, visible.width(), ROW_HEIGHT), color
            )

    def _draw_grid(self, painter: QPainter, visible: QRect) -> None:
        score = self._editor.score
        beat = score.divisions
        for measure in score.measures():
            if measure.end * self._px_per_tick < visible.left():
                continue
            if measure.start * self._px_per_tick > visible.right():
                break
            tick = measure.start
            while tick < measure.end:
                x = int(tick * self._px_per_tick)
                is_measure_start = tick == measure.start
                painter.setPen(QPen(_MEASURE_LINE if is_measure_start else _BEAT_LINE, 1))
                painter.drawLine(x, visible.top(), x, visible.bottom())
                tick += beat

    def _draw_notes(self, painter: QPainter, visible: QRect) -> None:
        for note in self._editor.score.notes:
            if note.pitch is None:
                continue
            rect = self._note_rect(note)
            if not rect.intersects(visible):
                continue
            painter.fillRect(rect, self.colors[note.hand])
            if note in self._selection:
                painter.setPen(_SELECTED_PEN)
                painter.drawRect(rect.adjusted(0, 0, -1, -1))

    def _draw_band(self, painter: QPainter) -> None:
        if self._drag is None or self._drag.mode != "band" or self._drag.current is None:
            return
        rect = QRect(self._drag.origin, self._drag.current).normalized()
        painter.fillRect(rect, _BAND_FILL)
        painter.setPen(_BAND_PEN)
        painter.drawRect(rect)

    def _draw_playhead(self, painter: QPainter, visible: QRect) -> None:
        if self._playhead is None:
            return
        x = int(self._playhead * self._px_per_tick)
        if visible.left() <= x <= visible.right():
            painter.setPen(_PLAYHEAD_PEN)
            painter.drawLine(x, visible.top(), x, visible.bottom())

    def set_playhead(self, tick: int | None, *, follow: bool = False) -> None:
        self._playhead = tick
        if follow and tick is not None:
            self._scroll_playhead_into_view(tick)
        self.viewport().update()

    def _scroll_playhead_into_view(self, tick: int) -> None:
        x = int(tick * self._px_per_tick)
        bar = self.horizontalScrollBar()
        view = max(self.viewport().width() - KEYBOARD_WIDTH, 1)
        if x < bar.value() + view * 0.1 or x > bar.value() + view * 0.9:
            bar.setValue(max(x - int(view * 0.3), 0))

    def _draw_keyboard(self, painter: QPainter, scroll_y: int) -> None:
        painter.setClipRect(QRect(0, 0, KEYBOARD_WIDTH, self.viewport().height()))
        first_row = scroll_y // ROW_HEIGHT
        last_row = first_row + self.viewport().height() // ROW_HEIGHT + 1
        for row in range(first_row, last_row):
            pitch = MAX_PITCH - row
            if pitch < MIN_PITCH:
                break
            y = row * ROW_HEIGHT - scroll_y
            is_black = pitch % 12 in BLACK_PITCH_CLASSES
            painter.fillRect(
                QRect(0, y, KEYBOARD_WIDTH, ROW_HEIGHT),
                QColor("#111214") if is_black else QColor("#e8e8e8"),
            )
            if pitch % 12 == 0:
                painter.setPen(QColor("#111214"))
                painter.drawText(
                    QRect(0, y, KEYBOARD_WIDTH - 4, ROW_HEIGHT),
                    Qt.AlignmentFlag.AlignRight,
                    f"C{pitch // 12 - 1}",
                )

    # ---- 选择 ----

    def _select(self, notes: list[Note]) -> None:
        self._selection = list(notes)
        self.selectionChanged.emit()

    def select(self, notes: Iterable[Note]) -> None:
        self._select(list(notes))
        self.viewport().update()

    def _toggle_selection(self, note: Note) -> None:
        if note in self._selection:
            self._selection.remove(note)
        else:
            self._selection.append(note)
        self.selectionChanged.emit()

    def _hit_test(self, point: QPoint) -> tuple[Note | None, bool]:
        for note in reversed(self._editor.score.notes):
            if note.pitch is None:
                continue
            rect = self._note_rect(note)
            if rect.contains(point):
                return note, point.x() >= rect.right() - RESIZE_GRIP
        return None, False

    def _notes_in(self, rect: QRect) -> list[Note]:
        found = []
        for note in self._editor.score.notes:
            if note.pitch is not None and self._note_rect(note).intersects(rect):
                found.append(note)
        return found

    # ---- 鼠标 ----

    def mousePressEvent(self, event) -> None:
        if event.button() != Qt.MouseButton.LeftButton:
            return
        point = self._to_content(event.position().toPoint())
        note, on_edge = self._hit_test(point)
        if note is not None:
            if event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._toggle_selection(note)
            elif note not in self._selection:
                self._select([note])
            self._drag = _Drag(
                mode="resize" if on_edge else "move",
                origin=point,
                before=[(n, NoteState.of(n)) for n in self._selection],
            )
        else:
            if not event.modifiers() & Qt.KeyboardModifier.ShiftModifier:
                self._select([])
            self._drag = _Drag(mode="band", origin=point, current=point)
        self.viewport().update()

    def mouseMoveEvent(self, event) -> None:
        point = self._to_content(event.position().toPoint())
        if self._drag is None:
            note, on_edge = self._hit_test(point)
            if note is None:
                self.viewport().setCursor(Qt.CursorShape.ArrowCursor)
            elif on_edge:
                self.viewport().setCursor(Qt.CursorShape.SizeHorCursor)
            else:
                self.viewport().setCursor(Qt.CursorShape.SizeAllCursor)
            return
        self._drag.current = point
        if self._drag.mode != "band":
            self._apply_drag(point)
        self.viewport().update()

    def _apply_drag(self, point: QPoint) -> None:
        drag = self._drag
        if drag is None:
            return
        delta_tick = self._snap_to(int((point.x() - drag.origin.x()) / self._px_per_tick))
        if drag.mode == "move":
            delta_pitch = round((drag.origin.y() - point.y()) / ROW_HEIGHT)
            for note, state in drag.before:
                pitch = state.pitch if state.pitch is None else state.pitch + delta_pitch
                replace(state, start=max(state.start + delta_tick, 0), pitch=pitch).apply_to(note)
        else:
            for note, state in drag.before:
                duration = max(state.duration + delta_tick, MIN_DURATION)
                replace(state, duration=duration).apply_to(note)

    def mouseReleaseEvent(self, event) -> None:
        drag = self._drag
        self._drag = None
        if drag is None:
            return
        if drag.mode == "band":
            rect = QRect(drag.origin, drag.current or drag.origin).normalized()
            if not rect.isEmpty():
                self._select(self._notes_in(rect))
        else:
            after = [(note, NoteState.of(note)) for note, _ in drag.before]
            if any(old != new for (_, old), (_, new) in zip(drag.before, after, strict=True)):
                self._editor.commit(Edit(before=drag.before, after=after))
                self._update_scrollbars()
                self.scoreChanged.emit()
        self.viewport().update()

    def mouseDoubleClickEvent(self, event) -> None:
        point = self._to_content(event.position().toPoint())
        note, _ = self._hit_test(point)
        if note is not None:
            return
        tick = max(self._snap_to(int(point.x() / self._px_per_tick)), 0)
        pitch = MAX_PITCH - int(point.y() // ROW_HEIGHT)
        pitch = min(max(pitch, MIN_PITCH), MAX_PITCH)
        hand = Hand.RIGHT if pitch >= 60 else Hand.LEFT
        created = self._editor.add_note(pitch, tick, self._snap, hand)
        self._select([created])
        self._refresh()

    # ---- 键盘与菜单 ----

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            self._delete_selection()
        elif event.matches(QKeySequence.StandardKey.Undo):
            self.undo()
        elif event.matches(QKeySequence.StandardKey.Redo):
            self.redo()
        elif key == Qt.Key.Key_Left:
            self._nudge(-self._snap, 0)
        elif key == Qt.Key.Key_Right:
            self._nudge(self._snap, 0)
        elif key == Qt.Key.Key_Up:
            self._nudge(0, 1)
        elif key == Qt.Key.Key_Down:
            self._nudge(0, -1)
        else:
            super().keyPressEvent(event)

    def contextMenuEvent(self, event) -> None:
        if not self._selection:
            return
        menu = QMenu(self)
        right = menu.addAction("设为右手")
        left = menu.addAction("设为左手")
        menu.addSeparator()
        delete = menu.addAction("删除")
        chosen = menu.exec(event.globalPos())
        if chosen is right:
            self._set_hand(Hand.RIGHT)
        elif chosen is left:
            self._set_hand(Hand.LEFT)
        elif chosen is delete:
            self._delete_selection()

    def undo(self) -> None:
        self._editor.undo()
        self._select([])
        self._refresh()

    def redo(self) -> None:
        self._editor.redo()
        self._select([])
        self._refresh()

    def _delete_selection(self) -> None:
        if not self._selection:
            return
        self._editor.remove_notes(self._selection)
        self._select([])
        self._refresh()

    def _nudge(self, delta_tick: int, delta_pitch: int) -> None:
        if not self._selection:
            return
        self._editor.move_notes(self._selection, delta_tick, delta_pitch)
        self._refresh()

    def _set_hand(self, hand: Hand) -> None:
        self._editor.set_hand(self._selection, hand)
        self._refresh()

    def _refresh(self) -> None:
        self._update_scrollbars()
        self.scoreChanged.emit()
        self.viewport().update()
