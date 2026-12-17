"""Frame-accurate 88-key waterfall, shared by preview and MP4 export."""

from __future__ import annotations

from bisect import bisect_right
from math import cos, pi, sin

from PySide6.QtCore import QPointF, QRect, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QFont,
    QGuiApplication,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QRadialGradient,
)

from keyfall.gui.render.scene import Appearance, fill_media, sky
from keyfall.model.score import Hand, Score
from keyfall.palette import BACKGROUND, HAND_COLORS
from keyfall.playback.timeline import Timeline

MIN_PITCH = 21
MAX_PITCH = 108
WHITE_KEYS = 52
KEYBOARD_RATIO = 0.235
BLACK_KEY_WIDTH = 0.62
BLACK_KEY_HEIGHT = 0.65
DEFAULT_LOOKAHEAD = 2.6


def _build_keys():
    keys = {}
    white = 0
    for pitch in range(MIN_PITCH, MAX_PITCH + 1):
        if pitch % 12 in {1, 3, 6, 8, 10}:
            keys[pitch] = (True, white / WHITE_KEYS)
        else:
            keys[pitch] = (False, (white + 0.5) / WHITE_KEYS)
            white += 1
    return keys


KEYS = _build_keys()


class WaterfallRenderer:
    def __init__(
        self,
        score: Score,
        timeline: Timeline,
        *,
        lookahead: float = DEFAULT_LOOKAHEAD,
        style: Appearance | None = None,
    ):
        self.score = score
        self.timeline = timeline
        self.style = style
        self._lookahead = style.lookahead if style else lookahead
        self._colors = {hand: QColor(code) for hand, code in HAND_COLORS.items()}
        if style:
            self._colors = {Hand.LEFT: QColor(style.left), Hand.RIGHT: QColor(style.right)}
        notes = [
            (timeline.tick_to_seconds(n.start), timeline.tick_to_seconds(n.end), n.pitch, n.hand)
            for n in score.notes
            if n.pitch in KEYS and n.duration > 0
        ]
        self._notes = sorted(notes, key=lambda n: n[:3])
        self._starts = [n[0] for n in self._notes]
        self._longest = max((end - start for start, end, _, _ in notes), default=0.0)
        self._still = QImage()
        if style and style.media and not style.video:
            self._still = QImage(style.media)
            if self._still.isNull():
                raise ValueError("无法读取背景图片")
        self.video_frame = QImage()
        self._base = QImage()

    def _background(self, w, h):
        image = QImage(w, h, QImage.Format.Format_RGB32)
        image.fill(QColor(self.style.background if self.style else BACKGROUND))
        p = QPainter(image)
        try:
            if not self._still.isNull():
                p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                fill_media(p, QRectF(0, 0, w, h), self._still)
            elif self.style and self.style.stars and not self.style.video:
                sky(p, w, h)
        finally:
            p.end()
        return image

    def render(self, painter: QPainter, width: int, height: int, seconds: float):
        if min(width, height) < 2:
            return
        top = height - round(height * KEYBOARD_RATIO)
        if self._base.width() != width or self._base.height() != top:
            self._base = self._background(width, top)
        painter.save()
        try:
            area = QRectF(0, 0, width, top)
            if not self.video_frame.isNull():
                fill_media(painter, area, self.video_frame)
            else:
                painter.drawImage(0, 0, self._base)
            if self.style and self.style.media:
                painter.fillRect(area, QColor(2, 4, 12, round(self.style.dim * 2.55)))
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            if self.style and self.style.lines:
                for i in range(2, WHITE_KEYS, 7):
                    for j in (i, i + 3):
                        x = j * width / WHITE_KEYS
                        painter.fillRect(
                            QRectF(x, 0, max(1, width / 1600), top),
                            QColor(211, 227, 255, 38 if i == j else 19),
                        )
            painter.setClipRect(QRect(0, 0, width, top))
            active = {}
            left = bisect_right(self._starts, seconds - self._longest)
            right = bisect_right(self._starts, seconds + self._lookahead)
            for start, end, pitch, hand in self._notes[left:right]:
                if end <= seconds:
                    continue
                if start <= seconds:
                    active[pitch] = (hand, seconds - start)
                speed = top / self._lookahead
                self._bar(
                    painter,
                    width,
                    top,
                    pitch,
                    hand,
                    top - (end - seconds) * speed,
                    top - (start - seconds) * speed,
                )
            painter.setClipping(False)
            self._keyboard(painter, width, top, height, active)
            if self.style and self.style.glow:
                for pitch, (hand, age) in active.items():
                    self._flare(painter, width, top, pitch, hand, age)
        finally:
            painter.restore()

    def _bar(self, p, w, top, pitch, hand, y, bottom):
        black, center = KEYS[pitch]
        kw = w / WHITE_KEYS
        bw = kw * (BLACK_KEY_WIDTH if black else 0.95)
        gap = min(kw * 0.09, (bottom - y) * 0.12)
        rect = QRectF(center * w - bw / 2, y + gap, bw, max(1, bottom - y - gap))
        r = min(bw * 0.23, rect.height() * 0.32)
        c = self._colors[hand]
        p.setPen(Qt.PenStyle.NoPen)
        if self.style:
            c = c.darker(143) if black else c
            gradient = QLinearGradient(rect.left(), 0, rect.right(), 0)
            gradient.setColorAt(0, c.darker(124))
            gradient.setColorAt(0.09, c.lighter(112))
            gradient.setColorAt(0.46, c)
            gradient.setColorAt(0.93, c.darker(105))
            gradient.setColorAt(1, c.darker(128))
            p.setBrush(gradient)
            edge = c.lighter(135)
            edge.setAlpha(168)
            p.setPen(QPen(edge, max(0.65, w / 1800)))
        else:
            p.setBrush(c)
        p.drawRoundedRect(rect, r, r)

    def _keyboard(self, p, w, top, h, active):
        kw = w / WHITE_KEYS
        kh = h - top
        p.fillRect(0, top, w, kh, QColor("#080910"))
        for black in (False, True):
            for pitch, (is_black, center) in KEYS.items():
                if is_black != black:
                    continue
                keyw = kw * BLACK_KEY_WIDTH if black else kw
                keyh = kh * BLACK_KEY_HEIGHT if black else kh
                x = center * w
                c = QColor("#151617" if black else "#e8e8e8")
                if pitch in active:
                    c = self._colors[active[pitch][0]]
                if not self.style:
                    p.fillRect(QRectF(x - keyw / 2 + 0.5, top, keyw - 1, keyh), c)
                    continue
                edge = max(0.65, kw * 0.042)
                rect = QRectF(x - keyw / 2 + edge / 2, top, keyw - edge, keyh - edge)
                p.setPen(Qt.PenStyle.NoPen)
                if black:
                    shadow = rect.adjusted(-edge, 0, edge * 2, edge * 2)
                    p.setBrush(QColor(4, 6, 12, 95))
                    p.drawRoundedRect(shadow, edge * 1.4, edge * 1.4)
                    p.fillRect(rect, QColor("#08090c"))
                    rect = rect.adjusted(edge, 0, -edge, -edge * 2)
                gradient = QLinearGradient(0, top, 0, top + keyh)
                if pitch in active:
                    gradient.setColorAt(0, c.lighter(125))
                    gradient.setColorAt(0.65, c)
                    gradient.setColorAt(1, c.darker(128))
                elif black:
                    for stop, shade in [
                        (0, "#09090b"),
                        (0.8, "#222328"),
                        (0.91, "#34353b"),
                        (0.93, "#141418"),
                        (1, "#24252a"),
                    ]:
                        gradient.setColorAt(stop, QColor(shade))
                else:
                    for stop, shade in [
                        (0, "#babcc5"),
                        (0.13, "#f0f1f6"),
                        (0.9, "#fffdf7"),
                        (0.98, "#f5f4ef"),
                        (1, "#b8b8bf"),
                    ]:
                        gradient.setColorAt(stop, QColor(shade))
                p.setBrush(gradient)
                p.drawRoundedRect(rect, edge * 1.7, edge * 1.7)
                if (
                    self.style.labels
                    and pitch % 12 == 0
                    and kw >= 10
                    and QGuiApplication.instance()
                ):
                    font = QFont("Segoe UI")
                    font.setPixelSize(round(kw * 0.61))
                    p.setFont(font)
                    p.setPen(QColor(30, 34, 48, 140))
                    p.drawText(
                        QRectF(x - kw / 2, h - kw * 1.05, kw, kw * 0.9),
                        Qt.AlignmentFlag.AlignCenter,
                        f"C{pitch // 12 - 1}",
                    )
        if self.style:
            p.fillRect(QRectF(0, top - kw * 0.12, w, kw * 0.12), QColor("#ae495d"))
            p.fillRect(QRectF(0, top - kw * 0.12, w, max(0.5, kw * 0.03)), QColor("#ff99a5"))

    def _flare(self, p, w, top, pitch, hand, age):
        x = KEYS[pitch][1] * w
        kw = w / WHITE_KEYS
        power = 0.6 + 0.4 * max(0, 1 - age / 0.19) ** 2
        r = kw * 1.85 * power
        y = top - kw * 0.1
        c = QColor(self._colors[hand])
        p.save()
        p.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        g = QRadialGradient(x, y, r)
        g.setColorAt(0, QColor(255, 255, 255))
        c.setAlpha(156)
        g.setColorAt(0.21, c)
        c.setAlpha(0)
        g.setColorAt(1, c)
        p.fillRect(QRectF(x - r, y - r, r * 2, r * 2), g)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 245, 220))
        p.drawEllipse(QPointF(x, y), kw * 0.57, kw * 0.09)
        for i in range(11):
            f = (age * (1.5 + (i % 3) * 0.4) + i * 0.618) % 1.0
            a = pi * ((i * 7) % 11 + 1) / 12
            p.setPen(QPen(QColor(255, 255, 240, round(215 * (1 - f))), max(0.65, kw * 0.048)))
            d = kw * (0.14 + 0.98 * f) * power
            dx = cos(a) * 0.74
            dy = -sin(a)
            p.drawLine(
                QPointF(x + dx * d, y + dy * d), QPointF(x + dx * d * 0.72, y + dy * d * 0.72)
            )
        p.restore()
