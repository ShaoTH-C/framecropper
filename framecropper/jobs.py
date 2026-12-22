from __future__ import annotations

import threading
import time

from PySide6.QtCore import QThread, Signal

from .errors import Cancelled


class Job(QThread):
    # every signal carries the job, late ones have to be told apart

    progress = Signal(object, int, int)
    item = Signal(object, int, object)
    done = Signal(object, object)
    failed = Signal(object, object)
    cancelled = Signal(object)

    def __init__(self, work, parent=None):
        super().__init__(parent)
        self._work = work
        self._stop = threading.Event()
        self._told = 0.0

    def cancel(self):
        self._stop.set()

    def stopping(self):
        return self._stop.is_set()

    def report(self, done, total):
        now = time.monotonic()
        if done >= total or now - self._told > 0.05:
            self._told = now
            self.progress.emit(self, done, total)

    def run(self):
        try:
            result = self._work(self)
        except Cancelled:
            self.cancelled.emit(self)
        except Exception as exc:
            self.failed.emit(self, exc)
        else:
            self.done.emit(self, result)


class Player(QThread):
    frame = Signal(object, int, object)
    failed = Signal(object, object)

    def __init__(self, source, first, last, speed, begin, parent=None):
        super().__init__(parent)
        self._source, self._first, self._last = source, first, last
        self._speed, self._begin = speed, begin
        self._stop = threading.Event()
        # one frame in flight, a slow window would pile them up in memory
        self._free = threading.Semaphore(1)

    def stop(self):
        self._stop.set()

    def shown(self):
        self._free.release()

    def run(self):
        try:
            source = self._source.clone()
            try:
                self._play(source)
            finally:
                source.close()
        except Exception as exc:
            self.failed.emit(self, exc)

    def _play(self, source):
        start, end = float(source.times[self._first]), source.end_of(self._last)
        origin = time.monotonic() - (float(source.times[self._begin]) - start) / self._speed
        current = None
        while not self._stop.is_set():
            at = (time.monotonic() - origin) * self._speed
            if at >= end - start:
                origin = time.monotonic()
                at = 0.0
            index = min(max(source.frame_at(start + at), self._first), self._last)
            if index != current:
                if not self._free.acquire(timeout=0.1):
                    continue
                self.frame.emit(self, index, source.get_frame(index))
                current = index
            wait = (source.end_of(index) - start) / self._speed + origin - time.monotonic()
            self._stop.wait(min(max(wait, 0.001), 0.1))
