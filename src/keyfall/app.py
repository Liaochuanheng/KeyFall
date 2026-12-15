"""命令行入口。"""

from __future__ import annotations

import os
import sys


def _attach_stderr() -> None:
    # 窗口程序没有控制台，sys.stderr 是 None，music21 往里写东西会直接抛异常
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")


def main() -> int:
    _attach_stderr()

    from PySide6.QtWidgets import QApplication

    from keyfall.gui.main_window import MainWindow

    app = QApplication(sys.argv)
    window = MainWindow()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())
