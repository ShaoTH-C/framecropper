from __future__ import annotations

import os

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPalette, QPen, QPixmap, QPolygonF
from PySide6.QtWidgets import QApplication

ASSETS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets")

LIGHT = {
    "window": "#EFEDE9", "panel": "#FAF9F7", "canvas": "#D9D6D0", "field": "#FFFFFF", "soft": "#E7E3DC",
    "line": "#D3CEC6", "text": "#22201D", "muted": "#67625A", "accent": "#C9401A", "hover": "#B03513",
    "ok": "#285F37", "ok_back": "#E1ECE2", "bad": "#9C2811", "bad_back": "#F6E1DA",
}
DARK = {
    "window": "#1D1C1A", "panel": "#272523", "canvas": "#141312", "field": "#1B1A18", "soft": "#373431",
    "line": "#45413D", "text": "#EDEAE5", "muted": "#ABA59C", "accent": "#CF451D", "hover": "#B93B17",
    "ok": "#9BD2A6", "ok_back": "#233227", "bad": "#FFAA94", "bad_back": "#41251D",
}
PENCIL = "#FF6B3D"

SHEET = """
QWidget {{ color: {text}; font-size: 13px; }}
QMainWindow, #root {{ background: {window}; }}
#bar {{ background: {panel}; border-bottom: 1px solid {line}; }}
#side {{ background: {panel}; border-left: 1px solid {line}; }}
#side QScrollArea, #settings {{ background: {panel}; border: none; }}
#footer {{ background: {panel}; border-top: 1px solid {line}; }}
QLabel:disabled {{ color: {muted}; }}
QLabel[role="name"] {{ font-size: 14px; font-weight: 600; }}
QLabel[role="head"] {{ font-size: 14px; font-weight: 600; }}
QLabel[role="muted"] {{ color: {muted}; font-size: 12px; }}
QLabel[role="note"] {{ color: {bad}; font-size: 12px; }}
QLabel[role="clock"] {{ font-size: 14px; font-weight: 600; }}
QPushButton {{
    background: {field}; border: 1px solid {line}; border-radius: 6px;
    padding: 0 12px; min-height: 28px;
}}
QPushButton:hover {{ border-color: {muted}; }}
QPushButton:pressed {{ background: {soft}; }}
QPushButton:focus {{ border-color: {accent}; }}
QPushButton:disabled {{ color: {muted}; background: {panel}; }}
QPushButton[primary="true"] {{
    background: {accent}; color: #FFFFFF; border: 1px solid {accent};
    font-size: 14px; font-weight: 600; min-height: 38px; padding: 0 18px;
}}
QPushButton[primary="true"]:hover {{ background: {hover}; border-color: {hover}; }}
QPushButton[primary="true"]:focus {{ border-color: {text}; }}
QPushButton[primary="true"]:disabled {{ background: {soft}; border-color: {soft}; color: {muted}; }}
QPushButton[plain="true"] {{ background: transparent; border-color: transparent; padding: 0 8px; }}
QPushButton[plain="true"]:hover {{ background: {soft}; }}
QPushButton[plain="true"]:focus {{ border-color: {accent}; }}
QSpinBox, QDoubleSpinBox, QLineEdit, QComboBox {{
    background: {field}; border: 1px solid {line}; border-radius: 6px; padding: 0 8px; min-height: 28px; max-height: 28px;
    selection-background-color: {accent}; selection-color: #FFFFFF;
}}
QSpinBox:focus, QDoubleSpinBox:focus, QLineEdit:focus, QComboBox:focus {{ border-color: {accent}; }}
QSpinBox:disabled, QDoubleSpinBox:disabled, QLineEdit:disabled, QComboBox:disabled {{
    color: {muted}; background: {panel};
}}
QComboBox::drop-down {{ border: none; width: 24px; }}
QComboBox::down-arrow {{ image: url("{assets}/chevron-{mode}.svg"); width: 10px; height: 10px; }}
QComboBox QAbstractItemView {{
    background: {field}; border: 1px solid {line}; outline: none; padding: 4px;
    selection-background-color: {soft}; selection-color: {text};
}}
QCheckBox {{ spacing: 8px; min-height: 24px; }}
QCheckBox:disabled {{ color: {muted}; }}
QCheckBox::indicator {{
    width: 16px; height: 16px; border: 1px solid {muted}; border-radius: 4px; background: {field};
}}
QCheckBox::indicator:checked {{
    background: {accent}; border-color: {accent}; image: url("{assets}/check.svg");
}}
QCheckBox::indicator:focus {{ border: 2px solid {accent}; }}
QCheckBox::indicator:disabled {{ border-color: {line}; background: {panel}; }}
QProgressBar {{ background: {line}; border: none; border-radius: 3px; min-height: 6px; max-height: 6px; }}
QProgressBar::chunk {{ background: {accent}; border-radius: 3px; }}
#notice {{ background: {soft}; border-radius: 6px; }}
#notice[kind="ok"] {{ background: {ok_back}; }}
#notice[kind="ok"] QLabel {{ color: {ok}; }}
#notice[kind="bad"] {{ background: {bad_back}; }}
#notice[kind="bad"] QLabel {{ color: {bad}; }}
#notice QLabel[role="lead"] {{ font-weight: 600; }}
QScrollBar:vertical {{ background: transparent; width: 10px; margin: 0; }}
QScrollBar::handle:vertical {{ background: {line}; border-radius: 3px; min-height: 32px; margin: 2px; }}
QScrollBar::handle:vertical:hover {{ background: {muted}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{
    height: 0; background: transparent;
}}
QToolTip {{ background: {panel}; color: {text}; border: 1px solid {line}; padding: 4px; }}
"""

START = """
QLabel[role="title"] {{ font-size: {title}px; font-weight: 600; padding-top: {gap}px; }}
QLabel[role="muted"] {{ font-size: {types}px; padding: {gap4}px 0 {gap}px; }}
QPushButton {{ font-size: {button}px; min-height: {tall}px; padding: 0 {side}px; }}
"""

colors = dict(LIGHT)


def color(name):
    return QColor(colors[name])


def system_is_dark():
    return QApplication.styleHints().colorScheme() == Qt.ColorScheme.Dark


def apply(app, dark=None):
    dark = system_is_dark() if dark is None else dark
    colors.update(DARK if dark else LIGHT)
    app.setStyle("Fusion")
    pal = QPalette()
    for role, name in ((QPalette.Window, "window"), (QPalette.Base, "field"), (QPalette.AlternateBase, "panel"),
                       (QPalette.Button, "panel"), (QPalette.WindowText, "text"), (QPalette.Text, "text"),
                       (QPalette.ButtonText, "text"), (QPalette.ToolTipBase, "panel"),
                       (QPalette.ToolTipText, "text"), (QPalette.Highlight, "accent"),
                       (QPalette.PlaceholderText, "muted")):
        pal.setColor(role, color(name))
    pal.setColor(QPalette.HighlightedText, QColor("#FFFFFF"))
    app.setPalette(pal)
    app.setStyleSheet(SHEET.format(mode="dark" if dark else "light",
                                   assets=ASSETS.replace("\\", "/"), **colors))


def start_sheet(k):
    return START.format(title=round(24 * k), types=round(7 + 5 * k), gap=round(16 * k), gap4=round(4 * k),
                        button=round(9 + 5 * k), tall=round(22 + 16 * k), side=round(8 + 10 * k))


def _shape(name, p):
    fill, tri = p.brush(), lambda *pts: p.drawPolygon(QPolygonF([QPointF(*q) for q in pts]))
    if name == "play":
        tri((6, 3.5), (6, 16.5), (16.5, 10))
    elif name == "pause":
        p.drawRect(QRectF(5, 4, 3.6, 12))
        p.drawRect(QRectF(11.4, 4, 3.6, 12))
    elif name == "previous":
        p.drawRect(QRectF(5, 5, 2, 10))
        tri((15, 5), (15, 15), (8, 10))
    elif name == "next":
        p.drawRect(QRectF(13, 5, 2, 10))
        tri((5, 5), (5, 15), (12, 10))
    elif name == "folder":
        path = QPainterPath()
        path.addPolygon(QPolygonF([QPointF(*q) for q in (
            (2.5, 4.5), (8, 4.5), (9.8, 6.5), (17.5, 6.5), (17.5, 15.5), (2.5, 15.5), (2.5, 4.5))]))
        p.setPen(QPen(fill.color(), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.setBrush(Qt.NoBrush)
        p.drawPath(path)


def icon(name, tint="text"):
    out = QIcon()
    for scale in (1, 1.25, 1.5, 2, 3):
        px = QPixmap(round(20 * scale), round(20 * scale))
        px.fill(Qt.transparent)
        p = QPainter(px)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(px.width() / 20, px.width() / 20)
        p.setPen(Qt.NoPen)
        p.setBrush(color(tint))
        _shape(name, p)
        p.end()
        px.setDevicePixelRatio(scale)
        out.addPixmap(px)
    return out
