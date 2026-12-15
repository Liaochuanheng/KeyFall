"""播放条与播放控制测试：用假的播放器和采样器，不碰真实声卡。"""

from __future__ import annotations

import numpy as np
import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QObject, QThreadPool, Signal
from PySide6.QtWidgets import QApplication, QComboBox

from keyfall.gui.piano_roll import PianoRoll
from keyfall.gui.render.waterfall import KEYBOARD_RATIO, KEYS
from keyfall.gui.transport import PlaybackController, TransportBar
from keyfall.gui.waterfall_view import WaterfallView
from keyfall.model import Hand, Note, Score, Tempo, TimeSignature
from keyfall.model.edit import Editor
from keyfall.palette import BACKGROUND, HAND_COLORS


class FakePlayer(QObject):
    positionChanged = Signal(float)
    stateChanged = Signal(bool)
    finished = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.available = True
        self.duration = 0.0
        self.loaded: np.ndarray | None = None
        self.seeks: list[float] = []
        self._playing = False
        self._position = 0.0

    @property
    def is_playing(self) -> bool:
        return self._playing

    @property
    def position(self) -> float:
        return self._position

    def load(self, audio, sample_rate=None) -> None:
        self.loaded = audio
        self.duration = len(audio) / (sample_rate or 44100)
        self._position = 0.0
        self.positionChanged.emit(0.0)
        self.stateChanged.emit(False)

    def play(self) -> None:
        self._playing = True
        self.stateChanged.emit(True)

    def pause(self) -> None:
        self._playing = False
        self.stateChanged.emit(False)

    def stop(self) -> None:
        self._playing = False
        self._position = 0.0
        self.positionChanged.emit(0.0)
        self.stateChanged.emit(False)

    def seek(self, seconds: float) -> None:
        self._position = seconds
        self.seeks.append(seconds)
        self.positionChanged.emit(seconds)


class StubSampler:
    """只按时长返回静音，够 ``render_score`` 走完全程。"""

    tail_seconds = 0.1

    def render(self, pitch, velocity, duration, sample_rate):
        length = max(int(round((duration + self.tail_seconds) * sample_rate)), 1)
        return np.zeros((length, 2))


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def rig(app):
    score = Score(divisions=480)
    score.time_signatures.append(TimeSignature(0, 4, 4))
    score.tempos.append(Tempo(0, 120.0))
    for index in range(4):
        score.add(Note(60 + index, index * 480, 480, Hand.RIGHT))
    score.sort()
    roll = PianoRoll(Editor(score))
    player = FakePlayer()
    controller = PlaybackController(roll, player=player, sampler=StubSampler())
    return controller, player, roll


def settle() -> None:
    QThreadPool.globalInstance().waitForDone(5000)
    QApplication.processEvents()


def test_changing_speed_emits_choice(app):
    bar = TransportBar()
    seen: list[float] = []
    bar.speedChosen.connect(seen.append)
    combo = bar.findChild(QComboBox)
    combo.setCurrentIndex(combo.findData(0.5))
    assert seen == [0.5]


def test_play_renders_in_background_then_starts(rig):
    controller, player, _ = rig
    controller.play()
    settle()
    assert player.is_playing
    assert player.loaded is not None
    assert player.duration == pytest.approx(2.1, abs=0.01)


def test_position_moves_the_playhead(rig):
    controller, player, roll = rig
    controller.play()
    settle()
    player.positionChanged.emit(1.0)
    assert controller.tick == 960
    assert roll._playhead == 960


def test_loop_renders_only_the_segment_and_wraps(rig):
    controller, player, _ = rig
    controller.seek(480)
    controller.mark_a()
    controller.seek(960)
    controller.mark_b()
    controller.set_loop(True)
    controller.play()
    settle()

    assert player.duration == pytest.approx(0.6, abs=0.01)

    player.positionChanged.emit(0.5)
    assert player.seeks[-1] == 0.0
    assert controller.tick == 480


def test_speed_change_rerenders_and_keeps_position(rig):
    controller, player, _ = rig
    controller.play()
    settle()
    player.positionChanged.emit(1.0)

    controller.set_speed(2.0)
    settle()

    assert player.is_playing
    assert player.duration == pytest.approx(1.1, abs=0.01)
    assert controller.tick == 960
    assert player.seeks[-1] == pytest.approx(0.5, abs=0.001)


def test_request_during_a_render_keeps_only_the_latest(rig):
    controller, player, _ = rig
    controller.play()
    controller.set_speed(2.0)
    settle()
    settle()
    assert player.duration == pytest.approx(1.1, abs=0.01)


def test_editing_the_score_while_playing_rerenders(rig):
    controller, player, roll = rig
    controller.play()
    settle()
    roll.editor.score.add(Note(72, 1920, 480, Hand.RIGHT))
    roll.scoreChanged.emit()
    settle()
    assert player.is_playing
    assert player.duration == pytest.approx(2.6, abs=0.01)


def test_stop_returns_to_the_start(rig):
    controller, player, roll = rig
    controller.play()
    settle()
    player.positionChanged.emit(1.0)

    controller.stop()

    assert not player.is_playing
    assert controller.tick == 0
    assert roll._playhead == 0


def test_without_a_soundfont_play_is_refused(app, monkeypatch):
    monkeypatch.setattr("keyfall.gui.transport.find_soundfont", lambda: None)
    score = Score(divisions=480)
    score.add(Note(60, 0, 480, Hand.RIGHT))
    player = FakePlayer()
    controller = PlaybackController(PianoRoll(Editor(score)), player=player)
    seen: list[str] = []
    controller.statusChanged.connect(seen.append)

    controller.play()

    assert not controller.can_play
    assert not player.is_playing
    assert seen == [controller.hint]
    assert "fetch_soundfont" in seen[0]


def test_waterfall_view_follows_the_playhead(rig):
    controller, _, roll = rig
    view = WaterfallView(controller)
    view.resize(1040, 585)
    view.show()
    QApplication.processEvents()
    top = 585 - round(585 * KEYBOARD_RATIO)

    controller.seek(960)
    QApplication.processEvents()
    image = view.grab().toImage()
    assert image.pixelColor(int(KEYS[62][1] * 1040), top - 2).name() == HAND_COLORS[Hand.RIGHT]
    assert image.pixelColor(int(KEYS[60][1] * 1040), top - 2).name() == BACKGROUND

    roll.editor.score.add(Note(84, 960, 480, Hand.LEFT))
    roll.scoreChanged.emit()
    QApplication.processEvents()
    image = view.grab().toImage()
    assert image.pixelColor(int(KEYS[84][1] * 1040), top - 2).name() == HAND_COLORS[Hand.LEFT]
