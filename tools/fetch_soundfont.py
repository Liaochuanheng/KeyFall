"""下载钢琴音色库到 assets/soundfonts/。

音色库是 CC0 公有领域素材，不进仓库；打包 exe 时由本脚本取回。
用法::

    python tools/fetch_soundfont.py            # 默认取小体积版
    python tools/fetch_soundfont.py --full     # 取立体声双力度层的完整版
"""

from __future__ import annotations

import argparse
import tarfile
import urllib.request
import zipfile
from pathlib import Path

BASE = "https://freepats.zenvoid.org/Piano/UprightPianoKW/"
DESTINATION = Path(__file__).resolve().parent.parent / "assets" / "soundfonts"

VARIANTS = {
    "small": ("UprightPianoKW-small-SF2-20190703.7z", "UprightPianoKW-small-20190703.sf2"),
    "full": ("UprightPianoKW-SF2-20220221.7z", "UprightPianoKW-20220221.sf2"),
}


def _extract(archive: Path, target: Path) -> None:
    if archive.suffix == ".7z":
        import py7zr

        with py7zr.SevenZipFile(archive) as handle:
            handle.extractall(target)
    elif archive.suffix == ".zip":
        with zipfile.ZipFile(archive) as handle:
            handle.extractall(target)
    else:
        with tarfile.open(archive) as handle:
            handle.extractall(target)


def fetch(variant: str) -> Path:
    name, wanted = VARIANTS[variant]
    existing = next(DESTINATION.rglob(wanted), None)
    if existing is not None:
        print(f"已存在：{existing}")
        return existing

    DESTINATION.mkdir(parents=True, exist_ok=True)
    archive = DESTINATION / name
    print(f"下载 {BASE}{name}")
    urllib.request.urlretrieve(BASE + name, archive)
    print(f"解压 {archive.name}")
    _extract(archive, DESTINATION)
    archive.unlink()

    found = next(DESTINATION.rglob(wanted), None)
    if found is None:
        raise SystemExit(f"压缩包里没有找到 {wanted}")
    print(f"完成：{found}（{found.stat().st_size / 1048576:.1f} MiB）")
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description="下载 Upright Piano KW 音色库（CC0）")
    parser.add_argument("--full", action="store_true", help="下载完整版（约 55 MiB）")
    args = parser.parse_args()
    fetch("full" if args.full else "small")


if __name__ == "__main__":
    main()
