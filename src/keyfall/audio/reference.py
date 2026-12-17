"""Decode the local reference track for both preview and export."""

from __future__ import annotations

import shutil
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from keyfall.resources import assets_dir


def ffmpeg() -> str:
    bundled = assets_dir() / "ffmpeg.exe"
    if bundled.is_file():
        return str(bundled)
    found = shutil.which("ffmpeg")
    if not found:
        raise RuntimeError("未找到 ffmpeg，请安装并加入 PATH。")
    return found


def flags() -> int:
    return subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0


def decode(
    path: Path,
    rate: int,
    channels: int,
    start: float = 0,
    length: float | None = None,
    speed: float = 1,
):
    if not path.is_file():
        raise ValueError(f"找不到原曲文件：{path.name}")
    cmd = [
        ffmpeg(),
        "-nostdin",
        "-v",
        "error",
        "-ss",
        f"{start:.7f}",
        "-i",
        str(path),
        "-map",
        "0:a:0",
    ]
    if length is not None:
        cmd += ["-t", f"{length:.7f}"]
    if speed != 1:
        filters = []
        while speed < 0.5:
            filters.append("atempo=0.5")
            speed *= 2
        filters.append(f"atempo={speed}")
        cmd += ["-af", ",".join(filters)]
    cmd += ["-ac", str(channels), "-ar", str(rate), "-f", "f32le", "-"]
    result = subprocess.run(cmd, capture_output=True, creationflags=flags())
    if result.returncode or not result.stdout:
        reason = result.stderr.decode("utf8", "replace")[-300:]
        raise ValueError("无法读取原曲，请检查音轨和起始位置。" + reason)
    return np.frombuffer(result.stdout, dtype="<f4").reshape(-1, channels)


@dataclass(frozen=True)
class Soundtrack:
    path: str = ""
    offset: float = 0.0  # source seconds at score zero, before playback speed
    mode: str = "piano"

    def render(
        self, base: float, duration: float, speed: float, rate: int, piano: np.ndarray | None = None
    ) -> np.ndarray:
        if self.mode == "piano":
            if piano is None:
                raise ValueError("没有可用的钢琴音色库")
            return piano
        origin = self.offset + base * speed
        frames = max(round(duration * rate), 1)
        audio = np.zeros((frames, 2), dtype=np.float32)
        silence = max(0, round(-origin * rate / speed))
        if silence < frames:
            source = decode(
                Path(self.path), rate, 2, max(0, origin), (frames - silence) / rate, speed
            )
            count = min(len(source), frames - silence)
            audio[silence : silence + count] = source[:count]
        if self.mode == "mix" and piano is not None:
            audio *= 0.72
            count = min(len(piano), frames)
            audio[:count] += piano[:count] * 0.65
            audio /= max(1.0, float(np.abs(audio).max()))
        return audio
