from __future__ import annotations

import os
import sys
import time

from PySide6.QtCore import QSettings, QSize, QStandardPaths, Qt, QUrl
from PySide6.QtGui import QDesktopServices, QGuiApplication, QIcon, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QCheckBox,
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QSpinBox,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from . import i18n, theme
from .canvas import Canvas, OutputPreview, fit, shaped
from .errors import UserError
from .exporter import existing_images, export_frames, free_folder, process_frame
from .extractor import MEDIA_EXTS, FrameSource
from .i18n import tr
from .jobs import Job, Player
from .loopdetect import collect_signatures, find_loop_period
from .timeline import Timeline, make_thumbs

ICON = os.path.join(theme.ASSETS, "icon.ico")
SAMPLE = os.path.join(theme.ASSETS, "windmill.mp4")
SAMPLE_BOX = (236, 34, 200, 200)
SHAPES = ((1, 1), (4, 3), (3, 2), (16, 9), (9, 16))
SPEEDS = (0.25, 0.5, 1, 2, 4)
SIMILAR = {"strict": 0.4, "normal": 1.0, "loose": 3.0}  # mean grey difference, 0-255


def clock(seconds):
    whole, ms = divmod(round(seconds * 1000), 1000)
    minutes, s = divmod(whole, 60)
    hours, m = divmod(minutes, 60)
    return (f"{hours}:" if hours else "") + f"{m:02d}:{s:02d}.{ms:03d}"


def file_size(n):
    for unit in ("KB", "MB", "GB"):
        n /= 1000
        if n < 1000 or unit == "GB":
            return f"{n:.0f} {unit}" if n >= 10 else f"{n:.1f} {unit}"


def message_of(exc):
    if isinstance(exc, UserError):
        info = {k: file_size(v) if k in ("need", "free") else v for k, v in exc.info.items()}
        return exc.key, info
    return "unexpected", {"why": str(exc) or type(exc).__name__}


class Notice(QFrame):
    def __init__(self):
        super().__init__()
        self.setObjectName("notice")
        box = QVBoxLayout(self)
        box.setContentsMargins(12, 10, 12, 10)
        box.setSpacing(8)
        self.lead, self.text = QLabel(), QLabel()
        self.lead.setProperty("role", "lead")
        for lbl in (self.lead, self.text):
            lbl.setWordWrap(True)
            lbl.setTextFormat(Qt.PlainText)
            box.addWidget(lbl)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        box.addWidget(self.bar)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.buttons = [QPushButton(), QPushButton()]
        for n, b in enumerate(self.buttons):
            b.clicked.connect(self._first if n == 0 else self._second)
            row.addWidget(b)
        row.addStretch(1)
        box.addLayout(row)
        self.clear()

    def _first(self):
        self._actions[0][1]()

    def _second(self):
        self._actions[1][1]()

    def clear(self):
        self._lead = self._msg = None
        self._actions = ()
        self.kind = None
        self.hide()

    def tell(self, kind, msg, lead=None, actions=(), progress=False):
        self.kind, self._msg, self._lead, self._actions = kind, msg, lead, actions
        self.bar.setVisible(progress)
        self.bar.setRange(0, 0)
        self.setProperty("kind", kind)
        for w in (self, self.lead, self.text):
            w.style().unpolish(w)
            w.style().polish(w)
        self.retranslate()
        self.show()

    def advance(self, done, total, msg=None):
        self.bar.setRange(0, total)
        self.bar.setValue(done)
        if msg:
            self._msg = msg
            self.text.setText(tr(msg[0], **msg[1]))

    def retranslate(self):
        for lbl, msg in ((self.lead, self._lead), (self.text, self._msg)):
            lbl.setVisible(msg is not None)
            lbl.setText(tr(msg[0], **msg[1]) if msg else "")
        for n, b in enumerate(self.buttons):
            b.setVisible(n < len(self._actions))
            if n < len(self._actions):
                b.setText(tr(self._actions[n][0]))


class StartPage(QWidget):
    def __init__(self, title, types, buttons):
        super().__init__()
        self.setMinimumSize(440, 220)
        box = QVBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(0)
        box.addStretch(4)
        self.art = QLabel()
        for w in (self.art, title, types):
            w.setAlignment(Qt.AlignHCenter)
            box.addWidget(w)
        row = QHBoxLayout()
        row.setSpacing(12)
        row.addStretch(1)
        for b in buttons:
            row.addWidget(b)
        row.addStretch(1)
        box.addLayout(row)
        box.addStretch(5)

    def resizeEvent(self, e):
        k = min(max(min(self.width() / 600, self.height() / 330), 1), 2.4)
        self.art.setPixmap(QIcon(ICON).pixmap(QSize(round(76 * k), round(76 * k))))
        self.setStyleSheet(theme.start_sheet(k))


class MainWindow(QMainWindow):
    def __init__(self, settings=None):
        super().__init__()
        self.settings = settings or QSettings(QSettings.IniFormat, QSettings.UserScope, "FrameCropper", "FrameCropper")
        i18n.set_language(self.settings.value("language") or i18n.system_language())
        self.source = None
        self.first = self.last = self.current = 0
        self._frame = None
        self._threads = []
        self._open_job = self._export_job = self._loop_job = self._thumb_job = None
        self._player = None
        self._previewed = 0.0
        self._out_driver = "w"
        self._texts = []
        self._icons = []

        self.setWindowTitle("FrameCropper")
        self.setAcceptDrops(True)
        self._build()
        self._retranslate()
        self._enable()

        room = self.screen().availableGeometry()
        self.resize(min(1280, int(room.width() * 0.92)), min(820, int(room.height() * 0.9)))
        QGuiApplication.styleHints().colorSchemeChanged.connect(self._retheme)
        self.setFocus()

    def _t(self, setter, key):
        self._texts.append((setter, key))

    def _label(self, key, role=None):
        lbl = QLabel()
        if role:
            lbl.setProperty("role", role)
        self._t(lbl.setText, key)
        return lbl

    def _button(self, key=None, action=None, tip=None, icon=None, plain=False):
        b = QPushButton()
        b.setAutoDefault(False)
        if key:
            self._t(b.setText, key)
        if tip:
            self._t(b.setToolTip, tip)
            self._t(b.setAccessibleName, tip)
        if icon:
            b.setIconSize(QSize(20, 20))
            b.setFixedWidth(36)
            b.setStyleSheet("padding: 0;")
            self._icons.append((b, icon))
        if plain:
            b.setProperty("plain", True)
        if action:
            b.clicked.connect(action)
        return b

    def _number(self, low, high, value, name, changed=None, decimals=0):
        sp = QDoubleSpinBox() if decimals else QSpinBox()
        if decimals:
            sp.setDecimals(decimals)
        sp.setRange(low, high)
        sp.setValue(value)
        sp.setButtonSymbols(QAbstractSpinBox.NoButtons)
        sp.setKeyboardTracking(False)
        sp.setMinimumWidth(56)
        self._t(sp.setAccessibleName, name)
        if changed:
            sp.valueChanged.connect(changed)
        return sp

    def _build(self):
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        page = QVBoxLayout(root)
        page.setContentsMargins(0, 0, 0, 0)
        page.setSpacing(0)
        page.addWidget(self._build_bar())
        body = QHBoxLayout()
        body.setSpacing(0)
        page.addLayout(body, 1)

        left = QVBoxLayout()
        left.setContentsMargins(16, 16, 16, 14)
        left.setSpacing(12)
        self.banner = Notice()
        left.addWidget(self.banner)
        self.stage = QStackedWidget()
        self.stage.addWidget(self._build_empty())
        self.canvas = Canvas()
        self.canvas.boxChanged.connect(self._box_changed)
        self.stage.addWidget(self.canvas)
        left.addWidget(self.stage, 1)
        left.addWidget(self._build_transport())
        body.addLayout(left, 1)
        body.addWidget(self._build_side())

        # a click on these focuses the window, which passes it on to the picture
        self.setFocusPolicy(Qt.ClickFocus)
        for kind in (QPushButton, QCheckBox, QComboBox, QScrollArea):
            for w in root.findChildren(kind):
                w.setFocusPolicy(Qt.TabFocus)

        for keys, action in ((QKeySequence.Open, self._choose_file), ("Ctrl+E", self._export)):
            QShortcut(QKeySequence(keys), self, action)

    def _build_bar(self):
        bar = QWidget()
        bar.setObjectName("bar")
        bar.setAttribute(Qt.WA_StyledBackground)
        row = QHBoxLayout(bar)
        row.setContentsMargins(16, 9, 12, 9)
        row.setSpacing(14)
        self.open_btn = self._button("open", self._choose_file, "open_tip")
        self.name_lbl = QLabel("FrameCropper")
        self.name_lbl.setProperty("role", "name")
        self.name_lbl.setTextFormat(Qt.PlainText)
        self.name_lbl.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.facts_lbl = QLabel()
        self.facts_lbl.setProperty("role", "muted")
        self.lang_btn = self._button("other_language", self._switch_language, plain=True)
        row.addWidget(self.open_btn)
        row.addWidget(self.name_lbl, 1)
        row.addWidget(self.facts_lbl)
        row.addWidget(self.lang_btn)
        return bar

    def _build_empty(self):
        self.choose_btn = self._button("choose_file", self._choose_file)
        self.choose_btn.setProperty("primary", True)
        self.sample_btn = self._button("sample", self._open_sample)
        return StartPage(self._label("empty_title", "title"), self._label("empty_types", "muted"),
                         (self.choose_btn, self.sample_btn))

    def _build_transport(self):
        self.transport = QWidget()
        box = QVBoxLayout(self.transport)
        box.setContentsMargins(0, 0, 0, 0)
        box.setSpacing(8)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.prev_btn = self._button(tip="previous", icon="previous", action=lambda: self._go(self.current - 1))
        self.play_btn = self._button(tip="play", icon="play", action=self._toggle_play)
        self.next_btn = self._button(tip="next", icon="next", action=lambda: self._go(self.current + 1))
        self.clock_lbl = QLabel()
        self.clock_lbl.setProperty("role", "clock")
        self.frame_lbl = QLabel()
        self.frame_lbl.setProperty("role", "muted")
        self.speed_box = QComboBox()
        for s in SPEEDS:
            self.speed_box.addItem(f"{s}×", s)
        self.speed_box.setCurrentIndex(SPEEDS.index(1))
        self.speed_box.currentIndexChanged.connect(self._replay)
        self._t(self.speed_box.setToolTip, "speed")
        self._t(self.speed_box.setAccessibleName, "speed")
        for w in (self.prev_btn, self.play_btn, self.next_btn):
            row.addWidget(w)
        row.addSpacing(8)
        row.addWidget(self.clock_lbl)
        row.addSpacing(8)
        row.addWidget(self.frame_lbl)
        row.addStretch(1)
        row.addWidget(self.speed_box)
        box.addLayout(row)

        self.timeline = Timeline()
        self.timeline.seek.connect(self._go)
        self.timeline.rangeChanged.connect(self._range_dragged)
        box.addWidget(self.timeline)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.start_sp = self._number(0, 0, 0, "start", self._range_typed, 3)
        self.end_sp = self._number(0, 0, 0, "end", self._range_typed, 3)
        for sp in (self.start_sp, self.end_sp):
            sp.setFixedWidth(88)
        self.count_lbl = QLabel()
        self.count_lbl.setProperty("role", "muted")
        self.start_btn = self._button("start_here", self._start_here, "start_tip")
        self.end_btn = self._button("end_here", self._end_here, "end_tip")
        self.whole_btn = self._button("whole", self._whole_range)
        self.loop_btn = self._button("loop", self._find_loop)
        row.addWidget(self._label("range"))
        row.addWidget(self.start_sp)
        row.addWidget(self._label("to"))
        row.addWidget(self.end_sp)
        row.addWidget(self._label("seconds"))
        row.addWidget(self.count_lbl, 1)
        for b in (self.start_btn, self.end_btn, self.whole_btn, self.loop_btn):
            row.addWidget(b)
        box.addLayout(row)
        return self.transport

    def _build_side(self):
        side = QWidget()
        side.setObjectName("side")
        side.setAttribute(Qt.WA_StyledBackground)
        side.setFixedWidth(324)
        page = QVBoxLayout(side)
        page.setContentsMargins(1, 0, 0, 0)
        page.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.settings_page = QWidget()
        self.settings_page.setObjectName("settings")
        box = QVBoxLayout(self.settings_page)
        box.setContentsMargins(20, 16, 20, 16)
        box.setSpacing(8)
        self._build_crop(box)
        box.addSpacing(14)
        self._build_images(box)
        box.addStretch(1)
        scroll.setWidget(self.settings_page)
        page.addWidget(scroll, 1)
        page.addWidget(self._build_footer())
        return side

    def _build_crop(self, box):
        head = QHBoxLayout()
        head.addWidget(self._label("crop", "head"))
        head.addStretch(1)
        self.full_btn = self._button("full_frame", self._full_frame, plain=True)
        head.addWidget(self.full_btn)
        box.addLayout(head)

        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(8)
        self.box_sp = {}
        for n, key in enumerate("xywh"):
            sp = self._number(0 if key in "xy" else 1, 99999, 0, key, self._box_typed)
            self.box_sp[key] = sp
            lbl = self._label(key)
            lbl.setMinimumWidth(16)
            grid.addWidget(lbl, n // 2, n % 2 * 2)
            grid.addWidget(sp, n // 2, n % 2 * 2 + 1)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        box.addLayout(grid)
        self.box_note = QLabel()
        self.box_note.setProperty("role", "note")
        self.box_note.setWordWrap(True)
        self.box_note.hide()
        self._note = None
        box.addWidget(self.box_note)

        row = QHBoxLayout()
        row.setSpacing(8)
        self.shape_box = QComboBox()
        self.shape_box.addItem("")
        for a, b in SHAPES:
            self.shape_box.addItem(f"{a}:{b}")
        self.shape_box.addItem("")
        self.shape_box.currentIndexChanged.connect(self._shape_changed)
        self._t(self.shape_box.setAccessibleName, "shape")
        self.ratio_w = self._number(1, 9999, 16, "w", self._shape_changed)
        self.ratio_h = self._number(1, 9999, 5, "h", self._shape_changed)
        self.ratio_colon = QLabel(":")
        row.addWidget(self._label("shape"))
        row.addWidget(self.shape_box, 1)
        for w in (self.ratio_w, self.ratio_colon, self.ratio_h):
            w.hide()
            row.addWidget(w)
        box.addLayout(row)
        self.lock_cb = QCheckBox()
        self.lock_cb.toggled.connect(self._lock_changed)
        self._t(self.lock_cb.setText, "lock")
        self.hide_cb = QCheckBox()
        self.hide_cb.toggled.connect(self._hide_changed)
        self._t(self.hide_cb.setText, "hide_rest")
        box.addWidget(self.lock_cb)
        box.addWidget(self.hide_cb)

    def _build_images(self, box):
        head = QHBoxLayout()
        head.addWidget(self._label("images", "head"))
        head.addStretch(1)
        self.size_lbl = QLabel()
        self.size_lbl.setProperty("role", "muted")
        head.addWidget(self.size_lbl)
        box.addLayout(head)
        self.preview = OutputPreview()
        box.addWidget(self.preview)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.resize_cb = QCheckBox()
        self.resize_cb.toggled.connect(self._resize_toggled)
        self._t(self.resize_cb.setText, "resize")
        self.out_w = self._number(1, 99999, 160, "w", lambda _: self._out_typed("w"))
        self.out_h = self._number(1, 99999, 90, "h", lambda _: self._out_typed("h"))
        self.how_box = QComboBox()
        self.how_box.addItems(["", ""])
        self.how_box.currentIndexChanged.connect(self._refresh_output)
        row.addWidget(self.resize_cb)
        row.addStretch(1)
        row.addWidget(self.out_w)
        row.addWidget(QLabel("×"))
        row.addWidget(self.out_h)
        box.addLayout(row)
        box.addWidget(self.how_box)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.step_sp = self._number(1, 99999, 1, "step", self._refresh_count)
        row.addWidget(self._label("step"))
        row.addStretch(1)
        row.addWidget(self.step_sp)
        box.addLayout(row)

        row = QHBoxLayout()
        self.similar_cb = QCheckBox()
        self.similar_cb.toggled.connect(self._similar_toggled)
        self._t(self.similar_cb.setText, "similar")
        self.similar_box = QComboBox()
        for key in SIMILAR:
            self.similar_box.addItem("", key)
        self.similar_box.setCurrentIndex(1)
        self._t(self.similar_box.setAccessibleName, "similar")
        row.addWidget(self.similar_cb)
        row.addStretch(1)
        row.addWidget(self.similar_box)
        box.addLayout(row)

        row = QHBoxLayout()
        self.format_box = QComboBox()
        self.format_box.addItems(["PNG", "JPG"])
        self._t(self.format_box.setAccessibleName, "format")
        row.addWidget(self._label("format"))
        row.addWidget(self.format_box)
        row.addStretch(1)
        self.zip_cb = QCheckBox()
        self._t(self.zip_cb.setText, "zip")
        row.addWidget(self.zip_cb)
        box.addLayout(row)

    def _build_footer(self):
        foot = QWidget()
        foot.setObjectName("footer")
        foot.setAttribute(Qt.WA_StyledBackground)
        box = QVBoxLayout(foot)
        box.setContentsMargins(20, 14, 20, 16)
        box.setSpacing(10)
        self.result = Notice()
        box.addWidget(self.result)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.folder_edit = QLineEdit()
        self.folder_edit.textEdited.connect(self._folder_edited)
        self._t(self.folder_edit.setPlaceholderText, "choose_folder")
        self.folder_edit.textChanged.connect(self.folder_edit.setToolTip)
        self._t(self.folder_edit.setAccessibleName, "save_to")
        self.folder_btn = self._button(tip="choose_folder", icon="folder", action=self._choose_folder)
        self.save_lbl = self._label("save_to")
        row.addWidget(self.save_lbl)
        row.addWidget(self.folder_edit, 1)
        row.addWidget(self.folder_btn)
        box.addLayout(row)
        self.export_btn = self._button(action=self._export)
        self.export_btn.setProperty("primary", True)
        box.addWidget(self.export_btn)
        return foot

    def _switch_language(self):
        i18n.set_language("en" if i18n.language() == "zh" else "zh")
        self.settings.setValue("language", i18n.language())
        self._retranslate()

    def _retranslate(self):
        for setter, key in self._texts:
            setter(tr(key))
        self.shape_box.setItemText(0, tr("shape_free"))
        self.shape_box.setItemText(self.shape_box.count() - 1, tr("shape_custom"))
        for n, key in enumerate(("smooth", "sharp")):
            self.how_box.setItemText(n, tr(key))
        for n, key in enumerate(SIMILAR):
            self.similar_box.setItemText(n, tr(key))
        self.banner.retranslate()
        self.result.retranslate()
        self._show_note(self._note)
        self._retheme_icons()
        self._refresh_facts()
        self._refresh_position()
        self._refresh_count()
        self._refresh_output()

    def _retheme(self, *_):
        theme.apply(QApplication.instance())
        self._retheme_icons()
        self.update()

    def _retheme_icons(self):
        for b, name in self._icons:
            if b is self.play_btn:
                name = "pause" if self._player else "play"
                b.setToolTip(tr(name))
                b.setAccessibleName(tr(name))
            b.setIcon(theme.icon(name))

    def _enable(self):
        busy = bool(self._export_job or self._loop_job)
        ready = self.source is not None and not busy
        over = not busy and not self.canvas.isEnabled()
        if busy:
            self.setFocus()  # or Qt passes it on to the language button
        self.open_btn.setEnabled(not busy)
        self.canvas.setEnabled(not busy)
        for w in (self.transport, self.settings_page, self.save_lbl, self.folder_edit, self.folder_btn, self.export_btn):
            w.setEnabled(ready)
        self.export_btn.setVisible(self._export_job is None)
        resize, similar = self.resize_cb.isChecked(), self.similar_cb.isChecked()
        for w in (self.out_w, self.out_h, self.how_box):
            w.setEnabled(ready and resize)
        self.similar_box.setEnabled(ready and similar)
        for key in "wh":
            self.box_sp[key].setEnabled(ready and not self.lock_cb.isChecked())
        self.shape_box.setEnabled(ready and not self.lock_cb.isChecked())
        if over:
            self.canvas.setFocus()

    def _start(self, thread):
        thread.finished.connect(self._reap)
        self._threads.append(thread)
        thread.start()
        return thread

    def _reap(self):
        self._threads = [t for t in self._threads if not t.isFinished()]

    def _job(self, work, done, failed, cancelled, progress=None):
        job = Job(work)
        job.done.connect(done)
        job.failed.connect(failed)
        job.cancelled.connect(cancelled)
        if progress:
            job.progress.connect(progress)
        return job

    def dragEnterEvent(self, e):
        if self.open_btn.isEnabled() and any(u.isLocalFile() for u in e.mimeData().urls()):
            e.acceptProposedAction()

    def dropEvent(self, e):
        self.open_path(next(u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()))

    def _choose_file(self):
        if not self.open_btn.isEnabled():
            return
        types = " ".join("*" + ext for ext in MEDIA_EXTS)
        path, _ = QFileDialog.getOpenFileName(
            self, tr("open"), self.settings.value("folder") or "",
            f"{tr('filter_media')} ({types});;{tr('filter_all')} (*)")
        if path:
            self.settings.setValue("folder", os.path.dirname(path))
            self.open_path(path)

    def _open_sample(self):
        self.open_path(SAMPLE)

    def open_path(self, path):
        path = os.path.abspath(path)
        self._stop_play()
        if self._open_job:
            self._open_job.cancel()
        self._open_job = self._job(lambda job: FrameSource(path, job.stopping, job.report),
                                   self._opened, self._open_failed, self._open_cancelled, self._open_progress)
        self._open_job.path = path
        self.banner.tell("busy", ("reading", {"name": os.path.basename(path)}),
                         actions=[("cancel", self._open_job.cancel)], progress=True)
        self._start(self._open_job)

    def _open_progress(self, job, done, total):
        if job is self._open_job:
            self.banner.advance(done, total)

    def _open_cancelled(self, job):
        if job is self._open_job:
            self._open_job = None
            self.banner.clear()

    def _open_failed(self, job, exc):
        if job is self._open_job:
            self._open_job = None
            self.banner.tell("bad", message_of(exc), lead=("open_failed", {"name": os.path.basename(job.path)}))

    def _opened(self, job, source):
        if job is not self._open_job:
            source.close()
            return
        self._open_job = None
        self.banner.clear()
        self.result.clear()
        if self._thumb_job:
            self._thumb_job.cancel()
        if self.source:
            self.source.close()
        self.source = source
        for sp in (self.start_sp, self.end_sp):
            sp.blockSignals(True)
            sp.setRange(0, round(source.duration, 3))
            sp.blockSignals(False)
        self.timeline.set_source(source)
        self.stage.setCurrentWidget(self.canvas)
        self._frame = None
        self._set_range(0, source.count - 1)
        self._go(0)

        full = (0, 0, source.width, source.height)
        sample = job.path == SAMPLE
        self.lock_cb.setChecked(False)
        self.shape_box.setCurrentIndex(0)
        self.canvas.box = (0, 0, 0, 0)
        self.canvas.set_box(SAMPLE_BOX if sample else full)
        stem = os.path.splitext(os.path.basename(job.path))[0]
        # not into the program folder
        where = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation) if sample else os.path.dirname(job.path)
        self.folder_edit.setText(os.path.normpath(os.path.join(where, stem + "_crop")))
        self._refresh_facts()
        self._enable()
        if source.truncated:
            self.banner.tell("bad", ("file_cut", {"n": source.count}))
        self.canvas.setFocus()

        self._thumb_job = Job(lambda job: make_thumbs(source, job))
        self._thumb_job.item.connect(self._thumb_ready)
        self._start(self._thumb_job)

    def _thumb_ready(self, job, k, img):
        if job is self._thumb_job:
            self.timeline.set_thumb(k, img)

    def _refresh_facts(self):
        s = self.source
        self.name_lbl.setText(os.path.basename(s.path) if s else "FrameCropper")
        self.name_lbl.setToolTip(s.path if s else "")
        self.setWindowTitle(f"{os.path.basename(s.path)} - FrameCropper" if s else "FrameCropper")
        self.facts_lbl.setText(tr("facts", w=s.width, h=s.height, fps=f"{s.fps:.2f}".rstrip("0").rstrip("."),
                                  n=f"{s.count:,}", time=clock(s.duration)) if s else "")

    def _go(self, index):
        if not self.source:
            return
        self._stop_play()
        index = min(max(index, 0), self.source.count - 1)
        if index == self.current and self._frame is not None:
            return
        try:
            arr = self.source.get_frame(index)
        except UserError as exc:
            self.banner.tell("bad", message_of(exc))
            return
        self._show(index, arr)

    def _show(self, index, arr):
        self.current, self._frame = index, arr
        self.canvas.set_frame(arr)
        self.timeline.set_current(index)
        self._refresh_position()
        now = time.monotonic()
        if not self._player or now - self._previewed > 0.1:
            self._previewed = now
            self._refresh_output()

    def _refresh_position(self):
        s = self.source
        self.clock_lbl.setText(clock(s.times[self.current]) if s else clock(0))
        self.frame_lbl.setText(tr("frame_of", i=f"{self.current + 1:,}", n=f"{s.count:,}") if s else "")

    def focusInEvent(self, e):
        if e.reason() == Qt.MouseFocusReason:
            self.canvas.setFocus()

    def keyPressEvent(self, e):
        action = {Qt.Key_Space: self._toggle_play, Qt.Key_I: self._start_here, Qt.Key_O: self._end_here,
                  Qt.Key_Comma: lambda: self._go(self.current - 1),
                  Qt.Key_Period: lambda: self._go(self.current + 1)}.get(e.key())
        if action and self.source and self.transport.isEnabled() and not e.modifiers():
            action()
        else:
            super().keyPressEvent(e)

    def _toggle_play(self):
        if self._player:
            self._stop_play()
        elif self.source and self.last > self.first:
            begin = self.current if self.first <= self.current < self.last else self.first
            self._player = Player(self.source, self.first, self.last, self.speed_box.currentData(), begin)
            self._player.frame.connect(self._played)
            self._player.failed.connect(self._play_failed)
            self._start(self._player)
            self._retheme_icons()

    def _stop_play(self):
        if self._player:
            self._player.stop()
            self._player = None
            self._retheme_icons()
            self._refresh_output()

    def _replay(self):
        if self._player:
            self._stop_play()
            self._toggle_play()

    def _played(self, player, index, arr):
        if player is self._player:
            self._show(index, arr)
        player.shown()

    def _play_failed(self, player, exc):
        if player is self._player:
            self._stop_play()
            self.banner.tell("bad", message_of(exc))

    def _clear_banner(self):
        if self.banner.kind != "busy":
            self.banner.clear()

    def _set_range(self, first, last):
        self._clear_banner()
        self.first, self.last = first, last
        self.timeline.set_range(first, last)
        for sp, value in ((self.start_sp, self.source.times[first]), (self.end_sp, self.source.end_of(last))):
            sp.blockSignals(True)
            sp.setValue(float(value))
            sp.blockSignals(False)
        self._refresh_count()
        self._replay()

    def _range_dragged(self, first, last):
        end = "last" if last != self.last else "first"
        if (first, last) == (self.first, self.last):
            return
        self._stop_play()
        self._set_range(first, last)
        self._go(last if end == "last" else first)

    def _range_typed(self):
        self._set_range(*self.source.span(self.start_sp.value(), self.end_sp.value()))

    def _start_here(self):
        self._set_range(self.current, max(self.current, self.last))

    def _end_here(self):
        self._set_range(min(self.current, self.first), self.current)

    def _whole_range(self):
        self._set_range(0, self.source.count - 1)

    def _images(self):
        return len(range(self.first, self.last + 1, self.step_sp.value()))

    def _refresh_count(self):
        if not self.source:
            self.count_lbl.setText("")
            self.export_btn.setText(tr("export"))
            return
        n = self._images()
        self.count_lbl.setText(tr("range_frames", n=f"{self.last - self.first + 1:,}"))
        key = "export_1" if n == 1 else "export_most" if self.similar_cb.isChecked() else "export_n"
        self.export_btn.setText(tr(key, n=f"{n:,}"))

    def _find_loop(self):
        self._stop_play()
        source, box, first, last = self.source, self.canvas.box, self.first, self.last

        def work(job):
            reader = source.clone()
            try:
                return find_loop_period(collect_signatures(reader, box, first, last, job.report, job.stopping))
            finally:
                reader.close()

        self._loop_job = self._job(work, self._loop_done, self._loop_failed, self._loop_cancelled, self._loop_progress)
        self.banner.tell("busy", ("loop_busy", {}), actions=[("cancel", self._loop_job.cancel)], progress=True)
        self._enable()
        self._start(self._loop_job)

    def _loop_progress(self, job, done, total):
        if job is self._loop_job:
            self.banner.advance(done, total)

    def _loop_done(self, job, period):
        self._loop_job = None
        self._enable()
        if period and period > 1:
            self._set_range(self.first, self.first + period - 1)
            self.banner.tell("ok", ("loop_found", {"n": period}))
        else:
            self.banner.tell("info", ("loop_still" if period else "loop_none", {}))

    def _loop_failed(self, job, exc):
        self._loop_job = None
        self._enable()
        self.banner.tell("bad", message_of(exc))

    def _loop_cancelled(self, job):
        self._loop_job = None
        self._enable()
        self.banner.clear()

    def _box_changed(self):
        for key, value in zip("xywh", self.canvas.box):
            self.box_sp[key].blockSignals(True)
            self.box_sp[key].setValue(value)
            self.box_sp[key].blockSignals(False)
        self._show_note(None)
        self._clear_banner()
        self._refresh_output()

    def _show_note(self, note):
        self._note = note
        self.box_note.setVisible(note is not None)
        if note:
            self.box_note.setText(tr(note[0], **note[1]))

    def _box_typed(self):
        size = (self.source.width, self.source.height)
        x, y, w, h = (self.box_sp[k].value() for k in "xywh")
        if self.canvas.ratio and self.sender() is self.box_sp["w"]:
            h = max(round(w / self.canvas.ratio), 1)
        elif self.canvas.ratio and self.sender() is self.box_sp["h"]:
            w = max(round(h * self.canvas.ratio), 1)
        note = None
        if w > size[0] or h > size[1]:
            note = ("box_shrunk", {"w": size[0], "h": size[1]})
            if self.canvas.ratio:
                _, _, w, h = shaped((0, 0, *size), self.canvas.ratio, size)
        elif x + w > size[0] or y + h > size[1]:
            note = ("box_moved", {})
        self.canvas.box = fit((x, y, w, h), size)
        self.canvas.update()
        self._box_changed()
        self._show_note(note)

    def _full_frame(self):
        size = (self.source.width, self.source.height)
        self.lock_cb.setChecked(False)
        whole = (0, 0, *size)
        self.canvas.set_box(shaped(whole, self.canvas.ratio, size) if self.canvas.ratio else whole)

    def _shape_changed(self):
        n = self.shape_box.currentIndex()
        custom = n == self.shape_box.count() - 1
        for w in (self.ratio_w, self.ratio_colon, self.ratio_h):
            w.setVisible(custom)
        a, b = (self.ratio_w.value(), self.ratio_h.value()) if custom else SHAPES[n - 1]
        self.canvas.ratio = a / b if n else None
        if self.canvas.ratio and self.source:
            self.canvas.set_box(shaped(self.canvas.box, a / b, (self.source.width, self.source.height)))
        self._refresh_output()

    def _lock_changed(self, on):
        self.canvas.locked = on
        self.canvas.update()
        self._enable()

    def _hide_changed(self, on):
        self.canvas.hide_rest = on
        self.canvas.update()

    def _resize_toggled(self):
        self._enable()
        self._refresh_output()

    def _similar_toggled(self):
        self._enable()
        self._refresh_count()

    def _out_typed(self, side):
        self._out_driver = side
        self._refresh_output()

    def _target(self):
        return (self.out_w.value(), self.out_h.value()) if self.resize_cb.isChecked() else None

    def _how(self):
        return "sharp" if self.how_box.currentIndex() == 1 else "smooth"

    def _refresh_output(self):
        if self._frame is None or not all(self.canvas.box[2:]):
            self.preview.set_image(None)
            self.size_lbl.setText("")
            return
        _, _, w, h = self.canvas.box
        ratio = self.canvas.ratio or w / h
        follower, value = ((self.out_h, self.out_w.value() / ratio) if self._out_driver == "w"
                           else (self.out_w, self.out_h.value() * ratio))
        follower.blockSignals(True)
        follower.setValue(max(round(value), 1))
        follower.blockSignals(False)
        out = process_frame(self._frame, self.canvas.box, self._target(), self._how())
        self.preview.set_image(out)
        self.size_lbl.setText(tr("output_size", w=out.shape[1], h=out.shape[0]))

    def _folder_edited(self):
        if self.result.kind != "busy":
            self.result.clear()

    def _choose_folder(self):
        folder = QFileDialog.getExistingDirectory(self, tr("choose_folder"), os.path.dirname(self.folder_edit.text()))
        if folder:
            self.folder_edit.setText(os.path.normpath(folder))
            self._folder_edited()

    def _folder(self):
        typed = self.folder_edit.text().strip().strip('"')
        return os.path.normpath(os.path.join(os.path.dirname(self.source.path), typed)) if typed else ""

    def _export(self):
        typing = self.focusWidget()
        if isinstance(typing, QAbstractSpinBox):
            typing.interpretText()  # Ctrl+E can come before a typed number is taken over
        if not self.export_btn.isEnabled() or self._export_job:
            return
        folder = self._folder()
        if not folder:
            self.result.tell("bad", ("folder_empty", {}))
            self.folder_edit.setFocus()
            return
        old = existing_images(folder)
        if old or (self.zip_cb.isChecked() and os.path.exists(folder + ".zip")):
            self.result.tell("info", ("folder_used", {"n": len(old)}) if old else ("zip_used", {}),
                             actions=[("replace", self._export_over), ("new_folder", self._export_beside)])
            return
        self._run_export(folder, False)

    def _export_over(self):
        self._run_export(self._folder(), True)

    def _export_beside(self):
        folder = free_folder(self._folder())
        self.folder_edit.setText(folder)
        self._run_export(folder, False)

    def _run_export(self, folder, replace):
        self._stop_play()
        source = self.source
        options = dict(
            rect=self.canvas.box, folder=folder, fmt=self.format_box.currentText().lower(),
            make_zip=self.zip_cb.isChecked(), step=self.step_sp.value(), target_size=self._target(),
            resample=self._how(), first=self.first, last=self.last, replace=replace,
            skip_similar=SIMILAR[self.similar_box.currentData()] if self.similar_cb.isChecked() else None)

        def work(job):
            reader = source.clone()
            try:
                return export_frames(reader, progress=job.report, stopping=job.stopping, **options)
            finally:
                reader.close()

        self._export_job = self._job(work, self._exported, self._export_failed, self._export_cancelled,
                                     self._export_progress)
        self.result.tell("busy", ("exporting", {"done": 0, "total": f"{self._images():,}"}),
                         actions=[("cancel", self._export_job.cancel)], progress=True)
        self._enable()
        self._start(self._export_job)

    def _export_progress(self, job, done, total):
        if job is self._export_job:
            self.result.advance(done, total, ("exporting", {"done": f"{done:,}", "total": f"{total:,}"}))

    def _exported(self, job, r):
        self._export_job = None
        self._enable()
        self._last_folder = r.folder
        n, k = f"{r.saved:,}", f"{r.skipped:,}"
        msg = (("saved_skipped", {"n": n, "k": k}) if r.skipped else
               ("saved_1", {}) if r.saved == 1 else ("saved_n", {"n": n}))
        self.result.tell("ok", msg, actions=[("open_folder", self._open_folder)])

    def _export_failed(self, job, exc):
        self._export_job = None
        self._enable()
        self.result.tell("bad", message_of(exc))

    def _export_cancelled(self, job):
        self._export_job = None
        self._enable()
        self.result.tell("info", ("export_cancelled", {}))

    def _open_folder(self):
        QDesktopServices.openUrl(QUrl.fromLocalFile(self._last_folder))

    def _confirm_quit(self):
        ask = QMessageBox(self)
        ask.setWindowTitle(tr("quit_title"))
        ask.setText(tr("quit_text"))
        stop = ask.addButton(tr("quit_yes"), QMessageBox.DestructiveRole)
        ask.setDefaultButton(ask.addButton(tr("quit_no"), QMessageBox.RejectRole))
        ask.exec()
        return ask.clickedButton() is stop

    def closeEvent(self, e):
        if self._export_job and not self._confirm_quit():
            e.ignore()
            return
        self._stop_play()
        for t in self._threads:
            if isinstance(t, Job):
                t.cancel()
        for t in self._threads:
            t.wait()
        if self.source:
            self.source.close()
        super().closeEvent(e)


def main():
    if sys.platform == "win32":
        import ctypes

        # or the taskbar groups it under Python, with Python's icon
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("FrameCropper")
    app = QApplication(sys.argv)
    app.setApplicationName("FrameCropper")
    app.setWindowIcon(QIcon(ICON))
    theme.apply(app)
    win = MainWindow()
    win.show()
    if len(app.arguments()) > 1:
        win.open_path(app.arguments()[1])
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
