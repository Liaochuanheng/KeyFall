"""瀑布流预览：和导出用同一个渲染器，只是尺寸取自 widget。"""

from __future__ import annotations

from PySide6.QtGui import QPainter
from PySide6.QtWidgets import QWidget

from keyfall.gui.render.waterfall import WaterfallRenderer
from keyfall.gui.transport import PlaybackController


class WaterfallView(QWidget):
    def __init__(self, playback: PlaybackController, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMinimumSize(320, 180)
        self._playback = playback
        self._renderer: WaterfallRenderer | None = None
        playback.tickChanged.connect(self._on_tick)

    def _on_tick(self, _tick: int) -> None:
        self.update()

    def paintEvent(self, event) -> None:
        playback = self._playback
        renderer = self._renderer
        if (
            renderer is None
            or renderer.score is not playback.score
            or renderer.timeline is not playback.timeline
        ):
            renderer = self._renderer = WaterfallRenderer(playback.score, playback.timeline)
        painter = QPainter(self)
        timeline = playback.timeline
        renderer.render(
            painter, self.width(), self.height(), timeline.tick_to_seconds(playback.tick)
        )
