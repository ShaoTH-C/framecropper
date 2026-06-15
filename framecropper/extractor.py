from __future__ import annotations

import os

import numpy as np

VIDEO_EXTS = {".mp4", ".avi", ".mov", ".mkv", ".webm", ".m4v", ".wmv", ".flv", ".mpg", ".mpeg"}
GIF_EXTS = {".gif"}

FORWARD_GRAB_MAX = 30


class FrameSource:
    def __init__(self, path: str, count=None, fps=None):
        if not os.path.isfile(path):
            raise FileNotFoundError(path)
        self.path = path
        self._known_count = count
        self._known_fps = fps
        ext = os.path.splitext(path)[1].lower()
        self.is_gif = ext in GIF_EXTS
        if self.is_gif:
            self._load_gif()
        else:
            self._open_video()

    def _load_gif(self):
        from PIL import Image, ImageSequence

        im = Image.open(self.path)
        self._frames = [np.asarray(fr.convert("RGB")) for fr in ImageSequence.Iterator(im)]
        if not self._frames:
            raise ValueError(f"no frames in GIF: {self.path}")
        self.count = len(self._frames)
        dur = im.info.get("duration", 100) or 100
        self.fps = 1000.0 / dur
        h, w = self._frames[0].shape[:2]
        self.width, self.height = int(w), int(h)

    def _open_video(self):
        import cv2

        self._cv2 = cv2
        self._cap = cv2.VideoCapture(self.path)
        if not self._cap.isOpened():
            raise ValueError(f"cannot open video: {self.path}")
        self.width = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        self.height = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cv_count = int(self._cap.get(cv2.CAP_PROP_FRAME_COUNT)) or 0
        cv_fps = float(self._cap.get(cv2.CAP_PROP_FPS) or 0.0)
        self._last_idx = -1
        if self._known_count is not None:
            self.count = int(self._known_count)
            self.fps = float(self._known_fps) if self._known_fps else \
                (cv_fps if 0 < cv_fps < 1000 else 24.0)
        else:
            self.count, self.fps = self._reliable_count_fps(cv_count, cv_fps)

    def _reliable_count_fps(self, cv_count, cv_fps):
        try:
            import imageio_ffmpeg

            n, secs = imageio_ffmpeg.count_frames_and_secs(self.path)
            if n and n > 0:
                fps = n / secs if secs else cv_fps
                return int(n), float(fps)
        except Exception:
            pass
        if 0 < cv_fps < 1000 and cv_count > 0:
            return cv_count, cv_fps
        return self._count_by_scan(), (cv_fps if 0 < cv_fps < 1000 else 0.0)

    def _count_by_scan(self) -> int:
        cv2 = self._cv2
        n = 0
        self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        while self._cap.grab():
            n += 1
        self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        self._last_idx = -1
        return n

    def get_frame(self, index: int) -> np.ndarray:
        index = max(0, min(int(index), self.count - 1))
        if self.is_gif:
            return self._frames[index]
        cv2 = self._cv2
        gap = index - self._last_idx
        if gap <= 0 or gap > FORWARD_GRAB_MAX:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, index)
        else:
            for _ in range(gap - 1):
                self._cap.grab()
        ok, frame = self._cap.read()
        if not ok:
            self._cap.set(cv2.CAP_PROP_POS_FRAMES, index)
            ok, frame = self._cap.read()
            if not ok:
                raise RuntimeError(f"failed to read frame {index}")
        self._last_idx = index
        return cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    def iter_frames(self):
        if self.is_gif:
            yield from self._frames
            return
        cv2 = self._cv2
        self._cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
        self._last_idx = -1
        while True:
            ok, frame = self._cap.read()
            if not ok:
                break
            yield cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)

    def close(self):
        if not self.is_gif and getattr(self, "_cap", None) is not None:
            self._cap.release()
            self._cap = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
