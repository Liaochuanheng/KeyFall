"""在 assets/soundfonts/ 里找音色库。"""

from __future__ import annotations

from pathlib import Path

from keyfall.resources import assets_dir

SOUNDFONT_DIR = assets_dir() / "soundfonts"


def find_soundfont(directory: Path | None = None) -> Path | None:
    """返回体积最小的那个 ``.sf2``，没有就返回 ``None``。"""
    folder = SOUNDFONT_DIR if directory is None else directory
    if not folder.is_dir():
        return None
    found = sorted(folder.rglob("*.sf2"), key=lambda path: (path.stat().st_size, str(path)))
    return found[0] if found else None
