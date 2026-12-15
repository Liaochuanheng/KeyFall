"""生成 examples/ 里的示例谱例（MusicXML + MIDI）。

用法（在仓库根目录）::

    python tools/make_examples.py

《欢乐颂》主题是贝多芬《第九交响曲》（1824）的旋律，属公有领域；左手是随手配的根音加五度，
不是原谱，够用来试编辑、变速和导出。
"""

from __future__ import annotations

from pathlib import Path

from keyfall.demo import demo_score
from keyfall.io import save_midi, save_musicxml
from keyfall.model.score import Hand, KeySignature, Note, Score, Tempo, TimeSignature

DESTINATION = Path(__file__).resolve().parent.parent / "examples"

# 每小节一组 (音高, 四分音符数)
_ODE_TO_JOY = [
    [(64, 1), (64, 1), (65, 1), (67, 1)],
    [(67, 1), (65, 1), (64, 1), (62, 1)],
    [(60, 1), (60, 1), (62, 1), (64, 1)],
    [(64, 1.5), (62, 0.5), (62, 2)],
    [(64, 1), (64, 1), (65, 1), (67, 1)],
    [(67, 1), (65, 1), (64, 1), (62, 1)],
    [(60, 1), (60, 1), (62, 1), (64, 1)],
    [(62, 1.5), (60, 0.5), (60, 2)],
    [(62, 1), (62, 1), (64, 1), (60, 1)],
    [(62, 1), (64, 0.5), (65, 0.5), (64, 1), (60, 1)],
    [(62, 1), (64, 0.5), (65, 0.5), (64, 1), (62, 1)],
    [(60, 1), (62, 1), (55, 2)],
    [(64, 1), (64, 1), (65, 1), (67, 1)],
    [(67, 1), (65, 1), (64, 1), (62, 1)],
    [(60, 1), (60, 1), (62, 1), (64, 1)],
    [(62, 1.5), (60, 0.5), (60, 2)],
]

# 每小节两个二分音符
_ODE_TO_JOY_BASS = [
    (48, 55),
    (48, 55),
    (48, 55),
    (48, 55),
    (48, 55),
    (48, 55),
    (48, 55),
    (55, 48),
    (43, 55),
    (43, 55),
    (43, 55),
    (48, 48),
    (48, 55),
    (48, 55),
    (48, 55),
    (55, 48),
]


def ode_to_joy() -> Score:
    score = Score(title="Ode to Joy", composer="L. van Beethoven")
    score.time_signatures.append(TimeSignature(0, 4, 4))
    score.key_signatures.append(KeySignature(0, 0))
    score.tempos.append(Tempo(0, 112.0))
    quarter = score.divisions
    bar = 4 * quarter

    for index, notes in enumerate(_ODE_TO_JOY):
        tick = index * bar
        for pitch, length in notes:
            duration = round(length * quarter)
            score.add(Note(pitch, tick, duration, Hand.RIGHT))
            tick += duration

    for index, (first, second) in enumerate(_ODE_TO_JOY_BASS):
        score.add(Note(first, index * bar, 2 * quarter, Hand.LEFT))
        score.add(Note(second, index * bar + 2 * quarter, 2 * quarter, Hand.LEFT))

    score.sort()
    return score


def main() -> None:
    DESTINATION.mkdir(exist_ok=True)
    for name, score in (("demo", demo_score()), ("ode-to-joy", ode_to_joy())):
        save_musicxml(score, DESTINATION / f"{name}.musicxml")
        save_midi(score, DESTINATION / f"{name}.mid")
        print(f"{name}: {len(score.notes)} 个音符")


if __name__ == "__main__":
    main()
