"""把 homr 写在 MusicXML 里的 ``<!-- imgpos: x, y -->`` 注释读出来，挂到音符上。

homr 的变压器模型不直接输出坐标，但会从注意力中心估出每个音符在原图上的大致位置，
以注释的形式写在每个 ``<note>`` 的末尾。位置是粗略的，够用来在原图上定位。
"""

from __future__ import annotations

import re
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from collections.abc import Iterable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from keyfall.model.score import DEFAULT_DIVISIONS, Hand, Score

_STEP_SEMITONES = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
_IMGPOS = re.compile(r"imgpos:\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)")
_DENOMINATOR_LIMIT = 960


@dataclass(frozen=True)
class NotePosition:
    part: int
    staff: int
    pitch: int
    onset: int
    x: float
    y: float


def read_positions(path: str | Path, *, divisions: int = DEFAULT_DIVISIONS) -> list[NotePosition]:
    """按文档顺序读出每个音符的位置。``onset`` 已经换算成本模型的 tick。"""
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    root = ET.parse(str(path), parser=parser).getroot()
    found: list[NotePosition] = []

    for part_index, part in enumerate(root.findall("part")):
        part_divisions = 1
        measure_start = Fraction(0)
        for measure in part.findall("measure"):
            cursor = 0
            peak = 0
            chord_onset = 0
            for element in measure:
                if element.tag == "attributes":
                    text = element.findtext("divisions")
                    if text:
                        part_divisions = int(text)
                elif element.tag == "backup":
                    cursor -= int(element.findtext("duration") or 0)
                elif element.tag == "forward":
                    cursor += int(element.findtext("duration") or 0)
                    peak = max(peak, cursor)
                elif element.tag == "note":
                    length = int(element.findtext("duration") or 0)
                    is_chord = element.find("chord") is not None
                    onset = chord_onset if is_chord else cursor
                    if not is_chord and element.find("grace") is None:
                        chord_onset = cursor
                        cursor += length
                        peak = max(peak, cursor)
                    position = _position_of(element)
                    if position is not None and element.find("rest") is None:
                        onset_quarters = measure_start + Fraction(onset, part_divisions)
                        found.append(
                            NotePosition(
                                part_index,
                                int(element.findtext("staff") or 1),
                                _midi(element),
                                round(
                                    onset_quarters.limit_denominator(_DENOMINATOR_LIMIT) * divisions
                                ),
                                *position,
                            )
                        )
            measure_start += Fraction(peak, part_divisions)
    return found


def attach_positions(score: Score, positions: Iterable[NotePosition]) -> int:
    """按（手、音高、起始 tick）把位置挂到音符上，返回挂上的个数。"""
    buckets: dict[tuple[Hand, int, int], deque[NotePosition]] = defaultdict(deque)
    for position in positions:
        hand = Hand.RIGHT if (position.part, position.staff) == (0, 1) else Hand.LEFT
        buckets[(hand, position.pitch, position.onset)].append(position)

    attached = 0
    for note in score.notes:
        if note.pitch is None:
            continue
        bucket = buckets.get((note.hand, note.pitch, note.start))
        if bucket:
            position = bucket.popleft()
            note.imgpos = (position.x, position.y)
            attached += 1
    return attached


def _position_of(note: ET.Element) -> tuple[float, float] | None:
    for child in note:
        if callable(child.tag) and child.text:
            match = _IMGPOS.search(child.text)
            if match:
                return float(match.group(1)), float(match.group(2))
    return None


def _midi(note: ET.Element) -> int:
    pitch = note.find("pitch")
    if pitch is None:
        return -1
    step = _STEP_SEMITONES[pitch.findtext("step") or "C"]
    alter = int(float(pitch.findtext("alter") or 0))
    octave = int(pitch.findtext("octave") or 4)
    return 12 * (octave + 1) + step + alter
