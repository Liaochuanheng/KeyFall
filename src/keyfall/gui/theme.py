"""KeyFall desktop icons and dark theme."""

from __future__ import annotations

import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QDir, QSize, Qt
from PySide6.QtGui import QFontDatabase, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer
from PySide6.QtWidgets import QFrame, QLabel, QPushButton, QVBoxLayout

from keyfall.resources import assets_dir

PATHS = {
    "play": "M6 4 L20 12 L6 20 Z",
    "pause": "M8 5V19 M16 5V19",
    "stop": "M5 5 H19 V19 H5 Z",
    "view": "M3 5 H21 V19 H3Z M7 9V13 M12 11V16 M17 8V11",
    "roll": "M3 4V20H21 M7 7H12 M11 11H17 M7 15H9 M17 15H20",
    "align": "M2 10V14 M6 6V18 M10 3V21 M14 8V16 M18 5V19 M22 10V14",
    "style": "M4 7H9 M15 7H20 M4 17H13 M19 17H20 M9 7a3 3 0 1 0 6 0a3 3 0 1 0 -6 0 "
    "M13 17a3 3 0 1 0 6 0a3 3 0 1 0 -6 0",
    "export": "M12 3V15 M7 10L12 15L17 10 M4 15V20H20V15",
    "open": "M3 18V5H9L11 8H20V10 M3 19L6 11H22L19 19Z",
    "save": "M4 4H16L20 8V20H4Z M8 4V10H15V4 M8 20V14H16V20",
    "menu": "M4 6H20 M4 12H20 M4 18H20",
    "back": "M9 5L3 11L9 17 M3 11H14Q20 11 20 19",
    "redo": "M15 5L21 11L15 17 M21 11H10Q4 11 4 19",
    "more": "M4 12H5 M11 12H12 M18 12H19",
    "full": "M3 9V4H8 M16 4H21V9 M3 15V20H8 M16 20H21V15",
    "plus": "M4 12H20 M12 4V20",
    "check": "M3 13L9 18L20 6",
    "music": "M9 17V5L20 3V15 M9 17a3 3 0 1 1 -6 0a3 3 0 1 1 6 0 "
    "M20 15a3 3 0 1 1 -6 0a3 3 0 1 1 6 0",
}


def fonts():
    QDir.setSearchPaths("kf", [str(assets_dir())])
    if sys.platform == "win32" and not QFontDatabase.families():
        for name in ("msyh.ttc", "msyhbd.ttc", "segoeui.ttf", "seguisb.ttf"):
            QFontDatabase.addApplicationFont(str(Path("C:/Windows/Fonts") / name))


def icon(name, color="#c8d3e5"):
    path = PATHS[name]
    svg = (
        f'<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg">'
        f'<path d="{path}" fill="none" stroke="{color}" stroke-width="1.85" '
        'stroke-linecap="round" stroke-linejoin="round"/></svg>'
    )
    render = QSvgRenderer(QByteArray(svg.encode()))
    pix = QPixmap(60, 60)
    pix.fill(Qt.GlobalColor.transparent)
    with QPainter(pix) as painter:
        render.render(painter)
    return QIcon(pix)


def button(text, callback=None, *, name="", kind=""):
    b = QPushButton(text)
    if name:
        b.setIcon(icon(name, "#162846" if kind == "primary" else "#cbd7eb"))
        b.setIconSize(QSize(18, 18))
    if kind:
        b.setObjectName(kind)
    if callback is not None:
        b.clicked.connect(callback)
    b.setCursor(Qt.CursorShape.PointingHandCursor)
    b.setFocusPolicy(Qt.FocusPolicy.NoFocus)
    return b


def label(text, kind="muted"):
    w = QLabel(text)
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setObjectName(kind)
    return w


def card(title):
    box = QFrame()
    box.setObjectName("card")
    stack = QVBoxLayout(box)
    stack.setSpacing(10)
    stack.setContentsMargins(15, 14, 15, 15)
    stack.addWidget(label(title, "sub"))
    return box, stack


STYLE = """
QWidget {font: 13px "Microsoft YaHei UI"; color:#e6eaf2; background:#121419;}
QLabel, QCheckBox, QSlider {background: transparent;}
QLabel#title {font-size:24px;font-weight:700;}
QLabel#sub {font-size:15px;font-weight:600;}
QLabel#brand {font: bold 19px "Segoe UI";color:#e5ebfb;}
QLabel#muted,QStatusBar,QLabel#time {color:#9ea9bd;font-size:12px;}
QLabel#accent {color:#adcbff;}
QFrame#card,QWidget#transport {border-radius:15px;background:#1d2027;}
QFrame#rail {background:#16191f;border-right:1px solid #242832;}
QPushButton,QToolButton,QComboBox,QSpinBox,QDoubleSpinBox,QLineEdit {
 background:#292e38;border:1px solid transparent;padding:7px 12px;border-radius:9px;}
QComboBox,QDoubleSpinBox,QSpinBox {padding:6px 8px;background:#15181e;border:1px solid #393e4b;}
QPushButton:hover,QToolButton:hover {background:#363d4b;}
QPushButton:pressed {background:#434a58;}
QPushButton:disabled {color:#798597;background:#20242b;}
QPushButton#primary {background:#a9c9ff;color:#122749;font-weight:600;
border-radius:16px;padding:8px 16px;}
QPushButton#primary:hover { background:#c6dcff;}
QPushButton#primary:disabled { background:#343c4c;color:#93a0b6;}
QPushButton#flat,QToolButton {background:transparent;color:#b5bfd3;
border-radius:12px;padding:7px 9px;}
QPushButton#flat:hover,QToolButton:hover {background:#292f3b;}
QToolButton:checked {background:#344664;color:#dbe8ff;}
QToolButton::menu-indicator {image:none;}
QCheckBox::indicator {width:13px;height:13px;border:1px solid #727f96;border-radius:4px;}
QCheckBox::indicator:checked {background:#9ec3fb;border:3px solid #344c70;width:9px;height:9px;}
QComboBox::drop-down {border:none;width:22px;}
QComboBox::down-arrow,QDoubleSpinBox::down-arrow {image:url(kf:down.svg);width:11px;height:9px;}
QDoubleSpinBox::up-arrow {image:url(kf:up.svg);width:11px;height:9px;}
QDoubleSpinBox::up-button,QDoubleSpinBox::down-button {background:#323a4a;border:0;width:18px;}
QDoubleSpinBox::up-button:hover,QDoubleSpinBox::down-button:hover {background:#52678a;}
QToolButton {font-size:12px;}
QPushButton#chip {border-radius:14px;padding:5px 10px;color:#b8d2ff;background:#23324b;}
QMenu,QMenuBar,QMenuBar::item {background:#1d212a;}
QMenu {border:1px solid #39404c;border-radius:9px;padding:5px;}
QMenu::item {padding:7px 24px;}
QMenu::item:selected,QComboBox QAbstractItemView::item:selected,
QListWidget::item:selected {background:#354966;color:white;}
QSlider::groove:horizontal {height:5px;border-radius:2px;background:#424956;}
QSlider::handle:horizontal {width:13px;margin:-4px 0;border-radius:6px;background:#c4dcff;}
QSlider::sub-page:horizontal {background:#a8caff;border-radius:2px;}
QScrollArea,QListWidget {border:0;}
QListWidget {border-radius:10px;background:#181c23;}
QListWidget::item {padding:6px;}
QScrollBar {background:#171a20;border:0;}
QScrollBar:vertical {width:9px;}
QScrollBar:horizontal {height:9px;}
QScrollBar::handle {background:#475163;border-radius:4px;min-height:26px;min-width:26px;}
QScrollBar::add-line,QScrollBar::sub-line {height:0;width:0;}
QStatusBar {padding:2px 10px;}
QStatusBar::item {border:none;}
QToolTip {background:#303743;border:1px solid #414b5b;color:#edf2ff;padding:6px;}
QProgressBar {text-align:center;background:#252a33;border-radius:8px;}
QProgressBar::chunk {background:#3e5c86;border-radius:8px;}
QSplitter::handle {background:#121419;}
QDockWidget::title {padding:8px;background:#242832;}
QMessageBox QPushButton,QDialog QPushButton {min-width:64px;}
"""
