"""MusicXML 导入导出。

时长一律用 ``Fraction`` 换算，避免三连音这类非整数四分音符长度在往返中漂移。
"""

from __future__ import annotations

from fractions import Fraction
from pathlib import Path

from music21 import bar, converter, key, meter, stream, tempo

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
        length = _to_tick(element.offset + element.duration.quarterLength, score.divisions) - start
        if length <= 0:
            continue

        if element.isRest:
            score.add(Note(None, start, length, hand, source=NoteSource.OMR))
            continue
        if not (element.isNote or element.isChord):
            continue

        for member in element.notes if element.isChord else [element]:
            pitch = member.pitch.midi
            tie_type = member.tie.type if member.tie is not None else None
            held = open_ties.get(pitch)
            if held is not None and held.end == start and tie_type in ("stop", "continue"):
                held.duration = start + length - held.start
                if tie_type == "stop":
                    del open_ties[pitch]
                continue
            velocity = member.volume.velocity or element.volume.velocity or 80
            note = score.add(Note(pitch, start, length, hand, velocity, source=NoteSource.OMR))
            if tie_type in ("start", "continue"):
                open_ties[pitch] = note
            else:
                open_ties.pop(pitch, None)


def load_musicxml(path: str | Path, *, divisions: int = DEFAULT_DIVISIONS) -> Score:
    """读入 MusicXML / MXL。第一行谱表视为右手，其余视为左手。"""
    parsed = converter.parse(str(path), format="musicxml", forceSource=True)
    score = Score(divisions=divisions)

    if parsed.metadata is not None:
        score.title = parsed.metadata.title or parsed.metadata.movementName or ""
        score.composer = parsed.metadata.composer or ""

    if parsed.recurse().getElementsByClass(bar.Repeat):
        parsed = parsed.expandRepeats()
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
    if parts:
        measures = list(parts[0].getElementsByClass(stream.Measure))
        if len(measures) > 1 and measures[0].paddingLeft:
            score.pickup = _to_tick(measures[1].offset, divisions)
    for index, part in enumerate(parts):
        _read_part(part, Hand.RIGHT if index == 0 else Hand.LEFT, score)

    # 同一份大谱表的两行谱表会各自带一份拍号/调号/速度，去重后只留一份
    score.time_signatures = sorted(set(score.time_signatures), key=lambda item: item.tick)
    score.key_signatures = sorted(set(score.key_signatures), key=lambda item: item.tick)
    score.tempos = list({mark.tick: mark for mark in score.tempos}.values())

    score.sort()
    return score


def save_musicxml(score: Score, path: str | Path) -> None:
    """Write exact ticks, independent voices and ties at every crossed barline."""
    import xml.etree.ElementTree as et
    from collections import defaultdict

    def put(parent, name, value=None, **attrs):
        node = et.SubElement(parent, name, attrs)
        if value is not None:
            node.text = str(value)
        return node

    root = et.Element("score-partwise", version="4.0")
    if score.title:
        put(put(root, "work"), "work-title", score.title)
        put(root, "movement-title", score.title)
    if score.composer:
        put(put(root, "identification"), "creator", score.composer, type="composer")
    parts = put(root, "part-list")
    put(put(parts, "score-part", id="P1"), "part-name", "Piano")
    part = put(root, "part", id="P1")
    # Use one chord for equal spans, additional voices for overlapping spans.
    groups = defaultdict(list)
    for n in score.notes:
        if n.duration > 0:
            groups[(n.hand, n.start, n.end, n.is_rest)].append(n)
    voices = defaultdict(list)
    for (hand, start, end, _), members in sorted(groups.items(), key=lambda kv: kv[0][1:]):
        tracks = voices[hand]
        lane = next((v for v in tracks if v[-1][1] <= start), None)
        if lane is None:
            lane = []
            tracks.append(lane)
        lane.append((start, end, members))
    previous = None
    for bar_num, measure in enumerate(score.measures()):
        start, stop = measure.start, min(measure.end, score.end_tick)
        pair = (measure.numerator, measure.denominator)
        bar = put(part, "measure", number=str(bar_num + (0 if score.pickup else 1)))
        if stop - start < score.measure_length(score.time_signature_at(start)):
            bar.set("implicit", "yes")
        key_at = next((k for k in score.key_signatures if k.tick == start), None)
        if previous != pair or key_at is not None:
            info = put(bar, "attributes")
            if not bar_num:
                put(info, "divisions", score.divisions)
            if key_at is not None:
                put(put(info, "key"), "fifths", key_at.fifths)
            if previous != pair:
                time = put(info, "time")
                put(time, "beats", pair[0])
                put(time, "beat-type", pair[1])
            if not bar_num:
                put(info, "staves", 2)
                for staff, sign, line in [("1", "G", 2), ("2", "F", 4)]:
                    clef = put(info, "clef", number=staff)
                    put(clef, "sign", sign)
                    put(clef, "line", line)
            previous = pair
        for mark in score.tempos:
            if start <= mark.tick < stop:
                direction = put(bar, "direction", placement="above")
                met = put(put(direction, "direction-type"), "metronome")
                put(met, "beat-unit", "quarter")
                put(met, "per-minute", f"{mark.bpm:.7f}")
                if mark.tick > start:
                    put(direction, "offset", mark.tick - start, sound="yes")
                put(direction, "staff", 1)
                put(direction, "sound", tempo=f"{mark.bpm:.7f}")
        voice = 0
        for staff, hand in enumerate((Hand.RIGHT, Hand.LEFT), 1):
            for track in voices[hand] or [[]]:
                if voice:
                    put(put(bar, "backup"), "duration", stop - start)
                voice += 1
                cursor = start
                for begin, end, notes in track:
                    if end <= start:
                        continue
                    if begin >= stop:
                        break
                    a, b = max(begin, start), min(end, stop)
                    if a > cursor:
                        put(put(bar, "forward"), "duration", a - cursor)
                    for i, n in enumerate(notes):
                        node = put(bar, "note")
                        if i:
                            put(node, "chord")
                        if n.is_rest:
                            put(node, "rest")
                        else:
                            node.set("dynamics", str(round(n.velocity / 0.9, 3)))
                            p = put(node, "pitch")
                            name = (
                                "C",
                                "C#",
                                "D",
                                "D#",
                                "E",
                                "F",
                                "F#",
                                "G",
                                "G#",
                                "A",
                                "A#",
                                "B",
                            )[n.pitch % 12]
                            put(p, "step", name[0])
                            if len(name) > 1:
                                put(p, "alter", 1)
                            put(p, "octave", n.pitch // 12 - 1)
                        put(node, "duration", b - a)
                        ties = []
                        if not n.is_rest:
                            if begin < a:
                                ties.append("stop")
                            if end > b:
                                ties.append("start")
                        for tie in ties:
                            put(node, "tie", type=tie)
                        put(node, "voice", voice)
                        put(node, "staff", staff)
                        if ties:
                            notations = put(node, "notations")
                            for tie in ties:
                                put(notations, "tied", type=tie)
                    cursor = b
                if stop > cursor:
                    put(put(bar, "forward"), "duration", stop - cursor)
    et.indent(root)
    et.ElementTree(root).write(path, encoding="utf-8", xml_declaration=True)
