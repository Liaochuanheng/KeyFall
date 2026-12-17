"""命令行入口。"""

from __future__ import annotations

import os
import sys
from pathlib import Path


def _attach_stderr() -> None:
    # 窗口程序没有控制台，sys.stderr 是 None，music21 往里写东西会直接抛异常
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def main() -> int:
    _attach_stderr()

    from PySide6.QtWidgets import QApplication

    from keyfall.gui.main_window import MainWindow

    app = QApplication(sys.argv)
    if len(sys.argv) == 4 and sys.argv[1] == "--render":
        return _render(Path(sys.argv[2]), Path(sys.argv[3]))
    window = MainWindow()
    window.show()
    if len(sys.argv) > 1:
        paths = [Path(p) for p in sys.argv[1:] if Path(p).is_file()]
        if paths:
            window.open_paths(paths)
    return app.exec()


def _render(source: Path, output: Path) -> int:
    """Noninteractive project export for batch use. Never replace an existing file."""
    from keyfall.audio.library import find_soundfont
    from keyfall.audio.sampler import Sampler
    from keyfall.audio.sf2 import SoundFont
    from keyfall.gui.render.encode import export_video
    from keyfall.gui.theme import fonts
    from keyfall.io.project import load_project

    if output.exists() or output.suffix.lower() != ".mp4":
        return 2
    try:
        fonts()
        project = load_project(source)
        path = find_soundfont()
        sampler = Sampler(SoundFont(path)) if path and project.track.mode != "source" else None
        export_video(
            project.score,
            output,
            sampler,
            track=project.track,
            style=project.style,
            fps=60,
            lead=1.5,
        )
        return 0
    except Exception as exc:
        print(exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
