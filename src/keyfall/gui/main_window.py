"""主窗口：菜单 + 左原图 + 右卷帘/瀑布流 + 播放条 + 状态栏。"""

from __future__ import annotations

import copy
import re
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import (
    QMimeData,
    QObject,
    QRunnable,
    QSettings,
    QSignalBlocker,
    Qt,
    QThreadPool,
    QTimer,
    Signal,
)
from PySide6.QtGui import QAction, QColor, QDragEnterEvent, QDropEvent, QIcon, QImage, QKeySequence
from PySide6.QtWidgets import (
    QDockWidget,
    QFileDialog,
    QListWidget,
    QMainWindow,
    QMessageBox,
    QProgressDialog,
    QSplitter,
    QStackedWidget,
)

from keyfall import __version__
from keyfall.ai import Review, ReviewCancelled, Reviewer, find_anchor
from keyfall.audio.sampler import Sampler
from keyfall.demo import demo_score
from keyfall.gui.image_view import ScoreImageView
from keyfall.gui.piano_roll import PianoRoll
from keyfall.gui.render.encode import ExportCancelled, export_video
from keyfall.gui.studio import Stage, Studio
from keyfall.gui.theme import STYLE, fonts
from keyfall.gui.transport import PlaybackController
from keyfall.gui.waterfall_view import WaterfallView
from keyfall.io import load_midi, load_musicxml, save_midi, save_musicxml
from keyfall.io.project import Project, load_project, save_project
from keyfall.model.edit import Editor
from keyfall.model.score import Hand, Score
from keyfall.omr import HomrEngine, OmrCancelled, OmrEngine, Recognition
from keyfall.omr.homr import SUPPORTED_SUFFIXES
from keyfall.omr.rhythm import join_pages
from keyfall.playback.align import align
from keyfall.resources import assets_dir
from keyfall.validate import Issue, validate

SCORES = (".mid", ".midi", ".xml", ".musicxml", ".mxl", ".keyfall")
AUDIO = (
    ".mp3",
    ".wav",
    ".flac",
    ".aac",
    ".m4a",
    ".ogg",
    ".opus",
    ".mp4",
    ".mkv",
    ".webm",
    ".avi",
    ".mov",
)

_ABOUT_TEXT = (
    f"KeyFall {__version__}\n\n"
    "Uses homr (https://github.com/liebharc/homr), licensed under AGPL-3.0\n\n"
    "homr model weights by the homr contributors, https://github.com/liebharc/homr,\n"
    "licensed under CC BY-SA 4.0"
)

_ANNOUNCEMENT_TITLE = "公告"
_ANNOUNCEMENT_TEXT = (
    "欢迎使用 KeyFall  1.0.0\n\n"
    "打开或拖入乐谱即可开始。多张谱图请一次选中，按文件名排序。\n"
    "图片识别后请核对 BPM，导入原曲后可以自动对齐。\n\n"
    "空格播放或暂停，F11 全屏，Ctrl+S 保存工程。\n"
    "遇到问题可以在 GitHub 提交 Issue。"
)
_ANNOUNCEMENT_KEY = "announcement/dismissed"


class _JobSignals(QObject):
    progress = Signal(int, int)
    done = Signal(object)
    failed = Signal(str)
    cancelled = Signal()


class _ExportJob(QRunnable):
    def __init__(
        self, score: Score, path: Path, sampler: Sampler | None, speed: float, **config
    ) -> None:
        super().__init__()
        self.signals = _JobSignals()
        self._score = score
        self._path = path
        self._sampler = sampler
        self._speed = speed
        self._config = config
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
                **self._config,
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
    def __init__(self, engine: OmrEngine, images: list[Path]) -> None:
        super().__init__()
        self.signals = _JobSignals()
        self._engine = engine
        self._images = images
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            pages = []
            for i, path in enumerate(self._images):
                if self._cancelled:
                    raise OmrCancelled
                self.signals.progress.emit(i, len(self._images))
                if i and hasattr(self._engine, "first_page"):
                    self._engine.first_page = False
                result = self._engine.recognise(path, cancelled=lambda: self._cancelled)
                pages.append(result)
            if self._cancelled:
                raise OmrCancelled
            self.signals.done.emit(join_pages(pages))
        except OmrCancelled:
            self.signals.cancelled.emit()
        except Exception as error:
            self.signals.failed.emit(str(error))


class _AlignmentJob(QRunnable):
    def __init__(self, project):
        super().__init__()
        self.signals = _JobSignals()
        self.score = replace(copy.deepcopy(project.score), tempos=list(project.original))
        self.path = Path(project.track.path)
        self._cancelled = False

    def cancel(self):
        self._cancelled = True

    def run(self):
        try:
            result = align(
                self.score, self.path, self.signals.progress.emit, lambda: self._cancelled
            )
            if self._cancelled:
                raise InterruptedError
        except InterruptedError:
            self.signals.cancelled.emit()
        except Exception as exc:
            self.signals.failed.emit(str(exc))
        else:
            self.signals.done.emit(result)


class _ReviewJob(QRunnable):
    def __init__(
        self, reviewer: Reviewer, issues: list[Issue], score: Score, images: tuple[Path, ...]
    ) -> None:
        super().__init__()
        self.signals = _JobSignals()
        self._reviewer = reviewer
        self._issues = issues
        self._score = score
        self._images = images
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
                    self._images[anchor.page],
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
        fonts()
        self.setStyleSheet(STYLE)
        self.setWindowTitle("KeyFall")
        self.setWindowIcon(QIcon(str(assets_dir() / "icon.png")))
        self.resize(1280, 810)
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
        self._views.addWidget(Stage(self._waterfall))
        self._split = QSplitter(Qt.Orientation.Horizontal, self)
        self._split.addWidget(self._image)
        self._split.addWidget(self._views)
        self._split.setStretchFactor(0, 2)
        self._split.setStretchFactor(1, 3)
        self._split.setSizes([480, 800])
        self._build_menu()
        self.statusBar().setSizeGripEnabled(False)
        self._issue_dock.hide()
        self._issue_dock.setMaximumHeight(180)
        self.project = Project(self._editor.score)
        self._file = None
        self._dirty = False
        self._page = 0
        self.studio = Studio(self)
        self.setCentralWidget(self.studio)
        self._waterfall.set_style(self.project.style)
        self._roll.selectionChanged.connect(self._on_selection)
        self._roll.scoreChanged.connect(self._on_score_changed)
        self._image.notePicked.connect(self._pick_note)
        self._playback.statusChanged.connect(self._show_notice)
        self._notice = self._playback.hint
        self._revalidate()
        self.studio.load(0)
        self._settings = QSettings(
            QSettings.Format.IniFormat, QSettings.Scope.UserScope, "KeyFall", "KeyFall"
        )
        if not self._settings.value(_ANNOUNCEMENT_KEY, False, type=bool):
            QTimer.singleShot(0, self._show_announcement)

    def _build_menu(self) -> None:
        file_menu = self.menuBar().addMenu("文件")
        file_menu.addAction("导入乐谱或工程…", self._open_any)
        file_menu.addAction("保存工程", self._save_project)
        file_menu.addAction("工程另存为…", self._save_as)
        file_menu.addSeparator()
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
        for index, title in enumerate(
            ("演奏预览", "乐谱编辑", "节奏对齐", "瀑布流外观", "导出作品")
        ):
            action = QAction(title, self)
            action.triggered.connect(lambda checked=False, i=index: self.studio.go(i))
            view_menu.addAction(action)
        issues = QAction("校验面板", self)
        issues.triggered.connect(self._toggle_issues)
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

    def _toggle_issues(self):
        self.studio.go(1)
        self._issue_dock.setVisible(not self._issue_dock.isVisible())

    def _confirm_replace(self):
        if not self._dirty:
            return True
        choice = QMessageBox.question(
            self,
            "未保存的工程",
            "保存当前工程的修改吗？",
            QMessageBox.StandardButton.Save
            | QMessageBox.StandardButton.Discard
            | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Save,
        )
        if choice == QMessageBox.StandardButton.Save:
            return self._save_project()
        return choice == QMessageBox.StandardButton.Discard

    def closeEvent(self, event):
        if self._job is not None:
            self._job.cancel()
            event.ignore()
            return
        if self._confirm_replace():
            self._playback.stop()
            event.accept()
        else:
            event.ignore()

    def _open_any(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self,
            "导入乐谱或工程（谱图可多选）",
            "",
            "乐谱与工程 (*.png *.jpg *.jpeg *.mid *.midi *.musicxml *.mxl *.xml *.keyfall)",
        )
        if paths:
            self.open_paths([Path(p) for p in paths])

    def _recognise(self, path):
        self.open_paths([path])

    def _open_midi(self):
        path, _ = QFileDialog.getOpenFileName(self, "打开 MIDI", "", "MIDI (*.mid *.midi)")
        if path:
            self.open_paths([Path(path)])

    def _open_musicxml(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "打开 MusicXML", "", "MusicXML (*.xml *.mxl *.musicxml)"
        )
        if path:
            self.open_paths([Path(path)])

    def open_paths(self, paths):
        if not paths or self._job:
            return
        self.studio.restore()
        path = paths[0]
        ext = path.suffix.lower()
        if ext in AUDIO and len(paths) == 1:
            self.studio.go(2)
            self.studio.inspector.set_track(path)
            return
        if not self._confirm_replace():
            return
        self._playback.pause()
        if all(p.suffix.lower() in SUPPORTED_SUFFIXES for p in paths):
            images = sorted(
                paths,
                key=lambda p: [
                    int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)", p.name)
                ],
            )
            job = _OmrJob(HomrEngine(), images)
            job.signals.progress.connect(self._on_export_progress)
            job.signals.done.connect(self._on_recognition_done)
            job.signals.failed.connect(self._on_job_failed)
            job.signals.cancelled.connect(self._on_job_cancelled)
            self._start_job(job, f"正在识别 {len(images)} 页谱图，首次使用需下载模型…")
            return
        try:
            if len(paths) > 1:
                raise ValueError("多选仅支持同一曲目的多页图片。")
            if ext == ".keyfall":
                project = load_project(path)
                missing = []
                if project.style.media and (
                    not Path(project.style.media).is_file()
                    or (not project.style.video and QImage(project.style.media).isNull())
                ):
                    project.style = replace(project.style, media="")
                    missing.append("背景")
                if project.track.path and not Path(project.track.path).is_file():
                    project.track = replace(project.track, mode="piano", path="")
                    missing.append("原曲")
                if any(not p.is_file() for p in project.pages):
                    missing.append("部分原图")
                self._load(project.score, project=project)
                self._file = path
                self._show_notice("请重新关联：" + "、".join(missing) if missing else "工程已打开")
            elif ext in SCORES:
                score = load_midi(path) if ext in (".mid", ".midi") else load_musicxml(path)
                if not score.title:
                    score.title = path.stem
                self._load(score)
            else:
                raise ValueError("不支持的文件格式")
        except Exception as exc:
            QMessageBox.warning(self, "打开失败", str(exc))

    @staticmethod
    def _dropped(mime: QMimeData):
        return [
            Path(url.toLocalFile())
            for url in mime.urls()
            if url.isLocalFile()
            and Path(url.toLocalFile()).suffix.lower() in SUPPORTED_SUFFIXES + SCORES + AUDIO
        ]

    def dragEnterEvent(self, event: QDragEnterEvent):
        if self._dropped(event.mimeData()):
            event.acceptProposedAction()

    def dropEvent(self, event: QDropEvent):
        paths = self._dropped(event.mimeData())
        if paths:
            event.acceptProposedAction()
            self.open_paths(paths)

    def _save_as(self):
        dest, _ = QFileDialog.getSaveFileName(self, "保存工程", "", "KeyFall (*.keyfall)")
        if not dest:
            return False
        path = Path(dest)
        if path.suffix.lower() != ".keyfall":
            path = Path(str(path) + ".keyfall")
        return self._write(path)

    def _save_project(self):
        return self._write(self._file) if self._file else self._save_as()

    def _write(self, path):
        try:
            save_project(self.project, path)
        except Exception as exc:
            QMessageBox.warning(self, "保存失败", str(exc))
            return False
        self._file = path
        self._dirty = False
        self._show_notice(f"已保存 {path.name}")
        return True

    def _save_score(self, kind):
        dest, _ = QFileDialog.getSaveFileName(self, "导出乐谱", "", f"{kind} (*.{kind})")
        if dest:
            path = Path(dest)
            if path.suffix.lower() != f".{kind}":
                path = Path(str(path) + f".{kind}")
            try:
                func = save_midi if kind == "mid" else save_musicxml
                func(self.project.score, path)
                self._show_notice(f"已导出 {path.name}")
            except Exception as exc:
                QMessageBox.warning(self, "导出乐谱", str(exc))

    def _load(self, score: Score, image: Path | None = None, *, project=None):
        self._file = None
        self._dirty = False
        self._notice = ""
        self.project = project or Project(
            score, (image,) if image else (), style=self.project.style
        )
        self._editor = Editor(score)
        self._playback.pause()
        self._roll.set_editor(self._editor)
        self._issue_dock.hide()
        self._playback.reset()
        self._playback.set_track(self.project.track)
        self._waterfall.set_style(self.project.style)
        self._set_page(0)
        self._revalidate()
        self.studio.load(1 if self.project.pages else 0)

    def _sync_colors(self):
        colors = {
            Hand.LEFT: QColor(self.project.style.left),
            Hand.RIGHT: QColor(self.project.style.right),
        }
        self._image.colors = colors
        self._roll.colors = colors

    def _set_page(self, index):
        if index < 0:
            return
        self._page = index
        paths = self.project.pages
        self._image_path = paths[index] if index < len(paths) else None
        self._image.set_image(self._image_path)
        self._image.set_notes(n for n in self.project.score.notes if n.page == index)
        self._image.set_suspects(
            n for issue in self._issues for n in issue.notes if n.page == index
        )
        self._image.set_selection(n for n in self._roll.selected_notes if n.page == index)
        if index < len(paths):
            with QSignalBlocker(self.studio.pages):
                self.studio.pages.setCurrentIndex(index)

    def _on_recognition_done(self, result: Recognition):
        self._finish_job()
        score = result.score
        if not score.title:
            score.title = result.image.stem
        proj = Project(score, result.pages or (result.image,), style=self.project.style)
        self._load(score, project=proj)
        positioned = sum(n.imgpos is not None for n in score.notes)
        mark = (
            f"{score.tempos[0].bpm:g} BPM，请核对"
            if score.tempos
            else "未读到速度，请在对齐页设置 BPM"
        )
        self._show_notice(
            f"识别完成：{len(score.notes)} 个音符，{positioned} 个标在原图上"
            f" · {mark} · 修正 {len(score.repairs)} 小节"
        )

    def _align(self):
        self._playback.pause()
        job = _AlignmentJob(self.project)
        job.signals.progress.connect(self._on_export_progress)
        job.signals.done.connect(self._aligned)
        job.signals.failed.connect(self._on_job_failed)
        job.signals.cancelled.connect(self._on_job_cancelled)
        self._start_job(job, "正在分析原曲音高与起音位置…")

    def _aligned(self, result):
        self._finish_job()
        if result.confidence < 0.48:
            if (
                QMessageBox.question(
                    self,
                    "匹配较弱",
                    "原曲与乐谱的匹配较弱。仍然应用自动校准吗？",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                != QMessageBox.StandardButton.Yes
            ):
                return
        self.project.track = replace(self.project.track, offset=result.offset)
        self._playback.set_track(self.project.track)
        self.studio.inspector._apply(result.anchors)
        self._show_notice(
            f"已对齐 {len(result.anchors)} 个位置 · 原曲起点 {result.offset:.3f} 秒 · 请试听核对"
        )

    def _on_selection(self) -> None:
        notes = self._roll.selected_notes
        if notes and self.project.pages and notes[0].page != self._page:
            self._set_page(notes[0].page)
        self._image.set_selection(n for n in notes if n.page == self._page)
        if notes:
            self._image.reveal(notes[0])
            if not self._playback.playing:
                self._playback.seek(notes[0].start)
        self._update_status()

    def _on_score_changed(self) -> None:
        self._dirty = True
        self._image.set_notes(n for n in self._editor.score.notes if n.page == self._page)
        self._revalidate()
        self.studio.summary()

    def _pick_note(self, note: object) -> None:
        self._roll.select([note])

    def _revalidate(self) -> None:
        self._issues = validate(self._editor.score)
        self._reviews = {}
        self._issue_list.clear()
        for issue in self._issues:
            self._issue_list.addItem(_issue_text(issue))
        suspects = [note for issue in self._issues for note in issue.notes]
        self._image.set_suspects(n for n in suspects if n.page == self._page)
        self._update_status()

    def _on_issue_chosen(self, row: int) -> None:
        if 0 <= row < len(self._issues):
            notes = [note for note in self._issues[row].notes if note in self._editor.score.notes]
            self._playback.seek(self._issues[row].tick)
            if notes:
                self._roll.select(notes)
                self._roll.set_playhead(notes[0].start, follow=True)

    def _review_issues(self) -> None:
        if not self._issues:
            self._show_notice("没有可疑之处，不用复核")
            return
        if self._image_path is None:
            QMessageBox.warning(self, "复核", "复核要看原图，先打开一张谱图")
            return
        job = _ReviewJob(Reviewer(), list(self._issues), self._editor.score, self.project.pages)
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
        if sampler is None and self.project.track.mode != "source":
            QMessageBox.warning(self, "导出 MP4", self._playback.hint)
            return
        chosen, _ = QFileDialog.getSaveFileName(self, "导出 MP4", "", "MP4 (*.mp4)")
        if not chosen:
            return
        path = Path(chosen)
        if path.suffix.lower() != ".mp4":
            path = path.with_suffix(".mp4")

        self._playback.pause()
        panel = self.studio.inspector
        job = _ExportJob(
            copy.deepcopy(self._editor.score),
            path,
            sampler,
            self._playback.speed,
            style=self.project.style,
            track=self.project.track,
            lead=panel.lead.value(),
            fps=panel.fps.currentData(),
            size=tuple(panel.resolution.currentData()),
        )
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
        total = sum(n.pitch is not None for n in self._editor.score.notes)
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
