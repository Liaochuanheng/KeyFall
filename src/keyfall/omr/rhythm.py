"""Reconstruct homr voices within fixed bar boundaries, keeping source positions.

Apply these heuristics only to optical recognition. A performance MIDI or
hand-authored MusicXML must retain its own expressive timing.
"""

from __future__ import annotations

import xml.etree.ElementTree as ET
from collections import defaultdict
from dataclasses import dataclass, replace
from fractions import Fraction
from pathlib import Path

from keyfall.model.score import Hand, KeySignature, Note, NoteSource, Score, Tempo, TimeSignature
from keyfall.omr.base import OmrError, Recognition
from keyfall.omr.positions import _midi, _position_of


@dataclass
class _Event:
    group: list[ET.Element]
    gap: int
    length: Fraction
    beam: str


def _voices(measure):
    tracks = defaultdict(list)
    cursor = 0
    previous = {}
    last = None
    for child in measure:
        n = int(child.findtext("duration") or 0)
        if child.tag == "backup":
            cursor = max(0, cursor - n)
        elif child.tag == "forward":
            cursor += n
        elif child.tag == "note" and n > 0 and child.find("grace") is None:
            if child.find("chord") is not None and last is not None:
                last.group.append(child)
                continue
            key = (int(child.findtext("staff") or 1), child.findtext("voice") or "1")
            gap = max(0, cursor - previous.get(key, 0))
            last = _Event([child], gap, Fraction(n), child.findtext("beam") or "")
            tracks[key].append(last)
            cursor += n
            previous[key] = cursor
    return tracks


def _fit(events, limit):
    """Remove spurious spacing first. Prefer complete beamed tuplets over stretching."""
    length = sum(e.length for e in events)
    gaps = sum(e.gap for e in events)
    changed = length + gaps > limit
    if length > limit:
        first = None
        for i, event in enumerate(events):
            if event.beam == "begin":
                first = i
            elif event.beam == "end" and first is not None:
                group = events[first : i + 1]
                first = None
                count = len(group)
                normal = {3: 2, 5: 4, 6: 4, 7: 4, 9: 8}.get(count)
                if normal and all(
                    e.length == event.length and e.group[0].find("time-modification") is None
                    for e in group
                ):
                    reduction = event.length * (count - normal)
                    if length - reduction >= limit:
                        for item in group:
                            item.length *= Fraction(normal, count)
                        length -= reduction
    gap_ratio = min(Fraction(1), max(Fraction(0), limit - length) / gaps) if gaps else 0
    ratio = min(Fraction(1), limit / length)
    pos = Fraction(0)
    for event in events:
        pos += event.gap * gap_ratio
        end = pos + event.length * ratio
        yield event.group, pos, end, changed
        pos = end


def read_score(path: Path, *, first_page: bool = True) -> Score:
    parser = ET.XMLParser(target=ET.TreeBuilder(insert_comments=True))
    root = ET.parse(path, parser=parser).getroot()
    score = Score(title=root.findtext("work/work-title") or "")
    held = {}
    for part_id, part in enumerate(root.findall("part")):
        base = 0
        units = 1
        num, den = 4, 4
        for index, m in enumerate(part.findall("measure")):
            units = int(m.findtext("attributes/divisions") or units)
            if m.find("attributes/time/beats") is not None:
                num = int(m.findtext("attributes/time/beats"))
                den = int(m.findtext("attributes/time/beat-type"))
                if part_id == 0:
                    score.time_signatures.append(TimeSignature(base, num, den))
            fifths = m.findtext("attributes/key/fifths")
            if part_id == 0 and fifths is not None:
                score.key_signatures.append(KeySignature(base, int(fifths)))
            sound = m.find(".//sound[@tempo]")
            bpm = sound.get("tempo") if sound is not None else m.findtext(".//metronome/per-minute")
            if bpm and part_id == 0 and float(bpm) > 0:
                score.tempos.append(Tempo(base, float(bpm)))
            tracks = _voices(m)
            unit = Fraction(score.divisions, units)
            limit = Fraction(units * 4 * num, den)
            sizes = [sum(e.gap + e.length for e in seq) for seq in tracks.values()]
            if (
                index == 0
                and first_page
                and sizes
                and max(sizes) < limit
                and (
                    m.get("implicit") == "yes"
                    or (len(set(sizes)) == 1 and max(sizes) <= limit * 3 / 4)
                )
            ):
                limit = max(sizes)
                score.pickup = round(limit * unit)
            for (staff, voice), events in tracks.items():
                hand = Hand.RIGHT if (part_id, staff) == (0, 1) else Hand.LEFT
                for group, begin, end, adjusted in _fit(events, limit):
                    if adjusted and base not in score.repairs:
                        score.repairs.append(base)
                    start_tick = base + round(begin * unit)
                    end_tick = base + round(end * unit)
                    for elem in group:
                        if elem.find("pitch") is None and elem.find("rest") is None:
                            continue
                        pitch = None if elem.find("rest") is not None else _midi(elem)
                        key = (part_id, staff, voice, pitch)
                        ties = {t.get("type") for t in elem.findall("tie")}
                        prev = held.pop(key, None)
                        if "stop" in ties and prev is not None and prev.end == start_tick:
                            prev.duration = end_tick - prev.start
                            note = prev
                        else:
                            note = score.add(
                                Note(
                                    pitch,
                                    start_tick,
                                    max(1, end_tick - start_tick),
                                    hand,
                                    source=NoteSource.OMR,
                                    imgpos=_position_of(elem) if pitch is not None else None,
                                )
                            )
                        if "start" in ties:
                            held[key] = note
            base += round(limit * unit)
        score.bar_end = max(score.bar_end, base)
    if not any(n.pitch is not None for n in score.notes):
        raise OmrError("没有识别出音符，请换用较清晰的完整五线谱。")
    score.sort()
    return score


def join_pages(results: list[Recognition]) -> Recognition:
    if len(results) == 1:
        return results[0]
    first = results[0].score
    joined = Score(
        title=first.title, composer=first.composer, divisions=first.divisions, pickup=first.pickup
    )
    for page, result in enumerate(results):
        score = result.score
        offset = joined.bar_end
        for note in score.notes:
            joined.add(replace(note, start=offset + note.start, page=page, uid=-1))
        for name in ("time_signatures", "key_signatures", "tempos"):
            target = getattr(joined, name)
            for marker in getattr(score, name):
                marker = replace(marker, tick=offset + marker.tick)
                if not target or replace(target[-1], tick=marker.tick) != marker:
                    target.append(marker)
        joined.repairs.extend(offset + t for t in score.repairs)
        joined.bar_end = offset + score.end_tick
    joined.sort()
    return Recognition(joined, results[0].image, tuple(res.image for res in results))
