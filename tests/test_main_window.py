"""主窗口接线测试：识别完成后，原图、卷帘和状态栏要连成一条线。"""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("PySide6")

from PySide6.QtCore import QEvent, QMimeData, QPoint, QPointF, QSettings, Qt, QThreadPool, QUrl
from PySide6.QtGui import QColor, QDragEnterEvent, QDropEvent, QImage, QMouseEvent
from PySide6.QtWidgets import QApplication, QFileDialog, QMessageBox

from keyfall.ai import Review
from keyfall.gui import main_window as main_window_module
from keyfall.gui.main_window import MainWindow
from keyfall.model import Hand, Note, Score, TimeSignature
from keyfall.omr import OmrCancelled, OmrError, Recognition


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


def _sheet(tmp_path: Path) -> Path:
    image = QImage(400, 300, QImage.Format.Format_RGB32)
    image.fill(QColor("#e9e2d0"))
    path = tmp_path / "sheet.png"
    assert image.save(str(path))
    return path


def _score() -> Score:
    score = Score(divisions=480)
    score.add(Note(72, 0, 480, Hand.RIGHT, imgpos=(120.0, 90.0)))
    score.add(Note(48, 0, 480, Hand.LEFT, imgpos=(260.0, 90.0)))
    score.sort()
    return score


class FakeEngine:
    name = "fake"

    def __init__(self, outcome: Recognition | Exception) -> None:
        self._outcome = outcome

    def recognise(self, image: Path, *, cancelled=None) -> Recognition:
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


def _open_window() -> MainWindow:
    widget = MainWindow()
    widget.show()
    QApplication.processEvents()
    return widget


@pytest.fixture
def window(app, monkeypatch, tmp_path):
    monkeypatch.setattr("keyfall.gui.transport.find_soundfont", lambda: None)
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    return _open_window()


def _recognise(window: MainWindow, monkeypatch, tmp_path: Path, outcome) -> None:
    sheet = _sheet(tmp_path)
    monkeypatch.setattr(main_window_module, "HomrEngine", lambda: FakeEngine(outcome))
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(sheet), ""))

    window._open_image()
    QThreadPool.globalInstance().waitForDone(5000)
    QApplication.processEvents()


def _press(view, point: QPoint) -> None:
    event = QMouseEvent(
        QEvent.Type.MouseButtonPress,
        QPointF(point),
        QPointF(point),
        Qt.MouseButton.LeftButton,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )
    QApplication.sendEvent(view.viewport(), event)


def test_recognition_loads_the_score_and_marks_the_image(window, monkeypatch, tmp_path):
    outcome = Recognition(score=_score(), image=_sheet(tmp_path))

    _recognise(window, monkeypatch, tmp_path, outcome)

    assert window._job is None
    assert [note.pitch for note in window._editor.score.notes] == [48, 72]
    assert window._image._notes == window._editor.score.notes
    assert "识别完成：2 个音符，2 个标在原图上" in window.statusBar().currentMessage()


def test_clicking_a_marker_selects_the_note_in_the_roll(window, monkeypatch, tmp_path):
    _recognise(window, monkeypatch, tmp_path, Recognition(score=_score(), image=_sheet(tmp_path)))
    right = next(note for note in window._editor.score.notes if note.pitch == 72)

    _press(window._image, window._image._to_viewport(right.imgpos))
    QApplication.processEvents()

    assert window._roll.selected_notes == [right]
    assert window._image._selected == [right]
    assert "选中 1" in window.statusBar().currentMessage()


def test_selecting_in_the_roll_marks_the_image(window, monkeypatch, tmp_path):
    _recognise(window, monkeypatch, tmp_path, Recognition(score=_score(), image=_sheet(tmp_path)))
    left = next(note for note in window._editor.score.notes if note.pitch == 48)

    window._roll.select([left])

    assert window._image._selected == [left]


def test_failed_recognition_explains_why(window, monkeypatch, tmp_path):
    seen: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: seen.append(args[-1]))
    before = window._editor.score

    _recognise(window, monkeypatch, tmp_path, OmrError("没有找到 uvx，请先安装 uv"))

    assert seen == ["没有找到 uvx，请先安装 uv"]
    assert window._editor.score is before
    assert window._job is None


def test_cancelled_recognition_keeps_the_current_score(window, monkeypatch, tmp_path):
    before = window._editor.score

    _recognise(window, monkeypatch, tmp_path, OmrCancelled("识别已取消"))

    assert window._editor.score is before
    assert "已取消" in window.statusBar().currentMessage()


def _drag_mime(path: Path) -> QMimeData:
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(path))])
    return mime


def _drag_enter(mime: QMimeData) -> QDragEnterEvent:
    return QDragEnterEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )


def _drop(mime: QMimeData) -> QDropEvent:
    return QDropEvent(
        QPointF(10, 10),
        Qt.DropAction.CopyAction,
        mime,
        Qt.MouseButton.LeftButton,
        Qt.KeyboardModifier.NoModifier,
    )


def test_dropping_an_image_recognises_it(window, monkeypatch, tmp_path):
    sheet = _sheet(tmp_path)
    outcome = Recognition(score=_score(), image=sheet)
    monkeypatch.setattr(main_window_module, "HomrEngine", lambda: FakeEngine(outcome))
    mime = _drag_mime(sheet)
    enter = _drag_enter(mime)

    # 鼠标停在卷帘上时，事件先落在卷帘的视口，再往上传到主窗口
    QApplication.sendEvent(window._roll.viewport(), enter)
    QApplication.sendEvent(window, _drop(mime))
    QThreadPool.globalInstance().waitForDone(5000)
    QApplication.processEvents()

    assert enter.isAccepted()
    assert [note.pitch for note in window._editor.score.notes] == [48, 72]


def test_dropping_something_else_is_ignored(window, tmp_path):
    other = tmp_path / "notes.txt"
    other.write_text("x", encoding="utf-8")
    mime = _drag_mime(other)
    enter = _drag_enter(mime)

    QApplication.sendEvent(window, enter)
    QApplication.sendEvent(window, _drop(mime))
    QApplication.processEvents()

    assert not enter.isAccepted()
    assert window._job is None


def _suspect_score() -> Score:
    """右手两个 C5 叠在一起，左手撑满一小节。"""
    score = Score(divisions=480)
    score.time_signatures.append(TimeSignature(0, 4, 4))
    score.add(Note(72, 0, 480, Hand.RIGHT, imgpos=(120.0, 90.0)))
    score.add(Note(72, 240, 480, Hand.RIGHT, imgpos=(160.0, 90.0)))
    score.add(Note(48, 0, 1920, Hand.LEFT, imgpos=(260.0, 200.0)))
    score.sort()
    return score


class FakeReviewer:
    def __init__(self) -> None:
        self.seen: list[str] = []

    def review(self, issue, image, *, anchor=None, cancelled=None, divisions=None):
        self.seen.append(issue.kind)
        return Review(issue=issue, verdict="wrong", suggestion="这里该是八分音符", model="fake")


def test_suspicious_notes_are_listed_and_marked(window, monkeypatch, tmp_path):
    _recognise(
        window, monkeypatch, tmp_path, Recognition(score=_suspect_score(), image=_sheet(tmp_path))
    )

    assert [issue.kind for issue in window._issues] == ["clash", "measure"]
    assert window._issue_list.count() == 2
    assert "重叠" in window._issue_list.item(0).text()
    assert len(window._image._suspects) == 2
    assert "可疑 2" in window.statusBar().currentMessage()


def test_choosing_an_issue_selects_its_notes(window, monkeypatch, tmp_path):
    _recognise(
        window, monkeypatch, tmp_path, Recognition(score=_suspect_score(), image=_sheet(tmp_path))
    )

    window._issue_list.setCurrentRow(0)

    assert len(window._roll.selected_notes) == 2


def test_review_fills_in_the_verdicts(window, monkeypatch, tmp_path):
    _recognise(
        window, monkeypatch, tmp_path, Recognition(score=_suspect_score(), image=_sheet(tmp_path))
    )
    reviewer = FakeReviewer()
    monkeypatch.setattr(main_window_module, "Reviewer", lambda: reviewer)

    window._review_issues()
    QThreadPool.globalInstance().waitForDone(5000)
    QApplication.processEvents()

    assert reviewer.seen == ["clash", "measure"]
    assert "模型认为错了" in window._issue_list.item(0).text()
    assert "这里该是八分音符" in window._issue_list.item(1).text()
    assert "复核完成：2 条里有 2 条模型认为识别错了" in window.statusBar().currentMessage()
    assert window._job is None


def test_about_shows_the_homr_notices(window, monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(QMessageBox, "about", lambda *args: seen.append(args[-1]))

    window._show_about()

    assert "Uses homr (https://github.com/liebharc/homr), licensed under AGPL-3.0" in seen[0]
    assert "licensed under CC BY-SA 4.0" in seen[0]


def test_the_window_is_called_keyfall(window):
    assert window.windowTitle() == "KeyFall"


def _answer(monkeypatch, text: str, seen: list[QMessageBox]) -> None:
    def fake_exec(box: QMessageBox) -> int:
        seen.append(box)
        return 0

    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    monkeypatch.setattr(
        QMessageBox,
        "clickedButton",
        lambda self: next(button for button in self.buttons() if button.text() == text),
    )


def test_the_announcement_greets_the_first_launch(window, monkeypatch):
    seen: list[QMessageBox] = []
    _answer(monkeypatch, "我知道了", seen)

    _open_window()

    assert len(seen) == 1
    assert seen[0].windowTitle() == "公告"
    assert "欢迎使用 KeyFall" in seen[0].text()
    assert "GitHub 提交 Issue" in seen[0].text()
    assert [button.text() for button in seen[0].buttons()] == ["我知道了", "不再提醒"]


def test_never_remind_me_stops_the_announcement(window, monkeypatch):
    seen: list[QMessageBox] = []
    _answer(monkeypatch, "不再提醒", seen)

    _open_window()
    _open_window()

    assert len(seen) == 1


def test_i_know_keeps_the_announcement(window, monkeypatch):
    seen: list[QMessageBox] = []
    _answer(monkeypatch, "我知道了", seen)

    _open_window()
    _open_window()

    assert len(seen) == 2


def test_review_without_an_image_is_refused(window, monkeypatch):
    seen: list[str] = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *args: seen.append(args[-1]))
    window._load(_suspect_score())

    window._review_issues()

    assert seen == ["复核要看原图，先打开一张谱图"]
