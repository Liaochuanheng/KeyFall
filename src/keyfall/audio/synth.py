"""把乐谱按时间轴渲染成一段立体声。

变速只缩放音符的起止时刻，采样的播放速率不变，所以慢放不会降调。
"""

from __future__ import annotations

import numpy as np

from keyfall.audio.sampler import Sampler
from keyfall.model.score import Score
from keyfall.playback.timeline import Timeline

DEFAULT_PEAK = 0.89


def render_score(
    score: Score,
    timeline: Timeline,
    sampler: Sampler,
    sample_rate: int,
    *,
    start_tick: int = 0,
    end_tick: int | None = None,
    peak: float = DEFAULT_PEAK,
) -> np.ndarray:
    """渲染 ``[start_tick, end_tick)`` 这一段，返回 ``(采样数, 2)`` 的立体声。

    在段首之前就已经按下、但此刻仍在发声的音符会被保留，所以选段循环听不出缺口。
    """
    last = score.end_tick if end_tick is None else min(end_tick, score.end_tick)
    base = timeline.tick_to_seconds(start_tick)
    finish = timeline.tick_to_seconds(last)
    length = max(int(round((finish - base + sampler.tail_seconds) * sample_rate)), 1)
    mix = np.zeros((length, 2))

    for note in score.notes:
        if note.pitch is None or note.duration <= 0:
            continue
        if note.start >= last or note.end <= start_tick:
            continue
        onset = timeline.tick_to_seconds(note.start) - base
        duration = timeline.tick_to_seconds(note.end) - timeline.tick_to_seconds(note.start)
        audio = sampler.render(note.pitch, note.velocity, duration, sample_rate)

        offset = int(round(onset * sample_rate))
        skip = max(-offset, 0)
        begin = max(offset, 0)
        usable = min(len(audio) - skip, length - begin)
        if usable > 0:
            mix[begin : begin + usable] += audio[skip : skip + usable]

    return _normalise(mix, peak)


def _normalise(audio: np.ndarray, peak: float) -> np.ndarray:
    highest = float(np.abs(audio).max())
    if highest <= 0.0 or peak <= 0.0:
        return audio
    return audio * (peak / highest)
