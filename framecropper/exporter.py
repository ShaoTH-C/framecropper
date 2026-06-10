from __future__ import annotations

import os
import zipfile

import numpy as np


def crop_rgb(frame: np.ndarray, x: int, y: int, w: int, h: int) -> np.ndarray:
    H, W = frame.shape[:2]
    x0 = max(0, min(int(x), W))
    y0 = max(0, min(int(y), H))
    x1 = max(x0, min(int(x) + int(w), W))
    y1 = max(y0, min(int(y) + int(h), H))
    return frame[y0:y1, x0:x1]


def export_frames(source, rect, out_dir, fmt="png", make_zip=False, step=1, progress=None):
    from PIL import Image

    x, y, w, h = rect
    step = max(1, int(step))
    os.makedirs(out_dir, exist_ok=True)
    total = max(source.count, 1)
    out_total = max((total + step - 1) // step, 1)
    pad = max(4, len(str(out_total)))
    ext = "jpg" if fmt.lower() in ("jpg", "jpeg") else "png"

    saved = 0
    for i, frame in enumerate(source.iter_frames()):
        if i % step != 0:
            continue
        crop = crop_rgb(frame, x, y, w, h)
        if crop.size == 0:
            continue
        img = Image.fromarray(crop)
        path = os.path.join(out_dir, f"frame_{saved + 1:0{pad}d}.{ext}")
        if ext == "jpg":
            img.save(path, quality=95)
        else:
            img.save(path)
        saved += 1
        if progress:
            progress(saved, out_total)

    zip_path = None
    if make_zip:
        zip_path = out_dir.rstrip("/\\") + ".zip"
        with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
            for fn in sorted(os.listdir(out_dir)):
                if fn.lower().endswith((".png", ".jpg")):
                    zf.write(os.path.join(out_dir, fn), fn)

    return saved, zip_path
