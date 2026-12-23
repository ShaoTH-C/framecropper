from __future__ import annotations

import cv2
import numpy as np

from .errors import Cancelled, UserError
from .extractor import on_white

SIG_N = 32
MAX_FRAMES = 10000  # the search grows with the square of this


def frame_signature(frame, n=SIG_N):
    gray = cv2.cvtColor(on_white(np.ascontiguousarray(frame)), cv2.COLOR_RGB2GRAY)
    small = cv2.resize(gray, (n, n), interpolation=cv2.INTER_AREA)
    return small.astype(np.int16).ravel()


def sig_diff(a, b):
    return float(np.abs(a.astype(np.int32) - b).mean())


def collect_signatures(source, rect=None, first=0, last=None, progress=None, stopping=None):
    x, y, w, h = rect or (0, 0, source.width, source.height)
    last = source.count - 1 if last is None else last
    total = last - first + 1
    if total > MAX_FRAMES:
        raise UserError("loop_too_long", most=f"{MAX_FRAMES:,}")
    sigs = []
    for frame in source.frames(first, last):
        if stopping and stopping():
            raise Cancelled
        sigs.append(frame_signature(frame[y:y + h, x:x + w]))
        if progress:
            progress(len(sigs), total)
    return np.asarray(sigs, dtype=np.int16)


def period_error_curve(sigs, max_p):
    return np.array([cv2.norm(sigs[:-p], sigs[p:], cv2.NORM_L1) / sigs[p:].size
                     for p in range(1, max_p + 1)])


def find_loop_period(sigs, min_repeats=2):
    # neighbours always look alike, the picture has to move away first and come back
    n = len(sigs)
    if n < 4:
        return None
    max_p = n // min_repeats
    E = period_error_curve(sigs, max_p + 1)
    baseline = float(E[: min(5, len(E))].min())
    peak = float(E.max())
    if peak < 0.5:
        return 1
    if peak < baseline + 1.5:  # motion too subtle to judge
        return None
    rise_th = baseline + 0.5 * (peak - baseline)
    back_th = baseline + max(0.6, 0.10 * peak)
    risen = False
    for i in range(len(E)):
        if not risen:
            risen = E[i] >= rise_th
        elif E[i] <= back_th:
            best = i
            j = i
            while j < len(E) and E[j] <= back_th * 1.3:
                if E[j] < E[best]:
                    best = j
                j += 1
            return best + 1 if best < max_p else None  # still falling, one round is longer
    return None
