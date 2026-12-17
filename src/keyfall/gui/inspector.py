"""Studio sidebar controls for timing, scene and output."""

from __future__ import annotations

from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QColor, QImage
from PySide6.QtWidgets import (
    QCheckBox,
    QColorDialog,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QHBoxLayout,
    QMessageBox,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from keyfall.audio.reference import Soundtrack
from keyfall.gui.render.scene import PALETTES, VIDEO_EXTENSIONS, Appearance
from keyfall.gui.theme import button, card, label
from keyfall.model.score import Tempo
from keyfall.playback.timeline import DEFAULT_BPM


def row(*items):
    layout = QHBoxLayout()
    layout.setSpacing(6)
    for item in items:
        if isinstance(item, str):
            layout.addWidget(label(item))
            layout.addStretch(1)
        else:
            layout.addWidget(item)
    return layout


def number(low, high, step, decimals, suffix):
    spin = QDoubleSpinBox()
    spin.setRange(low, high)
    spin.setDecimals(decimals)
    spin.setSingleStep(step)
    spin.setSuffix(suffix)
    spin.setKeyboardTracking(False)
    return spin


def hint(text):
    item = label(text)
    item.setWordWrap(True)
    return item


def combo(items):
    box = QComboBox()
    for text, value in items:
        box.addItem(text, value)
    box.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    box.setMinimumContentsLength(5)
    return box


class Inspector(QStackedWidget):
    def __init__(self, window):
        super().__init__()
        self.window = window
        self.play = window._playback
        self.setFixedWidth(305)
        self.loading = False
        for build in (self._timing, self._scene, self._output):
            page = QWidget()
            stack = QVBoxLayout(page)
            stack.setContentsMargins(0, 0, 6, 0)
            stack.setSpacing(10)
            build(stack)
            stack.addStretch()
            scroll = QScrollArea()
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
            scroll.setWidget(page)
            self.addWidget(scroll)

    @property
    def project(self):
        return self.window.project

    def _timing(self, stack):
        box, s = card("谱面速度")
        self.bpm = number(10, 600, 1, 2, " BPM")
        self.bpm.editingFinished.connect(self._bpm)
        self.tempo_note = hint("")
        s.addLayout(row("四分音符", self.bpm))
        s.addWidget(self.tempo_note)
        stack.addWidget(box)
        box, s = card("原曲音轨")
        self.choose = button("导入音频或视频", self._pick_track, name="music")
        self.file = hint("")
        s.addWidget(self.choose)
        s.addWidget(self.file)
        self.align_button = button("自动对齐原曲", self.window._align, kind="primary")
        s.addWidget(self.align_button)
        self.mode = combo([("合成钢琴", "piano"), ("原曲音轨", "source"), ("原曲 + 钢琴", "mix")])
        self.mode.currentIndexChanged.connect(self._track_change)
        self.offset = number(-36000, 36000, 0.01, 3, " 秒")
        self.offset.valueChanged.connect(self._track_change)
        s.addLayout(row("试听与导出", self.mode))
        s.addLayout(row("原曲起点", self.offset))
        s.addWidget(hint("正值跳过原曲片头，负值在原曲前补静音。每格微调 10 毫秒。"))
        stack.addWidget(box)
        box, s = card("分段校准")
        self.points = combo([])
        self.points.activated.connect(self._choose_anchor)
        s.addWidget(self.points)
        self.current = hint("")
        self.target = number(-36000, 36000, 0.01, 3, " 秒")
        s.addWidget(self.current)
        s.addLayout(row("对应原曲", self.target))
        s.addLayout(
            row(button("写入校准点", self._add_anchor), button("移除", self._remove_anchor))
        )
        s.addWidget(button("恢复谱面节奏", self._reset_timing, kind="flat"))
        s.addWidget(
            hint(
                "暂停后拖动进度条，或在编辑页选中音符。输入这个位置在原曲中的秒数，写入后前后两段会分别校准。"
            )
        )
        stack.addWidget(box)
        self.play.tickChanged.connect(self._position)

    def _position(self, tick):
        if self.loading or not self.isVisible() or self.currentIndex() != 0:
            return
        self.current.setText(f"当前谱位   第 {tick / self.project.score.divisions + 1:.3f} 拍")
        if not self.target.hasFocus():
            self.target.setValue(
                self.project.track.offset
                + self.play.timeline.tick_to_seconds(tick) * self.play.speed
            )

    def _bpm(self):
        proj = self.project
        first = (
            proj.original[0].bpm if proj.original and proj.original[0].tick == 0 else DEFAULT_BPM
        )
        if self.loading or abs(first - self.bpm.value()) < 0.005:
            return
        if (
            proj.anchors
            and QMessageBox.question(self, "更改速度", "更改谱面速度会清除原曲校准点，继续吗？")
            != QMessageBox.StandardButton.Yes
        ):
            self.refresh()
            return
        factor = self.bpm.value() / first
        proj.original = [
            Tempo(0, self.bpm.value()),
            *[Tempo(m.tick, m.bpm * factor) for m in proj.original if m.tick > 0],
        ]
        self._apply([])

    def _apply(self, points):
        try:
            self.project.set_anchors(points)
        except ValueError as exc:
            QMessageBox.warning(self, "无法校准", str(exc))
            return
        self.window._roll.scoreChanged.emit()
        self.refresh()

    def _pick_track(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择原曲音轨",
            "",
            "音频与视频 (*.wav *.mp3 *.flac *.m4a *.aac *.ogg *.opus "
            "*.mp4 *.mov *.mkv *.webm *.avi)",
        )
        if path:
            self.set_track(path)

    def set_track(self, path):
        self.play.pause()
        self.project.track = Soundtrack(str(path), 0.0, "source")
        self.play.set_track(self.project.track)
        self._apply([])
        self.window._show_notice("原曲已载入，点击「自动对齐原曲」匹配起音，或手动调整。")

    def _track_change(self, *_):
        if self.loading:
            return
        proj = self.project
        proj.track = replace(proj.track, mode=self.mode.currentData(), offset=self.offset.value())
        self.play.set_track(proj.track)
        self.window._dirty = True
        self._position(self.play.tick)
        self.window.studio.summary()

    def _choose_anchor(self, index):
        if index >= 0:
            self.play.pause()
            self.play.seek(self.points.itemData(index))

    def _add_anchor(self):
        tick = self.play.tick
        if not tick:
            self.offset.setValue(self.target.value())
            return
        updated = dict(self.project.anchors)
        updated[tick] = round(self.target.value() - self.project.track.offset, 6)
        self._apply(sorted(updated.items()))
        self.points.setCurrentIndex(self.points.findData(tick))

    def _remove_anchor(self):
        tick = self.points.currentData()
        self._apply([a for a in self.project.anchors if a[0] != tick])

    def _reset_timing(self):
        if self.project.anchors:
            self._apply([])

    def _scene(self, stack):
        box, s = card("音符配色")
        self.presets = combo([(key, key) for key in PALETTES] + [("自定义", "")])
        self.presets.activated.connect(self._preset)
        s.addWidget(self.presets)
        self.swatches = {}
        for title, field in (("左手", "left"), ("右手", "right"), ("底色", "background")):
            chip = button("", lambda checked=False, key=field: self._color(key))
            chip.setFixedWidth(125)
            self.swatches[field] = chip
            s.addLayout(row(title, chip))
        stack.addWidget(box)
        box, s = card("舞台背景")
        self.bg = hint("")
        s.addWidget(self.bg)
        s.addLayout(
            row(
                button("图片或视频", self._pick_media, name="open"),
                button("清除", lambda: self._change(media="")),
            )
        )
        self.dim = QSlider(Qt.Orientation.Horizontal)
        self.dim.setRange(0, 95)
        self.dim.valueChanged.connect(lambda v: self._change(dim=v))
        s.addLayout(row("压暗", self.dim))
        self.stars = QCheckBox("使用内置星空")
        self.stars.toggled.connect(lambda v: self._change(stars=v))
        s.addWidget(self.stars)
        stack.addWidget(box)
        box, s = card("下落与键盘")
        self.look = number(0.6, 10, 0.1, 1, " 秒")
        self.look.valueChanged.connect(lambda v: self._change(lookahead=v))
        s.addLayout(row("提前显示", self.look))
        self.effects = {}
        for key, title in (
            ("glow", "触键辉光与火花"),
            ("labels", "标记 C1 至 C8"),
            ("lines", "八度辅助线"),
        ):
            check = QCheckBox(title)
            check.toggled.connect(lambda checked, k=key: self._change(**{k: checked}))
            self.effects[key] = check
            s.addWidget(check)
        stack.addWidget(box)
        stack.addWidget(button("恢复默认外观", lambda: self._set_style(Appearance()), kind="flat"))

    def _preset(self, _):
        pair = PALETTES.get(self.presets.currentData())
        if pair:
            self._change(left=pair[0], right=pair[1])

    def _color(self, key):
        color = QColorDialog.getColor(QColor(getattr(self.project.style, key)), self, "选择颜色")
        if color.isValid():
            self._change(**{key: color.name()})

    def _pick_media(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "选择背景素材",
            "",
            "背景 (*.png *.jpg *.jpeg *.webp *.bmp *.mp4 *.mov *.mkv *.webm *.avi *.m4v)",
        )
        if path:
            if Path(path).suffix.lower() not in VIDEO_EXTENSIONS and QImage(path).isNull():
                QMessageBox.warning(self, "背景", "无法读取该图片。")
                return
            self._change(media=path)

    def _change(self, **fields):
        if not self.loading:
            self._set_style(replace(self.project.style, **fields))

    def _set_style(self, style):
        self.window._dirty = True
        self.project.style = style
        self.window._waterfall.set_style(style)
        self._display_style()

    def _display_style(self):
        self.loading = True
        a = self.project.style
        for field, chip in self.swatches.items():
            code = getattr(a, field)
            ink = "#0e1321" if QColor(code).lightness() > 142 else "#f1f3ff"
            chip.setText(code.upper())
            chip.setStyleSheet(
                f"background:{code};color:{ink};font-weight:bold;border:1px solid #717889;"
            )
        pair = next((k for k, v in PALETTES.items() if v == (a.left, a.right)), "")
        self.presets.setCurrentIndex(self.presets.findData(pair))
        self.bg.setText(Path(a.media).name if a.media else ("星空 · 远山" if a.stars else "纯色"))
        self.stars.setEnabled(not a.media)
        self.stars.setChecked(a.stars)
        self.dim.setEnabled(bool(a.media))
        self.dim.setValue(a.dim)
        self.look.setValue(a.lookahead)
        for key, w in self.effects.items():
            w.setChecked(getattr(a, key))
        self.loading = False

    def _output(self, stack):
        box, s = card("导出视频")
        self.resolution = combo(
            [
                ("720p", (1280, 720)),
                ("1080p", (1920, 1080)),
                ("1440p", (2560, 1440)),
                ("4K", (3840, 2160)),
            ]
        )
        self.resolution.setCurrentIndex(1)
        self.fps = combo([("30 fps", 30), ("60 fps", 60)])
        self.lead = number(0, 10, 0.5, 1, " 秒")
        self.lead.setValue(1.5)
        s.addLayout(row("分辨率", self.resolution))
        s.addLayout(row("帧率", self.fps))
        s.addLayout(row("片头留白", self.lead))
        self.overview = hint("")
        s.addWidget(self.overview)
        s.addWidget(button("导出 MP4", self.window._export_video, name="export", kind="primary"))
        stack.addWidget(box)
        box, s = card("乐谱与工程")
        s.addWidget(button("保存工程", self.window._save_project, name="save"))
        s.addWidget(button("导出 MIDI", lambda: self.window._save_score("mid")))
        s.addWidget(button("导出 MusicXML", lambda: self.window._save_score("musicxml")))
        s.addWidget(hint("工程保留音符、节奏与外观。原曲、背景和谱图以路径引用，请保留这些文件。"))
        stack.addWidget(box)

    def refresh(self):
        proj = self.project
        self.loading = True
        marks = proj.original
        bpm = marks[0].bpm if marks and marks[0].tick == 0 else DEFAULT_BPM
        self.bpm.setValue(bpm)
        self.tempo_note.setText(
            f"已应用 {len(proj.anchors)} 个校准点"
            if proj.anchors
            else (
                "未读到速度标记，请核对并填写 BPM。"
                if not marks
                else (
                    "从谱图估读，请核对原图。" if proj.pages else f"谱面含 {len(marks)} 个速度标记"
                )
            )
        )
        tr = proj.track
        self.file.setText(Path(tr.path).name if tr.path else "可从视频提取音轨，原文件保持不变。")
        for w in (self.align_button, self.offset, self.mode):
            w.setEnabled(bool(tr.path))
        self.mode.setCurrentIndex(self.mode.findData(tr.mode))
        self.offset.setValue(tr.offset)
        with QSignalBlocker(self.points):
            self.points.clear()
            for tick, t in proj.anchors:
                self.points.addItem(
                    f"{tick / proj.score.divisions + 1:.2f} 拍   ·   {t + tr.offset:.3f} 秒", tick
                )
            self.points.setPlaceholderText("未添加校准点")
            if proj.anchors:
                self.points.setCurrentIndex(
                    min(
                        range(len(proj.anchors)),
                        key=lambda i: abs(proj.anchors[i][0] - self.play.tick),
                    )
                )
        self.overview.setText(
            f"MP4   /   H.264 + AAC\n"
            f"{self.mode.currentText()}   ·   {self.play.speed:g}×   ·   全曲\n"
            "含静音片头与尾音，忽略 A–B 循环。"
        )
        self._display_style()
        self._position(self.play.tick)
