"""大模型复核测试：用假的 HTTP 回调，不连真服务。"""

from __future__ import annotations

import base64
import io
import json
import urllib.error
from pathlib import Path

import pytest
from PIL import Image

from keyfall.ai import Review, ReviewCancelled, Reviewer, ReviewError, find_anchor
from keyfall.model import Hand, Note, Score, TimeSignature
from keyfall.validate import Issue


def _image(tmp_path: Path) -> Path:
    path = tmp_path / "sheet.png"
    Image.new("RGB", (800, 600), "#ffffff").save(path)
    return path


def _issue(tmp_path: Path) -> Issue:
    note = Note(72, 0, 320, Hand.RIGHT, imgpos=(400.0, 300.0))
    return Issue(
        kind="rhythm",
        severity="warning",
        message="右手 C5 时值 320 不在十六分音符网格上",
        tick=0,
        notes=(note,),
    )


def _reply(content: str) -> dict:
    return {"choices": [{"message": {"content": content}}]}


def test_review_parses_the_verdict(tmp_path: Path):
    seen: list[dict] = []

    def post(url: str, payload: dict) -> dict:
        seen.append(payload)
        return _reply('{"verdict": "wrong", "suggestion": "这里应该是一个八分音符"}')

    review = Reviewer(model="qwen-test", post=post).review(_issue(tmp_path), _image(tmp_path))

    assert isinstance(review, Review)
    assert review.verdict == "wrong"
    assert review.suggestion == "这里应该是一个八分音符"
    assert review.model == "qwen-test"
    assert len(seen) == 1


def test_the_crop_is_sent_as_a_png_data_url(tmp_path: Path):
    captured: list[dict] = []

    def post(url: str, payload: dict) -> dict:
        captured.append(payload)
        return _reply('{"verdict": "ok", "suggestion": ""}')

    Reviewer(post=post).review(_issue(tmp_path), _image(tmp_path))

    url = captured[0]["messages"][0]["content"][1]["image_url"]["url"]
    assert url.startswith("data:image/png;base64,")
    raw = base64.b64decode(url.split(",", 1)[1])
    assert Image.open(io.BytesIO(raw)).size == (480, 320)


def test_the_prompt_carries_the_issue_and_the_note(tmp_path: Path):
    captured: list[dict] = []

    def post(url: str, payload: dict) -> dict:
        captured.append(payload)
        return _reply('{"verdict": "ok", "suggestion": ""}')

    Reviewer(post=post).review(_issue(tmp_path), _image(tmp_path))

    text = captured[0]["messages"][0]["content"][0]["text"]
    assert "时值 320" in text
    assert "不在十六分音符网格上" in text


def test_the_prompt_explains_the_tick_unit(tmp_path: Path):
    captured: list[dict] = []

    def post(url: str, payload: dict) -> dict:
        captured.append(payload)
        return _reply('{"verdict": "ok", "suggestion": ""}')

    Reviewer(post=post).review(_issue(tmp_path), _image(tmp_path), divisions=960)

    text = captured[0]["messages"][0]["content"][0]["text"]
    assert "一个四分音符是 960 tick" in text
    assert "时值 320（1/3 个四分音符）" in text


def test_answer_that_is_not_json_becomes_unsure(tmp_path: Path):
    review = Reviewer(post=lambda url, payload: _reply("我看不清这一块")).review(
        _issue(tmp_path), _image(tmp_path)
    )

    assert review.verdict == "unsure"
    assert review.suggestion == "我看不清这一块"


def test_unknown_verdict_becomes_unsure(tmp_path: Path):
    review = Reviewer(post=lambda url, payload: _reply('{"verdict": "maybe"}')).review(
        _issue(tmp_path), _image(tmp_path)
    )

    assert review.verdict == "unsure"


def test_missing_choices_is_an_error(tmp_path: Path):
    with pytest.raises(ReviewError, match="格式不对"):
        Reviewer(post=lambda url, payload: {}).review(_issue(tmp_path), _image(tmp_path))


def test_issue_without_a_position_cannot_be_reviewed(tmp_path: Path):
    issue = Issue(kind="measure", severity="warning", message="第 1 小节右手缺 2 拍", tick=960)

    with pytest.raises(ReviewError, match="没有位置"):
        Reviewer(post=lambda url, payload: _reply("{}")).review(issue, _image(tmp_path))


def test_cancelling_before_the_call_stops_it(tmp_path: Path):
    def post(url: str, payload: dict) -> dict:
        raise AssertionError("不该发出请求")

    with pytest.raises(ReviewCancelled):
        Reviewer(post=post).review(_issue(tmp_path), _image(tmp_path), cancelled=lambda: True)


def test_environment_overrides_model_and_base_url(monkeypatch, tmp_path: Path):
    monkeypatch.setenv("KEYFALL_AI_MODEL", "qwen-local")
    monkeypatch.setenv("KEYFALL_AI_BASE_URL", "http://127.0.0.1:8000/v1")
    captured: list[str] = []

    def post(url: str, payload: dict) -> dict:
        captured.append(url)
        return _reply('{"verdict": "ok", "suggestion": ""}')

    reviewer = Reviewer(post=post)
    reviewer.review(_issue(tmp_path), _image(tmp_path))

    assert reviewer.model == "qwen-local"
    assert captured == ["http://127.0.0.1:8000/v1/chat/completions"]


def test_payload_is_json_serialisable(tmp_path: Path):
    captured: list[dict] = []

    def post(url: str, payload: dict) -> dict:
        captured.append(payload)
        return _reply('{"verdict": "ok", "suggestion": ""}')

    Reviewer(post=post).review(_issue(tmp_path), _image(tmp_path))

    json.dumps(captured[0])


def test_thinking_is_switched_off(tmp_path: Path):
    captured: list[dict] = []

    def post(url: str, payload: dict) -> dict:
        captured.append(payload)
        return _reply('{"verdict": "ok", "suggestion": ""}')

    Reviewer(post=post).review(_issue(tmp_path), _image(tmp_path))

    assert captured[0]["reasoning_effort"] == "none"


def test_a_backend_that_rejects_reasoning_effort_is_retried_without_it(monkeypatch, tmp_path: Path):
    sent: list[dict] = []

    class _Response:
        def __init__(self, body: dict) -> None:
            self._body = json.dumps(body).encode("utf-8")

        def read(self) -> bytes:
            return self._body

        def __enter__(self) -> _Response:
            return self

        def __exit__(self, *_: object) -> None:
            return None

    def urlopen(request, timeout=None):
        sent.append(json.loads(request.data.decode("utf-8")))
        if len(sent) == 1:
            raise urllib.error.HTTPError(
                request.full_url, 400, "Bad Request", {}, io.BytesIO(b"unsupported")
            )
        return _Response(_reply('{"verdict": "wrong", "suggestion": "应该是八分音符"}'))

    monkeypatch.setattr("keyfall.ai.review.urllib.request.urlopen", urlopen)

    review = Reviewer(model="vllm-test").review(_issue(tmp_path), _image(tmp_path))

    assert review.verdict == "wrong"
    assert sent[0]["reasoning_effort"] == "none"
    assert "reasoning_effort" not in sent[1]


def test_score_and_issue_stay_untouched(tmp_path: Path):
    score = Score(divisions=480)
    score.time_signatures.append(TimeSignature(0, 4, 4))
    note = score.add(Note(72, 0, 320, Hand.RIGHT, imgpos=(400.0, 300.0)))
    issue = Issue(kind="rhythm", severity="warning", message="时值可疑", tick=0, notes=(note,))

    Reviewer(post=lambda url, payload: _reply('{"verdict": "ok", "suggestion": ""}')).review(
        issue, _image(tmp_path)
    )

    assert (note.pitch, note.start, note.duration) == (72, 0, 320)


def test_find_anchor_prefers_the_issue_note():
    note = Note(72, 0, 320, Hand.RIGHT, imgpos=(10.0, 20.0))
    issue = Issue(kind="rhythm", severity="warning", message="时值可疑", tick=0, notes=(note,))

    assert find_anchor(issue, [note]) is note


def test_find_anchor_falls_back_to_the_nearest_note():
    near = Note(60, 960, 480, Hand.RIGHT, imgpos=(10.0, 20.0))
    far = Note(62, 0, 480, Hand.RIGHT, imgpos=(30.0, 40.0))
    issue = Issue(kind="measure", severity="warning", message="第 1 小节缺拍", tick=1000)

    assert find_anchor(issue, [far, near]) is near


def test_find_anchor_gives_up_without_positions():
    issue = Issue(kind="measure", severity="warning", message="第 1 小节缺拍", tick=0)

    assert find_anchor(issue, [Note(60, 0, 480, Hand.RIGHT)]) is None


def test_defaults_point_at_a_local_ollama(monkeypatch):
    for name in ("KEYFALL_AI_MODEL", "KEYFALL_AI_BASE_URL", "KEYFALL_AI_KEY"):
        monkeypatch.delenv(name, raising=False)

    reviewer = Reviewer()

    assert reviewer.model == "qwen3.8:27b"
    assert reviewer.base_url == "http://localhost:11434/v1"
