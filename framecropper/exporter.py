from __future__ import annotations

import errno
import os
import re
import shutil
import zipfile
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image

from .errors import Cancelled, UserError
from .extractor import on_white
from .loopdetect import frame_signature, sig_diff

OUR_IMAGE = re.compile(r"frame_\d{4,}\.(png|jpg)", re.IGNORECASE)


@dataclass
class ExportResult:
    saved: int
    skipped: int
    folder: str
    zip_path: str | None


def crop_rgb(frame, x, y, w, h):
    H, W = frame.shape[:2]
    x0, y0 = max(0, min(int(x), W)), max(0, min(int(y), H))
    x1, y1 = max(x0, min(int(x) + int(w), W)), max(y0, min(int(y) + int(h), H))
    return frame[y0:y1, x0:x1]


def process_frame(frame, rect, target_size=None, resample="smooth"):
    crop = crop_rgb(frame, *rect)
    if not target_size or not crop.size or crop.shape[1::-1] == tuple(target_size):
        return crop
    how = Image.Resampling.NEAREST if resample == "sharp" else Image.Resampling.LANCZOS
    return np.asarray(Image.fromarray(np.ascontiguousarray(crop)).resize(tuple(target_size), how))


def encode(img, ext):
    # cv2.imwrite cannot open non-ASCII paths on Windows
    if ext == "jpg":
        options = [cv2.IMWRITE_JPEG_QUALITY, 95,
                   cv2.IMWRITE_JPEG_SAMPLING_FACTOR, cv2.IMWRITE_JPEG_SAMPLING_FACTOR_444]
        img = on_white(img)
    else:
        options = [cv2.IMWRITE_PNG_COMPRESSION, 6]
    swap = cv2.COLOR_RGBA2BGRA if img.shape[2] == 4 else cv2.COLOR_RGB2BGR
    ok, data = cv2.imencode("." + ext, cv2.cvtColor(img, swap), options)
    if not ok:
        raise UserError("export_failed", why="imencode")
    return data.tobytes()


def existing_images(folder):
    try:
        return sorted(n for n in os.listdir(folder) if OUR_IMAGE.fullmatch(n))
    except OSError:
        return []


def free_folder(folder):
    folder = folder.rstrip("/\\")
    n = 2
    while os.path.exists(f"{folder}_{n}") or os.path.exists(f"{folder}_{n}.zip"):
        n += 1
    return f"{folder}_{n}"


def missing_folders(folder):
    found = []
    while not os.path.isdir(folder) and os.path.dirname(folder) != folder:
        found.append(folder)
        folder = os.path.dirname(folder)
    return found


def explain(exc, folder):
    code = getattr(exc, "winerror", None)
    if exc.errno == errno.ENOSPC or code in (39, 112):
        return UserError("disk_full")
    if isinstance(exc, PermissionError):
        return UserError("folder_denied", folder=folder)
    if isinstance(exc, (FileExistsError, NotADirectoryError)):
        return UserError("folder_is_file", folder=folder)
    if isinstance(exc, FileNotFoundError) or code in (123, 161, 206):  # bad name, bad path, too long
        return UserError("folder_missing", folder=folder)
    return UserError("export_failed", why=exc.strerror or str(exc))


def export_frames(source, rect, folder, fmt="png", make_zip=False, step=1, target_size=None,
                  resample="smooth", first=0, last=None, skip_similar=None, replace=False,
                  progress=None, stopping=None):
    # skip_similar is a threshold on the mean grey difference to the last kept frame, 0-255
    folder = os.path.abspath(folder)
    last = source.count - 1 if last is None else min(last, source.count - 1)
    total = len(range(first, last + 1, step))
    pad = max(4, len(str(total)))
    ext = "jpg" if fmt.lower() in ("jpg", "jpeg") else "png"
    zip_path = folder + ".zip" if make_zip else None
    old = existing_images(folder)
    if not replace and (old or (zip_path and os.path.exists(zip_path))):
        raise UserError("folder_used", n=len(old))

    work = os.path.join(folder, f".framecropper-{os.getpid()}")
    new_folders = missing_folders(folder)
    names, done, kept = [], 0, None
    try:
        os.makedirs(folder, exist_ok=True)
        os.makedirs(work, exist_ok=True)
        for frame in source.frames(first, last, step):
            if stopping and stopping():
                raise Cancelled
            img = process_frame(frame, rect, target_size, resample)
            done += 1
            if progress:
                progress(done, total)
            if skip_similar is not None:
                sig = frame_signature(img)
                if kept is not None and sig_diff(sig, kept) <= skip_similar:
                    continue
                kept = sig
            data = encode(img, ext)
            if not names and skip_similar is None:
                need, free = len(data) * total * (2 if make_zip else 1), shutil.disk_usage(folder).free
                if need > free:
                    raise UserError("disk_too_small", need=need, free=free)
            name = f"frame_{len(names) + 1:0{pad}d}.{ext}"
            with open(os.path.join(work, name), "wb") as f:
                f.write(data)
            names.append(name)

        if make_zip:
            packed = os.path.join(work, "all.zip")
            with zipfile.ZipFile(packed, "w", zipfile.ZIP_STORED) as zf:
                for name in names:
                    zf.write(os.path.join(work, name), name)
        for name in old:
            os.remove(os.path.join(folder, name))
        for name in names:
            os.replace(os.path.join(work, name), os.path.join(folder, name))
        if make_zip:
            os.replace(packed, zip_path)
        new_folders = []
    except OSError as exc:
        raise explain(exc, folder) from exc
    finally:
        shutil.rmtree(work, ignore_errors=True)
        for made in new_folders:
            if os.path.isdir(made) and not os.listdir(made):
                os.rmdir(made)
    return ExportResult(len(names), done - len(names), folder, zip_path)
