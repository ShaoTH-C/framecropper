# the sails repeat every 30 frames, the clouds never do
import math
import os
import subprocess
from pathlib import Path

import imageio_ffmpeg

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtCore import QPointF, QRectF, Qt  # noqa: E402
from PySide6.QtGui import QColor, QGuiApplication, QImage, QLinearGradient, QPainter, QPen, QPolygonF  # noqa: E402

W, H, FRAMES, FPS = 640, 360, 96, 24
HUB = QPointF(336, 134)
OUT = Path(__file__).resolve().parent.parent / "assets" / "windmill.mp4"


def poly(p, color, *pts):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawPolygon(QPolygonF([QPointF(*q) for q in pts]))


def cloud(p, x, y, s):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FFF7E8"))
    for dx, dy, rx, ry in ((0, 0, 46, 13), (-20, -9, 20, 14), (10, -15, 26, 19), (34, -5, 16, 11)):
        p.drawEllipse(QPointF(x + dx * s, y + dy * s), rx * s, ry * s)


def sails(p, angle):
    p.save()
    p.translate(HUB)
    p.rotate(angle)
    for _ in range(4):
        p.setPen(QPen(QColor("#4A3428"), 5, Qt.SolidLine, Qt.RoundCap))
        p.drawLine(QPointF(0, 0), QPointF(0, -88))
        p.setPen(QPen(QColor("#4A3428"), 1.6))
        p.setBrush(QColor("#F6E3C0"))
        p.drawRect(QRectF(3, -86, 20, 66))
        for y in range(-75, -20, 11):
            p.drawLine(QPointF(3, y), QPointF(23, y))
        p.drawLine(QPointF(13, -86), QPointF(13, -20))
        p.rotate(90)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#2E211B"))
    p.drawEllipse(QPointF(0, 0), 8, 8)
    p.restore()


def frame(n):
    img = QImage(W, H, QImage.Format_RGB888)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    sky = QLinearGradient(0, 0, 0, 260)
    for at, color in ((0, "#6FB3C8"), (0.65, "#BFDCD2"), (1, "#F6E2B8")):
        sky.setColorAt(at, QColor(color))
    p.fillRect(img.rect(), sky)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#FBE7A8"))
    p.drawEllipse(QPointF(520, 92), 30, 30)
    for x, y, s, speed in ((90, 78, 1.0, 0.9), (430, 52, 0.75, 0.6), (600, 132, 0.9, 0.75)):
        cloud(p, (x + n * speed) % (W + 160) - 60, y, s)
    p.setBrush(QColor("#8FB79B"))
    p.drawEllipse(QPointF(140, 330), 300, 100)
    p.setBrush(QColor("#6F9F7C"))
    p.drawEllipse(QPointF(560, 345), 330, 105)
    poly(p, "#5D8B5E", (0, 270), (W, 256), (W, H), (0, H))
    for row, color in enumerate(("#D9482F", "#F0B73C", "#E2718A", "#D9482F", "#F0B73C")):
        y0, y1 = 276 + row * row * 4.6 + row * 3, 281 + (row + 1) ** 2 * 4.6 + row * 2
        poly(p, color, (0, y0 + 9), (W, y0 - 3), (W, y1 - 8), (0, y1 + 4))
        p.setPen(QPen(QColor("#3F6B45"), 1 + row * 0.5))
        for x in range(-10, W + 20, 9 + row * 3):
            sway = math.sin(n / FRAMES * math.tau * 2 + x / 60) * (1 + row * 0.6)
            y = y1 + 3 - x / W * 12
            p.drawLine(QPointF(x, y), QPointF(x + sway, y - 7 - row * 2))
    poly(p, "#7A4B36", (302, 276), (370, 276), (356, 140), (316, 140))
    poly(p, "#935C42", (302, 276), (330, 276), (328, 140), (316, 140))
    poly(p, "#3B2A22", (308, 144), (364, 144), (354, 116), (336, 106), (318, 116))
    p.setBrush(QColor("#F6E3C0"))
    p.drawRect(QRectF(330, 170, 12, 16))
    p.drawRect(QRectF(328, 212, 15, 18))
    poly(p, "#2E211B", (326, 276), (326, 252), (346, 252), (346, 276))
    sails(p, 12 + n * 3)
    p.end()
    raw = bytes(img.constBits())
    return b"".join(raw[y * img.bytesPerLine():y * img.bytesPerLine() + W * 3] for y in range(H))


app = QGuiApplication([])
cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{W}x{H}",
       "-r", str(FPS), "-i", "-", "-vf", "scale=out_color_matrix=bt709:out_range=tv", "-colorspace", "bt709",
       "-c:v", "libx264", "-preset", "slow", "-crf", "23", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(OUT)]
subprocess.run(cmd, input=b"".join(frame(n) for n in range(FRAMES)), check=True)
