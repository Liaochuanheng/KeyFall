"""Exercise the v1 desktop, the media path and re-opening calibrated sessions."""

import shutil
import subprocess

import numpy as np
import pytest

pytest.importorskip("PySide6")
from PySide6.QtCore import QPoint, QSettings, Qt
from PySide6.QtGui import QImage, QPainter
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from keyfall.audio.reference import Soundtrack, decode
from keyfall.audio.wav import write_wav
from keyfall.gui.main_window import MainWindow
from keyfall.gui.render.encode import ExportCancelled, ExportError, export_video
from keyfall.gui.render.scene import Appearance
from keyfall.gui.render.waterfall import KEYBOARD_RATIO, KEYS, WaterfallRenderer
from keyfall.io.project import Project, load_project, save_project
from keyfall.model import Hand, Note, Score, Tempo
from keyfall.playback.timeline import Timeline

needs_ffmpeg = pytest.mark.skipif(shutil.which("ffmpeg") is None, reason="ffmpeg missing")


@pytest.fixture(scope="session")
def app():
    return QApplication.instance() or QApplication([])


def test_document_reopens_including_custom_palette_and_relative_media(tmp_path, sample_score):
    path = tmp_path / "project.keyfall"
    image = tmp_path / "photo.png"
    track = tmp_path / "source.mp4"
    doc = Project(
        sample_score,
        (image,),
        Appearance(media=str(image), right="#a3e9ba"),
        Soundtrack(str(track), 0.133, "mix"),
    )
    doc.set_anchors([(960, 1.25), (1920, 2.5)])
    save_project(doc, path)
    assert str(tmp_path) not in path.read_text(encoding="utf8")
    loaded = load_project(path)
    assert loaded == doc
    assert Timeline(loaded.score).tick_to_seconds(1920) == pytest.approx(2.5)
    loaded.set_anchors([])
    assert loaded.score.tempos == [Tempo(0, 120)]
    # Saving should not leave a stale partial project.
    assert list(tmp_path.iterdir()) == [path]


@pytest.fixture
def window(tmp_path, monkeypatch, app):
    QSettings.setPath(QSettings.Format.IniFormat, QSettings.Scope.UserScope, str(tmp_path))
    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    monkeypatch.setattr("keyfall.gui.transport.find_soundfont", lambda: None)
    win = MainWindow()
    win.show()
    app.processEvents()
    yield win
    win._dirty = False
    win.close()
    win.deleteLater()
    app.processEvents()


def test_edit_calibrate_save_and_reopen(window, tmp_path, app):
    window.studio.go(2)
    panel = window.studio.inspector
    panel.bpm.setValue(70)
    panel.bpm.editingFinished.emit()
    assert window._playback.timeline.tick_to_seconds(480) == pytest.approx(60 / 70)
    window._playback.seek(960)
    panel.target.setValue(2.1)
    panel._add_anchor()
    assert window._playback.timeline.tick_to_seconds(960) == pytest.approx(2.1)
    window.studio.go(3)
    panel._change(right="#33aaee", lookahead=3.3, glow=False)
    path = tmp_path / "a.keyfall"
    assert window._write(path)
    window.open_paths([path])
    assert not window._dirty
    assert window._waterfall.style_options.right == "#33aaee"
    assert window.project.anchors == [(960, 2.1)]
    window.studio.go(0)
    app.processEvents()
    slider = window._playback.bar._slider
    QTest.mouseClick(slider, Qt.MouseButton.LeftButton, pos=QPoint(slider.width() // 2, 8))
    assert abs(window._playback.tick - window.project.score.end_tick / 2) < 30
    window.studio.fullscreen()
    assert window.studio._focus
    window.studio.restore()
    assert not window.studio._focus


def test_custom_render_matches_trigger_frame_with_unison_and_out_of_range(app):
    s = Score(notes=[Note(60, 480, 480, hand) for hand in Hand] + [Note(8, 480, 480, Hand.LEFT)])
    style = Appearance(
        right="#ff0000",
        left="#ff0000",
        background="#112233",
        stars=False,
        lines=False,
        glow=False,
        labels=False,
    )
    render = WaterfallRenderer(s, Timeline(s), style=style)
    image = QImage(960, 540, QImage.Format.Format_RGB32)
    x = round(KEYS[60][1] * 960)
    for sec, triggered in [(0.48, False), (0.5, True), (0.8, True), (1.0, False)]:
        with QPainter(image) as painter:
            render.render(painter, 960, 540, sec)
        color = image.pixelColor(x, 500)
        assert (color.red() > color.green() + 100) is triggered
        assert image.pixelColor(8, 8).name() == style.background
    assert image.pixelColor(x, int(540 * (1 - KEYBOARD_RATIO)) - 20).name() == style.background


@needs_ffmpeg
def test_video_background_loops_and_audio_is_synced(app, tmp_path):
    rate = 44100
    wave = tmp_path / "原曲.wav"
    audio = np.zeros((rate, 2), dtype="f")
    audio[round(0.4 * rate) : round(0.45 * rate)] = 0.5
    write_wav(wave, audio, rate)
    bg = tmp_path / "loop.mp4"
    subprocess.run(
        [
            "ffmpeg",
            "-v",
            "error",
            "-f",
            "lavfi",
            "-i",
            "color=blue:s=160x90:r=10:d=0.2",
            "-c:v",
            "libx264",
            str(bg),
        ],
        check=True,
    )
    out = tmp_path / "out.mp4"
    s = Score(notes=[Note(64, 240, 240, Hand.RIGHT)])
    export_video(
        s,
        out,
        None,
        size=(320, 180),
        fps=30,
        lead=0.1,
        style=Appearance(media=str(bg), dim=0),
        track=Soundtrack(str(wave), 0.15, "source"),
    )
    pcm = decode(out, rate, 1)
    first = np.flatnonzero(np.abs(pcm[:, 0]) > 0.1)[0]
    assert first / rate == pytest.approx(0.35, abs=0.005)
    raw = subprocess.check_output(
        [
            "ffmpeg",
            "-v",
            "error",
            "-ss",
            "0.8",
            "-i",
            str(out),
            "-frames:v",
            "1",
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-",
        ]
    )
    assert np.frombuffer(raw, np.uint8).reshape(180, 320, 3)[30, 30, 2] > 190
    track = Soundtrack(str(wave), -0.1, "source")
    assert np.argmax(track.render(0, 1, 1, rate)[:, 0]) / rate == pytest.approx(0.5, abs=0.001)
    before = bg.read_bytes()
    with pytest.raises(ExportError, match="覆盖"):
        export_video(s, bg, None, style=Appearance(media=str(bg)), track=track)
    assert bg.read_bytes() == before


@needs_ffmpeg
def test_cancel_during_piano_render_leaves_existing_video(tmp_path, sample_score):
    class Piano:
        tail_seconds = 0.2

    path = tmp_path / "existing.mp4"
    path.write_bytes(b"unchanged")
    with pytest.raises(ExportCancelled):
        export_video(sample_score, path, Piano(), cancelled=lambda: True)
    assert path.read_bytes() == b"unchanged"
