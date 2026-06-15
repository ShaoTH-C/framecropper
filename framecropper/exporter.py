from __future__ import annotations

import os
import zipfile

import numpy as np

try:
    from PIL.Image import Resampling

    _LANCZOS, _NEAREST = Resampling.LANCZOS, Resampling.NEAREST
except Exception:
    from PIL import Image as _PILImage

    _LANCZOS, _NEAREST = _PILImage.LANCZOS, _PILImage.NEAREST


def crop_rgb(frame: np.ndarray, x: int, y: int, w: int, h: int) -> np.ndarray:
    H, W = frame.shape[:2]
    x0 = max(0, min(int(x), W))
    y0 = max(0, min(int(y), H))
    x1 = max(x0, min(int(x) + int(w), W))
    y1 = max(y0, min(int(y) + int(h), H))
    return frame[y0:y1, x0:x1]


def process_frame(frame, rect, target_size=None, resample="smooth"):
    crop = crop_rgb(frame, *rect)
    if target_size and crop.size:
        tw, th = int(target_size[0]), int(target_size[1])
        if tw > 0 and th > 0 and (crop.shape[1], crop.shape[0]) != (tw, th):
            from PIL import Image

            flt = _NEAREST if resample == "sharp" else _LANCZOS
            crop = np.asarray(Image.fromarray(crop).resize((tw, th), flt))
    return crop


def export_frames(source, rect, out_dir, fmt="png", make_zip=False, step=1,
                  target_size=None, resample="smooth", start=0, end=None,
                  dedup_thresh=None, progress=None):
    from PIL import Image

    from .loopdetect import frame_signature, sig_diff

    step = max(1, int(step))
    start = max(0, int(start))
    last = source.count - 1 if end is None else min(int(end), source.count - 1)
    os.makedirs(out_dir, exist_ok=True)
    nrange = max(last - start + 1, 0)
    out_total = max((nrange + step - 1) // step, 1)
    pad = max(4, len(str(out_total)))
    ext = "jpg" if fmt.lower() in ("jpg", "jpeg") else "png"

    saved = 0
    seen = 0
    last_sig = None
    for i, frame in enumerate(source.iter_frames()):
        if i < start:
            continue
        if i > last:
            break
        if (i - start) % step != 0:
            continue
        out = process_frame(frame, rect, target_size, resample)
        if out.size == 0:
            continue
        seen += 1
        if dedup_thresh and dedup_thresh > 0:
            sig = frame_signature(out)
            if last_sig is not None and sig_diff(sig, last_sig) <= dedup_thresh:
                if progress:
                    progress(seen, out_total)
                continue
            last_sig = sig
        img = Image.fromarray(out)
        path = os.path.join(out_dir, f"frame_{saved + 1:0{pad}d}.{ext}")
        if ext == "jpg":
            img.save(path, quality=95)
        else:
            img.save(path)
        saved += 1
        if progress:
            progress(seen, out_total)

    zip_path = None
    if make_zip:
        zip_path = out_dir.rstrip("/\\") + ".zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for fn in sorted(os.listdir(out_dir)):
                if fn.lower().endswith((".png", ".jpg")):
                    zf.write(os.path.join(out_dir, fn), fn)

    return saved, zip_path
