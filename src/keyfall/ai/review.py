"""大模型复核：把可疑区域从原图上裁下来，交给本机的 OpenAI 兼容接口。

默认指向 Ollama（http://localhost:11434/v1），换成 vLLM 或别的服务只需要改地址。
接口地址、模型名、密钥都可以用环境变量覆盖，密钥不写进仓库。
"""

from __future__ import annotations

import base64
import io
import json
import os
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from PIL import Image, ImageDraw

from keyfall.model.score import DEFAULT_DIVISIONS, Note
from keyfall.validate.rules import Issue

DEFAULT_BASE_URL = "http://localhost:11434/v1"
DEFAULT_MODEL = "qwen3.8:27b"
DEFAULT_TIMEOUT = 120.0
CROP_WIDTH = 480
CROP_HEIGHT = 320
_RING_RADIUS = 26
_VERDICTS = ("ok", "wrong", "unsure")
_REJECTED_REQUEST_CODES = (400, 422)
_DENOMINATOR_LIMIT = 12

_PROMPT = """你是乐谱校对助手。下面这张图是五线谱的一块局部，圆圈标出的是需要核对的音符。

识别结果：{notes}
可疑之处：{message}

起点和时值都以 tick 计，一个四分音符是 {divisions} tick。

请只根据图片判断识别结果是否正确，用 JSON 回答，不要输出别的内容：
{{"verdict": "ok" 或 "wrong" 或 "unsure", "suggestion": "一句话说明理由或改法"}}"""


class ReviewError(RuntimeError):
    """复核失败。"""


class ReviewCancelled(ReviewError):
    """用户取消了复核。"""


@dataclass(frozen=True)
class Review:
    issue: Issue
    verdict: str
    suggestion: str
    model: str


class Reviewer:
    def __init__(
        self,
        *,
        model: str | None = None,
        base_url: str | None = None,
        api_key: str | None = None,
        timeout: float = DEFAULT_TIMEOUT,
        post: Callable[[str, dict], dict] | None = None,
    ) -> None:
        self.model = model or os.environ.get("KEYFALL_AI_MODEL") or DEFAULT_MODEL
        self.base_url = base_url or os.environ.get("KEYFALL_AI_BASE_URL") or DEFAULT_BASE_URL
        self._api_key = api_key or os.environ.get("KEYFALL_AI_KEY") or "keyfall"
        self._timeout = timeout
        self._post = post or self._request

    def review(
        self,
        issue: Issue,
        image: Path,
        *,
        anchor: Note | None = None,
        cancelled: Callable[[], bool] | None = None,
        divisions: int = DEFAULT_DIVISIONS,
    ) -> Review:
        """就一条问题问模型。``anchor`` 是原图上用来定位的音符，默认取问题自带的第一个。"""
        note = anchor or (issue.notes[0] if issue.notes else None)
        if note is None or note.imgpos is None:
            raise ReviewError("这条问题在原图上没有位置，无法复核")
        if cancelled is not None and cancelled():
            raise ReviewCancelled("复核已取消")

        crop = _crop(image, note.imgpos)
        prompt = _PROMPT.format(
            notes=_describe(issue, divisions), message=issue.message, divisions=divisions
        )
        payload = {
            "model": self.model,
            "temperature": 0,
            "reasoning_effort": "none",
            "messages": [
                {
                    "role": "user",
                    "content": [
                        {"type": "text", "text": prompt},
                        {"type": "image_url", "image_url": {"url": _data_url(crop)}},
                    ],
                }
            ],
        }
        data = self._post(f"{self.base_url}/chat/completions", payload)
        if cancelled is not None and cancelled():
            raise ReviewCancelled("复核已取消")
        content = _content(data)
        verdict, suggestion = _parse(content)
        return Review(issue=issue, verdict=verdict, suggestion=suggestion, model=self.model)

    def _request(self, url: str, payload: dict) -> dict:
        try:
            try:
                return self._send(url, payload)
            except urllib.error.HTTPError as error:
                if error.code not in _REJECTED_REQUEST_CODES:
                    raise
                if "reasoning_effort" not in payload:
                    raise
                error.close()
                # vLLM 这类后端不认 reasoning_effort，会直接回 400；去掉它再试一次
                fallback = {**payload}
                fallback.pop("reasoning_effort")
                return self._send(url, fallback)
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")[:300]
            raise ReviewError(f"模型服务返回 {error.code}：{detail}") from error
        except urllib.error.URLError as error:
            raise ReviewError(
                f"连不上模型服务（{self.base_url}），确认 Ollama 或 vLLM 已经启动：{error.reason}"
            ) from error
        except json.JSONDecodeError as error:
            raise ReviewError("模型服务返回的不是 JSON") from error

    def _send(self, url: str, payload: dict) -> dict:
        request = urllib.request.Request(
            url,
            data=json.dumps(payload).encode("utf-8"),
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._api_key}",
            },
        )
        with urllib.request.urlopen(request, timeout=self._timeout) as response:
            return json.loads(response.read().decode("utf-8"))


def find_anchor(issue: Issue, notes: Iterable[Note]) -> Note | None:
    """找出用来在原图上定位这条问题的音符。

    问题自带音符就用第一个有坐标的；小节缺口这类不带音符的问题，取离缺口最近的音符。
    """
    for note in issue.notes:
        if note.imgpos is not None:
            return note
    positioned = [note for note in notes if note.imgpos is not None]
    if not positioned:
        return None
    return min(positioned, key=lambda note: abs(note.start - issue.tick))


def _describe(issue: Issue, divisions: int) -> str:
    if not issue.notes:
        return "（没有具体音符）"
    parts = []
    for note in issue.notes:
        hand = "右手" if note.hand.value == "right" else "左手"
        length = Fraction(note.duration, divisions).limit_denominator(_DENOMINATOR_LIMIT)
        parts.append(
            f"{hand} {note.pitch}，起点 {note.start}，时值 {note.duration}（{length} 个四分音符）"
        )
    return "；".join(parts)


def _crop(image: Path, centre: tuple[float, float]) -> bytes:
    with Image.open(image) as source:
        source = source.convert("RGB")
        left = _clamp(centre[0] - CROP_WIDTH / 2, source.width - CROP_WIDTH)
        top = _clamp(centre[1] - CROP_HEIGHT / 2, source.height - CROP_HEIGHT)
        box = (
            left,
            top,
            min(left + CROP_WIDTH, source.width),
            min(top + CROP_HEIGHT, source.height),
        )
        crop = source.crop(box)
    draw = ImageDraw.Draw(crop)
    x, y = centre[0] - left, centre[1] - top
    draw.ellipse(
        (x - _RING_RADIUS, y - _RING_RADIUS, x + _RING_RADIUS, y + _RING_RADIUS),
        outline=(255, 60, 60),
        width=3,
    )
    buffer = io.BytesIO()
    crop.save(buffer, format="PNG")
    return buffer.getvalue()


def _clamp(value: float, limit: int) -> int:
    return int(min(max(value, 0), max(limit, 0)))


def _data_url(png: bytes) -> str:
    return f"data:image/png;base64,{base64.b64encode(png).decode('ascii')}"


def _content(data: dict) -> str:
    try:
        return data["choices"][0]["message"]["content"]
    except (KeyError, IndexError, TypeError) as error:
        raise ReviewError("模型返回的格式不对，缺少 choices[0].message.content") from error


def _parse(content: str) -> tuple[str, str]:
    """模型不一定严格输出 JSON，取第一个对象，取不到就当它没看懂。"""
    start = content.find("{")
    end = content.rfind("}")
    if start < 0 or end <= start:
        return "unsure", content.strip()[:200]
    try:
        data = json.loads(content[start : end + 1])
    except json.JSONDecodeError:
        return "unsure", content.strip()[:200]
    verdict = str(data.get("verdict", "unsure")).lower()
    if verdict not in _VERDICTS:
        verdict = "unsure"
    return verdict, str(data.get("suggestion", "")).strip()[:200]
