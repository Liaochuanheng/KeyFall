"""把画好的帧和合成好的琴声交给 ffmpeg，封装成 MP4。

帧不落盘，直接从内存写进 ffmpeg 的标准输入；琴声先渲染成 WAV，再作为第二路输入合流。
"""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
from collections.abc import Callable
from pathlib import Path

from PySide6.QtGui import QImage, QPainter

from keyfall.audio.sampler import Sampler
from keyfall.audio.synth import render_score
from keyfall.audio.wav import write_wav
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
        "ffmpeg",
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
    sampler: Sampler,
    *,
    speed: float = 1.0,
    fps: int = DEFAULT_FPS,
    size: tuple[int, int] = DEFAULT_SIZE,
    lookahead: float = DEFAULT_LOOKAHEAD,
    progress: Callable[[int, int], None] | None = None,
    cancelled: Callable[[], bool] | None = None,
) -> Path:
    """渲染整段乐谱并导出成 MP4，返回最终文件路径。

    画面和琴声按同一个时间轴生成，所以慢放时画面变慢、琴声不变调。
    """
    if shutil.which("ffmpeg") is None:
        raise ExportError("没有找到 ffmpeg，请先安装并加入 PATH")

    width, height = size
    timeline = Timeline(score, speed)
    audio = render_score(score, timeline, sampler, AUDIO_RATE)
    renderer = WaterfallRenderer(score, timeline, lookahead=lookahead)
    total = max(int(round(len(audio) / AUDIO_RATE * fps)), 1)

    path = Path(path)
    partial = path.with_name(f"{path.stem}.part.mp4")
    with tempfile.TemporaryDirectory() as folder:
        wav_path = Path(folder) / "audio.wav"
        log_path = Path(folder) / "ffmpeg.log"
        write_wav(wav_path, audio, AUDIO_RATE)
        with open(log_path, "wb") as log:
            process = _spawn(_command(partial, wav_path, size, fps), log)
            image = QImage(width, height, QImage.Format.Format_RGB32)
            try:
                for frame in range(total):
                    if cancelled is not None and cancelled():
                        raise ExportCancelled("导出已取消")
                    painter = QPainter(image)
                    renderer.render(painter, width, height, frame / fps)
                    painter.end()
                    process.stdin.write(bytes(image.constBits()))
                    if progress is not None:
                        progress(frame + 1, total)
            except BaseException:
                process.kill()
                process.wait()
                partial.unlink(missing_ok=True)
                raise
            process.stdin.close()
            code = process.wait()
        if code != 0:
            partial.unlink(missing_ok=True)
            detail = log_path.read_text(encoding="utf-8", errors="replace").strip()
            raise ExportError(f"ffmpeg 编码失败：{detail or f'退出码 {code}'}")

    partial.replace(path)
    return path


def _spawn(command: list[str], log) -> subprocess.Popen:
    options: dict = {"stdin": subprocess.PIPE, "stdout": subprocess.DEVNULL, "stderr": log}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.Popen(command, **options)
