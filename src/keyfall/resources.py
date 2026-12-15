"""资源路径：从源码运行和从打包后的 exe 运行都要能找到 assets。"""

from __future__ import annotations

import sys
from pathlib import Path


def assets_dir() -> Path:
    """打包后资源被 PyInstaller 解到临时目录（``sys._MEIPASS``），源码运行时在仓库根目录下。"""
    bundle = getattr(sys, "_MEIPASS", None)
    if bundle is not None:
        return Path(bundle) / "assets"
    return Path(__file__).resolve().parents[2] / "assets"
