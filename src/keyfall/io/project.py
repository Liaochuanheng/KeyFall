"""Portable, versioned JSON score documents. Media is linked, never embedded."""

from __future__ import annotations

import json
import math
import os
import tempfile
from dataclasses import asdict, dataclass, field
from pathlib import Path

from keyfall.audio.reference import Soundtrack
from keyfall.gui.render.scene import Appearance
from keyfall.model.score import Hand, KeySignature, Note, NoteSource, Score, Tempo, TimeSignature
from keyfall.playback.align import calibrated_tempos
from keyfall.playback.timeline import Timeline


@dataclass
class Project:
    score: Score
    pages: tuple[Path, ...] = ()
    style: Appearance = field(default_factory=Appearance)
    track: Soundtrack = field(default_factory=Soundtrack)
    anchors: list[tuple[int, float]] = field(default_factory=list)
    original: list[Tempo] | None = None

    def __post_init__(self):
        if self.original is None:
            self.original = list(self.score.tempos)

    def set_anchors(self, anchors):
        from dataclasses import replace

        plain = replace(self.score, tempos=self.original)
        computed = calibrated_tempos(plain, anchors)
        self.anchors = list(anchors)
        self.score.tempos = computed


def _link(folder, path):
    if not path:
        return ""
    try:
        return os.path.relpath(path, folder)
    except ValueError:
        return str(path)


def save_project(project: Project, destination: Path):
    folder = destination.parent
    data = asdict(project.score)
    data.pop("_next_uid")
    for note in data["notes"]:
        note["source"] = note["source"].value
        note["hand"] = note["hand"].value
    data["tempos"] = [asdict(t) for t in project.original]
    payload = {
        "format": 1,
        "score": data,
        "pages": [_link(folder, p) for p in project.pages],
        "style": {**asdict(project.style), "media": _link(folder, project.style.media)},
        "track": {**asdict(project.track), "path": _link(folder, project.track.path)},
        "anchors": project.anchors,
    }
    text = json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=1)
    with tempfile.NamedTemporaryFile(dir=folder, delete=False) as f:
        tmp = Path(f.name)
    try:
        tmp.write_text(text, encoding="utf8")
        tmp.replace(destination)
    finally:
        tmp.unlink(missing_ok=True)


def load_project(path: Path) -> Project:
    def resolve(name):
        if not name:
            return ""
        if name.startswith(("//", "\\\\")) or "://" in name:
            raise ValueError("工程仅支持本地媒体")
        return str((path.parent / name).resolve())

    obj = json.loads(path.read_text(encoding="utf8"))
    if obj.get("format") != 1:
        raise ValueError("无法读取此版本的工程。")
    data = obj["score"]
    for key, cls in [
        ("tempos", Tempo),
        ("time_signatures", TimeSignature),
        ("key_signatures", KeySignature),
    ]:
        data[key] = [cls(**m) for m in data[key]]
    for n in data["notes"]:
        n["hand"] = Hand(n["hand"])
        n["source"] = NoteSource(n["source"])
        if n["imgpos"] is not None:
            n["imgpos"] = tuple(n["imgpos"])
        if n["duration"] < 1 or n["start"] < 0 or not 0 <= n["velocity"] <= 127:
            raise ValueError("工程包含无效音符。")
    data["notes"] = [Note(**n) for n in data["notes"]]
    score = Score(**data)
    if not 0 < score.divisions <= 32767 or score.end_tick > score.divisions * 100000:
        raise ValueError("乐谱时值超出范围。")
    for sig in score.time_signatures:
        if min(sig.numerator, sig.denominator) <= 0 or sig.denominator > 128:
            raise ValueError("无效的拍号")
    score.sort()
    obj["style"]["media"] = resolve(obj["style"]["media"])
    obj["track"]["path"] = resolve(obj["track"]["path"])
    style = Appearance(**obj["style"])
    track = Soundtrack(**obj["track"])
    if (
        not 0.5 <= style.lookahead <= 12
        or not 0 <= style.dim <= 100
        or not math.isfinite(track.offset)
    ):
        raise ValueError("无效的工程参数")
    result = Project(score, tuple(Path(resolve(p)) for p in obj["pages"]), style, track)
    result.set_anchors([tuple(a) for a in obj["anchors"]])
    if not 0 <= Timeline(score).duration < 36000:
        raise ValueError("工程时长超出范围。")
    return result
