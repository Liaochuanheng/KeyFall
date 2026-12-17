"""Read printed quarter-note metronome marks without an online OCR service.

Find an isolated '=' next to a note head, then compare cropped digits with
local font samples. Only offer high confidence readings for confirmation.
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont


def _runs(mask):
    edges = np.flatnonzero(np.diff(np.r_[False, mask, False]))
    return [(int(a), int(b)) for a, b in edges.reshape(-1, 2)]


def _shape(mask):
    ys, xs = np.nonzero(mask)
    if not len(ys):
        return None
    bitmap = mask[ys.min() : ys.max() + 1, xs.min() : xs.max() + 1]
    h, w = bitmap.shape
    pix = Image.fromarray(bitmap.astype("uint8") * 255).resize((12, 16), Image.Resampling.BILINEAR)
    return np.r_[np.asarray(pix, dtype=float).ravel() / 255, np.full(36, w / h)]


@lru_cache(maxsize=1)
def _templates():
    shapes = []
    for name in ("timesbd.ttf", "times.ttf", "arialbd.ttf", "arial.ttf", "DejaVuSans.ttf"):
        for size in (16, 22, 36, 50):
            try:
                font = ImageFont.truetype(name, size)
            except OSError:
                break
            for digit in range(10):
                image = Image.new("L", (80, 80))
                ImageDraw.Draw(image).text((5, 5), str(digit), 255, font=font)
                shapes.append(_shape(np.asarray(image) > 105))
    return np.array(shapes)


def _read_number(mask, unit):
    spans = _runs(mask.any(axis=0))
    if not spans or spans[0][0] > unit * 1.8:
        return None
    end = spans[0][1]
    for a, b in spans[1:]:
        if a - end > unit * 0.65:
            break
        end = b
    block = mask[:, spans[0][0] : end]
    rows = np.flatnonzero(block.any(axis=1))
    h = rows[-1] - rows[0] + 1
    if not unit * 0.95 <= h <= unit * 2.5 or not 0.95 <= block.shape[1] / h <= 2.85:
        return None
    best = None
    templates = _templates()
    if not len(templates):
        return None
    # Some engravings have touching digits. Search the two possible lengths.
    for count in (2, 3):
        digits = []
        errors = []
        for i in range(count):
            a = round(block.shape[1] * i / count)
            b = round(block.shape[1] * (i + 1) / count)
            part = block[:, a:b]
            y = np.flatnonzero(part.any(axis=1))
            if len(y) < h * 0.75:
                break
            error = np.mean((templates - _shape(part)) ** 2, axis=1)
            digits.append(str(int(np.argmin(error)) % 10))
            errors.append(float(error.min()))
        if len(digits) != count or digits[0] == "0":
            continue
        number = int("".join(digits))
        if 30 <= number <= 300 and max(errors) < 0.155:
            best = min(best or (1, 0), (sum(errors) / count, number))
    return best


def read_tempo(image: Path) -> int | None:
    with Image.open(image) as src:
        grey = src.convert("L")
        grey.thumbnail((2400, 3400))
        grey = np.asarray(grey.crop((0, 0, int(grey.width * 0.74), int(grey.height * 0.46))))
    candidates = []
    for level in (170, 215, 125):
        ink = grey < level
        for y, row in enumerate(ink):
            for left, r in _runs(row):
                w = r - left
                if (
                    w < max(5, ink.shape[1] // 190)
                    or w > ink.shape[1] / 16
                    or left < 2 * w
                    or y < 2 * w
                ):
                    continue
                if ink[y - 1, left:r].mean() > 0.3:
                    continue
                # Two short parallel strokes, with white above, between and below.
                patch = ink[y - w : y + w * 2, left - 1 : r + 1]
                bands = _runs(patch[:, 1:-1].mean(axis=1) > 0.68)
                if len(bands) != 2 or bands[0][0] != w:
                    continue
                (_, b), (c, d) = bands
                if not 0.2 * w <= c - w <= 0.86 * w or max(b - w, d - c) > 0.39 * w:
                    continue
                if patch[:, [0, -1]].mean() > 0.13 or patch[b:c].mean() > 0.12:
                    continue
                head = ink[y - int(w * 0.3) : y + w, left - 2 * w : left - 1]
                if head.sum() < 0.18 * w * w:
                    continue
                match = _read_number(
                    ink[y - round(w * 1.6) : y + round(w * 1.2), r + 1 : r + 7 * w], w
                )
                if match:
                    candidates.append(match)
    return min(candidates)[1] if candidates else None
