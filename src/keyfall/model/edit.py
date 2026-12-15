"""乐谱编辑操作与撤销/重做。

编辑层不依赖 Qt，界面只是它的视图：所有修改都经由 :class:`Editor` 提交，
因此撤销/重做和多选批量操作可以用普通单元测试覆盖。

拖拽时界面直接改音符做实时预览，松手后再提交一个 ``Edit``。``Edit.apply`` 是幂等的，
所以这种「先预览、后提交」不会把同一个修改记两遍。
"""

from __future__ import annotations

from collections.abc import Callable, Iterable
from dataclasses import dataclass, field, replace

from keyfall.model.score import Hand, Note, NoteSource, Score

MIN_DURATION = 1


@dataclass(frozen=True)
class NoteState:
    pitch: int | None
    start: int
    duration: int
    hand: Hand
    velocity: int

    @classmethod
    def of(cls, note: Note) -> NoteState:
        return cls(note.pitch, note.start, note.duration, note.hand, note.velocity)

    def apply_to(self, note: Note) -> None:
        note.pitch = self.pitch
        note.start = self.start
        note.duration = self.duration
        note.hand = self.hand
        note.velocity = self.velocity


@dataclass
class Edit:
    """一次可撤销的修改：新增、删除，以及一组音符修改前后的状态。"""

    added: list[Note] = field(default_factory=list)
    removed: list[Note] = field(default_factory=list)
    before: list[tuple[Note, NoteState]] = field(default_factory=list)
    after: list[tuple[Note, NoteState]] = field(default_factory=list)

    def apply(self, score: Score) -> None:
        for note in self.removed:
            score.remove(note)
        for note in self.added:
            score.add(note)
        for note, state in self.after:
            state.apply_to(note)

    def revert(self, score: Score) -> None:
        for note in self.added:
            score.remove(note)
        for note in self.removed:
            score.add(note)
        for note, state in self.before:
            state.apply_to(note)


class Editor:
    def __init__(self, score: Score) -> None:
        self.score = score
        self._undo: list[Edit] = []
        self._redo: list[Edit] = []

    @property
    def can_undo(self) -> bool:
        return bool(self._undo)

    @property
    def can_redo(self) -> bool:
        return bool(self._redo)

    def commit(self, edit: Edit) -> None:
        edit.apply(self.score)
        self._undo.append(edit)
        self._redo.clear()

    def undo(self) -> bool:
        if not self._undo:
            return False
        edit = self._undo.pop()
        edit.revert(self.score)
        self._redo.append(edit)
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        edit = self._redo.pop()
        edit.apply(self.score)
        self._undo.append(edit)
        return True

    def _restate(
        self,
        notes: Iterable[Note],
        transform: Callable[[NoteState], NoteState],
    ) -> None:
        before = [(note, NoteState.of(note)) for note in notes]
        after = [(note, transform(state)) for note, state in before]
        if all(old == new for (_, old), (_, new) in zip(before, after, strict=True)):
            return
        self.commit(Edit(before=before, after=after))

    def add_note(
        self,
        pitch: int | None,
        start: int,
        duration: int,
        hand: Hand,
        *,
        velocity: int = 80,
        source: NoteSource = NoteSource.MANUAL,
    ) -> Note:
        note = Note(pitch, start, max(duration, MIN_DURATION), hand, velocity, source)
        self.commit(Edit(added=[note]))
        return note

    def remove_notes(self, notes: Iterable[Note]) -> None:
        targets = list(notes)
        if targets:
            self.commit(Edit(removed=targets))

    def move_notes(self, notes: Iterable[Note], delta_tick: int, delta_pitch: int) -> None:
        def transform(state: NoteState) -> NoteState:
            pitch = state.pitch if state.pitch is None else state.pitch + delta_pitch
            return replace(state, start=max(state.start + delta_tick, 0), pitch=pitch)

        self._restate(notes, transform)

    def resize_notes(self, notes: Iterable[Note], delta_ticks: int) -> None:
        self._restate(
            notes,
            lambda state: replace(state, duration=max(state.duration + delta_ticks, MIN_DURATION)),
        )

    def set_hand(self, notes: Iterable[Note], hand: Hand) -> None:
        self._restate(notes, lambda state: replace(state, hand=hand))

    def set_velocity(self, notes: Iterable[Note], velocity: int) -> None:
        self._restate(notes, lambda state: replace(state, velocity=velocity))
