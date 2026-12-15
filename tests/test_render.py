"""瀑布流渲染测试：左右手颜色、下落、按键高亮都要钉死。"""

from __future__ import annotations

import pytest

pytest.importorskip("PySide6")

from PySide6.QtGui import QImage, QPainter

from keyfall.gui.render.waterfall import (
    KEYBOARD_RATIO,
    KEYS,
    MAX_PITCH,
    MIN_PITCH,
    WHITE_KEYS,
    WaterfallRenderer,
)
from keyfall.model import Hand, Note, Score, Tempo, TimeSignature
from keyfall.palette import BACKGROUND, HAND_COLORS
from keyfall.playback.timeline import Timeline

WIDTH, HEIGHT, LOOKAHEAD = 1920, 1080, 4.0
TOP = HEIGHT - round(HEIGHT * KEYBOARD_RATIO)
SPEED = TOP / LOOKAHEAD
WHITE_KEY = "#e8e8e8"


@pytest.fixture
def renderer():
    score = Score(divisions=480)
    score.time_signatures.append(TimeSignature(0, 4, 4))
    score.tempos.append(Tempo(0, 120.0))
    score.add(Note(72, 960, 480, Hand.RIGHT))
    score.add(Note(48, 960, 480, Hand.LEFT))
    score.add(Note(None, 0, 960, Hand.LEFT))
    score.sort()
    return WaterfallRenderer(score, Timeline(score), lookahead=LOOKAHEAD)


def frame(renderer: WaterfallRenderer, seconds: float) -> QImage:
    image = QImage(WIDTH, HEIGHT, QImage.Format.Format_RGB32)
    painter = QPainter(image)
    renderer.render(painter, WIDTH, HEIGHT, seconds)
    painter.end()
    return image


def key_x(pitch: int) -> int:
    return int(KEYS[pitch][1] * WIDTH)


def test_keyboard_covers_88_keys():
    assert len(KEYS) == MAX_PITCH - MIN_PITCH + 1 == 88
    assert sum(1 for is_black, _ in KEYS.values() if not is_black) == WHITE_KEYS == 52
    assert KEYS[MIN_PITCH] == (False, 0.5 / WHITE_KEYS)
    assert KEYS[MAX_PITCH] == (False, 51.5 / WHITE_KEYS)


def test_notes_use_the_palette_hand_colors(renderer):
    """右手蓝、左手绿：画出来的像素必须就是调色板里的颜色。"""
    image = frame(renderer, 1.25)
    assert image.pixelColor(key_x(72), TOP - 20).name() == HAND_COLORS[Hand.RIGHT]
    assert image.pixelColor(key_x(48), TOP - 20).name() == HAND_COLORS[Hand.LEFT]


def test_sounding_notes_light_up_their_keys(renderer):
    sounding = frame(renderer, 1.25)
    assert sounding.pixelColor(key_x(72), HEIGHT - 20).name() == HAND_COLORS[Hand.RIGHT]
    assert sounding.pixelColor(key_x(48), HEIGHT - 20).name() == HAND_COLORS[Hand.LEFT]

    silent = frame(renderer, 0.0)
    assert silent.pixelColor(key_x(72), HEIGHT - 20).name() == WHITE_KEY


def test_notes_fall_towards_the_keyboard(renderer):
    """提前 1 秒时音符在键盘上方 1 秒处，响起来之后那个位置已经空掉。"""
    early = frame(renderer, 0.0)
    y = int(TOP - 1.25 * SPEED)
    assert early.pixelColor(key_x(72), y).name() == HAND_COLORS[Hand.RIGHT]
    assert frame(renderer, 1.25).pixelColor(key_x(72), y).name() == BACKGROUND


def test_rests_are_not_drawn(renderer):
    image = frame(renderer, 0.4)
    assert image.pixelColor(key_x(60), int(TOP - 0.4 * SPEED)).name() == BACKGROUND
