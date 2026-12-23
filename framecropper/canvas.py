from __future__ import annotations

import cv2
import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, Signal
from PySide6.QtGui import QColor, QImage, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QWidget

from . import theme

GRIP = 9
MARGIN = 24
CURSORS = {
    "nw": Qt.SizeFDiagCursor, "se": Qt.SizeFDiagCursor, "ne": Qt.SizeBDiagCursor, "sw": Qt.SizeBDiagCursor,
    "n": Qt.SizeVerCursor, "s": Qt.SizeVerCursor, "w": Qt.SizeHorCursor, "e": Qt.SizeHorCursor,
    "move": Qt.SizeAllCursor, None: Qt.CrossCursor,
}


def to_qimage(arr):
    arr = np.ascontiguousarray(arr)
    h, w, n = arr.shape
    kind = QImage.Format_RGBA8888 if n == 4 else QImage.Format_RGB888
    return QImage(arr.data, w, h, n * w, kind).copy()


def scaled(arr, w, h):
    how = cv2.INTER_AREA if w < arr.shape[1] else cv2.INTER_NEAREST if w >= 3 * arr.shape[1] else cv2.INTER_LINEAR
    return to_qimage(cv2.resize(np.ascontiguousarray(arr), (max(w, 1), max(h, 1)), interpolation=how))


def paint_checks(p, area):
    p.fillRect(area, QColor("#FFFFFF"))
    p.save()
    p.setClipRect(area)
    for row in range(int(area.height() // 8) + 1):
        for col in range(row % 2, int(area.width() // 8) + 1, 2):
            p.fillRect(QRectF(area.x() + col * 8, area.y() + row * 8, 8, 8), QColor("#D8D8D8"))
    p.restore()


def fit(box, size):
    x, y, w, h = box
    w, h = min(max(w, 1), size[0]), min(max(h, 1), size[1])
    return min(max(x, 0), size[0] - w), min(max(y, 0), size[1] - h), w, h


def shaped(box, ratio, size):
    x, y, w, h = box
    nw = min(w, h * ratio)
    nw, nh = max(round(nw), 1), max(round(nw / ratio), 1)
    return fit((round(x + (w - nw) / 2), round(y + (h - nh) / 2), nw, nh), size)


def dragged(box, grip, dx, dy, size, ratio=None):
    x, y, w, h = box
    W, H = size
    if grip == "move":
        return fit((round(x + dx), round(y + dy), w, h), size)
    wide, tall = "w" in grip or "e" in grip, "n" in grip or "s" in grip
    # a stays, b moves
    ax, bx = (x + w, x + dx) if "w" in grip else (x, x + w + (dx if wide else 0))
    ay, by = (y + h, y + dy) if "n" in grip else (y, y + h + (dy if tall else 0))
    bx, by = min(max(bx, 0), W), min(max(by, 0), H)
    if not ratio:
        left, right = sorted((round(ax), round(bx)))
        top, bottom = sorted((round(ay), round(by)))
        return fit((left, top, right - left, bottom - top), size)

    cx, cy = x + w / 2, y + h / 2
    room_w = (W - ax if bx >= ax else ax) if wide else 2 * min(cx, W - cx)
    room_h = (H - ay if by >= ay else ay) if tall else 2 * min(cy, H - cy)
    nw = max(abs(bx - ax) if wide else 0, abs(by - ay) * ratio if tall else 0)
    nw = max(int(min(nw, room_w, room_h * ratio)), 1)
    nh = max(round(nw / ratio), 1)
    left = (ax if bx >= ax else ax - nw) if wide else cx - nw / 2
    top = (ay if by >= ay else ay - nh) if tall else cy - nh / 2
    return fit((round(left), round(top), nw, nh), size)


class Canvas(QWidget):
    # box is (x, y, w, h) in whole frame pixels

    boxChanged = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumSize(320, 180)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.box = (0, 0, 0, 0)
        self.locked = False
        self.ratio = None
        self.hide_rest = False
        self._frame = None
        self._shown = None
        self._drag = None

    def set_frame(self, arr):
        self._frame = arr
        self._shown = None
        self.update()

    def set_box(self, box):
        if box != self.box:
            self.box = box
            self.update()
            self.boxChanged.emit()

    def size_in_pixels(self):
        return self._frame.shape[1], self._frame.shape[0]

    def _view(self):
        w, h = self.size_in_pixels()
        s = max(min((self.width() - 2 * MARGIN) / w, (self.height() - 2 * MARGIN) / h), 0.01)
        return (self.width() - w * s) / 2, (self.height() - h * s) / 2, s

    def _box_on_screen(self):
        x, y, s = self._view()
        bx, by, bw, bh = self.box
        dpr = self.devicePixelRatioF()
        left, top, right, bottom = (round(v * dpr) / dpr for v in (
            x + bx * s, y + by * s, x + (bx + bw) * s, y + (by + bh) * s))
        return QRectF(QPointF(left, top), QPointF(right, bottom))

    def _in_frame(self, pos):
        x, y, s = self._view()
        w, h = self.size_in_pixels()
        return min(max((pos.x() - x) / s, 0), w), min(max((pos.y() - y) / s, 0), h)

    def _grip_at(self, pos):
        r = self._box_on_screen()
        if not r.adjusted(-GRIP, -GRIP, GRIP, GRIP).contains(pos):
            return None
        if self.locked:
            return "move"
        ix, iy = min(GRIP, r.width() / 4), min(GRIP, r.height() / 4)
        grip = "n" if pos.y() < r.top() + iy else "s" if pos.y() > r.bottom() - iy else ""
        grip += "w" if pos.x() < r.left() + ix else "e" if pos.x() > r.right() - ix else ""
        if not grip and self.box[2:] == self.size_in_pixels():
            return None  # nowhere to move it, draw a new one
        return grip or "move"

    def mousePressEvent(self, e):
        if self._frame is None or e.button() != Qt.LeftButton:
            return
        grip, at = self._grip_at(e.position()), self._in_frame(e.position())
        if self.locked and grip is None:
            _, _, w, h = self.box
            self.set_box(fit((round(at[0] - w / 2), round(at[1] - h / 2), w, h), self.size_in_pixels()))
            grip = "move"
        # only once the pointer moves, a stray click must not lose the old box
        self._drag = (grip, e.position(), at, self.box)

    def mouseMoveEvent(self, e):
        if self._frame is None:
            return
        if self._drag is None:
            self.setCursor(CURSORS[self._grip_at(e.position())])
            return
        grip, pressed, (x0, y0), box = self._drag
        if grip is None:
            if (e.position() - pressed).manhattanLength() < 5:
                return
            grip, box = "se", (x0, y0, 0, 0)
            self._drag = (grip, pressed, (x0, y0), box)
        x, y = self._in_frame(e.position())
        self.set_box(dragged(box, grip, x - x0, y - y0, self.size_in_pixels(), self.ratio))

    def mouseReleaseEvent(self, e):
        self._drag = None
        self.update()

    def keyPressEvent(self, e):
        step = {Qt.Key_Left: (-1, 0), Qt.Key_Right: (1, 0), Qt.Key_Up: (0, -1), Qt.Key_Down: (0, 1)}.get(e.key())
        if step is None or self._frame is None:
            super().keyPressEvent(e)
            return
        n = 10 if e.modifiers() & Qt.ShiftModifier else 1
        self.set_box(dragged(self.box, "move", step[0] * n, step[1] * n, self.size_in_pixels()))

    def paintEvent(self, e):
        p = QPainter(self)
        p.fillRect(self.rect(), theme.color("canvas"))
        if self._frame is not None:
            self._paint_frame(p)
        p.end()

    def _paint_frame(self, p):
        x, y, s = self._view()
        w, h = self.size_in_pixels()
        area = QRectF(x, y, w * s, h * s)
        if self._frame.shape[2] == 4:
            paint_checks(p, area)
        dpr = self.devicePixelRatioF()
        want = (round(area.width() * dpr), round(area.height() * dpr))
        if self._shown is None or (self._shown.width(), self._shown.height()) != want:
            self._shown = scaled(self._frame, *want)
        p.drawImage(area, self._shown)

        r = self._box_on_screen()
        rest, hole = QPainterPath(), QPainterPath()
        rest.addRect(area)
        hole.addRect(r)
        p.fillPath(rest.subtracted(hole), QColor(0, 0, 0, 255 if self.hide_rest else 125))

        if self._drag:
            p.setPen(QPen(QColor(255, 255, 255, 110), 1))
            for k in (1, 2):
                p.drawLine(QPointF(r.left() + r.width() * k / 3, r.top()), QPointF(r.left() + r.width() * k / 3, r.bottom()))
                p.drawLine(QPointF(r.left(), r.top() + r.height() * k / 3), QPointF(r.right(), r.top() + r.height() * k / 3))
        self._paint_outline(p, r)
        self._paint_size(p, r)

    def _paint_outline(self, p, r):
        shadow, pencil = QColor(0, 0, 0, 120), QColor(theme.PENCIL)
        for width, color in ((3, shadow), (2, pencil)):
            outer, inner = QPainterPath(), QPainterPath()
            outer.addRect(r.adjusted(-width, -width, width, width))
            inner.addRect(r)
            p.fillPath(outer.subtracted(inner), color)
        if self.locked:
            return
        n, t = min(16.0, r.width() / 3 + 5, r.height() / 3 + 5), 5
        for x, sx in ((r.left() - t, 1), (r.right() + t, -1)):
            for y, sy in ((r.top() - t, 1), (r.bottom() + t, -1)):
                p.fillRect(QRectF(QPointF(x, y), QPointF(x + sx * n, y + sy * t)).normalized(), pencil)
                p.fillRect(QRectF(QPointF(x, y), QPointF(x + sx * t, y + sy * n)).normalized(), pencil)

    def _paint_size(self, p, r):
        text = f"{self.box[2]} × {self.box[3]}"
        f = p.font()
        f.setPixelSize(12)
        p.setFont(f)
        w = p.fontMetrics().horizontalAdvance(text) + 14
        above = r.top() >= 34
        x = min(max(r.left() - 2 if above else r.left() + 8, 4), self.width() - w - 4)
        y = r.top() - 29 if above else r.top() + 8
        tag = QRectF(x, y, w, 20)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(20, 19, 18, 215))
        p.drawRoundedRect(tag, 4, 4)
        p.setPen(QColor("#FFFFFF"))
        p.drawText(tag, Qt.AlignCenter, text)


class OutputPreview(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(116)
        self._img = None

    def set_image(self, arr):
        self._img = arr if arr is not None and arr.size else None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.color("canvas"))
        p.drawRoundedRect(QRectF(self.rect()), 6, 6)
        if self._img is not None:
            h, w = self._img.shape[:2]
            s = min((self.width() - 12) / w, (self.height() - 12) / h)
            area = QRectF((self.width() - w * s) / 2, (self.height() - h * s) / 2, w * s, h * s)
            if self._img.shape[2] == 4:
                paint_checks(p, area)
            dpr = self.devicePixelRatioF()
            p.drawImage(area, scaled(self._img, round(area.width() * dpr), round(area.height() * dpr)))
        p.end()
