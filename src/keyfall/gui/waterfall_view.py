"""Preview follows the audio clock. A video background is always muted."""

from __future__ import annotations

from PySide6.QtCore import QUrl
from PySide6.QtGui import QImage, QPainter
from PySide6.QtMultimedia import QMediaPlayer, QVideoSink
from PySide6.QtWidgets import QWidget

from keyfall.gui.render.scene import Appearance
from keyfall.gui.render.waterfall import WaterfallRenderer
from keyfall.gui.transport import PlaybackController


class WaterfallView(QWidget):
    def __init__(self, playback: PlaybackController, parent=None):
        super().__init__(parent)
        self.setMinimumSize(300, 165)
        self._playback = playback
        self._renderer = None
        self.style_options = None
        self._movie = None
        self._frame = QImage()
        self._sink = QVideoSink(self)
        self._sink.videoFrameChanged.connect(self._video_frame)
        playback.tickChanged.connect(self._on_tick)
        playback._player.stateChanged.connect(self._sync_video)

    def set_style(self, style: Appearance):
        previous = self.style_options
        self.style_options = style
        self._renderer = None
        if not previous or previous.media != style.media:
            if self._movie:
                self._movie.stop()
                self._movie.setVideoSink(None)
                self._movie.deleteLater()
                self._movie = None
            self._frame = QImage()
            if style.video:
                self._movie = QMediaPlayer(self)
                self._movie.setVideoSink(self._sink)
                self._movie.setLoops(QMediaPlayer.Loops.Infinite)
                self._movie.durationChanged.connect(self._sync_video)
                self._movie.setSource(QUrl.fromLocalFile(style.media))
                self._movie.pause()
        self.update()

    def _video_frame(self, frame):
        if frame.isValid() and self._movie:
            self._frame = frame.toImage()
            self.update()

    def _sync_video(self, *_):
        video = self._movie
        if not video or not video.duration():
            return
        play = self._playback
        position = round(1000 * play.timeline.tick_to_seconds(play.tick)) % video.duration()
        if abs(video.position() - position) > (110 if play.playing else 10):
            video.setPosition(position)
        if play.playing and self.isVisible():
            if not video.isPlaying():
                video.play()
        else:
            video.pause()

    def hideEvent(self, event):
        if self._movie:
            self._movie.pause()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self._sync_video()

    def _on_tick(self, _tick):
        if self.isVisible():
            self._sync_video()
        self.update()

    def paintEvent(self, event):
        play = self._playback
        renderer = self._renderer
        if (
            renderer is None
            or renderer.score is not play.score
            or renderer.timeline is not play.timeline
        ):
            renderer = self._renderer = WaterfallRenderer(
                play.score, play.timeline, style=self.style_options
            )
        renderer.video_frame = self._frame
        with QPainter(self) as painter:
            renderer.render(
                painter, self.width(), self.height(), play.timeline.tick_to_seconds(play.tick)
            )
