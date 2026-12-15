"""入口测试：打包成窗口程序后没有控制台，标准错误也要能用。"""

from __future__ import annotations

import sys

from keyfall.app import _attach_stderr


def test_a_windowed_process_gets_a_usable_stderr(monkeypatch):
    monkeypatch.setattr(sys, "stderr", None)

    _attach_stderr()
    sys.stderr.write("不会崩")
    sys.stderr.close()
