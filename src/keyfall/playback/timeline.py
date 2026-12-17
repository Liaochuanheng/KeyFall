"""时间轴：tick 与秒之间的换算，以及变速与选段循环。

变速在这里只做一件事：把所有时长按同一个倍率缩放。音频必须在合成层按缩放后的
时间重新生成，这样慢放才不会降调。
"""

from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from math import isfinite
from operator import itemgetter

from keyfall.model.score import Score, Tempo

DEFAULT_BPM = 120.0


@dataclass(frozen=True)
class Segment:
    start: int
    end: int

    def __post_init__(self) -> None:
        if self.end <= self.start:
            raise ValueError("选段的结束位置必须晚于开始位置")

    @property
    def length(self) -> int:
        return self.end - self.start


class Timeline:
    def __init__(self, score: Score, speed: float = 1.0) -> None:
        if not isfinite(speed) or speed <= 0 or score.divisions <= 0:
            raise ValueError("播放速度必须为正")
        self._score = score
        self._speed = speed
        self.loop: Segment | None = None
        self._points = self._build_points()

    @property
    def speed(self) -> float:
        return self._speed

    def set_speed(self, speed: float) -> None:
        if not isfinite(speed) or speed <= 0:
            raise ValueError("播放速度必须为正")
        self._speed = speed

    @property
    def duration(self) -> float:
        return self.tick_to_seconds(self._score.end_tick)

    def _raw_seconds(self, start_tick: int, end_tick: int, bpm: float) -> float:
        return (end_tick - start_tick) / self._score.divisions * 60.0 / bpm

    def _build_points(self) -> list[tuple[int, float, float]]:
        """按速度变化点切段，每段记下 (起始 tick, 累计秒数, bpm)。"""
        tempos = sorted(self._score.tempos, key=lambda tempo: tempo.tick)
        if not tempos or tempos[0].tick > 0:
            tempos = [Tempo(0, DEFAULT_BPM), *tempos]

        points: list[tuple[int, float, float]] = []
        seconds = 0.0
        previous_tick = tempos[0].tick
        previous_bpm = tempos[0].bpm
        for tempo in tempos:
            if not isfinite(tempo.bpm) or tempo.bpm <= 0 or tempo.tick < 0:
                raise ValueError("速度标记无效，请检查谱面 BPM")
            seconds += self._raw_seconds(previous_tick, tempo.tick, previous_bpm)
            points.append((tempo.tick, seconds, tempo.bpm))
            previous_tick, previous_bpm = tempo.tick, tempo.bpm
        return points

    def tick_to_seconds(self, tick: int) -> float:
        point = self._points[max(0, bisect_right(self._points, tick, key=itemgetter(0)) - 1)]
        start_tick, start_seconds, bpm = point
        raw = start_seconds + self._raw_seconds(start_tick, tick, bpm)
        return raw / self._speed

    def seconds_to_tick(self, seconds: float) -> int:
        raw = seconds * self._speed
        point = self._points[max(0, bisect_right(self._points, raw, key=itemgetter(1)) - 1)]
        start_tick, start_seconds, bpm = point
        return start_tick + round((raw - start_seconds) * bpm * self._score.divisions / 60.0)

    def advance(self, tick: int, delta_seconds: float) -> int:
        """从 ``tick`` 前进 ``delta_seconds``，超出选段则回到选段起点。"""
        moved = self.seconds_to_tick(self.tick_to_seconds(tick) + delta_seconds)
        if self.loop is None:
            return min(max(moved, 0), self._score.end_tick)
        if moved < self.loop.start or moved >= self.loop.end:
            return self.loop.start
        return moved
