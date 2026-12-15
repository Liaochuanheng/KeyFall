"""主窗口：菜单 + 左原图 + 右卷帘/瀑布流 + 播放条 + 状态栏。"""

from __future__ import annotations

import copy
from pathlib import Path

from PySide6.QtCore import (
    QMimeData,
    QObject,
    QRunnable,
    QSettings,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import QAction, QActionGroup, QDragEnterEvent, QDropEvent, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QSplitter,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from keyfall import __version__
from keyfall.ai import Review, ReviewCancelled, Reviewer, find_anchor
from keyfall.audio.sampler import Sampler
from keyfall.demo import demo_score
from keyfall.gui.image_view import ScoreImageView
from keyfall.gui.piano_roll import PianoRoll
from keyfall.gui.render.encode import ExportCancelled, export_video
from keyfall.gui.transport import PlaybackController
from keyfall.gui.waterfall_view import WaterfallView
from keyfall.io import load_midi, load_musicxml
from keyfall.model.edit import Editor
from keyfall.model.score import Score
from keyfall.omr import HomrEngine, OmrCancelled, OmrEngine, Recognition
from keyfall.omr.homr import SUPPORTED_SUFFIXES
from keyfall.resources import assets_dir
from keyfall.validate import Issue, validate

_ABOUT_TEXT = (
    f"KeyFall {__version__}\n\n"
    "Uses homr (https://github.com/liebharc/homr), licensed under AGPL-3.0\n\n"
    "homr model weights by the homr contributors, https://github.com/liebharc/homr,\n"
    "licensed under CC BY-SA 4.0"
)

_ANNOUNCEMENT_TITLE = "公告"
_ANNOUNCEMENT_TEXT = (
    "欢迎使用 KeyFall\n\n"
    "KeyFall 目前刚开源，功能还在持续打磨。使用中如遇到问题，或对功能有建议，"
    "欢迎到 GitHub 提交 Issue 反馈。\n\n"
    "还很粗糙，但相信会有更多热爱音乐的人用上它。"
)
_ANNOUNCEMENT_KEY = "announcement/dismissed"


class _JobSignals(QObject):
    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)
    cancelled = Signal()


class _ExportJob(QRunnable):
    def __init__(self, score: Score, path: Path, sampler: Sampler, speed: float) -> None:
        super().__init__()
        self.signals = _JobSignals()
        self._score = score
        self._path = path
        self._sampler = sampler
        self._speed = speed
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            export_video(
                self._score,
                self._path,
                self._sampler,
                speed=self._speed,
                progress=self.signals.progress.emit,
                cancelled=lambda: self._cancelled,
            )
        except ExportCancelled:
            self.signals.cancelled.emit()
        except Exception as error:
            self.signals.failed.emit(str(error))
        else:
            self.signals.done.emit(str(self._path))


class _OmrJob(QRunnable):
    def __init__(self, engine: OmrEngine, image: Path) -> None:
        super().__init__()
        self.signals = _JobSignals()
        self._engine = engine
        self._image = image
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        try:
            result = self._engine.recognise(self._image, cancelled=lambda: self._cancelled)
        except OmrCancelled:
            self.signals.cancelled.emit()
        except Exception as error:
            self.signals.failed.emit(str(error))
        else:
            self.signals.done.emit(result)


class _ReviewJob(QRunnable):
    def __init__(self, reviewer: Reviewer, issues: list[Issue], score: Score, image: Path) -> None:
        super().__init__()
        self.signals = _JobSignals()
        self._reviewer = reviewer
        self._issues = issues
        self._score = score
        self._image = image
        self._cancelled = False

    def cancel(self) -> None:
        self._cancelled = True

    def run(self) -> None:
        reviews: list[tuple[int, Review]] = []
        total = len(self._issues)
        try:
            for index, issue in enumerate(self._issues):
                self.signals.progress.emit(index, total)
                anchor = find_anchor(issue, self._score.notes)
                if anchor is None:
                    continue
                review = self._reviewer.review(
                    issue,
                    self._image,
                    anchor=anchor,
                    cancelled=lambda: self._cancelled,
                    divisions=self._score.divisions,
                )
                reviews.append((index, review))
            self.signals.progress.emit(total, total)
        except ReviewCancelled:
            self.signals.cancelled.emit()
        except Exception as error:
            self.signals.failed.emit(str(error))
        else:
            self.signals.done.emit(reviews)


class MainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self.setWindowTitle("KeyFall")
        self.setWindowIcon(QIcon(str(assets_dir() / "icon.png")))
        self.resize(1280, 720)
        self.setAcceptDrops(True)
        self._notice = ""
        self._job: QRunnable | None = None
        self._progress: QProgressDialog | None = None
        self._image_path: Path | None = None
        self._issues: list[Issue] = []
        self._reviews: dict[int, Review] = {}
        self._editor = Editor(demo_score())
        self._roll = PianoRoll(self._editor)
        self._playback = PlaybackController(self._roll, parent=self)
        self._waterfall = WaterfallView(self._playback, self)
        self._image = ScoreImageView(self)
        self._issue_list = QListWidget()
        self._issue_list.currentRowChanged.connect(self._on_issue_chosen)
        self._issue_dock = QDockWidget("校验", self)
        self._issue_dock.setWidget(self._issue_list)
        self.addDockWidget(Qt.DockWidgetArea.BottomDockWidgetArea, self._issue_dock)

        self._views = QStackedWidget(self)
        self._views.addWidget(self._roll)
        self._views.addWidget(self._waterfall)
        self._split = QSplitter(Qt.Orientation.Horizontal, self)
        self._split.addWidget(self._image)
        self._split.addWidget(self._views)
        self._split.setStretchFactor(0, 2)
        self._split.setStretchFactor(1, 3)
        self._split.setSizes([480, 800])
        central = QWidget(self)
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        layout.addWidget(self._split, 1)
        layout.addWidget(self._playback.bar)
        self.setCentralWidget(central)

        self._build_menu()
        self.statusBar()
        self._roll.selectionChanged.connect(self._on_selection)
        self._roll.scoreChanged.connect(self._on_score_changed)
        self._image.notePicked.connect(self._pick_note)
        self._playback.statusChanged.connect(self._show_notice)
        self._notice = self._playback.hint
        self._revalidate()
        self._settings = QSettings(
            QSettings.Format.IniFormat, QSettings.Scope.UserScope, "KeyFall", "KeyFall"
        )
        if not self._settings.value(_ANNOUNCEMENT_KEY, False, type=bool):
            QTimer.singleShot(0, self._show_announcement)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("文件")
        open_image = QAction("打开谱图…", self)
        open_image.triggered.connect(self._open_image)
        file_menu.addAction(open_image)
        open_midi = QAction("打开 MIDI…", self)
        open_midi.triggered.connect(self._open_midi)
        file_menu.addAction(open_midi)
        open_xml = QAction("打开 MusicXML…", self)
        open_xml.triggered.connect(self._open_musicxml)
        file_menu.addAction(open_xml)
        file_menu.addSeparator()
        export = QAction("导出 MP4…", self)
        export.triggered.connect(self._export_video)
        file_menu.addAction(export)
        file_menu.addSeparator()
        quit_action = QAction("退出", self)
        quit_action.setShortcut(QKeySequence.StandardKey.Quit)
        quit_action.triggered.connect(self.close)
        file_menu.addAction(quit_action)

        edit_menu = self.menuBar().addMenu("编辑")
        undo = QAction("撤销", self)
        undo.setShortcut(QKeySequence.StandardKey.Undo)
        undo.triggered.connect(self._roll.undo)
        edit_menu.addAction(undo)
        redo = QAction("重做", self)
        redo.setShortcut(QKeySequence.StandardKey.Redo)
        redo.triggered.connect(self._roll.redo)
        edit_menu.addAction(redo)

        play_menu = self.menuBar().addMenu("播放")
        toggle = QAction("播放 / 暂停", self)
        toggle.setShortcut(QKeySequence(Qt.Key.Key_Space))
        toggle.triggered.connect(self._playback.toggle)
        play_menu.addAction(toggle)
        stop = QAction("停止", self)
        stop.triggered.connect(self._playback.stop)
        play_menu.addAction(stop)

        view_menu = self.menuBar().addMenu("视图")
        group = QActionGroup(self)
        group.setExclusive(True)
        for index, title in enumerate(("钢琴卷帘", "瀑布流")):
            action = QAction(title, self)
            action.setCheckable(True)
            action.setChecked(index == 0)
            action.triggered.connect(lambda _checked, page=index: self._views.setCurrentIndex(page))
            group.addAction(action)
            view_menu.addAction(action)
        view_menu.addSeparator()
        issues = QAction("校验面板", self)
        issues.setCheckable(True)
        issues.setChecked(True)
        issues.toggled.connect(self._issue_dock.setVisible)
        view_menu.addAction(issues)

        check_menu = self.menuBar().addMenu("校验")
        revalidate = QAction("重新校验", self)
        revalidate.triggered.connect(self._revalidate)
        check_menu.addAction(revalidate)
        review = QAction("用本机模型复核可疑处", self)
        review.triggered.connect(self._review_issues)
        check_menu.addAction(review)

        help_menu = self.menuBar().addMenu("帮助")
        about = QAction("关于 KeyFall", self)
        about.triggered.connect(self._show_about)
        help_menu.addAction(about)

    def _show_about(self) -> None:
        QMessageBox.about(self, "关于 KeyFall", _ABOUT_TEXT)

    def _show_announcement(self) -> None:
        box = QMessageBox(self)
        box.setWindowTitle(_ANNOUNCEMENT_TITLE)
        box.setText(_ANNOUNCEMENT_TEXT)
        known = box.addButton("我知道了", QMessageBox.ButtonRole.AcceptRole)
        never = box.addButton("不再提醒", QMessageBox.ButtonRole.NoRole)
        box.setDefaultButton(known)
        box.exec()
        if box.clickedButton() is never:
            self._settings.setValue(_ANNOUNCEMENT_KEY, True)

    def _open_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "打开谱图", "", "图片 (*.png *.jpg *.jpeg)")
        if path:
            self._recognise(Path(path))

    def _recognise(self, path: Path) -> None:
        job = _OmrJob(HomrEngine(), path)
        job.signals.done.connect(self._on_recognition_done)
        job.signals.failed.connect(self._on_job_failed)
        job.signals.cancelled.connect(self._on_job_cancelled)
        self._start_job(job, "正在识别谱图，首次运行要下载模型，请耐心等待…")

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        if self._dropped_image(event.mimeData()) is not None:
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent) -> None:
        path = self._dropped_image(event.mimeData())
        if path is not None:
            event.acceptProposedAction()
            self._recognise(path)

    @staticmethod
    def _dropped_image(mime: QMimeData) -> Path | None:
        for url in mime.urls():
            if url.isLocalFile():
                path = Path(url.toLocalFile())
                if path.suffix.lower() in SUPPORTED_SUFFIXES:
                    return path
        return None

    def _open_midi(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "打开 MIDI", "", "MIDI (*.mid *.midi)")
        if path:
            self._load(load_midi(Path(path)))

    def _open_musicxml(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "打开 MusicXML", "", "MusicXML (*.musicxml *.xml *.mxl)"
        )
        if path:
            self._load(load_musicxml(Path(path)))

    def _load(self, score: Score, image: Path | None = None) -> None:
        self._editor = Editor(score)
        self._image_path = image
        self._roll.set_editor(self._editor)
        self._playback.reset()
        self._image.set_image(image)
        self._image.set_notes(score.notes)
        self._revalidate()

    def _on_recognition_done(self, result: Recognition) -> None:
        self._finish_job()
        self._load(result.score, image=result.image)
        positioned = sum(1 for note in result.score.notes if note.imgpos is not None)
        self._show_notice(f"识别完成：{len(result.score.notes)} 个音符，{positioned} 个标在原图上")

    def _on_selection(self) -> None:
        notes = self._roll.selected_notes
        self._image.set_selection(notes)
        if notes:
            self._image.reveal(notes[0])
        self._update_status()

    def _on_score_changed(self) -> None:
        self._image.set_notes(self._editor.score.notes)
        self._revalidate()

    def _pick_note(self, note: object) -> None:
        self._roll.select([note])

    def _revalidate(self) -> None:
        self._issues = validate(self._editor.score)
        self._reviews = {}
        self._issue_list.clear()
        for issue in self._issues:
            self._issue_list.addItem(_issue_text(issue))
        suspects = [note for issue in self._issues for note in issue.notes]
        self._image.set_suspects(suspects)
        self._update_status()

    def _on_issue_chosen(self, row: int) -> None:
        if 0 <= row < len(self._issues):
            notes = [note for note in self._issues[row].notes if note in self._editor.score.notes]
            if notes:
                self._roll.select(notes)

    def _review_issues(self) -> None:
        if not self._issues:
            self._show_notice("没有可疑之处，不用复核")
            return
        if self._image_path is None:
            QMessageBox.warning(self, "复核", "复核要看原图，先打开一张谱图")
            return
        job = _ReviewJob(Reviewer(), list(self._issues), self._editor.score, self._image_path)
        job.signals.progress.connect(self._on_export_progress)
        job.signals.done.connect(self._on_review_done)
        job.signals.failed.connect(self._on_job_failed)
        job.signals.cancelled.connect(self._on_job_cancelled)
        self._start_job(job, "正在让本机模型复核，可疑处逐条送检…")

    def _on_review_done(self, reviews: object) -> None:
        self._finish_job()
        for index, review in reviews:
            self._reviews[index] = review
        for row in range(self._issue_list.count()):
            self._issue_list.item(row).setText(
                _issue_text(self._issues[row], self._reviews.get(row))
            )
        wrong = sum(1 for _, review in reviews if review.verdict == "wrong")
        self._show_notice(f"复核完成：{len(reviews)} 条里有 {wrong} 条模型认为识别错了")

    def _export_video(self) -> None:
        sampler = self._playback.sampler
        if sampler is None:
            QMessageBox.warning(self, "导出 MP4", self._playback.hint)
            return
        chosen, _ = QFileDialog.getSaveFileName(self, "导出 MP4", "", "MP4 (*.mp4)")
        if not chosen:
            return
        path = Path(chosen)
        if path.suffix.lower() != ".mp4":
            path = path.with_suffix(".mp4")

        job = _ExportJob(copy.deepcopy(self._editor.score), path, sampler, self._playback.speed)
        job.signals.progress.connect(self._on_export_progress)
        job.signals.done.connect(self._on_export_done)
        job.signals.failed.connect(self._on_job_failed)
        job.signals.cancelled.connect(self._on_job_cancelled)
        self._start_job(job, "正在导出…")

    def _start_job(self, job: QRunnable, text: str) -> None:
        if self._job is not None:
            return
        self._job = job
        self._progress = QProgressDialog(text, "取消", 0, 0, self)
        self._progress.setWindowModality(Qt.WindowModality.WindowModal)
        self._progress.setAutoClose(False)
        self._progress.setAutoReset(False)
        self._progress.canceled.connect(job.cancel)
        self._progress.show()
        QThreadPool.globalInstance().start(job)

    def _finish_job(self) -> None:
        if self._progress is not None:
            self._progress.hide()
            self._progress.deleteLater()
            self._progress = None
        self._job = None

    def _on_export_progress(self, done: int, total: int) -> None:
        if self._progress is not None:
            self._progress.setMaximum(total)
            self._progress.setValue(done)

    def _on_export_done(self, path: object) -> None:
        self._finish_job()
        self._show_notice(f"已导出 {path}")

    def _on_job_failed(self, message: str) -> None:
        self._finish_job()
        QMessageBox.warning(self, "keyfall", message)

    def _on_job_cancelled(self) -> None:
        self._finish_job()
        self._show_notice("已取消")

    def _show_notice(self, text: str) -> None:
        self._notice = text
        self._update_status()

    def _update_status(self) -> None:
        total = len(self._editor.score.notes)
        selected = len(self._roll.selected_notes)
        text = f"音符 {total} · 选中 {selected} · 可疑 {len(self._issues)}"
        if self._notice:
            text = f"{text} · {self._notice}"
        self.statusBar().showMessage(text)


def _issue_text(issue: Issue, review: Review | None = None) -> str:
    mark = {"error": "✗", "warning": "?"}[issue.severity]
    text = f"{mark} {issue.message}"
    if review is not None:
        verdict = {"ok": "模型认为没问题", "wrong": "模型认为错了", "unsure": "模型没看懂"}[
            review.verdict
        ]
        text = (
            f"{text} — {verdict}：{review.suggestion}"
            if review.suggestion
            else f"{text} — {verdict}"
        )
    return text
