"""把画好的帧和合成好的琴声交给 ffmpeg，封装成 MP4。

帧不落盘，直接从内存写进 ffmpeg 的标准输入；琴声先渲染成 WAV，再作为第二路输入合流。
"""

from __future__ import annotations

import math
import subprocess
import sys
import tempfile
import uuid
from collections.abc import Callable
from pathlib import Path

from PySide6.QtGui import QImage, QPainter

from keyfall.audio.reference import Soundtrack, ffmpeg
from keyfall.audio.sampler import Sampler
from keyfall.audio.synth import render_audio
from keyfall.audio.wav import write_wav
from keyfall.gui.render.scene import Appearance, VideoFrames
from keyfall.gui.render.waterfall import DEFAULT_LOOKAHEAD, WaterfallRenderer
from keyfall.model.score import Score
from keyfall.playback.timeline import Timeline

DEFAULT_SIZE = (1920, 1080)
DEFAULT_FPS = 30
AUDIO_RATE = 44100


class ExportError(RuntimeError):
    """导出失败：ffmpeg 缺失或编码出错。"""


class ExportCancelled(ExportError):
    """用户取消了导出。"""


def _command(output: Path, audio: Path, size: tuple[int, int], fps: int) -> list[str]:
    width, height = size
    return [
        ffmpeg(),
        "-y",
        "-loglevel",
        "error",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "bgra",
        "-s",
        f"{width}x{height}",
        "-r",
        str(fps),
        "-i",
        "-",
        "-i",
        str(audio),
        "-c:v",
        "libx264",
        "-preset",
        "veryfast",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
        str(output),
    ]


def export_video(
    score: Score,
    path: Path,
    sampler: Sampler | None,
    *,
    speed: float = 1.0,
    style: Appearance | None = None,
    track: Soundtrack | None = None,
    lead: float = 0.0,
    fps: int = DEFAULT_FPS,
    size: tuple[int, int] = DEFAULT_SIZE,
    lookahead: float = DEFAULT_LOOKAHEAD,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> Path:
    """渲染整段乐谱并导出成 MP4，返回最终文件路径。

    画面和琴声按同一个时间轴生成，所以慢放时画面变慢、琴声不变调。
    """
    try:
        ffmpeg()
    except RuntimeError as exc:
        raise ExportError(str(exc)) from exc
    track = track or Soundtrack()
    for media in [track.path, style.media if style else ""]:
        if media and Path(media).resolve() == Path(path).resolve():
            raise ExportError("请另选输出文件，避免覆盖原曲或背景。")
    if fps <= 0 or min(size) < 2 or any(i % 2 for i in size) or lead < 0:
        raise ExportError("视频尺寸应为正偶数，帧率应为正数，前奏不能为负。")

    width, height = size
    timeline = Timeline(score, speed)
    try:
        audio = render_audio(score, timeline, sampler, AUDIO_RATE, track, cancelled=cancelled)
    except InterruptedError as exc:
        raise ExportCancelled("导出已取消") from exc
    if lead:
        import numpy as np

        pad = round(lead * AUDIO_RATE)
        audio = np.pad(audio, ((pad, 0), (0, 0)))
        lead = pad / AUDIO_RATE
    renderer = WaterfallRenderer(score, timeline, lookahead=lookahead, style=style)
    total = max(math.ceil(len(audio) * fps / AUDIO_RATE), 1)

    path = Path(path)
    partial = path.with_name(f".{uuid.uuid4().hex}.part.mp4")
    with tempfile.TemporaryDirectory() as folder:
        wav_path = Path(folder) / "audio.wav"
        log_path = Path(folder) / "ffmpeg.log"
        write_wav(wav_path, audio, AUDIO_RATE)
        with open(log_path, "wb") as log:
            process = _spawn(_command(partial, wav_path, size, fps), log)
            image = QImage(width, height, QImage.Format.Format_RGB32)
            movie = None
            try:
                if style and style.video:
                    from keyfall.gui.render.waterfall import KEYBOARD_RATIO

                    movie = VideoFrames(
                        style.media, width, height - round(height * KEYBOARD_RATIO), fps
                    )
                for frame in range(total):
                    if cancelled is not None and cancelled():
                        raise ExportCancelled("导出已取消")
                    if movie:
                        renderer.video_frame = movie.read()
                    with QPainter(image) as painter:
                        renderer.render(painter, width, height, frame / fps - lead)
                    process.stdin.write(image.constBits())
                    if progress is not None:
                        progress(frame + 1, total)
                process.stdin.close()
                code = process.wait()
            except BaseException:
                process.kill()
                process.wait()
                partial.unlink(missing_ok=True)
                raise
            finally:
                if movie:
                    movie.close()
        if code != 0:
            partial.unlink(missing_ok=True)
            detail = log_path.read_text(encoding="utf-8", errors="replace").strip()
            raise ExportError(f"ffmpeg 编码失败：{detail or f'退出码 {code}'}")

    try:
        partial.replace(path)
    finally:
        partial.unlink(missing_ok=True)
    return path


def _spawn(command: list[str], log) -> subprocess.Popen:
    options: dict = {"stdin": subprocess.PIPE, "stdout": subprocess.DEVNULL, "stderr": log}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.Popen(command, **options)
