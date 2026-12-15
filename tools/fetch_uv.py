"""下载 uv 到 assets/uv/。

识别谱图要靠 uvx 拉起 homr。把 uv 随 exe 一起分发，用户就不用先装 uv。
uv 是 MIT / Apache-2.0 双许可，可以原样再分发；许可文件不在发布包里，从同版本的仓库里取。
只取 Windows x86_64 构建。用法::

    python tools/fetch_uv.py
"""

from __future__ import annotations

import shutil
import urllib.request
import zipfile
from pathlib import Path

VERSION = "0.13.15"
ARCHIVE = "uv-x86_64-pc-windows-msvc.zip"
RELEASE = f"https://github.com/astral-sh/uv/releases/download/{VERSION}/"
SOURCE = f"https://raw.githubusercontent.com/astral-sh/uv/{VERSION}/"
DESTINATION = Path(__file__).resolve().parent.parent / "assets" / "uv"

# uvx.exe 是个小外壳，真正干活的是 uv.exe，两个都要
EXECUTABLES = ("uv.exe", "uvx.exe")
LICENCES = ("LICENSE-MIT", "LICENSE-APACHE")


def fetch() -> Path:
    target = DESTINATION / "uvx.exe"
    if all((DESTINATION / name).is_file() for name in (*EXECUTABLES, *LICENCES)):
        print(f"已存在：{target}")
        return target

    DESTINATION.mkdir(parents=True, exist_ok=True)
    archive = DESTINATION / ARCHIVE
    print(f"下载 {RELEASE}{ARCHIVE}")
    urllib.request.urlretrieve(RELEASE + ARCHIVE, archive)
    print(f"解压 {ARCHIVE}")
    with zipfile.ZipFile(archive) as handle:
        members = {
            Path(info.filename).name: info for info in handle.infolist() if not info.is_dir()
        }
        missing = [name for name in EXECUTABLES if name not in members]
        if missing:
            raise SystemExit(f"压缩包里没有找到 {', '.join(missing)}")
        for name in EXECUTABLES:
            with handle.open(members[name]) as source:
                with open(DESTINATION / name, "wb") as written:
                    shutil.copyfileobj(source, written)
    archive.unlink()

    for name in LICENCES:
        print(f"下载 {SOURCE}{name}")
        urllib.request.urlretrieve(SOURCE + name, DESTINATION / name)

    print(f"完成：{target}（uv {VERSION}）")
    return target


if __name__ == "__main__":
    fetch()
