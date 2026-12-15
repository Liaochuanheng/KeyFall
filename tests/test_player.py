"""播放器测试：不依赖声卡，只验证位置与状态的记账。"""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6.QtWidgets import QApplication

from keyfall.playback.player import DEFAULT_RATE, AudioPlayer


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


def _silence(seconds: float) -> np.ndarray:
    return np.zeros((int(seconds * DEFAULT_RATE), 2))


def test_load_reports_duration_and_resets_position(app):
    player = AudioPlayer()
    seen: list[float] = []
    player.positionChanged.connect(seen.append)

    player.load(_silence(1.5))

    assert player.duration == pytest.approx(1.5)
    assert player.position == 0.0
    assert seen == [0.0]
    assert not player.is_playing


def test_seek_clamps_to_the_audio(app):
    player = AudioPlayer()
    player.load(_silence(1.0))

    player.seek(2.0)
    assert player.position == pytest.approx(1.0)

    player.seek(-1.0)
    assert player.position == 0.0


def test_play_without_an_audio_device_does_nothing(app):
    player = AudioPlayer()
    player.load(_silence(1.0))

    player.play()

    if player.available:
        pytest.skip("这台机器有音频输出设备")
    assert not player.is_playing
    assert player.position == 0.0
