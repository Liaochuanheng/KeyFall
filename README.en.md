<p align="center"><img src="assets/icon.png" alt="KeyFall icon" width="120"></p>

# KeyFall

Turn sheet music images into Synthesia-style falling-note videos.

> **Status: early development (Pre-Alpha).** The score data model, bidirectional MIDI / MusicXML
> import/export, the piano roll editor, the playback engine (tempo, A-B loop, piano synthesis)
> with its transport bar, the falling-note renderer with MP4 export (video muxed with audio),
> sheet image recognition with source-image linking, and music-theory validation with a
> local-model re-check exist. The re-check has been run against a real local model
> (Ollama + qwen3.8:27b), and the app packages into a Windows one-folder exe with PyInstaller.
> See the roadmap below.

[中文](README.md) | English

## What it is

KeyFall imports a photo or scan of piano sheet music (grand staff, both hands, multiple voices),
recognises it into an editable score, and renders a falling-note video where notes drop onto a
piano keyboard at the bottom of the frame. You can preview in real time (tempo changes, A-B loop)
or export an MP4.

Recognition always makes mistakes, so manual editing is not an afterthought — it is the core.
Recognised notes land directly in a piano roll where you can drag to fix pitch, duration and hand.

## Planned features

- Import images of piano sheet music (grand staff, both hands, multiple voices)
- Dedicated OMR engine for the first pass, a vision LLM to re-check suspicious regions,
  manual editing as the safety net
- Piano roll editor: add/remove/move notes, undo/redo, bulk hand reassignment
- Real-time preview with tempo control and A-B loop
- Export 1920x1080 landscape falling-note video (MP4, video muxed with synthesised piano audio)
- Import and export MIDI and MusicXML

## Roadmap

| Stage | Scope | Status |
|---|---|---|
| M0 | Repository skeleton, CI, licence, docs | Done |
| M1 | Score data model + bidirectional MIDI / MusicXML | Done |
| M2 | Piano roll editor | Done |
| M3 | Playback engine: tempo, A-B loop, real-time preview, piano synthesis | Done |
| M4 | Falling-note renderer + MP4 export (video muxed with audio) | Done |
| M5 | OMR integration + source image highlighting | Done |
| M6 | Music-theory validation + LLM re-check | Done |
| M7 | Windows exe build, bilingual docs, sample scores | Done |

## Architecture

```
gui/        PySide6 UI: source image (with recognised notes marked) + roll/waterfall + transport bar
 ├ editor/  piano roll editor
 ├ render/  falling-note drawing, shared by preview and export
 ├ playback/timeline, tempo, A-B loop, audio output
 ├ audio/   SoundFont parsing + sampler + score synthesis, zero external binary dependencies
 ├ ai/      vision LLM re-check over an OpenAI-compatible API
 ├ validate/music-theory checks: measure duration, voice clashes, range, rhythm groupings
 ├ omr/     recognition layer: swappable interface + homr adapter + image position mapping
 ├ io/      MusicXML / MIDI import and export
 └ model/   score data model
```

The internal model is deliberately flat: a list of notes plus the metadata needed to derive the
measure grid. The nested MusicXML / MIDI structures (Part / Staff / Measure / Voice) only exist
in the `io/` layer.

## Recognising a sheet image

Use *File → Open sheet image…* and pick a JPG or PNG, or drag the image straight into the window.
Recognition runs in the background and can be cancelled at any time:

1. The bundled `uvx` launches homr (running from source needs [uv](https://docs.astral.sh/uv/)
   installed first). The first run downloads Python 3.12, onnxruntime and the model weights,
   which takes a while;
2. The recognised notes land in the piano roll, and each one is marked on the source image at its
   approximate position (blue for the right hand, green for the left);
3. Selecting a note in the roll scrolls the image to it and draws a white ring around it; clicking
   a marker on the image selects that note in the roll;
4. Fix anything homr got wrong by dragging in the roll, or import a corrected file with
   *Open MusicXML…*.

Ctrl + mouse wheel zooms the image. Recognition output only goes to a temporary directory, so the
folder holding your image stays untouched.

## Validation and re-check

Every load and every edit re-runs the music-theory checks. Results land in the *校验* panel at the
bottom, and the notes involved get an amber ring on the source image:

| Rule | Severity | Meaning |
|---|---|---|
| Range | error | Pitch outside the 88 keys |
| Voice clash | error | Two notes of one hand share a pitch and overlap |
| Measure closure | warning | A hand leaves a gap inside a measure |
| Rhythm | warning | Start or duration is off the sixteenth grid — a triplet or a misread |

Clicking an issue selects the notes in the roll and scrolls the image to them.

*Check → 用本机模型复核可疑处* sends each issue, together with a crop of the source image, to a
local vision model behind an OpenAI-compatible API (Ollama, vLLM, …). The model only judges and
suggests; it never edits the score. Configure the endpoint, model and key through environment
variables — the key is never stored in the repository:

```bash
export KEYFALL_AI_BASE_URL=http://localhost:11434/v1   # default
export KEYFALL_AI_MODEL=qwen3.8:27b                      # default
export KEYFALL_AI_KEY=...                               # usually not needed locally
```

The re-check uses `urllib` from the standard library, so it adds no dependencies. Requests carry
`reasoning_effort: none` so the model answers directly instead of thinking first: on a 27B model
that only partly fits in VRAM, one re-check drops from about a minute and a half to ten seconds.
A backend that rejects the field (400 / 422) gets the request retried once without it.

Treat the verdict as a hint: the model can see the staff, but the tick values it quotes are often
wrong, and two notes of one chord can get opposite verdicts.

## Development setup

Requires Python 3.12 or newer.

```bash
python -m venv .venv
# Windows
.venv\Scripts\activate
# macOS / Linux
source .venv/bin/activate

pip install -e ".[dev,gui]"      # the GUI dependency is needed to run KeyFall
pytest
```

The piano soundfont is too large for the repository, so fetch it once before the first run
(CC0, about 9 MiB):

```bash
python tools/fetch_soundfont.py          # small build by default
python tools/fetch_soundfont.py --full   # stereo + two velocity layers, about 55 MiB
```

Audio synthesis needs no external binary: `audio/` parses SoundFont 2 itself and resamples with
numpy, so the exe ships without FluidSynth DLLs. Swapping the piano means swapping one `.sf2` file.

MP4 export needs ffmpeg (any build with libx264 and AAC) on PATH. Frames are piped straight
into ffmpeg from memory, never written to disk. Preview and export share the same drawing code
in `render/`.

The OMR engine [homr](https://github.com/liebharc/homr) only supports Python 3.11 / 3.12, so it is
not a dependency of this project. It is invoked as a separate process (install
[uv](https://docs.astral.sh/uv/) first). Opening a sheet image runs this command for you:

```bash
uvx --python 3.12 --from 'homr[cpu]' homr <image>
```

## Sample scores

The repository ships two scores you can open straight away, enough to try editing, tempo changes
and export:

| File | Content |
|---|---|
| `examples/demo.musicxml`, `examples/demo.mid` | The built-in demo score: right-hand scale, left-hand broken chords |
| `examples/ode-to-joy.musicxml`, `examples/ode-to-joy.mid` | The Ode to Joy theme (Beethoven, 1824, public domain); the left hand is an improvised root-plus-fifth accompaniment, not the original |

Both are generated by `python tools/make_examples.py`.

## Documentation

- [User guide](docs/en/usage.md)
- [Building and packaging](docs/en/build.md)
- [Hardware support matrix](docs/en/hardware-matrix.md)
- [Contributing](CONTRIBUTING.en.md)

## Support development

If KeyFall was useful to you, you can leave a tip with the code below — any amount is welcome.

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
