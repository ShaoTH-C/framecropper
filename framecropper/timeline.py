from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

from . import theme
from .canvas import scaled, to_qimage

THUMBS = 18
STRIP = QRectF(0, 8, 0, 44)
SIDE = 10  # width of a range handle


def make_thumbs(source, job):
    reader = source.clone()
    try:
        for k in range(THUMBS):
            if job.stopping():
                return
            arr = reader.get_frame(source.frame_at((k + 0.5) / THUMBS * source.duration))
            h = int(STRIP.height()) * 2
            w = max(round(arr.shape[1] * h / arr.shape[0]), 1)
            job.item.emit(job, k, scaled(arr, w, h) if h < arr.shape[0] else to_qimage(arr))
    finally:
        reader.close()


class Timeline(QWidget):
    seek = Signal(int)
    rangeChanged = Signal(int, int)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setMouseTracking(True)
        self.setFocusPolicy(Qt.StrongFocus)
        self.source = None
        self.first = self.last = self.current = 0
        self._thumbs = {}
        self._drag = None

    def sizeHint(self):
        return QSize(600, 60)

    def set_source(self, source):
        self.source = source
        self._thumbs = {}
        self.first, self.last, self.current = 0, source.count - 1 if source else 0, 0
        self.update()

    def set_thumb(self, k, img):
        self._thumbs[k] = img
        self.update()

    def set_range(self, first, last):
        self.first, self.last = first, last
        self.update()

    def set_current(self, index):
        self.current = index
        self.update()

    def _x(self, seconds):
        return SIDE + seconds / self.source.duration * (self.width() - 2 * SIDE)

    def _frame(self, x):
        return self.source.frame_at((x - SIDE) / (self.width() - 2 * SIDE) * self.source.duration)

    def _ends(self):
        return self._x(self.source.times[self.first]), self._x(self.source.end_of(self.last))

    def _grip_at(self, pos):
        a, b = self._ends()
        if a - SIDE <= pos.x() <= a + 3:
            return "first"
        if b - 3 <= pos.x() <= b + SIDE:
            return "last"
        return "seek"

    def _pull(self, pos):
        i = self._frame(pos.x())
        if self._drag == "seek":
            self.seek.emit(i)
        elif self._drag == "first":
            self.rangeChanged.emit(min(i, self.last), self.last)
        else:
            self.rangeChanged.emit(self.first, max(i, self.first))

    def mousePressEvent(self, e):
        if self.source and e.button() == Qt.LeftButton:
            self._drag = self._grip_at(e.position())
            if self._drag == "seek":
                self._pull(e.position())

    def mouseMoveEvent(self, e):
        if not self.source:
            return
        if self._drag:
            self._pull(e.position())
        else:
            self.setCursor(Qt.ArrowCursor if self._grip_at(e.position()) == "seek" else Qt.SizeHorCursor)

    def mouseReleaseEvent(self, e):
        self._drag = None

    def keyPressEvent(self, e):
        goal = {Qt.Key_Left: self.current - 1, Qt.Key_Right: self.current + 1,
                Qt.Key_PageUp: self.current - 10, Qt.Key_PageDown: self.current + 10,
                Qt.Key_Home: self.first, Qt.Key_End: self.last}.get(e.key())
        if goal is None or not self.source:
            super().keyPressEvent(e)
            return
        self.seek.emit(min(max(goal, 0), self.source.count - 1))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        strip = QRectF(SIDE, STRIP.y(), self.width() - 2 * SIDE, STRIP.height())
        outline = QPainterPath()
        outline.addRoundedRect(strip, 3, 3)
        p.fillPath(outline, theme.color("soft"))
        if self.source:
            p.save()
            p.setClipPath(outline)
            self._paint_thumbs(p, strip)
            p.restore()
            self._paint_range(p, strip)
            self._paint_head(p, strip)
        if self.hasFocus():
            p.setPen(QPen(theme.color("muted"), 1, Qt.DotLine))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5), 4, 4)
        p.end()

    def _paint_thumbs(self, p, strip):
        if not self._thumbs:
            return
        any_thumb = next(iter(self._thumbs.values()))
        wide = strip.height() * any_thumb.width() / any_thumb.height()
        slots = max(round(strip.width() / min(max(wide, 24), 160)), 1)
        w = strip.width() / slots
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        for n in range(slots):
            img = self._thumbs.get(int((n + 0.5) / slots * THUMBS))
            if img is None:
                continue
            keep_w = min(img.width(), img.height() * w / strip.height())
            keep_h = min(img.height(), img.width() * strip.height() / w)
            part = QRectF((img.width() - keep_w) / 2, (img.height() - keep_h) / 2, keep_w, keep_h)
            p.drawImage(QRectF(strip.x() + n * w, strip.y(), w + 0.5, strip.height()), img, part)

    def _paint_range(self, p, strip):
        a, b = self._ends()
        shade = theme.color("window")
        shade.setAlpha(205)
        p.fillRect(QRectF(strip.left(), strip.top(), a - strip.left(), strip.height()), shade)
        p.fillRect(QRectF(b, strip.top(), strip.right() - b, strip.height()), shade)
        pencil = theme.color("accent")
        p.fillRect(QRectF(a, strip.top() - 2, b - a, 2), pencil)
        p.fillRect(QRectF(a, strip.bottom(), b - a, 2), pencil)
        p.setPen(Qt.NoPen)
        for x in (a - SIDE, b):
            p.setBrush(pencil)
            p.drawRoundedRect(QRectF(x, strip.top() - 2, SIDE, strip.height() + 4), 3, 3)
            p.fillRect(QRectF(x + SIDE / 2 - 0.75, strip.center().y() - 7, 1.5, 14), QColor("#FFFFFF"))

    def _paint_head(self, p, strip):
        a = self._x(self.source.times[self.current])
        b = self._x(self.source.end_of(self.current))
        if b - a > 4:
            p.fillRect(QRectF(a, strip.top(), b - a, strip.height()), QColor(255, 255, 255, 70))
        p.setPen(QPen(QColor(0, 0, 0, 150), 4))
        p.drawLine(QPointF(a, 3), QPointF(a, self.height() - 3))
        p.setPen(QPen(QColor("#FFFFFF"), 2))
        p.drawLine(QPointF(a, 3), QPointF(a, self.height() - 3))
