import os
import string
import time

import numpy as np
import pytest
from clips import gif, picture
from PIL import Image
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QPushButton, QWidget

from framecropper import i18n, theme, ui
from framecropper.canvas import dragged, fit, shaped
from framecropper.extractor import FrameSource
from framecropper.jobs import Player

app = QApplication.instance() or QApplication([])
theme.apply(app, dark=False)


def wait(done, seconds=30):
    end = time.time() + seconds
    while not done():
        assert time.time() < end, "timed out"
        app.processEvents()
        time.sleep(0.002)


@pytest.fixture
def win(tmp_path):
    settings = QSettings(str(tmp_path / "settings.ini"), QSettings.IniFormat)
    settings.setValue("language", "en")
    w = ui.MainWindow(settings)
    w.resize(1200, 780)
    w.show()
    yield w
    w._confirm_quit = lambda: True
    w.close()


def load(win, path):
    win.open_path(str(path))
    wait(lambda: win._open_job is None)
    app.processEvents()
    return win


@pytest.fixture
def sample(win, tmp_path):
    load(win, ui.SAMPLE)
    win.folder_edit.setText(str(tmp_path / "图片 out"))
    return win


def at(win, x, y):
    left, top, s = win.canvas._view()
    return QPointF(left + x * s, top + y * s).toPoint()


def drag(win, a, b):
    c = win.canvas
    QTest.mousePress(c, Qt.LeftButton, Qt.NoModifier, at(win, *a))
    QTest.mouseMove(c, at(win, (a[0] + b[0]) / 2, (a[1] + b[1]) / 2))
    QTest.mouseMove(c, at(win, *b))
    QTest.mouseRelease(c, Qt.LeftButton, Qt.NoModifier, at(win, *b))


def click(w):
    QTest.mouseClick(w, Qt.LeftButton, Qt.NoModifier, QPoint(9, w.height() // 2))


def fields(win):
    return tuple(win.box_sp[k].value() for k in "xywh")


def near(box, want, off=2):
    return all(abs(a - b) <= off for a, b in zip(box, want))


def export(win):
    win.export_btn.click()
    wait(lambda: win._export_job is None)


def test_drag_a_box_and_export_it(sample, tmp_path):
    drag(sample, (60, 200), (180, 290))
    assert near(sample.canvas.box, (60, 200, 120, 90))
    assert fields(sample) == sample.canvas.box
    sample._range_dragged(10, 24)
    assert sample.export_btn.text() == "Export 15 images"
    export(sample)
    out = tmp_path / "图片 out"
    assert sorted(os.listdir(out)) == [f"frame_{n:04d}.png" for n in range(1, 16)]
    x, y, w, h = sample.canvas.box
    src = FrameSource(ui.SAMPLE)
    for name, n in (("frame_0001.png", 10), ("frame_0015.png", 24)):
        assert np.array_equal(np.asarray(Image.open(out / name)), src.get_frame(n)[y:y + h, x:x + w])
    src.close()
    assert sample.result.kind == "ok" and sample.result.text.text() == "15 images saved"


def test_stray_click_keeps_the_box(sample):
    before = sample.canvas.box
    drag(sample, (20, 340), (20, 340))
    assert sample.canvas.box == before


def test_draw_over_the_full_frame(sample):
    sample._full_frame()
    drag(sample, (60, 200), (180, 290))
    assert near(sample.canvas.box, (60, 200, 120, 90))


def test_locked_size_only_moves(sample):
    sample.lock_cb.setChecked(True)
    drag(sample, (300, 120), (330, 140))
    assert near(sample.canvas.box, (174, 8, 352, 352))
    drag(sample, (100, 300), (100, 300))
    assert sample.canvas.box == (0, 8, 352, 352)
    assert not sample.box_sp["w"].isEnabled()


def test_typed_box_never_differs_from_the_real_one(sample):
    sample.box_sp["x"].setValue(500)
    assert fields(sample) == sample.canvas.box == (288, 4, 352, 352)
    assert sample.box_note.text() == "Box moved back inside the frame"
    sample.box_sp["w"].setValue(5000)
    assert fields(sample) == sample.canvas.box == (0, 4, 640, 352)
    assert "640 × 360" in sample.box_note.text()
    sample.box_sp["w"].setValue(100)
    assert not sample.box_note.isVisible()


def test_shape(sample):
    sample.shape_box.setCurrentIndex(4)
    assert sample.canvas.box[2:] == (352, 198)
    sample.box_sp["w"].setValue(320)
    assert sample.canvas.box[2:] == (320, 180)
    drag(sample, (20, 20), (220, 60))
    assert sample.canvas.box[2] / sample.canvas.box[3] == pytest.approx(16 / 9, abs=0.02)
    sample.shape_box.setCurrentIndex(sample.shape_box.count() - 1)
    assert sample.canvas.ratio == 16 / 5 and sample.ratio_w.isVisible()
    sample._full_frame()
    assert sample.canvas.box == (0, 80, 640, 200)


def test_folder_in_use_asks_first(sample, tmp_path):
    sample._range_dragged(0, 4)
    export(sample)
    sample._range_dragged(0, 1)
    sample.export_btn.click()
    assert sample._export_job is None
    assert "already has 5" in sample.result.text.text()
    sample.result.buttons[0].click()
    wait(lambda: sample._export_job is None)
    assert len(os.listdir(tmp_path / "图片 out")) == 2
    sample.export_btn.click()
    sample.result.buttons[1].click()
    wait(lambda: sample._export_job is None)
    assert len(os.listdir(tmp_path / "图片 out_2")) == 2
    assert sample.folder_edit.text().endswith("图片 out_2")


def slow_down(monkeypatch):
    real = ui.export_frames

    def slowly(source, progress, **kw):
        def told(done, total):
            time.sleep(0.02)
            progress(done, total)
        return real(source, progress=told, **kw)

    monkeypatch.setattr(ui, "export_frames", slowly)


def test_cancel_an_export(sample, tmp_path, monkeypatch):
    slow_down(monkeypatch)
    sample.export_btn.click()
    wait(lambda: sample.result.bar.value() > 3)
    assert not sample.open_btn.isEnabled() and not sample.export_btn.isVisible()
    assert sample.result.text.text().startswith("Saving ")
    sample.result.buttons[0].click()
    wait(lambda: sample._export_job is None)
    assert sample.result.text.text() == "Cancelled, nothing saved"
    assert not (tmp_path / "图片 out").exists()
    assert sample.export_btn.isEnabled()


def test_close_during_an_export(sample, tmp_path, monkeypatch):
    slow_down(monkeypatch)
    sample.export_btn.click()
    wait(lambda: sample.result.bar.value() > 3)
    sample._confirm_quit = lambda: False
    assert not sample.close() and sample.isVisible()
    sample._confirm_quit = lambda: True
    threads = list(sample._threads)
    assert sample.close()
    assert all(t.isFinished() for t in threads)
    assert not (tmp_path / "图片 out").exists()


def test_unwritable_folder(sample, tmp_path):
    (tmp_path / "taken").write_text("a file")
    sample.folder_edit.setText(str(tmp_path / "taken"))
    export(sample)
    assert sample.result.kind == "bad" and sample.result.text.text() == "This path is a file, not a folder."
    sample.folder_edit.setText("  ")
    export(sample)
    assert sample.result.text.text() == "Choose a folder first."


def test_bad_file_keeps_the_open_one(sample, tmp_path):
    (tmp_path / "笔记.mp4").write_text("not a video " * 100)
    load(sample, tmp_path / "笔记.mp4")
    assert sample.banner.kind == "bad" and sample.banner.lead.text() == "Could not open 笔记.mp4"
    assert sample.source.count == 100 and sample.export_btn.isEnabled()
    load(sample, ui.SAMPLE)
    assert not sample.banner.isVisible()


def test_example_export(win, tmp_path):
    win.sample_btn.click()
    wait(lambda: win._open_job is None)
    assert win.source.path == ui.SAMPLE
    assert win.canvas.box == ui.SAMPLE_BOX
    win.folder_edit.setText(str(tmp_path / "moon"))
    win.loop_btn.click()
    wait(lambda: win._loop_job is None)
    win.step_sp.setValue(5)
    assert win.export_btn.text() == "Export 10 images"
    export(win)
    files = sorted((tmp_path / "moon").glob("*.png"))
    assert len(files) == 10
    for i, file in enumerate(files):
        with Image.open(file) as pic:
            assert pic.size == (352, 352)
            assert np.array_equal(pic, win.source.get_frame(5 * i)[4:356, 144:496])


def test_find_loop(sample):
    sample.loop_btn.click()
    wait(lambda: sample._loop_job is None)
    assert (sample.first, sample.last) == (0, 49)
    assert sample.banner.text.text() == "Loop found, 50 frames"
    sample.box_sp["w"].setValue(120)
    assert not sample.banner.isVisible()
    sample._full_frame()
    sample.loop_btn.click()
    wait(lambda: sample._loop_job is None)
    assert (sample.first, sample.last) == (0, 49) and "No loop" in sample.banner.text.text()


def test_range_in_seconds(sample):
    sample.start_sp.setValue(1)
    sample.end_sp.setValue(2)
    assert (sample.first, sample.last) == (25, 49)
    sample._go(30)
    sample._start_here()
    sample._go(35)
    QTest.keyClick(sample.canvas, Qt.Key_O)
    assert (sample.first, sample.last) == (30, 35)
    sample.step_sp.setValue(4)
    assert sample.export_btn.text() == "Export 2 images"


def test_keys(sample):
    QTest.keyClick(sample.canvas, Qt.Key_Right, Qt.ShiftModifier)
    QTest.keyClick(sample.canvas, Qt.Key_Up)
    assert sample.canvas.box == (154, 3, 352, 352)
    QTest.keyClick(sample.canvas, Qt.Key_Period)
    QTest.keyClick(sample.timeline, Qt.Key_Right)
    assert sample.current == 2 and sample.frame_lbl.text() == "Frame 3 of 100"
    QTest.keyClick(sample.canvas, Qt.Key_Space)
    assert sample._player
    QTest.keyClick(sample.canvas, Qt.Key_Space)
    assert not sample._player


@pytest.mark.parametrize("name", ["whole_btn", "full_btn", "lock_cb", "zip_cb", "lang_btn", "settings_page"])
def test_a_click_gives_the_keys_back_to_the_picture(sample, name):
    sample.box_sp["w"].setValue(100)
    x = sample.box_sp["x"]
    x.setFocus()
    x.selectAll()
    QTest.keyClicks(x, "50")
    click(getattr(sample, name))
    assert sample.canvas.box[0] == (0 if name == "full_btn" else 50)
    sample.canvas.set_box((50, 34, 100, 200))
    QTest.keyClick(sample.focusWidget(), Qt.Key_Right)
    assert sample.canvas.box == (51, 34, 100, 200)
    QTest.keyClick(sample.focusWidget(), Qt.Key_Space)
    assert sample._player


@pytest.mark.parametrize("by", ["mouse", "keyboard"])
def test_the_picture_has_the_keys_after_a_job(sample, by):
    for button, job in ((sample.loop_btn, "_loop_job"), (sample.export_btn, "_export_job")):
        if by == "mouse":
            click(button)
        else:
            button.setFocus()
            QTest.keyClick(button, Qt.Key_Space)
        assert getattr(sample, job) and sample.focusWidget() is not sample.lang_btn
        wait(lambda: getattr(sample, job) is None)
        QTest.keyClick(sample.focusWidget(), Qt.Key_Space)
        assert sample._player and i18n.language() == "en"
        QTest.keyClick(sample.focusWidget(), Qt.Key_Space)
        assert not sample._player


def test_tab_goes_through_the_buttons(win):
    def tab():
        QTest.keyClick(win.focusWidget(), Qt.Key_Tab)
        return win.focusWidget()

    assert [tab() for _ in range(4)] == [win.open_btn, win.lang_btn, win.choose_btn, win.sample_btn]
    load(win, ui.SAMPLE)
    win.export_btn.setFocus()
    assert [tab() for _ in range(4)] == [win.open_btn, win.lang_btn, win.canvas, win.prev_btn]


def test_playback_stays_in_the_range(sample):
    sample._range_dragged(20, 29)
    seen = []
    show = sample._show
    sample._show = lambda i, arr: (seen.append(i), show(i, arr))
    sample._toggle_play()
    wait(lambda: len(seen) > 14 and 20 in seen[3:])
    sample._stop_play()
    assert set(seen) <= set(range(20, 30))
    ups = [b - a for a, b in zip(seen, seen[1:]) if b > a]
    assert len(ups) >= len(seen) - 1 - len(seen) // 3


def test_player_keeps_to_the_clock(tmp_path):
    src = FrameSource(str(gif(tmp_path / "g.gif", [picture(i) for i in range(4)], [100, 300, 100, 100])))
    when = {}
    p = Player(src, 0, 3, 1, 0)

    def got(player, i, arr):
        when.setdefault(i, time.monotonic())
        player.shown()

    p.frame.connect(got, Qt.DirectConnection)
    p.start()
    wait(lambda: len(when) == 4)
    p.stop()
    p.wait()
    assert 0.2 < when[2] - when[1] < 0.5


def test_resize_follows_the_box(sample):
    sample.resize_cb.setChecked(True)
    sample.out_w.setValue(80)
    assert sample.out_h.value() == 80 and sample.size_lbl.text() == "80 × 80 px"
    sample.box_sp["h"].setValue(176)
    assert sample.out_h.value() == 40
    sample.out_h.setValue(50)
    assert sample.out_w.value() == 100


def test_resize_keeps_to_a_set_ratio(sample):
    sample.resize_cb.setChecked(True)
    sample.box_sp["w"].setValue(152)
    sample.box_sp["h"].setValue(48)
    sample.out_w.setValue(159)
    sample.out_w.setValue(160)
    assert sample.size_lbl.text() == "160 × 51 px"
    sample.shape_box.setCurrentIndex(sample.shape_box.count() - 1)
    assert sample.canvas.box[2:] == (152, 48) and sample.size_lbl.text() == "160 × 50 px"


def test_both_languages(sample):
    assert set(i18n.EN) == set(i18n.ZH)
    names = lambda s: sorted(f[1] for f in string.Formatter().parse(s) if f[1])
    for key in i18n.EN:
        assert names(i18n.EN[key]) == names(i18n.ZH[key]), key

    sample.box_sp["w"].setValue(5000)
    sample.lang_btn.click()
    assert sample.export_btn.text() == "导出 100 张" and sample.lang_btn.text() == "English"
    assert sample.box_note.text() == "选框不能超出画面 (640 × 360)"
    assert sample.settings.value("language") == "zh"
    sample.lang_btn.click()
    assert sample.export_btn.text() == "Export 100 images"


@pytest.mark.parametrize("lang", ["en", "zh"])
def test_nothing_is_cut_off_in_the_smallest_window(sample, lang):
    if i18n.language() != lang:
        sample.lang_btn.click()
    sample.resize(100, 100)
    app.processEvents()
    assert sample.width() <= 1100
    for b in sample.findChildren(QPushButton):
        if b.isVisible() and b.text():
            assert b.width() >= b.sizeHint().width(), b.text()


def test_start_page_follows_the_window(win):
    heights = []
    for size in ((100, 100), (1920, 1080), (100, 100)):
        win.resize(*size)
        app.processEvents()
        page = win.stage.currentWidget()
        for w in page.findChildren(QWidget):
            assert page.rect().contains(w.geometry()) and w.width() >= w.sizeHint().width()
        heights.append(win.choose_btn.height())
    assert heights[0] == heights[2] < heights[1]


def test_cut_off_gif_says_so(win, tmp_path):
    path = gif(tmp_path / "half.gif", [picture(i) for i in range(12)])
    path.write_bytes(path.read_bytes()[:path.stat().st_size // 2])
    load(win, path)
    assert win.banner.isVisible() and str(win.source.count) in win.banner.text.text()
    win.box_sp["w"].setValue(40)
    assert not win.banner.isVisible()


def test_every_grip_stays_inside():
    rng = np.random.default_rng(3)
    size = (320, 180)
    for _ in range(4000):
        w, h = int(rng.integers(1, 321)), int(rng.integers(1, 181))
        box = (int(rng.integers(0, 321 - w)), int(rng.integers(0, 181 - h)), w, h)
        grip = str(rng.choice(["move", "n", "s", "e", "w", "ne", "nw", "se", "sw"]))
        ratio = [None, 1.0, 16 / 9, 9 / 16][rng.integers(0, 4)]
        x, y, w, h = dragged(box, grip, *(float(v) for v in rng.uniform(-400, 400, 2)), size, ratio)
        assert x >= 0 and y >= 0 and w >= 1 and h >= 1 and x + w <= 320 and y + h <= 180
        if ratio and grip != "move":
            assert abs(w / ratio - h) <= 1
        if grip == "move":
            assert (w, h) == box[2:]


def test_pulling_one_side_leaves_the_others():
    size = (320, 180)
    assert dragged((50, 40, 100, 60), "e", 20, 99, size) == (50, 40, 120, 60)
    assert dragged((50, 40, 100, 60), "nw", -10, 5, size) == (40, 45, 110, 55)
    assert dragged((50, 40, 100, 60), "w", 130, 0, size) == (150, 40, 30, 60)
    assert dragged((50, 40, 100, 50), "se", 20, 0, size, 2) == (50, 40, 120, 60)
    assert fit((300, 0, 100, 500), size) == (220, 0, 100, 180)
    assert shaped((0, 0, 320, 180), 1, size) == (70, 0, 180, 180)
