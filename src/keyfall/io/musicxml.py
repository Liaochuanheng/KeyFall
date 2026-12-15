"""MusicXML 导入导出。

时长一律用 ``Fraction`` 换算，避免三连音这类非整数四分音符长度在往返中漂移。
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from music21 import converter, key, layout, metadata, meter, stream, tempo
from music21 import note as m21note

from keyfall.model.score import (
    DEFAULT_DIVISIONS,
    Hand,
    KeySignature,
    Note,
    NoteSource,
    Score,
    Tempo,
    TimeSignature,
)

_DENOMINATOR_LIMIT = 960


def _to_tick(quarter_length: float | Fraction, divisions: int) -> int:
    return round(Fraction(quarter_length).limit_denominator(_DENOMINATOR_LIMIT) * divisions)


def _read_part(part: stream.Stream, hand: Hand, score: Score) -> None:
    open_ties: dict[int, Note] = {}
    for element in part.flatten().notesAndRests:
        start = _to_tick(element.offset, score.divisions)
        length = _to_tick(element.duration.quarterLength, score.divisions)
        if length <= 0:
            continue

        if element.isRest:
            score.add(Note(None, start, length, hand, source=NoteSource.OMR))
            continue
        if not (element.isNote or element.isChord):
            continue

        pitches = [p.midi for p in element.pitches] if element.isChord else [element.pitch.midi]
        tie_type = element.tie.type if element.tie is not None else None

        for pitch in pitches:
            held = open_ties.get(pitch)
            if held is not None and tie_type in ("stop", "continue"):
                held.duration = start + length - held.start
                if tie_type == "stop":
                    del open_ties[pitch]
                continue
            note = score.add(Note(pitch, start, length, hand, source=NoteSource.OMR))
            if tie_type in ("start", "continue"):
                open_ties[pitch] = note
            else:
                open_ties.pop(pitch, None)


def load_musicxml(path: str | Path, *, divisions: int = DEFAULT_DIVISIONS) -> Score:
    """读入 MusicXML / MXL。第一行谱表视为右手，其余视为左手。"""
    parsed = converter.parse(str(path))
    score = Score(divisions=divisions)

    if parsed.metadata is not None:
        score.title = parsed.metadata.title or parsed.metadata.movementName or ""
        score.composer = parsed.metadata.composer or ""

    flat = parsed.flatten()
    for signature in flat.getElementsByClass(meter.TimeSignature):
        score.time_signatures.append(
            TimeSignature(
                _to_tick(signature.offset, divisions), signature.numerator, signature.denominator
            )
        )
    for signature in flat.getElementsByClass(key.KeySignature):
        score.key_signatures.append(
            KeySignature(_to_tick(signature.offset, divisions), signature.sharps)
        )
    for mark in flat.getElementsByClass(tempo.MetronomeMark):
        bpm = mark.getQuarterBPM()
        if bpm:
            score.tempos.append(Tempo(_to_tick(mark.offset, divisions), float(bpm)))

    parts = list(parsed.parts) if hasattr(parsed, "parts") else [parsed]
    for index, part in enumerate(parts):
        _read_part(part, Hand.RIGHT if index == 0 else Hand.LEFT, score)

    # 同一份大谱表的两行谱表会各自带一份拍号/调号/速度，去重后只留一份
    score.time_signatures = sorted(set(score.time_signatures), key=lambda item: item.tick)
    score.key_signatures = sorted(set(score.key_signatures), key=lambda item: item.tick)
    score.tempos = sorted(set(score.tempos), key=lambda item: item.tick)

    score.sort()
    return score


def save_musicxml(score: Score, path: str | Path) -> None:
    """写出双谱表 MusicXML（右手为第一行谱表）。"""
    out = stream.Score()
    if score.title or score.composer:
        info = metadata.Metadata()
        info.title = score.title or None
        info.composer = score.composer or None
        out.metadata = info

    staves: dict[Hand, stream.PartStaff] = {}
    for hand in (Hand.RIGHT, Hand.LEFT):
        part = stream.PartStaff(id="RH" if hand is Hand.RIGHT else "LH")
        for signature in score.time_signatures:
            part.insert(
                Fraction(signature.tick, score.divisions),
                meter.TimeSignature(f"{signature.numerator}/{signature.denominator}"),
            )
        for signature in score.key_signatures:
            part.insert(
                Fraction(signature.tick, score.divisions), key.KeySignature(signature.fifths)
            )
        for mark in score.tempos:
            part.insert(Fraction(mark.tick, score.divisions), tempo.MetronomeMark(number=mark.bpm))
        for note in score.notes_of(hand):
            quarter_length = Fraction(note.duration, score.divisions)
            offset = Fraction(note.start, score.divisions)
            if note.pitch is None:
                element = m21note.Rest(quarterLength=quarter_length)
            else:
                element = m21note.Note(note.pitch, quarterLength=quarter_length)
                element.volume.velocity = note.velocity
            part.insert(offset, element)
        part.makeMeasures(inPlace=True)
        part.makeRests(fillGaps=True, inPlace=True)
        staves[hand] = part
        out.insert(0, part)

    out.insert(
        0,
        layout.StaffGroup(
            [staves[Hand.RIGHT], staves[Hand.LEFT]], symbol="brace", barTogether=True
        ),
    )
    out.write("musicxml", fp=str(path))
