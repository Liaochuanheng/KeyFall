"""资源路径测试。"""

from __future__ import annotations

import sys
from pathlib import Path

from keyfall.resources import assets_dir


def test_assets_live_next_to_the_sources():
    folder = assets_dir()

    assert folder.is_dir()
    assert (folder / "icon.png").is_file()
    assert (folder / "icon.ico").is_file()


def test_a_frozen_build_reads_assets_from_the_bundle(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(sys, "_MEIPASS", str(tmp_path), raising=False)

    assert assets_dir() == tmp_path / "assets"
