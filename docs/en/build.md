# Building and packaging

This explains how to produce the Windows `keyfall.exe` from source. For day-to-day use see the
[user guide](usage.md).

## Environment

Requires Python 3.12 or newer.

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -e ".[dev,gui,packaging]"
```

Three optional dependency groups: `gui` is PySide6, `dev` is pytest and ruff, `packaging` is
PyInstaller.

## Fetching the soundfont and uv

The soundfont and uv are too large for the repository, so fetch them before packaging:

```bash
python tools/fetch_soundfont.py          # small build, about 9 MiB
python tools/fetch_soundfont.py --full   # stereo + two velocity layers, about 55 MiB
python tools/fetch_uv.py                 # uv, used to recognise sheet images, about 33 MiB
```

`keyfall.spec` bundles the smallest `.sf2` under `assets/soundfonts/`, and aborts the build if there
is none. With both variants present, set `KEYFALL_FULL_SOUNDFONT=1` before building to ship the full
one instead. It also aborts if `assets/uv/` is missing `uv.exe` or `uvx.exe`.

## Packaging

```bash
python -m PyInstaller keyfall.spec
```

The result is a one-folder build:

```
dist/keyfall/keyfall.exe     entry point, windowed, no console
dist/keyfall/_internal/      Python runtime, Qt, numpy, music21, soundfont, uv, icon
```

Distribute the whole `dist/keyfall/` directory, not just the exe. Resource paths go through
`keyfall/resources.py`: the repository root when running from source, `sys._MEIPASS/assets` when
frozen. The window icon comes from `assets/icon.png`, the exe icon from `assets/icon.ico`.

## Size

About 231 MB today, mostly Qt and numpy:

| Component | Size | Notes |
|---|---|---|
| PySide6 | 116 MB | Qt libraries, plugins and the FFmpeg backend; `opengl32sw.dll` (software rendering fallback) alone is about 20 MB |
| uv | 33 MB | `uv.exe` plus the `uvx.exe` shim, used to launch homr for recognition |
| numpy | 27 MB | includes OpenBLAS |
| OpenSSL | 13 MB | two libcrypto runtimes |
| Soundfont | 9 MB | |
| Python runtime | 8 MB | `python314.dll` and `base_library.zip` |
| Pillow | 5 MB | |

The `excludes` list in `keyfall.spec` drops three things the app never uses at runtime: `tkinter`,
`matplotlib` (an optional music21 dependency, only needed for plotting) and `PIL._avif` (we neither
read nor write AVIF).

## What the exe still needs at runtime

Packaging only covers KeyFall itself. Once the exe is running:

| Feature | Also needs | Notes |
|---|---|---|
| Sheet image recognition | network access the first time | The exe does not embed homr, but it ships uv and calls `uvx --python 3.12 --from 'homr[cpu]' homr`, which downloads Python 3.12, onnxruntime and about 175 MB of model weights on first use |
| MP4 export | ffmpeg on PATH | any build with libx264 and AAC |
| Model re-check | an OpenAI-compatible model service | environment variables are listed in the [user guide](usage.md) |
| Playback | nothing | the soundfont ships in the bundle and synthesis uses numpy, so no external binary |

If the uv cache is cleared or the uv version changes, the homr environment is rebuilt and the model
weights are downloaded again.

## Verifying the build

Double-click `dist/keyfall/keyfall.exe`. The window title should read `KeyFall` and the preview shows
the built-in demo score. Then try, in order: open `examples/ode-to-joy.musicxml`, play it, export an
MP4. The first recognition run downloads the model weights and takes a while.

## CI

`.github/workflows/ci.yml` only runs `ruff check`, `ruff format --check` and `pytest`
(Ubuntu / Windows / macOS × Python 3.12 / 3.14). It does not package; packaging is done locally
before a release.
