"""乐理校验：找出识别结果里可疑的地方，交给人工或大模型复核。

规则都只读乐谱、不改乐谱。每条问题带 ``tick``，界面据此定位；
能定位到具体音符的（冲突、超音域）还会把音符带上，方便在原图上高亮。
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass

from keyfall.model.score import Hand, Note, NoteSource, Score

MIN_PITCH = 21
MAX_PITCH = 108
GRID_DIVISOR = 4

_NOTE_NAMES = ("C", "C#", "D", "D#", "E", "F", "F#", "G", "G#", "A", "A#", "B")
_HAND_NAMES = {Hand.RIGHT: "右手", Hand.LEFT: "左手"}


@dataclass(frozen=True)
class Issue:
    kind: str
    severity: str
    message: str
    tick: int
    notes: tuple[Note, ...] = ()


def validate(score: Score) -> list[Issue]:
    """跑全部规则，按出现位置排序。"""
    issues = [
        *[
            Issue(
                "repair",
                "warning",
                f"第 {m.number} 小节超拍，已按拍号校正，请核对连音",
                m.start,
                tuple(n for n in score.notes if m.start <= n.start < m.end and n.pitch is not None)[
                    :1
                ],
            )
            for m in score.measures()
            if m.start in score.repairs
        ],
        *check_range(score),
        *check_clashes(score),
        *check_rhythm(score),
        *check_measures(score),
    ]
    issues.sort(key=lambda issue: (issue.tick, issue.kind))
    return issues


def check_range(score: Score) -> list[Issue]:
    """音高跑出 88 键范围。"""
    issues = []
    for note in score.notes:
        if note.pitch is None or MIN_PITCH <= note.pitch <= MAX_PITCH:
            continue
        issues.append(
            Issue(
                kind="range",
                severity="error",
                message=f"{_HAND_NAMES[note.hand]} {_name(note.pitch)} 超出 88 键音域",
                tick=note.start,
                notes=(note,),
            )
        )
    return issues


def check_clashes(score: Score) -> list[Issue]:
    """同一只手、同一个音高，两个音符在时间上重叠。"""
    grouped: dict[tuple[Hand, int], list[Note]] = defaultdict(list)
    for note in score.notes:
        if note.pitch is not None:
            grouped[(note.hand, note.pitch)].append(note)

    issues = []
    for (hand, pitch), notes in grouped.items():
        notes.sort(key=lambda note: note.start)
        for first, second in zip(notes, notes[1:], strict=False):
            if second.start < first.end:
                issues.append(
                    Issue(
                        kind="clash",
                        severity="error",
                        message=f"{_HAND_NAMES[hand]} {_name(pitch)} 两个音符重叠",
                        tick=second.start,
                        notes=(first, second),
                    )
                )
    return issues


def check_rhythm(score: Score) -> list[Issue]:
    """起点或时值不在十六分音符网格上，多半是三连音或者识别错了。"""
    grid = max(score.divisions // GRID_DIVISOR, 1)
    issues = []
    for note in score.notes:
        if note.is_rest or (note.start % grid == 0 and note.duration % grid == 0):
            continue
        # Exact note groups in imported parts may use triplets, quintuplets
        # and smaller regular values. Avoid one warning for every group member.
        if note.source is NoteSource.OMR and any(
            all(
                abs(tick - round(tick * divisor / score.divisions) * score.divisions / divisor)
                < 0.51
                for tick in (note.start, note.end)
            )
            for divisor in (3, 5, 6, 7, 8, 10, 12, 14, 16, 24)
        ):
            continue
        issues.append(
            Issue(
                kind="rhythm",
                severity="warning",
                message=(
                    f"{_HAND_NAMES[note.hand]} {_name(note.pitch)} "
                    f"时值 {note.duration} 不在十六分音符网格上，可能是三连音或识别错误"
                ),
                tick=note.start,
                notes=(note,),
            )
        )
    return issues


def check_measures(score: Score) -> list[Issue]:
    """每只手在每个小节里都要填满，缺口处记一条问题。"""
    issues = []
    for measure in score.measures():
        for hand in (Hand.RIGHT, Hand.LEFT):
            notes = [note for note in score.notes_of(hand) if note.end > measure.start]
            gap = _first_gap(notes, measure.start, measure.end)
            if gap is None:
                continue
            missing = _gap_length(notes, gap, measure.end)
            issues.append(
                Issue(
                    kind="measure",
                    severity="warning",
                    message=(
                        f"第 {measure.number} 小节{_HAND_NAMES[hand]}缺 {_beats(missing, score)} 拍"
                    ),
                    tick=gap,
                )
            )
    return issues


def _first_gap(notes: list[Note], start: int, end: int) -> int | None:
    """返回第一个没被音符盖住的 tick，整段都盖住就返回 ``None``。"""
    spans = sorted(
        (max(note.start, start), min(note.end, end))
        for note in notes
        if note.start < end and note.end > start
    )
    cursor = start
    for span_start, span_end in spans:
        if span_start > cursor:
            return cursor
        cursor = max(cursor, span_end)
    return cursor if cursor < end else None


def _gap_length(notes: list[Note], gap: int, end: int) -> int:
    following = [note.start for note in notes if note.start > gap]
    return min([end, *following]) - gap


def _beats(ticks: int, score: Score) -> str:
    value = ticks / score.divisions
    return f"{value:g}"


def _name(pitch: int) -> str:
    return f"{_NOTE_NAMES[pitch % 12]}{pitch // 12 - 1}"
