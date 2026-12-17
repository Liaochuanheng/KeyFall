"""播放条与播放控制。

播放条只管显示和发信号；控制器把卷帘、时间轴、合成器和播放器接在一起。
合成放在线程池里，界面不会卡住。同一时刻只跑一个合成任务，期间再来请求就记下来，
等当前任务结束后按最新参数重做，所以变速和改谱之后不会听到过期的声音。
"""

from __future__ import annotations

import copy

from PySide6.QtCore import QObject, QRunnable, Qt, QThreadPool, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSlider,
    QWidget,
)

from keyfall.audio.library import find_soundfont
from keyfall.audio.sampler import Sampler
from keyfall.audio.sf2 import SoundFont
from keyfall.audio.synth import Soundtrack, render_audio
from keyfall.gui.piano_roll import PianoRoll
from keyfall.gui.theme import icon
from keyfall.model.score import Score
from keyfall.playback.player import DEFAULT_RATE, AudioPlayer
from keyfall.playback.timeline import Timeline

SPEEDS = (0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 2.0)
SAMPLE_RATE = DEFAULT_RATE


def _clock(seconds: float) -> str:
    return f"{int(seconds // 60)}:{seconds % 60:04.1f}"


class SeekSlider(QSlider):
    """Jump on a click as well as a drag. Keep the thumb under the pointer."""

    def _move(self, event):
        fraction = (event.position().x() - 6) / max(self.width() - 12, 1)
        self.setSliderPosition(round(max(0, min(1, fraction)) * self.maximum()))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.setSliderDown(True)
            self._move(event)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.isSliderDown():
            self._move(event)
        else:
            super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self.isSliderDown():
            self._move(event)
            self.setSliderDown(False)
        else:
            super().mouseReleaseEvent(event)


class TransportBar(QWidget):
    playToggled = Signal()
    stopRequested = Signal()
    seekRequested = Signal(int)
    speedChosen = Signal(float)
    loopToggled = Signal(bool)
    markARequested = Signal()
    markBRequested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("transport")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._play = QPushButton("播放")
        self._play.setObjectName("primary")
        self._play.setIcon(icon("play", "#162846"))
        self._stop = QPushButton("停止")
        self._stop.setIcon(icon("stop"))
        self._stop.setToolTip("停止并回到开头")
        self._slider = SeekSlider(Qt.Orientation.Horizontal)
        self._slider.setRange(0, 0)
        self._time = QLabel("0:00.0 / 0:00.0")
        self._status = QLabel("")
        self._speed = QComboBox()
        for value in SPEEDS:
            self._speed.addItem(f"{value:g}×", value)
        self._speed.setCurrentIndex(SPEEDS.index(1.0))
        self._mark_a = QPushButton("设 A")
        self._mark_b = QPushButton("设 B")
        self._loop = QCheckBox("循环 A–B")
        self._dragging = False

        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 12, 14, 12)
        layout.setSpacing(10)
        self._time.setObjectName("time")
        self._time.setMinimumWidth(104)
        layout.addWidget(self._play)
        layout.addWidget(self._stop)
        layout.addWidget(self._slider, 1)
        layout.addWidget(self._time)
        layout.addWidget(self._speed)
        layout.addWidget(self._mark_a)
        layout.addWidget(self._mark_b)
        layout.addWidget(self._loop)
        layout.addWidget(self._status)

        self._play.clicked.connect(self.playToggled)
        self._stop.clicked.connect(self.stopRequested)
        self._speed.currentIndexChanged.connect(lambda _: self.speedChosen.emit(self.speed))
        self._loop.toggled.connect(self.loopToggled)
        self._mark_a.clicked.connect(self.markARequested)
        self._mark_b.clicked.connect(self.markBRequested)
        self._slider.sliderPressed.connect(self._begin_drag)
        self._slider.sliderReleased.connect(self._end_drag)
        self._slider.actionTriggered.connect(self._slider_action)

    @property
    def speed(self) -> float:
        return float(self._speed.currentData())

    @property
    def loop_enabled(self) -> bool:
        return self._loop.isChecked()

    def set_playing(self, playing: bool) -> None:
        self._play.setText("暂停" if playing else "播放")
        self._play.setIcon(icon("pause" if playing else "play", "#162846"))

    def set_audio_available(self, available: bool) -> None:
        self._play.setEnabled(available)

    def set_range(self, end_tick: int) -> None:
        self._slider.setRange(0, max(end_tick, 0))

    def set_position(self, tick: int, seconds: float, total: float) -> None:
        if not self._dragging:
            self._slider.setValue(tick)
        self._time.setText(f"{_clock(seconds)} / {_clock(total)}")

    def set_marks(self, a_seconds: float, b_seconds: float) -> None:
        self._mark_a.setToolTip(f"设置起点 · {_clock(a_seconds)}")
        self._mark_b.setToolTip(f"设置终点 · {_clock(b_seconds)}")
        self._mark_a.setText(f"A {_clock(a_seconds)}" if a_seconds else "设 A")
        self._mark_b.setText(f"B {_clock(b_seconds)}" if b_seconds else "设 B")

    def set_loop(self, enabled: bool) -> None:
        self._loop.blockSignals(True)
        self._loop.setChecked(enabled)
        self._loop.blockSignals(False)

    def set_status(self, text: str) -> None:
        self._status.setText(text)

    def _slider_action(self, action):
        if not self._dragging:
            self.seekRequested.emit(self._slider.sliderPosition())

    def _begin_drag(self) -> None:
        self._dragging = True

    def _end_drag(self) -> None:
        self._dragging = False
        self.seekRequested.emit(self._slider.value())


class _RenderSignals(QObject):
    done = Signal(object)
    failed = Signal(str)


class _RenderJob(QRunnable):
    def __init__(
        self,
        score: Score,
        speed: float,
        start_tick: int,
        end_tick: int,
        sampler: Sampler | None,
        track: Soundtrack,
    ) -> None:
        super().__init__()
        self.signals = _RenderSignals()
        self._score = score
        self._speed = speed
        self._start = start_tick
        self._end = end_tick
        self._track = track
        self._sampler = sampler

    def run(self) -> None:
        try:
            timeline = Timeline(self._score, self._speed)
            audio = render_audio(
                self._score,
                timeline,
                self._sampler,
                SAMPLE_RATE,
                self._track,
                start_tick=self._start,
                end_tick=self._end,
            )
        except Exception as error:  # 合成出错不能把线程池里的线程带走
            self.signals.failed.emit(str(error))
        else:
            self.signals.done.emit(audio)


class PlaybackController(QObject):
    statusChanged = Signal(str)
    tickChanged = Signal(int)

    def __init__(
        self,
        roll: PianoRoll,
        *,
        player: AudioPlayer | None = None,
        sampler: Sampler | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._roll = roll
        self._player = AudioPlayer(self) if player is None else player
        self._sampler = sampler
        if self._sampler is None:
            path = find_soundfont()
            if path is not None:
                self._sampler = Sampler(SoundFont(path))
        self.track = Soundtrack()
        self.bar = TransportBar()
        self._speed = 1.0
        self._loop = False
        self._mark_a = 0
        self._mark_b = 0
        self._tick = 0
        self._base = 0.0
        self._ready = False
        self._busy = False
        self._stale = False
        self._loading = False
        self._wants_play = False
        self._timeline = Timeline(roll.editor.score, self._speed)

        self._player.positionChanged.connect(self._on_position)
        self._player.stateChanged.connect(self.bar.set_playing)
        self._player.finished.connect(self._on_finished)
        self.bar.playToggled.connect(self.toggle)
        self.bar.stopRequested.connect(self.stop)
        self.bar.seekRequested.connect(self.seek)
        self.bar.speedChosen.connect(self.set_speed)
        self.bar.loopToggled.connect(self.set_loop)
        self.bar.markARequested.connect(self.mark_a)
        self.bar.markBRequested.connect(self.mark_b)
        roll.scoreChanged.connect(self._on_score_changed)

        self.bar.set_audio_available(self.can_play)
        self.reset()

    @property
    def can_play(self) -> bool:
        return (self._sampler is not None or self.track.mode == "source") and self._player.available

    @property
    def hint(self) -> str:
        if self._sampler is None:
            return "没有找到音色库，先运行 python tools/fetch_soundfont.py"
        if not self._player.available:
            return "没有可用的音频输出设备"
        return ""

    @property
    def tick(self) -> int:
        return self._tick

    @property
    def score(self) -> Score:
        return self._roll.editor.score

    @property
    def timeline(self) -> Timeline:
        return self._timeline

    @property
    def sampler(self) -> Sampler | None:
        return self._sampler

    @property
    def speed(self) -> float:
        return self._speed

    @property
    def playing(self):
        return self._player.is_playing

    def set_track(self, track: Soundtrack):
        self.track = track
        self.bar.set_audio_available(self.can_play)
        self._invalidate()
        self._update_bar()

    def reset(self) -> None:
        """换了乐谱：停掉播放，回到开头，A–B 标记清空。"""
        self._ready = False
        self._stale = self._busy
        self._wants_play = False
        self._loop = False
        self._mark_a = 0
        self._mark_b = 0
        self._tick = 0
        self.bar.set_loop(False)
        self.bar.set_status("")
        self._player.stop()
        self._refresh()

    def toggle(self) -> None:
        if self._player.is_playing or self._wants_play:
            self.pause()
        else:
            self.play()

    def play(self) -> None:
        if not self.can_play:
            self.statusChanged.emit(self.hint)
            return
        if self._tick >= self._roll.editor.score.end_tick:
            self.seek(self._segment()[0])
        if self._ready:
            self._player.play()
        else:
            self._wants_play = True
            self._request_render()

    def pause(self) -> None:
        self._wants_play = False
        self._player.pause()

    def stop(self) -> None:
        self._wants_play = False
        self._player.stop()
        self._tick = 0
        self._roll.set_playhead(0)
        self._update_bar()

    def seek(self, tick: int) -> None:
        start, end = self._segment()
        tick = min(max(tick, 0), self._roll.editor.score.end_tick)
        if self._loop and not start <= tick < end:
            tick = start
        self._tick = tick
        self._roll.set_playhead(tick, follow=True)
        if self._ready:
            self._player.seek(self._audio_seconds(tick))
        self._update_bar()

    def set_speed(self, speed: float) -> None:
        self._speed = speed
        self._timeline = Timeline(self._roll.editor.score, speed)
        self._invalidate()
        self._update_bar()

    def set_loop(self, enabled: bool) -> None:
        self._loop = enabled
        self.bar.set_loop(enabled)
        start, end = self._segment()
        if enabled and not start <= self._tick < end:
            self._tick = start
        self._invalidate()
        self._update_bar()

    def mark_a(self) -> None:
        self._mark_a = self._tick
        self._after_mark()

    def mark_b(self) -> None:
        self._mark_b = self._tick
        self._after_mark()

    def _after_mark(self) -> None:
        if self._loop:
            start, end = self._segment()
            if not start <= self._tick < end:
                self._tick = start
            self._invalidate()
        self._update_bar()

    def _segment(self) -> tuple[int, int]:
        end = self._roll.editor.score.end_tick
        if self._loop:
            start, stop = min(self._mark_a, self._mark_b), max(self._mark_a, self._mark_b)
            if stop > start:
                return start, stop
        return 0, end

    def _audio_seconds(self, tick: int) -> float:
        return max(self._timeline.tick_to_seconds(tick) - self._base, 0.0)

    def _refresh(self) -> None:
        end = self._roll.editor.score.end_tick
        self._timeline = Timeline(self._roll.editor.score, self._speed)
        self._tick = min(self._tick, end)
        self._mark_a = min(self._mark_a, end)
        self._mark_b = min(self._mark_b, end)
        self.bar.set_range(end)
        self._update_bar()
        self._roll.set_playhead(self._tick)

    def _update_bar(self) -> None:
        timeline = self._timeline
        self.bar.set_position(self._tick, timeline.tick_to_seconds(self._tick), timeline.duration)
        self.bar.set_marks(
            timeline.tick_to_seconds(self._mark_a), timeline.tick_to_seconds(self._mark_b)
        )
        self.tickChanged.emit(self._tick)

    def _invalidate(self) -> None:
        self._ready = False
        self._stale = self._busy
        if self._player.is_playing:
            self._player.pause()
            self._wants_play = True
        if self._wants_play:
            self._request_render()

    def _request_render(self) -> None:
        if self._sampler is None and self.track.mode != "source":
            return
        if self._busy:
            self._stale = True
            return
        start, end = self._segment()
        self._busy = True
        self.bar.set_status("合成中…")
        job = _RenderJob(
            copy.deepcopy(self._roll.editor.score),
            self._speed,
            start,
            end,
            self._sampler,
            self.track,
        )
        job.signals.done.connect(self._on_rendered)
        job.signals.failed.connect(self._on_failed)
        QThreadPool.globalInstance().start(job)

    def _on_rendered(self, audio: object) -> None:
        self._busy = False
        if self._stale:
            self._stale = False
            if self._wants_play:
                self._request_render()
            else:
                self.bar.set_status("")
            return
        self._timeline = Timeline(self._roll.editor.score, self._speed)
        self._base = self._timeline.tick_to_seconds(self._segment()[0])
        self._ready = True
        self.bar.set_status("")
        self._loading = True
        try:
            self._player.load(audio, SAMPLE_RATE)
        finally:
            self._loading = False
        self._player.seek(self._audio_seconds(self._tick))
        if self._wants_play:
            self._wants_play = False
            self._player.play()

    def _on_failed(self, message: str) -> None:
        if self._stale:
            self._on_rendered(None)
            return
        self._busy = False
        self._wants_play = False
        self.bar.set_status("合成失败")
        self.statusChanged.emit(f"合成失败：{message}")

    def _on_position(self, seconds: float) -> None:
        if self._loading or not self._ready:
            return
        _, end = self._segment()
        tick = self._timeline.seconds_to_tick(self._base + seconds)
        if self._loop and self._player.is_playing and tick >= end:
            self._player.seek(0.0)
            return
        self._tick = min(max(tick, 0), self._roll.editor.score.end_tick)
        self._roll.set_playhead(self._tick, follow=self._player.is_playing)
        self._update_bar()

    def _on_finished(self) -> None:
        self._tick = self._roll.editor.score.end_tick
        self._roll.set_playhead(self._tick)
        self._update_bar()

    def _on_score_changed(self) -> None:
        self._refresh()
        self._invalidate()
