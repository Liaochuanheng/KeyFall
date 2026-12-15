"""瀑布流绘制：音符从上方落下，落在底部的钢琴键盘上。

预览和导出共用这一份代码：预览把 widget 的尺寸传进来，导出传 1920×1080。
"""

from __future__ import annotations

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen

from keyfall.model.score import Hand, Score
from keyfall.palette import BACKGROUND, BEAT_LINE, HAND_COLORS, MEASURE_LINE
from keyfall.playback.timeline import Timeline

MIN_PITCH = 21
MAX_PITCH = 108
WHITE_KEYS = 52
KEYBOARD_RATIO = 0.15
BLACK_KEY_WIDTH = 0.62
BLACK_KEY_HEIGHT = 0.62
NOTE_INSET = 0.92
DEFAULT_LOOKAHEAD = 4.0

_BLACK_PITCH_CLASSES = frozenset({1, 3, 6, 8, 10})
_WHITE_KEY = QColor("#e8e8e8")
_BLACK_KEY = QColor("#111214")
_KEY_EDGE = QPen(QColor("#8a8d93"), 1)
_BACKGROUND = QColor(BACKGROUND)
_BEAT_PEN = QPen(QColor(BEAT_LINE), 1)
_MEASURE_PEN = QPen(QColor(MEASURE_LINE), 1)
_HAND_COLORS = {hand: QColor(code) for hand, code in HAND_COLORS.items()}


def _build_keys() -> dict[int, tuple[bool, float]]:
    """每个音高记下 (是否黑键, 键中心占整条键盘宽度的比例)。"""
    keys: dict[int, tuple[bool, float]] = {}
    white = 0
    for pitch in range(MIN_PITCH, MAX_PITCH + 1):
        if pitch % 12 in _BLACK_PITCH_CLASSES:
            keys[pitch] = (True, white / WHITE_KEYS)
        else:
            keys[pitch] = (False, (white + 0.5) / WHITE_KEYS)
            white += 1
    return keys


KEYS = _build_keys()


class WaterfallRenderer:
    """把某一时刻的画面画到 painter 上。

    尺寸每次调用传入，所以同一个渲染器既能画预览也能画导出。
    左右手颜色只从 :mod:`keyfall.palette` 取，右手蓝、左手绿。
    """

    def __init__(
        self, score: Score, timeline: Timeline, *, lookahead: float = DEFAULT_LOOKAHEAD
    ) -> None:
        self.score = score
        self.timeline = timeline
        self._lookahead = lookahead
        notes = [
            (
                timeline.tick_to_seconds(note.start),
                timeline.tick_to_seconds(note.end),
                note.pitch,
                note.hand,
            )
            for note in score.notes
            if note.pitch is not None and note.duration > 0
        ]
        self._notes = sorted(notes)
        self._grid = self._build_grid(score, timeline)

    @staticmethod
    def _build_grid(score: Score, timeline: Timeline) -> list[tuple[float, bool]]:
        beat = score.divisions
        lines: list[tuple[float, bool]] = []
        for measure in score.measures():
            tick = measure.start
            while tick < measure.end:
                lines.append((timeline.tick_to_seconds(tick), tick == measure.start))
                tick += beat
        return lines

    def render(self, painter: QPainter, width: int, height: int, seconds: float) -> None:
        top = height - round(height * KEYBOARD_RATIO)
        speed = top / self._lookahead
        painter.fillRect(QRect(0, 0, width, height), _BACKGROUND)
        painter.save()
        painter.setClipRect(QRect(0, 0, width, top))
        self._draw_grid(painter, width, top, seconds, speed)
        self._draw_notes(painter, width, top, seconds, speed)
        painter.restore()
        self._draw_keyboard(painter, width, top, height, seconds)

    def _draw_grid(
        self, painter: QPainter, width: int, top: int, seconds: float, speed: float
    ) -> None:
        for line_seconds, is_measure in self._grid:
            y = round(top - (line_seconds - seconds) * speed)
            if y < 0:
                break
            if y >= top:
                continue
            painter.setPen(_MEASURE_PEN if is_measure else _BEAT_PEN)
            painter.drawLine(0, y, width, y)

    def _draw_notes(
        self, painter: QPainter, width: int, top: int, seconds: float, speed: float
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        for start, end, pitch, hand in self._notes:
            bottom = top - (start - seconds) * speed
            if bottom <= 0:
                break
            begin = top - (end - seconds) * speed
            if begin >= top:
                continue
            is_black, centre = KEYS[pitch]
            key_width = width / WHITE_KEYS * (BLACK_KEY_WIDTH if is_black else 1.0)
            note_width = key_width * NOTE_INSET
            rect = QRectF(
                centre * width - note_width / 2,
                begin,
                note_width,
                max(min(bottom, top) - begin, 2.0),
            )
            painter.setBrush(_HAND_COLORS[hand])
            radius = min(note_width / 4, 4.0)
            painter.drawRoundedRect(rect, radius, radius)

    def _draw_keyboard(
        self, painter: QPainter, width: int, top: int, height: int, seconds: float
    ) -> None:
        active: dict[int, Hand] = {}
        for start, end, pitch, hand in self._notes:
            if start <= seconds < end:
                active[pitch] = hand

        white_width = width / WHITE_KEYS
        black_width = white_width * BLACK_KEY_WIDTH
        black_height = (height - top) * BLACK_KEY_HEIGHT
        painter.fillRect(QRect(0, top, width, height - top), _WHITE_KEY)
        for pitch, hand in active.items():
            is_black, centre = KEYS[pitch]
            if not is_black:
                painter.fillRect(
                    QRectF(centre * width - white_width / 2, top, white_width, height - top),
                    _HAND_COLORS[hand],
                )
        painter.setPen(_KEY_EDGE)
        for index in range(1, WHITE_KEYS):
            x = round(index * white_width)
            painter.drawLine(x, top, x, height)
        for pitch, (is_black, centre) in KEYS.items():
            if is_black:
                rect = QRectF(centre * width - black_width / 2, top, black_width, black_height)
                painter.fillRect(
                    rect, _HAND_COLORS[active[pitch]] if pitch in active else _BLACK_KEY
                )
