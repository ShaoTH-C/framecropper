from __future__ import annotations

import numpy as np

SIG_N = 32


def frame_signature(frame, n=SIG_N):
    import cv2

    gray = cv2.cvtColor(frame, cv2.COLOR_RGB2GRAY)
    small = cv2.resize(gray, (n, n), interpolation=cv2.INTER_AREA)
    return small.astype(np.int16).ravel()


def sig_diff(a, b):
    return float(np.abs(a.astype(np.int32) - b.astype(np.int32)).mean())


def collect_signatures(source, n=SIG_N, progress=None):
    sigs = []
    total = max(source.count, 1)
    for i, fr in enumerate(source.iter_frames()):
        sigs.append(frame_signature(fr, n))
        if progress:
            progress(i + 1, total)
    return np.asarray(sigs, dtype=np.int16)


def period_error_curve(sigs, max_p):
    s = sigs.astype(np.int32)
    return np.array([np.abs(s[:-p] - s[p:]).mean() for p in range(1, max_p + 1)])


def find_loop_period(sigs, min_repeats=2):
    n = len(sigs)
    if n < 4:
        return None
    max_p = n // min_repeats
    E = period_error_curve(sigs, max_p)
    baseline = float(E[: min(5, len(E))].min())
    peak = float(E.max())
    if peak < 0.5:
        return 1
    if peak < baseline + 1.5:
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
            return best + 1
    return None
