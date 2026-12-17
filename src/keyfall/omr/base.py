"""识别层接口。引擎可替换，界面只认这一层。"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Protocol

from keyfall.model.score import Score


class OmrError(RuntimeError):
    """识别失败。"""


class OmrCancelled(OmrError):
    """用户取消了识别。"""


@dataclass(frozen=True)
class Recognition:
    score: Score
    image: Path
    pages: tuple[Path, ...] = ()


class OmrEngine(Protocol):
    name: str

    def recognise(
        self, image: Path, *, cancelled: Callable[[], bool] | None = None
    ) -> Recognition: ...
