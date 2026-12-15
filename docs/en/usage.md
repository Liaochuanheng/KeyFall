# User guide

This walks through the interface in the order you actually use it: open a sheet image,
recognise it, fix it, listen, export. Installation and configuration live in the
[README](../../README.en.md); packaging lives in [Building and packaging](build.md).

The interface is Chinese-only, so every menu below is written as it appears on screen with an
English gloss in brackets.

## Layout

| Area | Content |
|---|---|
| Left | Source image, with recognised notes marked at their approximate positions: blue for the right hand, green for the left |
| Right | Piano roll (for editing) or waterfall (for preview), switched from the 视图 (View) menu |
| Bottom | Transport bar, then the 校验 (validation) panel and the status bar |

With nothing open, the roll starts with a built-in demo score (right-hand scale, left-hand broken
chords).

An announcement pops up at start-up: 我知道了 (Got it) closes it and it comes back next time,
不再提醒 (Don't remind me) stops it for good.

## Opening a score

| Menu | File types | Notes |
|---|---|---|
| 文件 → 打开谱图… (File → Open sheet image…) | `.png` `.jpg` `.jpeg` | Handed to homr, see the next section |
| 文件 → 打开 MIDI… (File → Open MIDI…) | `.mid` `.midi` | Loaded directly |
| 文件 → 打开 MusicXML… (File → Open MusicXML…) | `.musicxml` `.xml` `.mxl` | Loaded directly |

The repository ships two samples to try things on: `examples/demo.musicxml` (the demo score) and
`examples/ode-to-joy.musicxml` (the Ode to Joy theme). The `.mid` files with the same names open
just as well.

## Recognising a sheet image

After 文件 → 打开谱图… (File → Open sheet image…), or after dragging an image from Explorer into
the window:

1. Recognition runs in the background behind a progress box that can be cancelled at any time.
   **The first run** has `uvx` download Python 3.12, onnxruntime and about 175 MB of model
   weights, which takes a good quarter of an hour on a slow connection. Later runs are quick;
2. The recognised notes land in the roll, and each one is marked on the source image at its
   approximate position;
3. Selecting a note in the roll scrolls the image to it and draws a white ring around it;
   clicking a marker on the image selects that note in the roll;
4. Fix whatever homr got wrong in the roll, see the next section.

Ctrl + mouse wheel zooms the image (0.1× to 8×); it starts scaled to the window width.
Recognition output only goes to a temporary directory, so the folder holding your image stays
untouched.

> The packaged exe ships uv, so nothing has to be installed. Running from source needs
> [uv](https://docs.astral.sh/uv/) installed first.

## Editing in the roll

Time runs left to right, pitch runs bottom to top, and a keyboard strip stays pinned on the left.
Notes are drawn as rectangles, so moving them and stretching them are both drags. Time snaps to
the sixteenth-note grid.

| Action | Effect |
|---|---|
| Click a note | Select it |
| Shift + click | Add to / remove from the selection |
| Drag on empty space | Rubber-band select |
| Drag a note | Change its time and pitch |
| Drag a note's right edge | Change its duration |
| Double-click empty space | Add a sixteenth note; middle C and above go to the right hand, below to the left |
| Delete / Backspace | Delete the selected notes |
| Arrow keys | Nudge: left/right by a sixteenth note, up/down by a semitone |
| Right-click | Menu: 设为右手 (set right hand) / 设为左手 (set left hand) / 删除 (delete) |
| Ctrl+Z / Ctrl+Y | Undo / redo |

Every edit re-runs the validation, and if playback is running the piano sound is re-synthesised
from the edited score.

## Playback

| Control | What it does |
|---|---|
| 播放 / 暂停 (Play / Pause) | The space bar does the same |
| 停止 (Stop) | Back to the start |
| Position slider | Drag to seek |
| 速度 (Speed) | 0.25× 0.5× 0.75× 1× 1.25× 1.5× 2× |
| 设 A / 设 B (Set A / Set B) | Mark the current position as the start / end of the loop |
| 循环 A–B (Loop A–B) | When ticked, playback loops between A and B |

Changing the tempo, editing the score or moving the loop makes the app re-synthesise the sound.
The right end of the transport bar shows 合成中… (synthesising) until it is done, then playback
resumes.

A greyed-out 播放 button means no soundfont was found or there is no audio output device; the
status bar says which.

## Views

- 视图 → 钢琴卷帘 (View → Piano roll): for editing.
- 视图 → 瀑布流 (View → Waterfall): notes fall onto the keyboard at the bottom, exactly as in the
  exported video.
- 视图 → 校验面板 (View → Validation panel): show or hide the issue list at the bottom.

## Validation and re-check

Every load and every edit re-runs the music-theory checks. Results land in the 校验 panel at the
bottom, and the notes involved get an amber ring on the source image.

| Rule | Severity | Meaning |
|---|---|---|
| 音域 (Range) | ✗ error | Pitch outside the 88 keys |
| 声部冲突 (Voice clash) | ✗ error | Two notes of one hand share a pitch and overlap |
| 小节时值 (Measure closure) | ? warning | A hand leaves a gap inside a measure |
| 时值组合 (Rhythm) | ? warning | Start or duration is off the sixteenth grid: a triplet or a misread |

Clicking an issue selects the notes in the roll and scrolls the image to them.
校验 → 重新校验 (Check → Re-validate) runs the checks again by hand.

校验 → 用本机模型复核可疑处 (Check → Re-check suspicious notes with the local model) sends each
issue, together with a crop of the source image, to a local vision model behind an
OpenAI-compatible API (Ollama, vLLM, …). The model only judges and suggests; it never edits the
score. Open a sheet image first — the re-check needs the source. Endpoint, model and key are
configured through environment variables:

| Variable | Default |
|---|---|
| `KEYFALL_AI_BASE_URL` | `http://localhost:11434/v1` |
| `KEYFALL_AI_MODEL` | `qwen3.8:27b` |
| `KEYFALL_AI_KEY` | empty; usually not needed locally |

Treat the verdict as a hint: the model can see the staff, but the tick values it quotes are often
wrong.

## Exporting MP4

Pick a destination with 文件 → 导出 MP4… (File → Export MP4…). Export runs in the background
behind a progress bar and can be cancelled; cancelling or failing leaves no half-written file
behind.

| Item | Value |
|---|---|
| Video | 1920×1080, 30 fps, H.264 |
| Audio | Synthesised piano at 44.1 kHz, AAC |
| Tempo | Whatever the transport bar is set to |

Picture and sound are generated from the same timeline, so slow motion slows the picture and
leaves the pitch alone. Export needs ffmpeg (any build with libx264 and AAC) on PATH.

## Known limitations

- There is no Save As: an edited score can only be exported as MP4, not written back to MusicXML
  or MIDI.
- Recognition takes JPG and PNG only, not PDF.
