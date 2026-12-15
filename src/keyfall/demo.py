"""启动时展示用的示例乐谱：右手音阶，左手分解和弦。"""

from __future__ import annotations

from keyfall.model.score import Hand, Note, Score, Tempo, TimeSignature


def demo_score() -> Score:
    score = Score(title="keyfall demo")
    score.time_signatures.append(TimeSignature(0, 4, 4))
    score.tempos.append(Tempo(0, 96.0))
    quarter = score.divisions

    right = [60, 62, 64, 65, 67, 69, 71, 72, 71, 69, 67, 65, 64, 62, 60, 60]
    for index, pitch in enumerate(right):
        score.add(Note(pitch, index * quarter, quarter, Hand.RIGHT))

    left = [48, 52, 55, 48, 53, 57, 53, 55, 50, 53, 57, 50, 48, 52, 55, 48]
    for index, pitch in enumerate(left):
        score.add(Note(pitch, index * quarter, quarter, Hand.LEFT))

    score.sort()
    return score
