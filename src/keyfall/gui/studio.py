"""Desktop workspace and navigation."""

from __future__ import annotations

from PySide6.QtCore import QSignalBlocker, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
    QFrame,
    QHBoxLayout,
    QMenu,
    QSizePolicy,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from keyfall.gui.inspector import Inspector
from keyfall.gui.theme import button, icon, label


class Stage(QWidget):
    def __init__(self, view):
        super().__init__()
        self.view = view
        view.setParent(self)
        self.setMinimumSize(300, 170)

    def resizeEvent(self, event):
        w = min(self.width(), round(self.height() * 16 / 9))
        h = round(w * 9 / 16)
        self.view.setGeometry((self.width() - w) // 2, (self.height() - h) // 2, w, h)


class Studio(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.page = 0
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        rail = QFrame()
        rail.setObjectName("rail")
        rail.setFixedWidth(86)
        buttons = QVBoxLayout(rail)
        buttons.setContentsMargins(11, 17, 11, 14)
        buttons.setSpacing(10)
        logo = label("")
        logo.setPixmap(win.windowIcon().pixmap(40, 40))
        logo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        buttons.addWidget(logo)
        buttons.addSpacing(16)
        self.group = QButtonGroup(self)
        for i, (key, caption) in enumerate(
            [
                ("view", "预览"),
                ("roll", "编辑"),
                ("align", "对齐"),
                ("style", "外观"),
                ("export", "导出"),
            ]
        ):
            b = QToolButton()
            b.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            b.setIcon(icon(key))
            b.setIconSize(QSize(23, 23))
            b.setText(caption)
            b.setCheckable(True)
            b.setFixedSize(62, 62)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            self.group.addButton(b, i)
            buttons.addWidget(b)
        self.group.idClicked.connect(self.go)
        buttons.addStretch()
        burger = QToolButton()
        burger.setIcon(icon("menu"))
        burger.setToolTip("菜单与快捷键")
        burger.setIconSize(QSize(21, 21))
        burger.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        burger.setFixedSize(62, 41)
        menu = QMenu(burger)
        for parent in win.menuBar().actions():
            menu.addMenu(parent.menu())
            for action in parent.menu().actions():
                win.addAction(action)
        burger.setMenu(menu)
        win.menuBar().hide()
        buttons.addWidget(burger)
        root.addWidget(rail)
        body = QVBoxLayout()
        body.setContentsMargins(24, 16, 24, 8)
        body.setSpacing(14)
        header = QHBoxLayout()
        header.setSpacing(10)
        header.addWidget(label("KeyFall", "brand"))
        header.addSpacing(12)
        self.title = label("", "title")
        header.addWidget(self.title)
        header.addStretch()
        header.addWidget(button("导入乐谱", win._open_any, name="open"))
        header.addWidget(button("保存工程", win._save_project, name="save", kind="flat"))
        header.addWidget(button("导出视频", lambda: self.go(4), name="export", kind="primary"))
        body.addLayout(header)
        self.actions = QHBoxLayout()
        self.actions.setSpacing(10)
        self.caption = label("", "sub")
        self.caption.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.actions.addWidget(self.caption, 1)
        self.meta = label("")
        self.actions.addWidget(self.meta)
        self.bpm = button("速度", lambda: self.go(2), kind="chip")
        self.actions.addWidget(self.bpm)
        self.pages = QComboBox()
        self.pages.currentIndexChanged.connect(win._set_page)
        self.pages.activated.connect(self._page_chosen)
        self.undo = button("", win._roll.undo, name="back", kind="flat")
        self.undo.setToolTip("撤销 · Ctrl+Z")
        self.redo = button("", win._roll.redo, name="redo", kind="flat")
        self.redo.setToolTip("重做 · Ctrl+Y")
        self.check = button(
            "校验", lambda: win._issue_dock.setVisible(not win._issue_dock.isVisible())
        )
        self.check.setToolTip("查看乐谱中需要复查的音符与小节")
        self.full = button("", self.fullscreen, name="full", kind="flat")
        self.full.setToolTip("全屏预览 · F11")
        for w in [self.pages, self.undo, self.redo, self.check, self.full]:
            self.actions.addWidget(w)
        body.addLayout(self.actions)
        work = QHBoxLayout()
        work.setSpacing(16)
        work.addWidget(win._split, 1)
        self.inspector = Inspector(win)
        work.addWidget(self.inspector)
        body.addLayout(work, 1)
        body.addWidget(win._playback.bar)
        root.addLayout(body, 1)
        for seq, slot in [
            ("Ctrl+O", win._open_any),
            ("Ctrl+S", win._save_project),
            ("Ctrl+Shift+S", win._save_as),
            ("F11", self.fullscreen),
            ("Esc", self.restore),
        ]:
            action = QAction(win)
            action.setShortcut(QKeySequence(seq))
            action.triggered.connect(slot)
            win.addAction(action)
        self.rail = rail
        self.header = header
        self._focus = False
        self._body = body
        win._playback.bar.speedChosen.connect(lambda _: self.summary())

    def _page_chosen(self, index):
        tick = min((n.start for n in self.win.project.score.notes if n.page == index), default=0)
        self.win._playback.seek(tick)

    def summary(self):
        win = self.win
        p = win.project
        s = p.score
        caption = s.title or "未命名乐谱"
        self.caption.setText(caption)
        self.win._sync_colors()
        self.caption.setToolTip(caption)
        self.meta.setText(
            f"{len(s.measures())} 小节    ·    {sum(n.pitch is not None for n in s.notes)} 音符"
        )
        self.bpm.setText(
            f"已校准  {len(p.anchors)} 点"
            if p.anchors
            else (f"{s.tempos[0].bpm:g} BPM" if s.tempos else "核对 BPM")
        )
        self.check.setText(f"校验  {len(win._issues)}")
        self.undo.setEnabled(win._editor.can_undo)
        self.redo.setEnabled(win._editor.can_redo)
        if self.page == 4:
            self.inspector.refresh()

    def go(self, index):
        previous = self.page
        self.page = index
        w = self.win
        self.group.button(index).setChecked(True)
        self.title.setText(["演奏预览", "乐谱编辑", "节奏对齐", "瀑布流外观", "导出作品"][index])
        edit = index == 1
        self.full.setVisible(index == 0)
        self.pages.setVisible(edit and len(w.project.pages) > 1)
        self.check.setVisible(edit)
        self.undo.setVisible(edit)
        self.redo.setVisible(edit)
        if not edit:
            w._issue_dock.hide()
        w._views.setCurrentIndex(0 if edit else 1)
        w._image.setVisible(edit and bool(w.project.pages))
        if edit:
            if previous != 1 and w.project.pages:
                QTimer.singleShot(0, w._image.fit_image)
            if w.project.pages and not w._split.sizes()[0]:
                w._split.setSizes([380, 750])
            w._roll.setFocus()
        self.inspector.setVisible(index >= 2)
        if index >= 2:
            self.inspector.setCurrentIndex(index - 2)
            self.inspector.refresh()
        self.summary()

    def load(self, index):
        w = self.win
        with QSignalBlocker(self.pages):
            self.pages.clear()
            self.pages.addItems([f"第 {i + 1} 页" for i in range(len(w.project.pages))])
        self.inspector.refresh()
        self.go(index)
        if w.project.pages:
            QTimer.singleShot(0, w._image.fit_image)
        notes = [n.pitch for n in w.project.score.notes if n.pitch is not None]
        pitch = sum(notes) / len(notes) if notes else 60
        w._roll.verticalScrollBar().setValue(
            round((108 - pitch) * 16 - w._roll.viewport().height() / 2)
        )

    def fullscreen(self):
        if self._focus:
            self.restore()
            return
        self.go(0)
        self._maximized = self.win.isMaximized()
        self._focus = True
        self._chrome(False)
        self.win.showFullScreen()

    def restore(self):
        if self._focus:
            self._focus = False
            self._chrome(True)
            if self._maximized:
                self.win.showMaximized()
            else:
                self.win.showNormal()
            self.go(0)

    def _chrome(self, visible):
        for group in (self.header, self.actions):
            for i in range(group.count()):
                widget = group.itemAt(i).widget()
                if widget:
                    widget.setVisible(visible)
        self.rail.setVisible(visible)
        self.win._playback.bar.setVisible(visible)
        self.win.statusBar().setVisible(visible)
        self._body.setSpacing(14 if visible else 0)
        self._body.setContentsMargins(*((24, 16, 24, 8) if visible else (0, 0, 0, 0)))
