"""乐谱核心数据模型。

内部模型刻意保持扁平：一个音符列表，加上推导小节网格所需的元数据。
MusicXML / MIDI 的嵌套结构（Part / Staff / Measure / Voice）只出现在 io 层，
这样卷帘编辑和瀑布流渲染都不必处理声部嵌套。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum

DEFAULT_DIVISIONS = 480


class Hand(Enum):
    LEFT = "left"
    RIGHT = "right"


class NoteSource(Enum):
    OMR = "omr"
    MANUAL = "manual"
    AI = "ai"


@dataclass
class Note:
    pitch: int | None
    start: int
    duration: int
    hand: Hand
    velocity: int = 80
    source: NoteSource = NoteSource.MANUAL
    imgpos: tuple[float, float] | None = None
    uid: int = -1
    page: int = 0

    @property
    def end(self) -> int:
        return self.start + self.duration

    @property
    def is_rest(self) -> bool:
        return self.pitch is None


@dataclass(frozen=True)
class TimeSignature:
    tick: int
    numerator: int
    denominator: int


@dataclass(frozen=True)
class KeySignature:
    tick: int
    fifths: int


@dataclass(frozen=True)
class Tempo:
    tick: int
    bpm: float


@dataclass(frozen=True)
class Measure:
    number: int
    start: int
    end: int
    numerator: int
    denominator: int


@dataclass
class Score:
    divisions: int = DEFAULT_DIVISIONS
    notes: list[Note] = field(default_factory=list)
    time_signatures: list[TimeSignature] = field(default_factory=list)
    key_signatures: list[KeySignature] = field(default_factory=list)
    tempos: list[Tempo] = field(default_factory=list)
    title: str = ""
    composer: str = ""
    pickup: int = 0
    bar_end: int = 0
    repairs: list[int] = field(default_factory=list)
    _next_uid: int = field(default=1, init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        for note in self.notes:
            self._assign_uid(note)

    def _assign_uid(self, note: Note) -> None:
        if note.uid < 0:
            note.uid = self._next_uid
        self._next_uid = max(self._next_uid, note.uid + 1)

    def add(self, note: Note) -> Note:
        self._assign_uid(note)
        self.notes.append(note)
        return note

    def remove(self, note: Note) -> None:
        for index, existing in enumerate(self.notes):
            if existing is note:
                del self.notes[index]
                return
        raise ValueError("音符不在这个乐谱里")

    def notes_of(self, hand: Hand) -> list[Note]:
        return [note for note in self.notes if note.hand is hand]

    def sort(self) -> None:
        self.notes.sort(key=lambda n: (n.start, -1 if n.pitch is None else n.pitch))
        self.time_signatures.sort(key=lambda e: e.tick)
        self.key_signatures.sort(key=lambda e: e.tick)
        self.tempos.sort(key=lambda e: e.tick)

    @property
    def end_tick(self) -> int:
        return max(self.bar_end, max((note.end for note in self.notes), default=0))

    def time_signature_at(self, tick: int) -> TimeSignature:
        current = TimeSignature(0, 4, 4)
        for signature in self.time_signatures:
            if signature.tick > tick:
                break
            current = signature
        return current

    def measure_length(self, signature: TimeSignature) -> int:
        length = self.divisions * 4 * signature.numerator // signature.denominator
        if length <= 0:
            raise ValueError(
                f"拍号 {signature.numerator}/{signature.denominator} 算出的小节长度为 0"
            )
        return length

    def measures(self) -> list[Measure]:
        """按拍号推导小节网格，覆盖到最后一个音符结束处。"""
        end = self.end_tick
        if end <= 0:
            return []
        result: list[Measure] = []
        tick = 0
        number = 1
        while tick < end:
            signature = self.time_signature_at(tick)
            following = tick + self.measure_length(signature)
            if tick == 0 and 0 < self.pickup < following:
                following = self.pickup
            for change in self.time_signatures:
                if tick < change.tick < following:
                    following = change.tick
                    break
            result.append(
                Measure(number, tick, following, signature.numerator, signature.denominator)
            )
            tick = following
            number += 1
        return result
