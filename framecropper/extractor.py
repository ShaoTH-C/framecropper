from __future__ import annotations

import copy
import os
import subprocess
import zlib

import numpy as np

from .errors import Cancelled, UserError

MEDIA_EXTS = (".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg", ".ts", ".gif")
NOPTS = -(1 << 63)
FORWARD_GRAB_MAX = 30


def on_white(frame):
    if frame.shape[2] == 3:
        return frame
    a = frame[:, :, 3:].astype(np.uint16)
    return ((frame[:, :, :3] * a + 255 * (255 - a) + 127) // 255).astype(np.uint8)


def packet_times(path, stopping=None):
    """None if the container has no usable timestamps (AVI with B-frames, MPEG-PS)"""
    import imageio_ffmpeg

    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-copyts", "-i", path,
           "-map", "0:v:0", "-c", "copy", "-f", "framecrc", "-"]
    # or a console window flashes up under pythonw
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                            stderr=subprocess.DEVNULL, creationflags=flags, text=True)
    base, pts, durations = None, [], []
    try:
        for line in proc.stdout:
            if line.startswith("#"):
                if line.startswith("#tb 0:"):
                    num, den = line[6:].split("/")
                    base = int(num) / int(den)
                continue
            if stopping and len(pts) % 500 == 0 and stopping():
                raise Cancelled
            f = [s.strip() for s in line.split(",")]
            packet_flags = next((int(s[2:], 16) for s in f[6:] if s.startswith("F=")), 0)
            if packet_flags & 4:  # cut away by an edit list, never shown
                continue
            if int(f[2]) == NOPTS:
                return None
            pts.append(int(f[2]))
            durations.append(int(f[3]))
    finally:
        proc.kill()
        proc.stdout.close()
        proc.wait()
    if not pts or not base:
        return None
    order = np.argsort(pts)
    times = np.asarray(pts, dtype=np.float64)[order] * base
    return times - times[0], durations[order[-1]] * base


class FrameSource:
    # times[i] is the start of frame i, in seconds from the first one

    def __init__(self, path, stopping=None, progress=None):
        self.path = path
        self.truncated = False
        self._stopping = stopping or (lambda: False)
        self._progress = progress or (lambda done, total: None)
        if not os.path.isfile(path):
            raise UserError("file_missing")
        try:
            with open(path, "rb") as f:
                if not f.read(1):
                    raise UserError("file_empty")
        except PermissionError as exc:
            raise UserError("file_denied") from exc

        self.is_gif = os.path.splitext(path)[1].lower() == ".gif"
        if self.is_gif:
            self._load_gif()
        else:
            self._open_video()
        self.count = len(self.times)
        self.fps = self.count / self.duration

    def _load_gif(self):
        from PIL import Image

        try:
            im = Image.open(self.path)
            total = getattr(im, "n_frames", 1)
        except (OSError, EOFError, SyntaxError) as exc:
            raise UserError("file_unreadable") from exc
        self._frames, starts, clock = [], [], 0.0
        self.has_alpha = False
        for i in range(total):
            if self._stopping():
                raise Cancelled
            try:
                im.seek(i)
                rgba = np.asarray(im.convert("RGBA"))
            except (OSError, EOFError, SyntaxError):
                self.truncated = True
                break
            self.has_alpha = self.has_alpha or bool((rgba[:, :, 3] < 255).any())
            # raw frames of a long GIF can take gigabytes
            self._frames.append(zlib.compress(rgba.tobytes(), 1))
            starts.append(clock)
            ms = im.info.get("duration", 100)
            clock += (ms if ms > 10 else 100) / 1000  # browsers play 0 and 10 ms delays as 100
            self._progress(i + 1, total)
        if not self._frames:
            raise UserError("file_unreadable")
        self.width, self.height = im.size
        self.times, self.duration = np.asarray(starts), clock

    def _open_video(self):
        import cv2

        self._cv2 = cv2
        self.has_alpha = False
        self._cap = None
        self._restart()
        if not self._cap.grab():
            raise UserError("file_unreadable")
        first_ms = self._cap.get(cv2.CAP_PROP_POS_MSEC)
        ok, frame = self._cap.retrieve()
        if not ok:
            raise UserError("file_unreadable")
        self.height, self.width = frame.shape[:2]
        self._at = 0
        self._cap_fps = self._cap.get(cv2.CAP_PROP_FPS) or 25.0

        found = packet_times(self.path, self._stopping)
        if found:
            self.times, last = found
            stamps = self.times * 1000 + first_ms
        else:
            self.times, stamps = self._scan()
            last = 0
        usual = float(np.median(np.diff(self.times))) if len(self.times) > 1 else 1 / self._cap_fps
        self.duration = float(self.times[-1]) + (last or usual)
        self._order = np.argsort(stamps, kind="stable")
        self._stamps = stamps[self._order]

    def _scan(self):
        cv2 = self._cv2
        self._restart()
        guess = max(int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT)), 1)
        stamps = []
        while self._cap.grab():
            stamps.append(self._cap.get(cv2.CAP_PROP_POS_MSEC))
            if len(stamps) % 50 == 0:
                if self._stopping():
                    raise Cancelled
                self._progress(min(len(stamps), guess), guess)
        self._restart()
        stamps = np.asarray(stamps)
        times = (stamps - stamps[0]) / 1000
        if np.any(np.diff(times) <= 0):
            times = np.arange(len(stamps)) / self._cap_fps
        return times, stamps

    def clone(self):
        other = copy.copy(self)
        if not self.is_gif:
            other._cap = None
            other._restart()
        return other

    def _restart(self):
        # seeking to frame 0 loses the first frames of .ts and .mpg files
        if self._cap is not None:
            self._cap.release()
        self._cap = self._cv2.VideoCapture(self.path, self._cv2.CAP_FFMPEG)
        if not self._cap.isOpened():
            raise UserError("file_unreadable")
        self._at = -1

    def _forward(self, n):
        for _ in range(n):
            if not self._cap.grab():
                return False
            self._at += 1
        return True

    def _locate(self):
        ms = self._cap.get(self._cv2.CAP_PROP_POS_MSEC)
        a, b = np.searchsorted(self._stamps, (ms - 0.001, ms + 0.001))
        return int(self._order[a]) if b - a == 1 else None

    def _seek(self, index):
        # a container seek only lands near the target
        if index > FORWARD_GRAB_MAX:
            for back in (0, 12, 60, 240):
                near = self.times[max(index - back, 0)]
                self._cap.set(self._cv2.CAP_PROP_POS_FRAMES, int(near * self._cap_fps))
                if not self._cap.grab():
                    continue
                at = self._locate()
                if at is None or at > index:
                    continue
                self._at = at
                if self._forward(index - at) and self._locate() == index:
                    return True
        self._restart()
        return self._forward(index + 1)

    def _picture(self):
        ok, frame = self._cap.retrieve()
        if not ok:
            raise UserError("frame_unreadable", n=self._at + 1)
        return self._cv2.cvtColor(frame, self._cv2.COLOR_BGR2RGB)

    def _gif_frame(self, index):
        raw = zlib.decompress(self._frames[index])
        rgba = np.frombuffer(raw, np.uint8).reshape(self.height, self.width, 4)
        return rgba if self.has_alpha else rgba[:, :, :3].copy()

    def get_frame(self, index):
        index = max(0, min(int(index), self.count - 1))
        if self.is_gif:
            return self._gif_frame(index)
        gap = index - self._at
        if gap:
            ok = self._forward(gap) if 0 < gap <= FORWARD_GRAB_MAX else self._seek(index)
            if not ok:
                self._restart()
                raise UserError("frame_unreadable", n=index + 1)
        return self._picture()

    def frames(self, first=0, last=None, step=1):
        last = self.count - 1 if last is None else min(last, self.count - 1)
        for i in range(first, last + 1):
            if self.is_gif:
                if (i - first) % step == 0:
                    yield self._gif_frame(i)
                continue
            if not (self._seek(i) if i == first else self._forward(1)):
                return
            if (i - first) % step == 0:
                yield self._picture()

    def frame_at(self, seconds):
        i = int(np.searchsorted(self.times, seconds + 1e-6, side="right")) - 1
        return max(0, min(i, self.count - 1))

    def end_of(self, index):
        return float(self.times[index + 1]) if index + 1 < self.count else self.duration

    def span(self, start, end):
        slack = 0.0006  # the fields show whole milliseconds
        first = min(int(np.searchsorted(self.times, start - slack)), self.count - 1)
        last = min(int(np.searchsorted(self.times, end - slack)) - 1, self.count - 1)
        return first, max(first, last)

    def close(self):
        if not self.is_gif and self._cap is not None:
            self._cap.release()
            self._cap = None
