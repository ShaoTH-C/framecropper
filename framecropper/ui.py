from __future__ import annotations

import os

import numpy as np
from PySide6.QtCore import QElapsedTimer, QObject, QPoint, QRectF, Qt, QThread, Signal
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSlider,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from .exporter import export_frames, process_frame
from .extractor import FrameSource
from .loopdetect import collect_signatures, find_loop_period

HANDLE_PX = 8
MIN_SIZE = 1


ICON_PATH = os.path.join(os.path.dirname(__file__), "..", "assets", "icon.ico")


def app_icon() -> QIcon:
    return QIcon(ICON_PATH) if os.path.isfile(ICON_PATH) else QIcon()


def numpy_to_qpixmap(arr: np.ndarray) -> QPixmap:
    arr = np.ascontiguousarray(arr)
    h, w = arr.shape[:2]
    qimg = QImage(arr.data, w, h, 3 * w, QImage.Format_RGB888)
    return QPixmap.fromImage(qimg)


class ImageCanvas(QWidget):
    rectChanged = Signal(int, int, int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(480, 320)
        self.setMouseTracking(True)
        self._pixmap: QPixmap | None = None
        self._img_w = 0
        self._img_h = 0
        self._rect = QRectF()
        self.locked = False
        self.lock_ratio = False
        self.ratio = 16 / 9
        self.black_outside = False
        self._scale = 1.0
        self._off = QPoint(0, 0)
        self._mode = None
        self._press_img = (0.0, 0.0)
        self._press_rect = QRectF()

    def set_frame(self, arr: np.ndarray):
        self._pixmap = numpy_to_qpixmap(arr)
        self._img_h, self._img_w = arr.shape[:2]
        self.update()

    def set_image_size(self, w: int, h: int):
        self._img_w, self._img_h = int(w), int(h)

    def set_rect(self, x, y, w, h, emit=True):
        r = self._clamp(QRectF(float(x), float(y), float(w), float(h)))
        self._rect = r
        if emit:
            self._emit()
        self.update()

    def rect_ints(self):
        r = self._rect
        return int(round(r.x())), int(round(r.y())), int(round(r.width())), int(round(r.height()))

    def set_locked(self, locked: bool):
        self.locked = bool(locked)

    def set_lock_ratio(self, on: bool):
        self.lock_ratio = bool(on)

    def set_ratio(self, r: float):
        if r and r > 0:
            self.ratio = float(r)

    def set_black_outside(self, on: bool):
        self.black_outside = bool(on)
        self.update()

    def _recompute_transform(self):
        if self._img_w <= 0 or self._img_h <= 0:
            self._scale = 1.0
            self._off = QPoint(0, 0)
            return
        ww, wh = self.width(), self.height()
        self._scale = min(ww / self._img_w, wh / self._img_h)
        dw = self._img_w * self._scale
        dh = self._img_h * self._scale
        self._off = QPoint(int((ww - dw) / 2), int((wh - dh) / 2))

    def _img_to_widget(self, ix, iy):
        return QPoint(int(ix * self._scale + self._off.x()), int(iy * self._scale + self._off.y()))

    def _widget_to_img(self, wx, wy):
        if self._scale == 0:
            return 0.0, 0.0
        return (wx - self._off.x()) / self._scale, (wy - self._off.y()) / self._scale

    def _clamp(self, r: QRectF) -> QRectF:
        w = min(max(r.width(), MIN_SIZE), self._img_w)
        h = min(max(r.height(), MIN_SIZE), self._img_h)
        x = min(max(r.x(), 0), self._img_w - w)
        y = min(max(r.y(), 0), self._img_h - h)
        return QRectF(x, y, w, h)

    def _emit(self):
        x, y, w, h = self.rect_ints()
        self.rectChanged.emit(x, y, w, h)

    def _handle_at(self, pos: QPoint):
        if self._rect.isEmpty():
            return None
        r = self._rect
        cx = {"w": r.left(), "e": r.right(), "": r.center().x()}
        cy = {"n": r.top(), "s": r.bottom(), "": r.center().y()}
        names = ["nw", "n", "ne", "w", "e", "sw", "s", "se"]
        for name in names:
            hx = cx["w" if "w" in name else "e" if "e" in name else ""]
            hy = cy["n" if "n" in name else "s" if "s" in name else ""]
            wp = self._img_to_widget(hx, hy)
            if abs(pos.x() - wp.x()) <= HANDLE_PX and abs(pos.y() - wp.y()) <= HANDLE_PX:
                return name
        tl = self._img_to_widget(r.left(), r.top())
        br = self._img_to_widget(r.right(), r.bottom())
        if tl.x() <= pos.x() <= br.x() and tl.y() <= pos.y() <= br.y():
            return "move"
        return None

    def resizeEvent(self, e):
        self._recompute_transform()
        super().resizeEvent(e)

    def mousePressEvent(self, e):
        if self._img_w <= 0:
            return
        ix, iy = self._widget_to_img(e.position().x(), e.position().y())
        self._press_img = (ix, iy)
        self._press_rect = QRectF(self._rect)
        handle = self._handle_at(e.position().toPoint())

        if self.locked:
            w, h = self._rect.width(), self._rect.height()
            self._rect = self._clamp(QRectF(ix - w / 2, iy - h / 2, w, h))
            self._mode = "move"
            self._press_rect = QRectF(self._rect)
            self._press_img = (ix, iy)
            self._emit()
            self.update()
            return

        if handle in (None,):
            self._mode = "new"
            self._rect = QRectF(ix, iy, MIN_SIZE, MIN_SIZE)
        elif handle == "move":
            self._mode = "move"
        else:
            self._mode = handle
        self.update()

    def mouseMoveEvent(self, e):
        if self._img_w <= 0:
            return
        ix, iy = self._widget_to_img(e.position().x(), e.position().y())
        if self._mode is None:
            self.setCursor(self._cursor_for(self._handle_at(e.position().toPoint())))
            return

        if self._mode == "new":
            ax, ay = self._press_img
            if self.lock_ratio:
                self._rect = self._ratio_from_anchor(ax, ay, ix, iy)
            else:
                self._rect = self._clamp(QRectF(min(ax, ix), min(ay, iy), abs(ix - ax), abs(iy - ay)))
        elif self._mode == "move":
            dx = ix - self._press_img[0]
            dy = iy - self._press_img[1]
            r = QRectF(self._press_rect)
            r.moveTo(r.x() + dx, r.y() + dy)
            self._rect = self._clamp(r)
        elif self.lock_ratio:
            self._rect = self._resize_ratio(self._press_rect, self._mode, ix, iy)
        else:
            self._rect = self._clamp(self._resize(self._press_rect, self._mode, ix, iy))
        self._emit()
        self.update()

    def mouseReleaseEvent(self, e):
        self._mode = None

    def _resize(self, base: QRectF, handle: str, ix, iy) -> QRectF:
        left, top, right, bottom = base.left(), base.top(), base.right(), base.bottom()
        if "n" in handle:
            top = iy
        if "s" in handle:
            bottom = iy
        if "w" in handle:
            left = ix
        if "e" in handle:
            right = ix
        if right < left:
            left, right = right, left
        if bottom < top:
            top, bottom = bottom, top
        return QRectF(left, top, right - left, bottom - top)

    def _ratio_from_anchor(self, ax, ay, ix, iy) -> QRectF:
        r = self.ratio
        dirx = 1 if ix >= ax else -1
        diry = 1 if iy >= ay else -1
        max_w = (self._img_w - ax) if dirx > 0 else ax
        max_h = (self._img_h - ay) if diry > 0 else ay
        w = min(abs(ix - ax), max_w, max_h * r)
        w = max(w, MIN_SIZE)
        h = w / r
        left = ax if dirx > 0 else ax - w
        top = ay if diry > 0 else ay - h
        return QRectF(left, top, w, h)

    def _resize_ratio(self, base: QRectF, handle: str, ix, iy) -> QRectF:
        r = self.ratio
        ax = base.left() if ("e" in handle or handle in ("n", "s")) else base.right()
        ay = base.top() if ("s" in handle or handle in ("e", "w")) else base.bottom()
        if handle in ("n", "s"):
            w = abs(iy - ay) * r
        else:
            w = abs(ix - ax)
        dirx = -1 if "w" in handle else 1
        diry = -1 if "n" in handle else 1
        max_w = (self._img_w - ax) if dirx > 0 else ax
        max_h = (self._img_h - ay) if diry > 0 else ay
        w = min(w, max_w, max_h * r)
        w = max(w, MIN_SIZE)
        h = w / r
        left = ax if dirx > 0 else ax - w
        top = ay if diry > 0 else ay - h
        return QRectF(left, top, w, h)

    def _cursor_for(self, handle):
        m = {
            "nw": Qt.SizeFDiagCursor, "se": Qt.SizeFDiagCursor,
            "ne": Qt.SizeBDiagCursor, "sw": Qt.SizeBDiagCursor,
            "n": Qt.SizeVerCursor, "s": Qt.SizeVerCursor,
            "w": Qt.SizeHorCursor, "e": Qt.SizeHorCursor,
            "move": Qt.SizeAllCursor,
        }
        if self.locked:
            return Qt.SizeAllCursor if handle else Qt.CrossCursor
        return m.get(handle, Qt.CrossCursor)

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(0, 0, 0) if self.black_outside else QColor(30, 30, 30))
        self._recompute_transform()
        if self._pixmap is None:
            p.setPen(QColor(160, 160, 160))
            p.drawText(self.rect(), Qt.AlignCenter, "打开一个视频或 GIF 开始")
            return
        target = QRectF(
            self._off.x(), self._off.y(),
            self._img_w * self._scale, self._img_h * self._scale,
        )
        p.drawPixmap(target, self._pixmap, QRectF(self._pixmap.rect()))

        if self._rect.isEmpty():
            return
        tl = self._img_to_widget(self._rect.left(), self._rect.top())
        br = self._img_to_widget(self._rect.right(), self._rect.bottom())
        wrect = QRectF(tl.x(), tl.y(), br.x() - tl.x(), br.y() - tl.y())
        p.setBrush(QColor(0, 0, 0, 255 if self.black_outside else 110))
        p.setPen(Qt.NoPen)
        p.drawRect(QRectF(target.left(), target.top(), target.width(), wrect.top() - target.top()))
        p.drawRect(QRectF(target.left(), wrect.bottom(), target.width(), target.bottom() - wrect.bottom()))
        p.drawRect(QRectF(target.left(), wrect.top(), wrect.left() - target.left(), wrect.height()))
        p.drawRect(QRectF(wrect.right(), wrect.top(), target.right() - wrect.right(), wrect.height()))

        p.setBrush(Qt.NoBrush)
        pen = QPen(QColor(0, 200, 255), 1.5)
        p.setPen(pen)
        p.drawRect(wrect)

        if not self.locked:
            p.setBrush(QColor(0, 200, 255))
            p.setPen(Qt.NoPen)
            for hx, hy in self._handle_points():
                p.drawRect(QRectF(hx - HANDLE_PX / 2, hy - HANDLE_PX / 2, HANDLE_PX, HANDLE_PX))

        x, y, w, h = self.rect_ints()
        label = f"{w}x{h}  @({x},{y})"
        p.setPen(QColor(255, 255, 0))
        p.drawText(int(wrect.left()), int(max(wrect.top() - 6, 12)), label)

    def _handle_points(self):
        r = self._rect
        xs = {"w": r.left(), "c": r.center().x(), "e": r.right()}
        ys = {"n": r.top(), "c": r.center().y(), "s": r.bottom()}
        pts = []
        for name in ["nw", "n", "ne", "w", "e", "sw", "s", "se"]:
            hx = xs["w" if "w" in name else "e" if "e" in name else "c"]
            hy = ys["n" if "n" in name else "s" if "s" in name else "c"]
            wp = self._img_to_widget(hx, hy)
            pts.append((wp.x(), wp.y()))
        return pts


class PixelPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(220, 130)
        self._pix: QPixmap | None = None

    def set_image(self, arr):
        self._pix = numpy_to_qpixmap(arr) if (arr is not None and arr.size) else None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor(18, 18, 18))
        if self._pix is None:
            p.setPen(QColor(120, 120, 120))
            p.drawText(self.rect(), Qt.AlignCenter, "像素预览")
            return
        iw, ih = self._pix.width(), self._pix.height()
        s = min(self.width() / iw, self.height() / ih)
        dw, dh = iw * s, ih * s
        x = (self.width() - dw) / 2
        y = (self.height() - dh) / 2
        p.setRenderHint(QPainter.SmoothPixmapTransform, False)
        p.drawPixmap(QRectF(x, y, dw, dh), self._pix, QRectF(self._pix.rect()))


class ExportWorker(QObject):
    progress = Signal(int, int)
    finished = Signal(int, str)
    error = Signal(str)

    def __init__(self, path, rect, out_dir, fmt, make_zip, step, target_size, resample,
                 start, end, dedup_thresh):
        super().__init__()
        self.path = path
        self.rect = rect
        self.out_dir = out_dir
        self.fmt = fmt
        self.make_zip = make_zip
        self.step = step
        self.target_size = target_size
        self.resample = resample
        self.start = start
        self.end = end
        self.dedup_thresh = dedup_thresh

    def run(self):
        try:
            src = FrameSource(self.path)
            saved, zip_path = export_frames(
                src, self.rect, self.out_dir, self.fmt, self.make_zip,
                step=self.step, target_size=self.target_size, resample=self.resample,
                start=self.start, end=self.end, dedup_thresh=self.dedup_thresh,
                progress=lambda d, t: self.progress.emit(d, t),
            )
            src.close()
            self.finished.emit(saved, zip_path or "")
        except Exception as exc:
            self.error.emit(str(exc))


class RangeSlider(QSlider):
    def __init__(self, parent=None):
        super().__init__(Qt.Horizontal, parent)
        self._lo = 0
        self._hi = -1

    def set_band(self, lo, hi):
        self._lo, self._hi = lo, hi
        self.update()

    def paintEvent(self, e):
        super().paintEvent(e)
        span = self.maximum() - self.minimum()
        if self._hi <= self._lo or span <= 0:
            return
        m = 7
        usable = max(self.width() - 2 * m, 1)
        x0 = m + (self._lo - self.minimum()) / span * usable
        x1 = m + (self._hi - self.minimum()) / span * usable
        p = QPainter(self)
        y = self.height() / 2
        p.fillRect(QRectF(x0, y - 2, x1 - x0, 4), QColor(0, 200, 255, 150))


class LoopDetectWorker(QObject):
    progress = Signal(int, int)
    finished = Signal(int, int)
    error = Signal(str)

    def __init__(self, path, count, fps):
        super().__init__()
        self.path = path
        self.count = count
        self.fps = fps

    def run(self):
        try:
            src = FrameSource(self.path, count=self.count, fps=self.fps)
            sigs = collect_signatures(src, progress=lambda d, t: self.progress.emit(d, t))
            src.close()
            period = find_loop_period(sigs)
            self.finished.emit(period or 0, len(sigs))
        except Exception as exc:
            self.error.emit(str(exc))


class PlaybackWorker(QObject):
    frame_ready = Signal(int, object)
    finished = Signal()

    def __init__(self, path, start, end, rate, count, src_fps):
        super().__init__()
        self.path = path
        self.start = start
        self.end = end
        self.rate = max(rate, 0.1)
        self.count = count
        self.src_fps = src_fps
        self._running = True

    def stop(self):
        self._running = False

    def run(self):
        import time

        try:
            src = FrameSource(self.path, count=self.count, fps=self.src_fps)
        except Exception:
            self.finished.emit()
            return
        a, b = self.start, self.end
        cur = a
        self.frame_ready.emit(a, src.get_frame(a))
        t0 = time.monotonic()
        anchor = a
        while self._running:
            if b <= a:
                time.sleep(0.05)
                continue
            now = time.monotonic()
            target = anchor + int((now - t0) * self.rate)
            if target > b:
                anchor = a
                t0 = now
                cur = a
                self.frame_ready.emit(a, src.get_frame(a))
                continue
            if target > cur:
                cur = target
                self.frame_ready.emit(cur, src.get_frame(cur))
            due = t0 + (cur + 1 - anchor) / self.rate
            s = due - time.monotonic()
            time.sleep(min(s, 0.1) if s > 0 else 0)
        src.close()
        self.finished.emit()


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("FrameCropper")
        self.setWindowIcon(app_icon())
        self.resize(1280, 860)
        self.source: FrameSource | None = None
        self.path = None
        self._thread = None
        self._worker = None
        self._cur_frame = None
        self._comp_driver = "w"
        self._play_thread = None
        self._play_worker = None
        self._pp_clock = QElapsedTimer()
        self._pp_last_ms = 0
        self._build_ui()

    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)

        self.canvas = ImageCanvas()
        self.canvas.rectChanged.connect(self._on_canvas_rect)
        root.addWidget(self.canvas, 1)

        side_host = QWidget()
        side = QVBoxLayout(side_host)
        side.setSpacing(8)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setMinimumWidth(430)
        scroll.setMaximumWidth(470)
        scroll.setWidget(side_host)
        root.addWidget(scroll, 0)

        src_box, src_l = self._group("来源")
        self.open_btn = QPushButton("打开视频 / GIF")
        self.open_btn.clicked.connect(self._open)
        src_l.addWidget(self.open_btn)
        self.info_lbl = QLabel("未加载")
        self.info_lbl.setWordWrap(True)
        src_l.addWidget(self.info_lbl)
        side.addWidget(src_box)

        play_box, play_l = self._group("播放 / 时间区间")
        nav = QHBoxLayout()
        self.play_btn = QPushButton("▶")
        self.play_btn.setFixedWidth(36)
        self.play_btn.setEnabled(False)
        self.play_btn.clicked.connect(self._toggle_play)
        self.frame_slider = RangeSlider()
        self.frame_slider.setEnabled(False)
        self.frame_slider.valueChanged.connect(self._on_slider)
        self.frame_spin = QSpinBox()
        self.frame_spin.setEnabled(False)
        self.frame_spin.valueChanged.connect(self.frame_slider.setValue)
        nav.addWidget(self.play_btn)
        nav.addWidget(self.frame_slider, 1)
        nav.addWidget(self.frame_spin)
        play_l.addLayout(nav)
        info_row = QHBoxLayout()
        self.frame_lbl = QLabel("- / -")
        info_row.addWidget(self.frame_lbl)
        info_row.addStretch(1)
        info_row.addWidget(QLabel("倍速"))
        self.speed_combo = QComboBox()
        for s in ("0.25x", "0.5x", "1x", "2x", "4x"):
            self.speed_combo.addItem(s)
        self.speed_combo.setCurrentText("1x")
        self.speed_combo.currentIndexChanged.connect(self._on_speed_changed)
        info_row.addWidget(self.speed_combo)
        play_l.addLayout(info_row)
        range_row = QHBoxLayout()
        range_row.addWidget(QLabel("区间(秒)"))
        self.sp_start = QDoubleSpinBox(); self.sp_start.setDecimals(3); self.sp_start.setEnabled(False)
        self.sp_end = QDoubleSpinBox(); self.sp_end.setDecimals(3); self.sp_end.setEnabled(False)
        self.sp_start.valueChanged.connect(self._on_range_changed)
        self.sp_end.valueChanged.connect(self._on_range_changed)
        dash = QLabel("–"); dash.setAlignment(Qt.AlignCenter); dash.setFixedWidth(12)
        range_row.addWidget(self.sp_start, 1)
        range_row.addWidget(dash)
        range_row.addWidget(self.sp_end, 1)
        play_l.addLayout(range_row)
        rbtn_row = QHBoxLayout()
        self.start_here_btn = QPushButton("起=当前"); self.start_here_btn.setEnabled(False)
        self.end_here_btn = QPushButton("止=当前"); self.end_here_btn.setEnabled(False)
        self.start_here_btn.clicked.connect(lambda: self._set_range_here("start"))
        self.end_here_btn.clicked.connect(lambda: self._set_range_here("end"))
        rbtn_row.addWidget(self.start_here_btn)
        rbtn_row.addWidget(self.end_here_btn)
        self.detect_btn = QPushButton("检测循环")
        self.detect_btn.setEnabled(False)
        self.detect_btn.clicked.connect(self._detect_loop)
        rbtn_row.addWidget(self.detect_btn)
        play_l.addLayout(rbtn_row)
        self.range_lbl = QLabel("")
        self.range_lbl.setStyleSheet("color: gray; font-size: 11px;")
        play_l.addWidget(self.range_lbl)
        side.addWidget(play_box)

        sel_box, sel_l = self._group("选区 (源像素)")
        grid = QGridLayout()
        self.sp_x = self._spin()
        self.sp_y = self._spin()
        self.sp_w = self._spin(minimum=1)
        self.sp_h = self._spin(minimum=1)
        grid.addWidget(QLabel("X"), 0, 0); grid.addWidget(self.sp_x, 0, 1)
        grid.addWidget(QLabel("Y"), 0, 2); grid.addWidget(self.sp_y, 0, 3)
        grid.addWidget(QLabel("W"), 1, 0); grid.addWidget(self.sp_w, 1, 1)
        grid.addWidget(QLabel("H"), 1, 2); grid.addWidget(self.sp_h, 1, 3)
        sel_l.addLayout(grid)
        self.sp_x.valueChanged.connect(self._on_pos_spin)
        self.sp_y.valueChanged.connect(self._on_pos_spin)
        self.sp_w.valueChanged.connect(lambda _v: self._on_size_spin("w"))
        self.sp_h.valueChanged.connect(lambda _v: self._on_size_spin("h"))
        opt_row = QHBoxLayout()
        self.lock_cb = QCheckBox("锁定尺寸")
        self.lock_cb.toggled.connect(self._on_lock)
        self.ratio_cb = QCheckBox("锁定比例")
        self.ratio_cb.toggled.connect(self._on_lock_ratio)
        self.sp_rw = QSpinBox(); self.sp_rw.setRange(1, 100000); self.sp_rw.setValue(16)
        self.sp_rh = QSpinBox(); self.sp_rh.setRange(1, 100000); self.sp_rh.setValue(9)
        self.sp_rw.valueChanged.connect(self._on_ratio_changed)
        self.sp_rh.valueChanged.connect(self._on_ratio_changed)
        opt_row.addWidget(self.lock_cb)
        opt_row.addWidget(self.ratio_cb)
        opt_row.addWidget(self.sp_rw)
        opt_row.addWidget(QLabel(":"))
        opt_row.addWidget(self.sp_rh)
        sel_l.addLayout(opt_row)
        self.black_cb = QCheckBox("预览: 选区外纯黑")
        self.black_cb.toggled.connect(self.canvas.set_black_outside)
        sel_l.addWidget(self.black_cb)
        side.addWidget(sel_box)

        comp_box, comp_l = self._group("压缩像素 / 预览 (等比例)")
        comp_row = QHBoxLayout()
        self.comp_cb = QCheckBox("压缩到")
        self.comp_cb.toggled.connect(self._on_comp_toggle)
        self.sp_tw = QSpinBox(); self.sp_tw.setRange(1, 100000); self.sp_tw.setValue(160)
        self.sp_th = QSpinBox(); self.sp_th.setRange(1, 100000); self.sp_th.setValue(50)
        self.sp_tw.valueChanged.connect(lambda _v: self._on_comp_size("w"))
        self.sp_th.valueChanged.connect(lambda _v: self._on_comp_size("h"))
        comp_row.addWidget(self.comp_cb)
        comp_row.addWidget(self.sp_tw)
        comp_row.addWidget(QLabel("x"))
        comp_row.addWidget(self.sp_th)
        comp_row.addWidget(QLabel("px"))
        self.res_combo = QComboBox()
        self.res_combo.addItems(["平滑", "锐利"])
        self.res_combo.currentIndexChanged.connect(self._on_comp_changed)
        comp_row.addWidget(self.res_combo)
        comp_l.addLayout(comp_row)
        self.comp_hint = QLabel("填一个，另一个按选区比例自动")
        self.comp_hint.setStyleSheet("color: gray; font-size: 11px;")
        comp_l.addWidget(self.comp_hint)
        self.pixel_preview = PixelPreview()
        comp_l.addWidget(self.pixel_preview)
        self.pixel_lbl = QLabel("像素预览")
        comp_l.addWidget(self.pixel_lbl)
        side.addWidget(comp_box)

        exp_box, exp_l = self._group("导出")
        out_row = QHBoxLayout()
        self.out_edit = QLineEdit()
        self.out_edit.setPlaceholderText("输出文件夹")
        out_btn = QPushButton("...")
        out_btn.setFixedWidth(32)
        out_btn.clicked.connect(self._pick_out)
        out_row.addWidget(self.out_edit, 1); out_row.addWidget(out_btn)
        exp_l.addLayout(out_row)
        fmt_row = QHBoxLayout()
        fmt_row.addWidget(QLabel("格式"))
        self.fmt_combo = QComboBox()
        self.fmt_combo.addItems(["PNG", "JPG"])
        fmt_row.addWidget(self.fmt_combo, 1)
        self.zip_cb = QCheckBox("打包 .zip")
        fmt_row.addWidget(self.zip_cb)
        exp_l.addLayout(fmt_row)
        step_row = QHBoxLayout()
        step_row.addWidget(QLabel("帧间隔"))
        self.sp_step = QSpinBox()
        self.sp_step.setRange(1, 100000)
        self.sp_step.setValue(1)
        self.sp_step.valueChanged.connect(self._update_export_count)
        step_row.addWidget(self.sp_step)
        step_row.addWidget(QLabel("每 N 帧取 1"))
        step_row.addStretch(1)
        exp_l.addLayout(step_row)
        dedup_row = QHBoxLayout()
        self.dedup_cb = QCheckBox("跳过相似帧")
        self.dedup_cb.toggled.connect(self._update_export_count)
        self.sp_dedup = QDoubleSpinBox()
        self.sp_dedup.setDecimals(1); self.sp_dedup.setRange(0.1, 50.0); self.sp_dedup.setValue(1.0)
        dedup_row.addWidget(self.dedup_cb)
        dedup_row.addWidget(QLabel("阈值"))
        dedup_row.addWidget(self.sp_dedup)
        dedup_row.addStretch(1)
        exp_l.addLayout(dedup_row)
        self.count_lbl = QLabel("将导出: -")
        exp_l.addWidget(self.count_lbl)
        self.export_btn = QPushButton("导出全部帧")
        self.export_btn.setEnabled(False)
        self.export_btn.clicked.connect(self._export)
        exp_l.addWidget(self.export_btn)
        self.progress = QProgressBar()
        self.progress.setVisible(False)
        exp_l.addWidget(self.progress)
        self.status_lbl = QLabel("")
        self.status_lbl.setWordWrap(True)
        exp_l.addWidget(self.status_lbl)
        side.addWidget(exp_box)

        side.addStretch(1)

    def _group(self, title):
        box = QGroupBox(title)
        lay = QVBoxLayout(box)
        lay.setSpacing(6)
        return box, lay

    def _spin(self, minimum=0, value=0):
        sp = QSpinBox()
        sp.setMaximum(100000)
        sp.setMinimum(minimum)
        sp.setValue(value)
        sp.setEnabled(False)
        return sp

    def _hline(self):
        line = QFrame()
        line.setFrameShape(QFrame.HLine)
        line.setFrameShadow(QFrame.Sunken)
        return line

    def _open(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "选择视频或 GIF", "",
            "媒体 (*.mp4 *.avi *.mov *.mkv *.webm *.m4v *.wmv *.gif);;所有文件 (*.*)",
        )
        if not path:
            return
        try:
            src = FrameSource(path)
        except Exception as exc:
            QMessageBox.critical(self, "打开失败", str(exc))
            return
        self._stop_playback()
        if self.source:
            self.source.close()
        self.source = src
        self.path = path
        self._on_loaded()

    def _on_loaded(self):
        s = self.source
        self.canvas.set_image_size(s.width, s.height)
        self.info_lbl.setText(
            f"{os.path.basename(self.path)}\n{s.width}x{s.height} · {s.count} 帧 · {s.fps:.1f} fps"
        )
        for sp, mx in ((self.sp_x, s.width - 1), (self.sp_y, s.height - 1),
                       (self.sp_w, s.width), (self.sp_h, s.height)):
            sp.setEnabled(True)
            sp.setMaximum(max(mx, 1))

        self.frame_slider.setEnabled(True)
        self.frame_slider.setRange(0, max(s.count - 1, 0))
        self.frame_slider.setValue(0)
        self.frame_spin.setEnabled(True)
        self.frame_spin.setRange(0, max(s.count - 1, 0))
        self.export_btn.setEnabled(True)
        self.play_btn.setEnabled(True)

        duration = s.count / self._pfps()
        for sp in (self.sp_start, self.sp_end, self.start_here_btn, self.end_here_btn,
                   self.detect_btn):
            sp.setEnabled(True)
        for sp in (self.sp_start, self.sp_end):
            sp.blockSignals(True)
            sp.setRange(0.0, round(duration, 3))
            sp.blockSignals(False)
        self.sp_start.setValue(0.0)
        self.sp_end.setValue(round(duration, 3))

        self.canvas.set_rect(0, 0, s.width, s.height)
        stem = os.path.splitext(os.path.basename(self.path))[0]
        self.out_edit.setText(os.path.join(os.path.dirname(self.path), f"{stem}_crop"))
        self.frame_slider.setValue(0)
        self._on_range_changed()
        self._show_frame(0)

    def _show_frame(self, idx):
        if not self.source:
            return
        try:
            arr = self.source.get_frame(idx)
        except Exception as exc:
            self.status_lbl.setText(f"读取帧失败: {exc}")
            return
        self.canvas.set_frame(arr)
        self._cur_frame = arr
        self._update_frame_label(idx)
        self._refresh_pixel_preview()

    def _update_frame_label(self, idx):
        self.frame_lbl.setText(f"{idx + 1} / {self.source.count}")

    def _on_slider(self, v):
        if self._playing():
            self._stop_playback()
        if self.frame_spin.value() != v:
            self.frame_spin.blockSignals(True)
            self.frame_spin.setValue(v)
            self.frame_spin.blockSignals(False)
        self._show_frame(v)

    def _on_canvas_rect(self, x, y, w, h):
        for sp, val in ((self.sp_x, x), (self.sp_y, y), (self.sp_w, w), (self.sp_h, h)):
            sp.blockSignals(True)
            sp.setValue(val)
            sp.blockSignals(False)
        self._refresh_pixel_preview()

    def _on_pos_spin(self):
        self._apply_spin_rect()

    def _on_size_spin(self, which):
        if self.canvas.lock_ratio:
            r = self.canvas.ratio
            if which == "w":
                self._set_spin(self.sp_h, max(1, round(self.sp_w.value() / r)))
            else:
                self._set_spin(self.sp_w, max(1, round(self.sp_h.value() * r)))
        self._apply_spin_rect()

    def _apply_spin_rect(self):
        self.canvas.set_rect(self.sp_x.value(), self.sp_y.value(),
                             self.sp_w.value(), self.sp_h.value(), emit=False)
        self._refresh_pixel_preview()

    def _set_spin(self, sp, val):
        sp.blockSignals(True)
        sp.setValue(int(val))
        sp.blockSignals(False)

    def _on_lock(self, locked):
        if locked and self.ratio_cb.isChecked():
            self.ratio_cb.setChecked(False)
        self.canvas.set_locked(locked)
        self.sp_w.setReadOnly(locked)
        self.sp_h.setReadOnly(locked)

    def _on_lock_ratio(self, on):
        if on and self.lock_cb.isChecked():
            self.lock_cb.setChecked(False)
        self.canvas.set_lock_ratio(on)
        if on:
            self._on_ratio_changed()

    def _on_ratio_changed(self):
        rh = self.sp_rh.value()
        if rh <= 0:
            return
        self.canvas.set_ratio(self.sp_rw.value() / rh)
        if self.canvas.lock_ratio and self.source:
            x, y, w, _ = self.canvas.rect_ints()
            self.canvas.set_rect(x, y, w, max(1, round(w / self.canvas.ratio)))

    def _update_export_count(self):
        if not self.source:
            self.count_lbl.setText("将导出: -")
            return
        import math

        step = max(1, self.sp_step.value())
        a, b = self._start_frame(), self._end_frame()
        nrange = b - a + 1
        out = math.ceil(nrange / step)
        if self.dedup_cb.isChecked():
            self.count_lbl.setText(f"将导出: ≤{out} 张 (跳过相似帧后,导出时确定)")
        else:
            self.count_lbl.setText(f"将导出: {out} 张 (区间 {nrange} 帧)")

    def _target_size(self):
        if self.comp_cb.isChecked():
            return (self.sp_tw.value(), self.sp_th.value())
        return None

    def _resample(self):
        return "sharp" if self.res_combo.currentIndex() == 1 else "smooth"

    def _crop_aspect(self):
        _, _, w, h = self.canvas.rect_ints()
        return (w / h) if h else 1.0

    def _sync_comp_to_ratio(self):
        aspect = self._crop_aspect()
        if self._comp_driver == "w":
            self._set_spin(self.sp_th, max(1, round(self.sp_tw.value() / aspect)))
        else:
            self._set_spin(self.sp_tw, max(1, round(self.sp_th.value() * aspect)))

    def _on_comp_size(self, which):
        self._comp_driver = which
        self._refresh_pixel_preview()

    def _on_comp_toggle(self, on):
        self._refresh_pixel_preview()

    def _on_comp_changed(self):
        self._refresh_pixel_preview()

    def _refresh_pixel_preview(self):
        if self._cur_frame is None:
            self.pixel_preview.set_image(None)
            self.pixel_lbl.setText("像素预览")
            return
        if self.comp_cb.isChecked():
            self._sync_comp_to_ratio()
        out = process_frame(self._cur_frame, self.canvas.rect_ints(),
                            self._target_size(), self._resample())
        self.pixel_preview.set_image(out)
        if out.size:
            h, w = out.shape[:2]
            tag = " (压缩)" if self.comp_cb.isChecked() else ""
            self.pixel_lbl.setText(f"像素预览  {w}x{h}{tag}")
        else:
            self.pixel_lbl.setText("像素预览")

    def _pfps(self):
        f = self.source.fps if self.source else 0.0
        return f if 0 < f <= 240 else 24.0

    def _speed(self):
        return float(self.speed_combo.currentText().rstrip("x"))

    def _start_frame(self):
        if not self.source:
            return 0
        return max(0, min(round(self.sp_start.value() * self._pfps()), self.source.count - 1))

    def _end_frame(self):
        if not self.source:
            return 0
        return max(self._start_frame(), min(round(self.sp_end.value() * self._pfps()),
                                            self.source.count - 1))

    def _set_range_here(self, which):
        if not self.source:
            return
        sec = round(self.frame_slider.value() / self._pfps(), 3)
        (self.sp_start if which == "start" else self.sp_end).setValue(sec)

    def _detect_loop(self):
        if not self.source:
            return
        self._set_busy(True)
        self.progress.setVisible(True)
        self.progress.setRange(0, max(1, self.source.count))
        self.progress.setValue(0)
        self.status_lbl.setText("检测循环中...")
        self._thread = QThread()
        self._worker = LoopDetectWorker(self.path, self.source.count, self.source.fps)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_detect_done)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(self._thread.quit)
        self._worker.error.connect(self._thread.quit)
        self._thread.start()

    def _on_detect_done(self, period, n):
        self._set_busy(False)
        self.progress.setVisible(False)
        if period and 1 < period < n:
            self.sp_start.setValue(0.0)
            self.sp_end.setValue(round((period - 1) / self._pfps(), 3))
            reps = n / period
            self.status_lbl.setText(
                f"检测到循环周期 {period} 帧 (共 {n} 帧 ≈ {reps:.1f} 次),已限定到 0–{period - 1}"
            )
        elif period == 1:
            self.status_lbl.setText(f"所有 {n} 帧几乎相同 (静止),未改动区间")
        else:
            self.status_lbl.setText(f"未检测到精确循环 (共 {n} 帧;连续/单次动画,无完全重复)")

    def _on_range_changed(self):
        if not self.source:
            return
        a, b = self._start_frame(), self._end_frame()
        full = (a, b) == (0, self.source.count - 1)
        self.range_lbl.setText(
            ("整段 · 共 %d 帧" % self.source.count) if full
            else f"区间: 帧 {a}–{b} · 共 {b - a + 1} 帧"
        )
        self.frame_slider.set_band(0, -1) if full else self.frame_slider.set_band(a, b)
        self._update_export_count()
        if self._playing():
            self._stop_playback()
            self._start_playback()

    def _on_speed_changed(self):
        if self._play_worker is not None:
            self._stop_playback()
            self._start_playback()

    def _playing(self):
        return self._play_worker is not None

    def _toggle_play(self):
        if self._playing():
            self._stop_playback()
        elif self.source:
            self._start_playback()

    def _start_playback(self):
        a, b = self._start_frame(), self._end_frame()
        self._pp_clock.start()
        self._pp_last_ms = -1000
        rate = self._pfps() * self._speed()
        self._play_thread = QThread()
        self._play_worker = PlaybackWorker(self.path, a, b, rate,
                                           self.source.count, self.source.fps)
        self._play_worker.moveToThread(self._play_thread)
        self._play_thread.started.connect(self._play_worker.run)
        self._play_worker.frame_ready.connect(self._on_playback_frame)
        self._play_worker.finished.connect(self._play_thread.quit)
        self._play_thread.start()
        self.play_btn.setText("⏸")

    def _stop_playback(self):
        if self._play_worker is None:
            return
        self._play_worker.stop()
        self._play_thread.quit()
        self._play_thread.wait(2000)
        self._play_worker = None
        self._play_thread = None
        self.play_btn.setText("▶")
        self._refresh_pixel_preview()

    def _on_playback_frame(self, index, arr):
        self.canvas.set_frame(arr)
        self._cur_frame = arr
        self.frame_slider.blockSignals(True)
        self.frame_spin.blockSignals(True)
        self.frame_slider.setValue(index)
        self.frame_spin.setValue(index)
        self.frame_slider.blockSignals(False)
        self.frame_spin.blockSignals(False)
        self._update_frame_label(index)
        now = self._pp_clock.elapsed()
        if now - self._pp_last_ms >= 120:
            self._pp_last_ms = now
            self._refresh_pixel_preview()

    def _pick_out(self):
        start = self.out_edit.text() or (os.path.dirname(self.path) if self.path else "")
        d = QFileDialog.getExistingDirectory(self, "选择输出文件夹", start)
        if d:
            self.out_edit.setText(d)

    def _export(self):
        if not self.source:
            return
        out_dir = self.out_edit.text().strip()
        if not out_dir:
            QMessageBox.warning(self, "缺少输出目录", "请先选择输出文件夹")
            return
        import math

        rect = self.canvas.rect_ints()
        fmt = self.fmt_combo.currentText().lower()
        make_zip = self.zip_cb.isChecked()
        step = max(1, self.sp_step.value())
        target = self._target_size()
        resample = self._resample()
        a, b = self._start_frame(), self._end_frame()
        dedup = self.sp_dedup.value() if self.dedup_cb.isChecked() else None

        self._set_busy(True)
        self.progress.setVisible(True)
        self.progress.setRange(0, max(1, math.ceil((b - a + 1) / step)))
        self.progress.setValue(0)
        self.status_lbl.setText("导出中...")

        self._thread = QThread()
        self._worker = ExportWorker(self.path, rect, out_dir, fmt, make_zip, step,
                                    target, resample, a, b, dedup)
        self._worker.moveToThread(self._thread)
        self._thread.started.connect(self._worker.run)
        self._worker.progress.connect(self._on_progress)
        self._worker.finished.connect(self._on_done)
        self._worker.error.connect(self._on_error)
        self._worker.finished.connect(self._thread.quit)
        self._worker.error.connect(self._thread.quit)
        self._thread.start()

    def _on_progress(self, done, total):
        self.progress.setMaximum(total)
        self.progress.setValue(done)

    def _on_done(self, saved, zip_path):
        self._set_busy(False)
        self.progress.setVisible(False)
        msg = f"完成: 导出 {saved} 帧 → {self.out_edit.text()}"
        if zip_path:
            msg += f"\nzip: {zip_path}"
        self.status_lbl.setText(msg)

    def _on_error(self, msg):
        self._set_busy(False)
        self.progress.setVisible(False)
        self.status_lbl.setText("")
        QMessageBox.critical(self, "导出失败", msg)

    def _set_busy(self, busy):
        if busy:
            self._stop_playback()
        for w in (self.open_btn, self.export_btn, self.frame_slider, self.frame_spin,
                  self.play_btn, self.detect_btn):
            w.setEnabled(not busy)

    def closeEvent(self, e):
        self._stop_playback()
        if self.source:
            self.source.close()
        super().closeEvent(e)


def main():
    import sys

    if sys.platform == "win32":
        try:
            import ctypes

            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FrameCropper")
        except Exception:
            pass

    app = QApplication(sys.argv)
    app.setWindowIcon(app_icon())
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
