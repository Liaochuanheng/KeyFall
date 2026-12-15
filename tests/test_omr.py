"""识别层测试：用假的 homr 可执行文件，不联网也不下载模型。"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest

from keyfall.model import Hand, Note, Score
from keyfall.omr import HomrEngine, OmrCancelled, OmrError
from keyfall.omr import homr as homr_module
from keyfall.omr.positions import NotePosition, attach_positions, read_positions

# homr 的输出形状：一个 part、两行谱表、靠 <backup> 回退、和弦用 <chord/>，
# 位置写成每个 <note> 末尾的注释。
HOMR_OUTPUT = """<?xml version="1.0" encoding="UTF-8"?>
<score-partwise version="4.0">
  <part-list>
    <score-part id="P1"><part-name>Piano</part-name></score-part>
  </part-list>
  <part id="P1">
    <measure number="1">
      <attributes>
        <divisions>24</divisions>
        <key><fifths>0</fifths></key>
        <time><beats>4</beats><beat-type>4</beat-type></time>
        <staves>2</staves>
      </attributes>
      <note>
        <pitch><step>C</step><octave>5</octave></pitch>
        <duration>24</duration>
        <voice>1</voice>
        <type>quarter</type>
        <staff>1</staff>
        <!-- imgpos: 100.5, 200.25 -->
      </note>
      <note>
        <pitch><step>D</step><octave>5</octave></pitch>
        <duration>24</duration>
        <voice>1</voice>
        <type>quarter</type>
        <staff>1</staff>
        <!-- imgpos: 140, 200 -->
      </note>
      <note>
        <rest/>
        <duration>48</duration>
        <voice>1</voice>
        <type>half</type>
        <staff>1</staff>
        <!-- imgpos: 999, 999 -->
      </note>
      <backup><duration>96</duration></backup>
      <note>
        <pitch><step>C</step><octave>3</octave></pitch>
        <duration>96</duration>
        <voice>2</voice>
        <type>half</type>
        <staff>2</staff>
        <!-- imgpos: 100, 400 -->
      </note>
    </measure>
    <measure number="2">
      <attributes>
        <time><beats>3</beats><beat-type>4</beat-type></time>
      </attributes>
      <note>
        <pitch><step>E</step><octave>5</octave></pitch>
        <duration>72</duration>
        <voice>1</voice>
        <type>half</type>
        <staff>1</staff>
        <!-- imgpos: 300, 200 -->
      </note>
      <note>
        <chord/>
        <pitch><step>G</step><octave>5</octave></pitch>
        <duration>72</duration>
        <voice>1</voice>
        <type>half</type>
        <staff>1</staff>
        <!-- imgpos: 300, 180 -->
      </note>
    </measure>
  </part>
</score-partwise>
"""

_SUCCESS = (
    "import pathlib, sys\n"
    "pathlib.Path(sys.argv[1]).with_suffix('.musicxml')"
    f".write_text({HOMR_OUTPUT!r}, encoding='utf-8')\n"
)
_FAILING = "import sys\nprint('模型加载失败', file=sys.stderr)\nsys.exit(3)\n"
_SILENT = "import sys\n"
_SLOW = "import time\ntime.sleep(30)\n"


def _engine(tmp_path: Path, body: str) -> HomrEngine:
    script = tmp_path / "fake_homr.py"
    script.write_text(body, encoding="utf-8")
    return HomrEngine(command=[sys.executable, str(script)])


def _image(tmp_path: Path, name: str = "sheet.png") -> Path:
    image = tmp_path / name
    image.write_bytes(b"not a real image, the fake homr never looks at it")
    return image


def test_read_positions_follows_backup_and_chords(tmp_path: Path):
    path = tmp_path / "homr.musicxml"
    path.write_text(HOMR_OUTPUT, encoding="utf-8")

    assert read_positions(path) == [
        NotePosition(0, 1, 72, 0, 100.5, 200.25),
        NotePosition(0, 1, 74, 480, 140.0, 200.0),
        NotePosition(0, 2, 48, 0, 100.0, 400.0),
        NotePosition(0, 1, 76, 1920, 300.0, 200.0),
        NotePosition(0, 1, 79, 1920, 300.0, 180.0),
    ]


def test_attach_positions_matches_hand_pitch_and_onset():
    score = Score(divisions=480)
    right = score.add(Note(72, 0, 480, Hand.RIGHT))
    left = score.add(Note(48, 0, 1920, Hand.LEFT))
    unmatched = score.add(Note(72, 960, 480, Hand.RIGHT))
    positions = [
        NotePosition(0, 1, 72, 0, 100.5, 200.25),
        NotePosition(0, 2, 48, 0, 100.0, 400.0),
    ]

    assert attach_positions(score, positions) == 2
    assert right.imgpos == (100.5, 200.25)
    assert left.imgpos == (100.0, 400.0)
    assert unmatched.imgpos is None


def test_attach_positions_consumes_repeats_in_order():
    score = Score(divisions=480)
    first = score.add(Note(60, 0, 480, Hand.RIGHT))
    second = score.add(Note(60, 0, 480, Hand.RIGHT))
    positions = [
        NotePosition(0, 1, 60, 0, 10.0, 20.0),
        NotePosition(0, 1, 60, 0, 30.0, 40.0),
    ]

    assert attach_positions(score, positions) == 2
    assert first.imgpos == (10.0, 20.0)
    assert second.imgpos == (30.0, 40.0)


def test_recognise_loads_the_score_with_positions(tmp_path: Path):
    image = _image(tmp_path)

    result = _engine(tmp_path, _SUCCESS).recognise(image)

    assert result.image == image
    by_pitch = {note.pitch: note for note in result.score.notes if note.pitch is not None}
    assert by_pitch[72].hand is Hand.RIGHT
    assert by_pitch[48].hand is Hand.LEFT
    assert by_pitch[72].imgpos == (100.5, 200.25)
    assert by_pitch[79].imgpos == (300.0, 180.0)
    assert all(note.imgpos is not None for note in by_pitch.values())


def test_recognise_leaves_the_user_folder_alone(tmp_path: Path):
    image = _image(tmp_path)

    _engine(tmp_path, _SUCCESS).recognise(image)

    assert sorted(path.name for path in tmp_path.iterdir()) == ["fake_homr.py", "sheet.png"]


def test_unsupported_image_is_rejected(tmp_path: Path):
    image = _image(tmp_path, "sheet.pdf")

    with pytest.raises(OmrError, match="JPG"):
        _engine(tmp_path, _SUCCESS).recognise(image)


def test_missing_command_points_at_uv(tmp_path: Path):
    with pytest.raises(OmrError, match="请先安装 uv"):
        HomrEngine(command=["keyfall-没有这个命令"]).recognise(_image(tmp_path))


def test_the_bundled_uvx_is_used_when_present(monkeypatch, tmp_path: Path):
    bundled = tmp_path / "uv" / "uvx.exe"
    bundled.parent.mkdir()
    bundled.write_bytes(b"")
    monkeypatch.setattr(homr_module, "assets_dir", lambda: tmp_path)

    assert homr_module.default_command() == (
        str(bundled),
        "--python",
        "3.12",
        "--from",
        "homr[cpu]",
        "homr",
    )


def test_without_a_bundled_uvx_the_one_on_path_is_used(monkeypatch, tmp_path: Path):
    monkeypatch.setattr(homr_module, "assets_dir", lambda: tmp_path)

    assert homr_module.default_command() == (
        "uvx",
        "--python",
        "3.12",
        "--from",
        "homr[cpu]",
        "homr",
    )


def test_failure_reports_the_log_tail(tmp_path: Path):
    with pytest.raises(OmrError, match="模型加载失败"):
        _engine(tmp_path, _FAILING).recognise(_image(tmp_path))


def test_missing_output_is_an_error(tmp_path: Path):
    with pytest.raises(OmrError, match="没有输出"):
        _engine(tmp_path, _SILENT).recognise(_image(tmp_path))


def test_cancelling_stops_the_subprocess(tmp_path: Path):
    with pytest.raises(OmrCancelled):
        _engine(tmp_path, _SLOW).recognise(_image(tmp_path), cancelled=lambda: True)
