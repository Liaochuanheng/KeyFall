"""把一段渲染好的立体声交给 Qt Multimedia 播放。

只用 PySide6 自带的 QtMultimedia，所以 exe 里不需要额外的音频 DLL。
位置以秒为单位，由 ``QAudioSink.processedUSecs()`` 给出，暂停与跳转都精确到采样。
"""

from __future__ import annotations

import numpy as np
from PySide6.QtCore import QBuffer, QByteArray, QIODevice, QObject, QTimer, Signal
from PySide6.QtMultimedia import QAudioFormat, QAudioSink, QMediaDevices

DEFAULT_RATE = 44100
CHANNELS = 2
_BYTES_PER_FRAME = CHANNELS * 2
_POLL_MS = 30
_END_EPSILON = 1e-3


class AudioPlayer(QObject):
    positionChanged = Signal(float)
    stateChanged = Signal(bool)
    finished = Signal()

    def __init__(self, parent: QObject | None = None, sample_rate: int = DEFAULT_RATE) -> None:
        super().__init__(parent)
        self._rate = sample_rate
        self._buffer = QBuffer(self)
        self._buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self._sink: QAudioSink | None = None
        self._origin = 0.0
        self._duration = 0.0
        self._playing = False
        self._timer = QTimer(self)
        self._timer.setInterval(_POLL_MS)
        self._timer.timeout.connect(self._poll)

    @property
    def duration(self) -> float:
        return self._duration

    @property
    def is_playing(self) -> bool:
        return self._playing

    @property
    def available(self) -> bool:
        return not QMediaDevices.defaultAudioOutput().isNull()

    @property
    def position(self) -> float:
        if self._sink is None:
            return self._origin
        return min(self._origin + self._sink.processedUSecs() / 1_000_000.0, self._duration)

    def load(self, audio: np.ndarray, sample_rate: int | None = None) -> None:
        self._teardown()
        if sample_rate is not None:
            self._rate = sample_rate
        pcm = np.round(np.clip(audio, -1.0, 1.0) * 32767.0).astype("<i2")
        if pcm.ndim == 1:
            pcm = np.repeat(pcm[:, None], CHANNELS, axis=1)
        elif pcm.shape[1] == 1:
            pcm = np.repeat(pcm, CHANNELS, axis=1)

        self._buffer.close()
        self._buffer.setData(QByteArray(pcm.tobytes()))
        self._buffer.open(QIODevice.OpenModeFlag.ReadOnly)
        self._duration = len(pcm) / self._rate
        self._origin = 0.0
        self.positionChanged.emit(0.0)
        self.stateChanged.emit(False)

    def play(self) -> None:
        if self._playing or self._duration <= 0.0:
            return
        if self.position >= self._duration - _END_EPSILON:
            self._origin = 0.0
        self._start_sink()

    def pause(self) -> None:
        if not self._playing:
            return
        self._origin = self.position
        self._teardown()
        self.stateChanged.emit(False)

    def stop(self) -> None:
        self._teardown()
        self._origin = 0.0
        self.positionChanged.emit(0.0)
        self.stateChanged.emit(False)

    def seek(self, seconds: float) -> None:
        was_playing = self._playing
        self._teardown()
        self._origin = min(max(seconds, 0.0), self._duration)
        self.positionChanged.emit(self._origin)
        if was_playing:
            self._start_sink()
        else:
            self.stateChanged.emit(False)

    def _start_sink(self) -> None:
        device = QMediaDevices.defaultAudioOutput()
        if device.isNull():
            return
        audio_format = QAudioFormat()
        audio_format.setSampleRate(self._rate)
        audio_format.setChannelCount(CHANNELS)
        audio_format.setSampleFormat(QAudioFormat.SampleFormat.Int16)

        self._sink = QAudioSink(device, audio_format, self)
        self._buffer.seek(int(self._origin * self._rate) * _BYTES_PER_FRAME)
        self._sink.start(self._buffer)
        self._playing = True
        self._timer.start()
        self.stateChanged.emit(True)

    def _teardown(self) -> None:
        self._timer.stop()
        if self._sink is not None:
            self._sink.stop()
            self._sink.deleteLater()
            self._sink = None
        self._playing = False

    def _poll(self) -> None:
        current = self.position
        self.positionChanged.emit(current)
        if current >= self._duration - _END_EPSILON:
            self._teardown()
            self._origin = 0.0
            self.stateChanged.emit(False)
            self.finished.emit()
