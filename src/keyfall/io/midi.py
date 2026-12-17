"""MIDI 导入导出。

左右手分配是启发式的：多轨时第一条有音符的轨视为右手、第二条视为左手；
只有一条轨时按 ``split_pitch`` 分界。用户可以在卷帘里批量改手。
"""

from __future__ import annotations

from collections import defaultdict, deque
from pathlib import Path

import mido

from keyfall.model.score import (
    Hand,
    KeySignature,
    Note,
    NoteSource,
    Score,
    Tempo,
    TimeSignature,
)

_MAJOR_FIFTHS = {
    "C": 0,
    "G": 1,
    "D": 2,
    "A": 3,
    "E": 4,
    "B": 5,
    "F#": 6,
    "C#": 7,
    "F": -1,
    "Bb": -2,
    "Eb": -3,
    "Ab": -4,
    "Db": -5,
    "Gb": -6,
    "Cb": -7,
}
_MINOR_FIFTHS = {
    "A": 0,
    "E": 1,
    "B": 2,
    "F#": 3,
    "C#": 4,
    "G#": 5,
    "D#": 6,
    "A#": 7,
    "D": -1,
    "G": -2,
    "C": -3,
    "F": -4,
    "Bb": -5,
    "Eb": -6,
    "Ab": -7,
}

_META_FIRST = 0
_NOTE_OFF = 1
_NOTE_ON = 2


def _fifths_from_key(name: str) -> int | None:
    if name.endswith("m"):
        return _MINOR_FIFTHS.get(name[:-1])
    return _MAJOR_FIFTHS.get(name)


def _key_from_fifths(fifths: int) -> str | None:
    for name, value in _MAJOR_FIFTHS.items():
        if value == fifths:
            return name
    for name, value in _MINOR_FIFTHS.items():
        if value == fifths:
            return name + "m"
    return None


def _read_meta(msg: mido.MetaMessage, tick: int, score: Score) -> None:
    if msg.type == "set_tempo":
        if msg.tempo <= 0:
            raise ValueError("MIDI 速度必须大于零")
        score.tempos.append(Tempo(tick, 60_000_000 / msg.tempo))
    elif msg.type == "time_signature":
        score.time_signatures.append(TimeSignature(tick, msg.numerator, msg.denominator))
    elif msg.type == "key_signature":
        fifths = _fifths_from_key(msg.key)
        if fifths is not None:
            score.key_signatures.append(KeySignature(tick, fifths))


def load_midi(path: str | Path, *, split_pitch: int = 60) -> Score:
    """读入 MIDI。``split_pitch`` 是单轨文件划分左右手的音高分界（MIDI 音高）。"""
    mid = mido.MidiFile(str(path))
    if mid.ticks_per_beat <= 0 or mid.type == 2:
        raise ValueError("请转换成按拍计时的 0 型或 1 型 MIDI")
    score = Score(divisions=mid.ticks_per_beat)

    raw: list[tuple[int, int, int, int, int]] = []
    pending: dict[tuple[int, int, int], deque[tuple[int, int]]] = defaultdict(deque)
    last_tick = 0

    for index, track in enumerate(mid.tracks):
        tick = 0
        for msg in track:
            tick += msg.time
            last_tick = max(last_tick, tick)
            if msg.is_meta:
                _read_meta(msg, tick, score)
                continue
            if msg.type not in ("note_on", "note_off"):
                continue
            key = (index, msg.channel, msg.note)
            if msg.type == "note_on" and msg.velocity > 0:
                pending[key].append((tick, msg.velocity))
            elif pending[key]:
                started, velocity = pending[key].popleft()
                raw.append((index, started, max(1, tick - started), msg.note, velocity))

    for (index, _channel, pitch), events in pending.items():
        for started, velocity in events:
            raw.append((index, started, max(last_tick - started, 1), pitch, velocity))

    tracks_with_notes = sorted({entry[0] for entry in raw})
    hands: dict[int, Hand] = {}
    if len(tracks_with_notes) >= 2:
        hands[tracks_with_notes[0]] = Hand.RIGHT
        hands[tracks_with_notes[1]] = Hand.LEFT

    for index, start, duration, pitch, velocity in raw:
        hand = hands.get(index)
        if hand is None:
            hand = Hand.RIGHT if pitch >= split_pitch else Hand.LEFT
        score.add(Note(pitch, start, duration, hand, velocity, NoteSource.MANUAL))

    score.sort()
    score.tempos = list({mark.tick: mark for mark in score.tempos}.values())
    return score


def _write_track(track: mido.MidiTrack, events: list[tuple[int, int, mido.Message]]) -> None:
    events.sort(key=lambda event: (event[0], event[1]))
    previous = 0
    for tick, _priority, msg in events:
        track.append(msg.copy(time=tick - previous))
        previous = tick


def save_midi(score: Score, path: str | Path) -> None:
    """写出多轨 MIDI：第 0 轨是速度/拍号/调号，随后是右手和左手。"""
    mid = mido.MidiFile(ticks_per_beat=score.divisions)

    meta = mido.MidiTrack()
    mid.tracks.append(meta)
    events: list[tuple[int, int, mido.Message]] = [
        (
            0,
            _META_FIRST,
            mido.MetaMessage(
                "track_name",
                name=(score.title or "keyfall").encode("latin1", "replace").decode("latin1"),
            ),
        )
    ]
    for tempo in score.tempos:
        events.append(
            (
                tempo.tick,
                _META_FIRST,
                mido.MetaMessage("set_tempo", tempo=mido.bpm2tempo(tempo.bpm)),
            )
        )
    for signature in score.time_signatures:
        events.append(
            (
                signature.tick,
                _META_FIRST,
                mido.MetaMessage(
                    "time_signature",
                    numerator=signature.numerator,
                    denominator=signature.denominator,
                ),
            )
        )
    for signature in score.key_signatures:
        name = _key_from_fifths(signature.fifths)
        if name is not None:
            events.append(
                (signature.tick, _META_FIRST, mido.MetaMessage("key_signature", key=name))
            )
    _write_track(meta, events)

    for channel, hand in enumerate((Hand.RIGHT, Hand.LEFT)):
        track = mido.MidiTrack()
        mid.tracks.append(track)
        note_events: list[tuple[int, int, mido.Message]] = []
        for note in score.notes_of(hand):
            if note.pitch is None:
                continue
            note_events.append(
                (
                    note.start,
                    _NOTE_ON,
                    mido.Message(
                        "note_on", channel=channel, note=note.pitch, velocity=note.velocity
                    ),
                )
            )
            note_events.append(
                (
                    note.end,
                    _NOTE_OFF,
                    mido.Message("note_off", channel=channel, note=note.pitch, velocity=0),
                )
            )
        _write_track(track, note_events)

    mid.save(str(path))
