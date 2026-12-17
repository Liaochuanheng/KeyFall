# KeyFall 1.0 user guide

Extract the complete portable folder. Keep `_internal` next to the executable. Install FFmpeg with libx264 and AAC on PATH to work with reference tracks or export video. See the [README](../../README.en.md) for setup.

Use Ctrl+O or drop a MIDI, MusicXML, MXL or KeyFall document. Select multiple JPG / PNG pages of a single piece to read them in natural filename order. On the first run uvx downloads the Python 3.12 environment and homr models.

Choose 编辑 to compare the source image to the roll. Ctrl + mouse wheel zooms the image. Click a marker or select a note to highlight its counterpart. The validation panel lists bars that needed correction. The bottom-left menu also contains the optional model review command. Review sends local crops to the configured endpoint.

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

## Match a recording

In 对齐, verify quarter-note BPM first. A missing tempo defaults to 120. Multiply dotted quarter markings by 1.5. Changing the BPM proportionally scales the original tempo map. For optical scores, check the pickup and any bar whose recognized duration exceeded the meter. Beamed tuplets are corrected where possible. The importer trims extra spacing before scaling remaining overlong voices to fit.

Open or drop the reference recording, then select 自动对齐原曲. A recording of the same piano arrangement in the same key works best. Match quality drops with vocals, missing passages, different repeats or arrangements. Review the beginning, middle and end by mixing the piano and the recording. Positive start offsets skip the intro, negative offsets add silence. To refine a passage, pause, select a note or seek, enter its timestamp in the original recording and add an anchor. Anchors must increase in both time and beat position. Restoring the original tempo clears anchors but retains the start offset.

## Preview and export

Space toggles playback, F11 opens full screen and Esc exits it. Set A and B on the transport to repeat a section. Set the playback speed between 0.25× and 2×. The built-in piano uses key durations without sustain pedal simulation.

In 外观, choose left and right hand colors, lights and the note travel time. Background images or looping silent videos fill the stage and crop at the center. Audio and video backgrounds are selected independently.

Ctrl+S saves the score, appearance, anchors and media references. Ctrl+Shift+S saves a copy. Preserve relative file locations when moving a project. In 导出 choose 720p to 4K at 30 or 60 fps. Video includes the whole piece at the selected speed, audio mode and optional silent lead-in. The loop is for practice only. MIDI and MusicXML include tempo changes.

For noninteractive 1080p60 export, use `keyfall.exe --render "song.keyfall" "song.mp4"` with a new destination filename.
