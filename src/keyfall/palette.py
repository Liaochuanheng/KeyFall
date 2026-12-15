"""配色。

左右手颜色只在这里定义一次，卷帘和瀑布流都从这里取，避免两处走样。
"""

from __future__ import annotations

from keyfall.model.score import Hand

# Synthesia 的默认约定：右手蓝色，左手绿色。
HAND_COLORS: dict[Hand, str] = {
    Hand.RIGHT: "#4a90d9",
    Hand.LEFT: "#4caf50",
}

BACKGROUND = "#1e1f22"
WHITE_KEY_ROW = "#2a2c30"
BLACK_KEY_ROW = "#232427"
BEAT_LINE = "#3a3d42"
MEASURE_LINE = "#6b7078"
SELECTION = "#ffffff"
REST = "#7a7d84"
PLAYHEAD = "#ff5c5c"
SUSPECT = "#ffb020"
