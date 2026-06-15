import os

import numpy as np
from PIL import Image

from framecropper.exporter import crop_rgb, export_frames, process_frame
from framecropper.extractor import FrameSource


def _make_gif(path, n=8, w=64, h=48):
    frames = []
    for i in range(n):
        arr = np.zeros((h, w, 3), dtype=np.uint8)
        arr[:, :, i % 3] = (i * 30) % 256
        arr[5:15, 5:25] = 255
        frames.append(Image.fromarray(arr))
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=100, loop=0)
    return n, w, h


def test_crop_rgb_clamps():
    f = np.arange(10 * 10 * 3, dtype=np.uint8).reshape(10, 10, 3)
    c = crop_rgb(f, 8, 8, 50, 50)
    assert c.shape == (2, 2, 3)
    empty = crop_rgb(f, 20, 20, 5, 5)
    assert empty.size == 0


def test_gif_source_and_export(tmp_path):
    gif = tmp_path / "clip.gif"
    n, w, h = _make_gif(str(gif))
    src = FrameSource(str(gif))
    assert src.count == n
    assert (src.width, src.height) == (w, h)

    fr = src.get_frame(0)
    assert fr.shape == (h, w, 3)

    out = tmp_path / "out"
    saved, zip_path = export_frames(src, (5, 5, 20, 10), str(out), fmt="png",
                                    make_zip=True)
    src.close()

    assert saved == n
    files = sorted(os.listdir(out))
    assert len(files) == n
    assert files[0] == "frame_0001.png"
    first = Image.open(out / files[0])
    assert first.size == (20, 10)
    assert os.path.isfile(zip_path)


def test_export_step(tmp_path):
    gif = tmp_path / "clip3.gif"
    n, w, h = _make_gif(str(gif), n=10)
    src = FrameSource(str(gif))
    out = tmp_path / "stepped"
    saved, _ = export_frames(src, (0, 0, w, h), str(out), step=3)
    src.close()
    files = sorted(os.listdir(out))
    assert saved == 4
    assert len(files) == 4
    assert files == ["frame_0001.png", "frame_0002.png", "frame_0003.png", "frame_0004.png"]


def test_process_frame_resize():
    f = np.zeros((48, 64, 3), dtype=np.uint8)
    out = process_frame(f, (0, 0, 64, 48), target_size=(16, 12))
    assert out.shape == (12, 16, 3)
    same = process_frame(f, (0, 0, 64, 48), target_size=None)
    assert same.shape == (48, 64, 3)
    sharp = process_frame(f, (0, 0, 64, 48), target_size=(8, 6), resample="sharp")
    assert sharp.shape == (6, 8, 3)


def test_export_target_size(tmp_path):
    gif = tmp_path / "clip5.gif"
    n, w, h = _make_gif(str(gif), n=5)
    src = FrameSource(str(gif))
    out = tmp_path / "small"
    saved, _ = export_frames(src, (0, 0, w, h), str(out), target_size=(16, 12))
    src.close()
    from PIL import Image

    im = Image.open(out / "frame_0001.png")
    assert im.size == (16, 12)
    assert saved == n


def test_export_range(tmp_path):
    gif = tmp_path / "clip6.gif"
    n, w, h = _make_gif(str(gif), n=10)
    src = FrameSource(str(gif))
    out = tmp_path / "rng"
    saved, _ = export_frames(src, (0, 0, w, h), str(out), start=3, end=7)
    src.close()
    files = sorted(os.listdir(out))
    assert saved == 5
    assert files == [f"frame_000{i}.png" for i in range(1, 6)]


def test_export_range_and_step(tmp_path):
    gif = tmp_path / "clip7.gif"
    n, w, h = _make_gif(str(gif), n=12)
    src = FrameSource(str(gif))
    out = tmp_path / "rs"
    saved, _ = export_frames(src, (0, 0, w, h), str(out), start=2, end=11, step=3)
    src.close()
    assert saved == 4


def test_export_dedup(tmp_path):
    vals = [0, 0, 0, 0, 128, 128, 128, 255, 255, 255]
    frames = [Image.fromarray(np.full((48, 64, 3), v, dtype=np.uint8)) for v in vals]
    gif = tmp_path / "held.gif"
    frames[0].save(gif, save_all=True, append_images=frames[1:], duration=100, loop=0)
    src = FrameSource(str(gif))
    out = tmp_path / "dd"
    saved, _ = export_frames(src, (0, 0, 64, 48), str(out), dedup_thresh=5.0)
    src.close()
    assert saved == 3


def test_find_loop_period():
    from framecropper.loopdetect import find_loop_period

    base = ((np.arange(20) * 12).reshape(20, 1) * np.ones((1, 4))).astype(np.int16)
    sigs = np.vstack([base, base])
    assert find_loop_period(sigs) == 20
    noloop = ((np.arange(30) * 12).reshape(30, 1) * np.ones((1, 4))).astype(np.int16)
    assert find_loop_period(noloop) is None
    static = np.full((10, 4), 50, dtype=np.int16)
    assert find_loop_period(static) == 1


def test_iter_matches_count(tmp_path):
    gif = tmp_path / "clip2.gif"
    n, _, _ = _make_gif(str(gif), n=12)
    src = FrameSource(str(gif))
    frames = list(src.iter_frames())
    src.close()
    assert len(frames) == n
