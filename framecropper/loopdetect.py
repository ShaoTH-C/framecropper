from __future__ import annotations

import numpy as np


def frame_signature(frame, n=16):
    import cv2

    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
    small = cv2.resize(gray, (n, n), interpolation=cv2.INTER_AREA)
    return small.astype(np.int16).ravel()


def collect_signatures(source, n=16, progress=None):
    sigs = []
    total = max(source.count, 1)
    for i, fr in enumerate(source.iter_frames()):
        sigs.append(frame_signature(fr, n))
        if progress:
            progress(i + 1, total)
    return np.asarray(sigs, dtype=np.int16)


def find_loop_period(sigs, tol=2.0, min_repeats=2):
    n = len(sigs)
    if n < 2:
        return None
    max_p = n // min_repeats
    for p in range(1, max_p + 1):
        if np.abs(sigs[:-p] - sigs[p:]).mean() <= tol:
            return p
    return None
