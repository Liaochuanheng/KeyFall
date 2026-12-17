"""导出测试：帧管线用替身进程验证；真 ffmpeg 有就测，没有就跳过。"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import numpy as np
import pytest

pytest.importorskip("PySide6")

from keyfall.gui.render import encode
from keyfall.gui.render.encode import ExportCancelled, ExportError, export_video
from keyfall.model import Hand, Note, Score, Tempo, TimeSignature

SIZE = (320, 180)
FPS = 10


class StubSampler:
    tail_seconds = 0.1

    def render(self, pitch, velocity, duration, sample_rate):
        length = max(int(round((duration + self.tail_seconds) * sample_rate)), 1)
        return np.zeros((length, 2))


class FakeStdin:
    def __init__(self) -> None:
        self.data = bytearray()
        self.closed = False

    def write(self, chunk: bytes) -> None:
        self.data += chunk

    def close(self) -> None:
        self.closed = True


class FakePopen:
    created: list[FakePopen] = []

    def __init__(self, command: list[str], **options) -> None:
        self.command = command
        self.stdin = FakeStdin()
        self.returncode = 0
        self.killed = False
        self.log = options.get("stderr")
        FakePopen.created.append(self)

    def kill(self) -> None:
        self.killed = True

    def wait(self) -> int:
        if self.returncode == 0 and not self.killed:
            Path(self.command[-1]).write_bytes(b"fake mp4")
        return self.returncode


@pytest.fixture
def score() -> Score:
    result = Score(divisions=480)
    result.time_signatures.append(TimeSignature(0, 4, 4))
    result.tempos.append(Tempo(0, 120.0))
    result.add(Note(60, 0, 960, Hand.RIGHT))
    result.sort()
    return result


@pytest.fixture
def fake_ffmpeg(monkeypatch):
    FakePopen.created.clear()
    monkeypatch.setattr(shutil, "which", lambda name: "ffmpeg")
    monkeypatch.setattr(encode.subprocess, "Popen", FakePopen)
    return FakePopen


def test_export_writes_every_frame_and_muxes_audio(tmp_path, score, fake_ffmpeg):
    steps: list[tuple[int, int]] = []
    target = export_video(
        score,
        tmp_path / "out.mp4",
        StubSampler(),
        fps=FPS,
        size=SIZE,
        progress=lambda done, total: steps.append((done, total)),
    )

    assert target == tmp_path / "out.mp4"
    assert target.read_bytes() == b"fake mp4"
    process = fake_ffmpeg.created[-1]
    assert process.stdin.closed
    assert len(process.stdin.data) == 11 * SIZE[0] * SIZE[1] * 4
    assert steps[-1] == (11, 11)
    assert process.command.count("-i") == 2
    first = process.command.index("-i")
    audio = process.command[process.command.index("-i", first + 1) + 1]
    assert audio.endswith("audio.wav")
    assert "-c:a" in process.command and "aac" in process.command


def test_missing_ffmpeg_is_reported(tmp_path, score, monkeypatch):
    monkeypatch.setattr(shutil, "which", lambda name: None)
    with pytest.raises(ExportError, match="ffmpeg"):
        export_video(score, tmp_path / "out.mp4", StubSampler(), fps=FPS, size=SIZE)


def test_cancelling_kills_ffmpeg_and_leaves_no_file(tmp_path, score, fake_ffmpeg):
    with pytest.raises(ExportCancelled):
        export_video(
            score,
            tmp_path / "out.mp4",
            StubSampler(),
            fps=FPS,
            size=SIZE,
            cancelled=lambda: bool(fake_ffmpeg.created),
        )
    assert fake_ffmpeg.created[-1].killed
    assert list(tmp_path.iterdir()) == []


def test_failed_encode_reports_ffmpeg_output(tmp_path, score, fake_ffmpeg, monkeypatch):
    def failing(command, **options):
        process = FakePopen(command, **options)
        process.returncode = 1
        process.log.write("编码器炸了".encode())
        return process

    monkeypatch.setattr(encode.subprocess, "Popen", failing)
    with pytest.raises(ExportError, match="编码器炸了"):
        export_video(score, tmp_path / "out.mp4", StubSampler(), fps=FPS, size=SIZE)
    assert list(tmp_path.iterdir()) == []


@pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="没有 ffmpeg")
def test_real_export_has_video_and_audio(tmp_path, score):
    target = export_video(score, tmp_path / "real.mp4", StubSampler(), fps=FPS, size=SIZE)
    assert target.read_bytes()[4:8] == b"ftyp"
    if shutil.which("ffprobe") is None:
        pytest.skip("没有 ffprobe，只能确认容器头")
    probe = subprocess.run(
        ["ffprobe", "-v", "error", "-show_entries", "stream=codec_type", "-of", "csv=p=0", target],
        capture_output=True,
        text=True,
        check=True,
    )
    assert set(probe.stdout.split()) == {"video", "audio"}
