"""Static scene layers, keyboard geometry and moving background decoder."""

from __future__ import annotations

import math
import random
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QImage,
    QLinearGradient,
    QPainter,
    QPen,
    QPolygonF,
    QRadialGradient,
)

from keyfall.audio.reference import ffmpeg, flags

VIDEO_EXTENSIONS = {".mp4", ".mkv", ".webm", ".mov", ".avi", ".m4v"}
PALETTES = {
    "极光": ("#86b7ff", "#acf378"),
    "海盐": ("#56dfe2", "#ffad91"),
    "星芒": ("#aca0ff", "#ff91c2"),
    "琥珀": ("#8ce5d3", "#ffc76e"),
}


@dataclass(frozen=True)
class Appearance:
    left: str = "#86b7ff"
    right: str = "#acf378"
    background: str = "#101829"
    media: str = ""
    dim: int = 58
    lookahead: float = 2.6
    glow: bool = True
    labels: bool = True
    lines: bool = True
    stars: bool = True

    @property
    def video(self):
        return Path(self.media).suffix.lower() in VIDEO_EXTENSIONS


def fill_media(painter, rect, media):
    size = media.size().scaled(rect.size().toSize(), Qt.AspectRatioMode.KeepAspectRatioByExpanding)
    source = QRectF(
        0,
        0,
        media.width() * rect.width() / size.width(),
        media.height() * rect.height() / size.height(),
    )
    source.moveCenter(QPointF(media.width() / 2, media.height() / 2))
    painter.drawImage(rect, media, source)


def sky(p, w, h):
    """A reproducible night sky. Drawn once per viewport size."""
    rng = random.Random(711)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setPen(Qt.PenStyle.NoPen)
    for x, y, r, c in [
        (0.15, 0.55, 0.46, "#293c74"),
        (0.75, 0.86, 0.52, "#22476a"),
        (0.46, 0.8, 0.4, "#543569"),
    ]:
        g = QRadialGradient(x * w, y * h, r * w)
        g.setColorAt(0, QColor(c))
        g.setColorAt(1, QColor(20, 30, 56, 0))
        p.fillRect(0, 0, w, h, g)
    # Translucent ribbons following continuous spline-like curves.
    for j, color in enumerate(("#5bc9e9", "#b09afa", "#6af8d6")):
        for i in range(112):
            f = i / 112
            points = []
            for k in range(161):
                x = k / 160
                y = 0.58 + 0.12 * math.sin(5 * x + 1.7 * j + f) + 0.16 * math.sin(4 * x - j)
                y -= 0.33 * f**2 * (1 + 0.5 * math.cos(10 * x + 2 * j))
                points.append(QPointF(x * w, y * h))
            ink = QColor(color)
            ink.setAlpha(round(7 * (1 - f) ** 1.6))
            p.setPen(QPen(ink, max(1.0, h * 0.003)))
            p.drawPolyline(QPolygonF(points))
    p.setPen(Qt.PenStyle.NoPen)
    for _ in range(620):
        x, y = rng.random() * w, rng.random() * h * 0.91
        r = w * (0.00015 + 0.00076 * rng.random() ** 3)
        p.setBrush(QColor(198, 222, 255, rng.randrange(45, 191)))
        p.drawEllipse(QPointF(x, y), r, r)
        if r > 0.00084 * w:
            p.drawEllipse(QPointF(x, y), r * 0.24, r * 3)
            p.drawEllipse(QPointF(x, y), r * 2.4, r * 0.22)
    for j, c in enumerate(("#283759", "#1e2c48", "#121c30", "#0c1424")):
        rough = [rng.uniform(-1, 1) for _ in range(18)]
        points = [QPointF(0, h)]
        for i in range(601):
            x = i / 600
            a = 16 * x
            n = int(a)
            y = 0.71 + j * 0.065 + 0.045 * math.sin(x * 11 + j * 2)
            y += 0.095 * (rough[n] * (n + 1 - a) + rough[n + 1] * (a - n))
            y += 0.009 * math.sin(110 * x + j) + rng.uniform(-0.006, 0.006)
            points.append(QPointF(x * w, h * y))
        points.append(QPointF(w, h))
        p.setBrush(QColor(c))
        p.drawPolygon(QPolygonF(points))
    fade = QLinearGradient(0, 0, 0, h)
    fade.setColorAt(0, QColor(3, 7, 22, 90))
    fade.setColorAt(1, QColor(3, 7, 22, 40))
    p.fillRect(0, 0, w, h, fade)


class VideoFrames:
    """Decode a muted, looping video at the output cadence without buffering a movie."""

    def __init__(self, path: str, width: int, height: int, fps: int):
        self.width = width
        self.height = height
        # Scale to even dimensions before converting YUV to raw BGRA.
        rw, rh = width + width % 2, height + height % 2
        vf = (
            f"fps={fps},scale={rw}:{rh}:force_original_aspect_ratio=increase,"
            f"crop={rw}:{rh},format=bgra,crop={width}:{height}"
        )
        self.process = subprocess.Popen(
            [
                ffmpeg(),
                "-nostdin",
                "-v",
                "error",
                "-stream_loop",
                "-1",
                "-i",
                str(Path(path).resolve()),
                "-an",
                "-vf",
                vf,
                "-pix_fmt",
                "bgra",
                "-f",
                "rawvideo",
                "-",
            ],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            creationflags=flags(),
        )

    def read(self):
        size = self.width * self.height * 4
        raw = self.process.stdout.read(size)
        if len(raw) != size:
            raise ValueError("无法解码背景视频，请检查文件或更换视频格式。")
        return QImage(
            raw, self.width, self.height, self.width * 4, QImage.Format.Format_RGB32
        ).copy()

    def close(self):
        self.process.kill()
        self.process.stdout.close()
        self.process.wait()
