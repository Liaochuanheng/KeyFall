# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller 打包配置。在仓库根目录运行：

    python -m PyInstaller keyfall.spec

产物是 dist/keyfall/keyfall.exe（文件夹版，资源在 dist/keyfall/_internal/ 里）。
音色库和 uv 都不进仓库，打包前先取回：

    python tools/fetch_soundfont.py          # 小体积版，约 9 MiB
    python tools/fetch_soundfont.py --full   # 完整版，约 55 MiB
    python tools/fetch_uv.py                 # 识别谱图用的 uvx，约 33 MiB

两个音色库版本都在时默认只带最小的那个；想带完整版就设 KEYFALL_FULL_SOUNDFONT=1。
"""

import os
from pathlib import Path

ROOT = Path(SPECPATH)
ASSETS = ROOT / "assets"

fonts = sorted((ASSETS / "soundfonts").rglob("*.sf2"), key=lambda path: path.stat().st_size)
if not fonts:
    raise SystemExit("没有找到音色库，先运行 python tools/fetch_soundfont.py")
font = fonts[-1] if os.environ.get("KEYFALL_FULL_SOUNDFONT") else fonts[0]

# uvx.exe 只是外壳，真正干活的是 uv.exe；许可文件要跟着一起分发
uv = [ASSETS / "uv" / name for name in ("uv.exe", "uvx.exe")]
if not all(path.is_file() for path in uv):
    raise SystemExit("没有找到 uv，先运行 python tools/fetch_uv.py")
uv += sorted((ASSETS / "uv").glob("LICENSE*"))

a = Analysis(
    [str(ROOT / "src" / "keyfall" / "app.py")],
    pathex=[str(ROOT / "src")],
    binaries=[],
    datas=[
        (str(ASSETS / "icon.png"), "assets"),
        *((str(path),"assets") for path in ASSETS.glob("*.svg")),
        (str(font), "assets/soundfonts"),
        *((str(path),"assets/soundfonts") for path in font.parent.glob("*.txt")),
        (str(ROOT / "LICENSE"), "licenses/KeyFall"),
        *((str(path), "assets/uv") for path in uv),
    ],
    hiddenimports=[],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # matplotlib 只有 music21 画图时才用，AVIF 插件我们不读不写
    excludes=["tkinter", "matplotlib", "PIL._avif"],
    noarchive=False,
)
pyz = PYZ(a.pure)
exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="keyfall",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    console=False,
    icon=str(ASSETS / "icon.ico"),
    version=str(ROOT / "tools" / "version_info.txt"),
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=True,
    name="keyfall",
)
