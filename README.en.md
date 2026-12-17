<p align="center">
  <img src="assets/icon.png" width="88" alt="KeyFall">
</p>
<h1 align="center">KeyFall</h1>
<p align="center">Turn piano scores into falling-note videos that follow your recording.</p>
<p align="center">
  <a href="https://github.com/Liaochuanheng/KeyFall/releases/download/v1.0.0/KeyFall-v1.0.0-windows-x64.zip"><strong>Download for Windows x64</strong></a> ·
  <a href="https://github.com/Liaochuanheng/KeyFall/releases">Releases</a> ·
  <a href="docs/en/usage.md">User guide</a> ·
  <a href="https://github.com/Liaochuanheng/KeyFall/issues">Issues</a> ·
  <a href="README.md">简体中文</a>
</p>

![KeyFall’s alignment view showing falling notes for Idol, the reference audio track and timing anchors](docs/studio.png)

KeyFall is an open-source piano video editor for Windows. Start with photos of sheet music, correct the notes in the piano roll, align them to a recording, and export an MP4. If you already have MIDI or MusicXML, you can go straight to editing.

## Try it out

1. Download **`KeyFall-v1.0.0-windows-x64.zip`** from [Releases](https://github.com/Liaochuanheng/KeyFall/releases/latest). Extract the entire archive and run `KeyFall-v1.0.0\keyfall.exe`. Keep the `_internal` folder beside the executable.
2. Press **Space** to play the built-in demo and **F11** for full screen. Use **Ctrl+O** to open *Ode to Joy* from the `examples` folder and try the editor.
3. For reference audio and MP4 export, install [FFmpeg](https://ffmpeg.org/download.html) with libx264 and AAC, add its bin directory to PATH, and restart KeyFall.

The portable build includes a piano soundfont and uv. You can run it without installing Python. The first image recognition job downloads the homr environment and model weights. Playing MIDI or MusicXML with the built-in piano does not require this download.

## Make a piano video

| Workspace | What you can do |
| --- | --- |
| 编辑 · Edit | Drop in multiple PNG, JPG or JPEG pages in natural filename order. Click a marker on the score to select a note, drag to edit pitch and timing, or right-click to change hands. Also accepts `.mid`, `.midi`, `.xml`, `.musicxml` and `.mxl`. |
| 对齐 · Align | Check quarter-note BPM, load a recording from an audio or video file, and match piano attacks. Listen to the synthesized piano, the recording or both. |
| 外观 · Appearance | Set hand colors, note travel time, key labels and lights. Use the night sky, a solid color, a still image or a looping video as the backdrop. |
| 预览 · Preview | Check key strikes on an 88-key keyboard. Slow down to 0.25×, speed up to 2× or loop an A–B section. |
| 导出 · Export | Save MIDI, MusicXML or an MP4 with H.264 and AAC. Choose 720p, 1080p, 1440p or 4K at 30 or 60 fps. |

**Ctrl+S** saves notes, alignment anchors and visual settings in a `.keyfall` project. Keep linked score images, audio and backgrounds in the same relative locations when moving the project. The exported MP4 plays on its own.

## Getting the timing right

Check quarter-note BPM first. If KeyFall cannot read a tempo marking, it starts at 120 BPM. Choose a recording of the same arrangement and click 自动对齐原曲. Mix the recording and the piano to check accents at the beginning, middle and end.

- **Constant offset** — Adjust 原曲起点 in 10 ms steps. Positive values skip the intro. Negative values insert silence.
- **Gradual drift** — Pause, select a note, and enter its time in the original recording under 分段校准 to place an anchor.
- **One bar sounds wrong** — Open 编辑 → 校验 and check pickups, tuplets, rests and repeats against the original. Alignment adjusts timing. You can add missing notes in the piano roll.

Different arrangements, transpositions and repeats can confuse automatic matching. Use an A–B loop to check these passages before exporting. See the [user guide](docs/en/usage.md) for the full workflow.

## UI acknowledgements

Parts of KeyFall’s interface, including the sidebar navigation and dark theme, draw inspiration from [YunX-Desktop](https://github.com/tidain/YunX-Desktop). Thank you to its creator for sharing the project. I haven’t been able to reach you directly. If you’re the author of YunX-Desktop, please feel free to contact me through [KeyFall Issues](https://github.com/Liaochuanheng/KeyFall/issues).

## Development

Use Python 3.12 or newer. In PowerShell, run these commands from the repository root.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev,gui]" py7zr
.\.venv\Scripts\python.exe tools/fetch_soundfont.py
.\.venv\Scripts\python.exe -m keyfall.app
```

Image recognition from source also requires [uv](https://docs.astral.sh/uv/). See the [build guide](docs/en/build.md) and [contributing guide](CONTRIBUTING.en.md) for packaging, soundfont options and tests.

<details>
<summary>Optional review with a vision model</summary>

The review command in the lower-left menu sends crops of the flagged regions to your configured OpenAI-compatible endpoint. You decide which suggestions to apply.

| Variable | Purpose |
| --- | --- |
| `KEYFALL_AI_BASE_URL` | Endpoint, defaulting to `http://localhost:11434/v1` |
| `KEYFALL_AI_MODEL` | Name of the deployed vision model |
| `KEYFALL_AI_KEY` | API key if required |

</details>

## Support development

If KeyFall helped you, please share feedback in [Issues](https://github.com/Liaochuanheng/KeyFall/issues) or leave a tip using the code below.

<img src="docs/sponsor.jpg" alt="Tipping code" width="270">

## Licence

This project is licensed under [Apache-2.0](LICENSE).

### Third-party components

Released builds use the following components as separate processes or via dynamic linking.
Each keeps its own licence:

| Component | Licence | Purpose |
|---|---|---|
| [homr](https://github.com/liebharc/homr) | AGPL-3.0 (with additional permission) | Optical music recognition |
| homr model weights | CC BY-SA 4.0 | Optical music recognition |
| [uv](https://docs.astral.sh/uv/) | MIT / Apache-2.0 | Launches homr; shipped with the exe |
| [music21](https://github.com/cuthbertLab/music21) | BSD-3-Clause | MusicXML I/O |
| [mido](https://github.com/mido/mido) | MIT | MIDI I/O |
| [PySide6](https://doc.qt.io/qtforpython/) | LGPL-3.0 / GPL-3.0 | GUI |
| [Upright Piano KW](https://freepats.zenvoid.org/Piano/acoustic-grand-piano.html) | CC0 1.0 | Default piano soundfont |
| ffmpeg | LGPL / GPL (depending on build) | Video encoding |

This project does not modify or vendor homr's source code; it only calls it. The
帮助 → 关于 (Help → About) dialog shows:

> Uses homr (https://github.com/liebharc/homr), licensed under AGPL-3.0
>
> homr model weights by the homr contributors, https://github.com/liebharc/homr,
> licensed under CC BY-SA 4.0
