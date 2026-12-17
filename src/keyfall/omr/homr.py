"""homr 适配器：用独立子进程跑 homr，不内嵌它的代码。

homr 只支持 Python 3.11 / 3.12，所以通过 ``uvx`` 调用：打包的 exe 自带 uvx，
源码运行时用 PATH 里的 uvx。结果 MusicXML 写在图片旁边，所以识别前先把图片复制到临时目录，
不往用户的文件夹里丢文件。
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Sequence
from pathlib import Path

from keyfall.model.score import Tempo
from keyfall.omr.base import OmrCancelled, OmrError, Recognition
from keyfall.omr.rhythm import read_score
from keyfall.omr.tempo import read_tempo
from keyfall.resources import assets_dir

UVX_ARGUMENTS = ("--python", "3.12", "--from", "homr[cpu]", "homr")
SUPPORTED_SUFFIXES = (".png", ".jpg", ".jpeg")
_POLL_SECONDS = 0.2
_LOG_TAIL_LINES = 8


def default_command() -> tuple[str, ...]:
    bundled = assets_dir() / "uv" / "uvx.exe"
    return (str(bundled) if bundled.is_file() else "uvx", *UVX_ARGUMENTS)


class HomrEngine:
    name = "homr"

    def __init__(self, command: Sequence[str] | None = None) -> None:
        self.first_page = True
        self._command = list(default_command() if command is None else command)

    def recognise(self, image: Path, *, cancelled: Callable[[], bool] | None = None) -> Recognition:
        image = Path(image)
        if image.suffix.lower() not in SUPPORTED_SUFFIXES:
            raise OmrError("homr 只认 JPG 和 PNG 图片")
        if shutil.which(self._command[0]) is None:
            raise OmrError(
                f"没有找到 {self._command[0]}，请先安装 uv（https://docs.astral.sh/uv/）"
            )

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            target = work / image.name
            shutil.copy2(image, target)
            log = work / "homr.log"
            with open(log, "w", encoding="utf-8") as stream:
                process = _spawn([*self._command, target.name], work, stream)
                try:
                    code = _wait(process, cancelled)
                except OmrCancelled:
                    process.kill()
                    process.wait()
                    raise
            if code != 0:
                raise OmrError(f"homr 识别失败：{_tail(log)}")
            produced = work / f"{target.stem}.musicxml"
            if not produced.exists():
                raise OmrError(f"homr 没有输出 MusicXML：{_tail(log)}")
            score = read_score(produced, first_page=self.first_page)
            if self.first_page and not score.tempos:
                try:
                    bpm = read_tempo(image)
                except (OSError, ValueError):
                    bpm = None
                if bpm:
                    score.tempos.append(Tempo(0, bpm))
        return Recognition(score=score, image=image)


def _spawn(command: list[str], work: Path, log) -> subprocess.Popen:
    # 子进程在 Windows 上默认按本地编码写日志，中文会变成乱码，所以固定成 UTF-8
    environment = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    # uvx starts an isolated Python 3.12 even if the desktop process uses another ABI.
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV"):
        environment.pop(key, None)
    options: dict = {"cwd": work, "stdout": log, "stderr": log, "env": environment}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.Popen(command, **options)


def _wait(process: subprocess.Popen, cancelled: Callable[[], bool] | None) -> int:
    while True:
        code = process.poll()
        if code is not None:
            return code
        if cancelled is not None and cancelled():
            raise OmrCancelled("识别已取消")
        time.sleep(_POLL_SECONDS)


def _tail(log: Path) -> str:
    lines = log.read_text(encoding="utf-8", errors="replace").strip().splitlines()
    return " / ".join(lines[-_LOG_TAIL_LINES:]) or "没有输出"
