import errno
import os
import shutil
import zipfile

import numpy as np
import pytest
from clips import H, SHARED_STAMPS, VFR, W, ffmpeg, gif, number, picture, video
from PIL import Image

from framecropper import exporter
from framecropper.errors import Cancelled, UserError
from framecropper.exporter import crop_rgb, export_frames, free_folder, process_frame
from framecropper.extractor import FrameSource
from framecropper.loopdetect import collect_signatures, find_loop_period

X264 = ["-c:v", "libx264", "-pix_fmt", "yuv420p", "-bf", "3", "-g", "250"]
MPEG4 = ["-c:v", "mpeg4", "-bf", "2", "-q:v", "3"]
CLIPS = {
    "b-frames.mp4": X264,
    "variable rate.mp4": [*VFR, *X264],
    "variable rate.mkv": [*VFR, *X264],
    "variable rate, keyframes.mp4": [*VFR, *X264[:-1], "25"],
    "shared timestamps.mp4": [*SHARED_STAMPS, *X264],
    "b-frames.avi": MPEG4,
    "stream.ts": [*X264[:-1], "40"],
    "program.mpg": ["-c:v", "mpeg2video", "-bf", "2", "-q:v", "3"],
    "windows.wmv": ["-c:v", "wmv2", "-q:v", "3"],
    "猫 é 视频.mp4": X264,
}


@pytest.fixture(scope="module")
def media(tmp_path_factory):
    folder = tmp_path_factory.mktemp("媒体 clips")
    for name, args in CLIPS.items():
        video(folder / name, *args)
    ffmpeg("-ss", "1.3", "-i", folder / "b-frames.mp4", "-c", "copy", folder / "trimmed.mp4")
    return folder


def exported(folder):
    return [number(Image.open(folder / n)) for n in sorted(os.listdir(folder))]


@pytest.mark.parametrize("name", [*CLIPS, "trimmed.mp4"])
def test_frame_numbers_are_exact(media, tmp_path, name):
    src = FrameSource(str(media / name))
    begin = 120 - src.count
    assert src.count == 120 if name != "trimmed.mp4" else 0 < begin < 40

    order = np.random.default_rng(1).permutation(src.count)[:40]
    assert [number(src.get_frame(i)) for i in order] == [begin + i for i in order]

    export_frames(src, (0, 0, W, H), tmp_path / "all")
    assert exported(tmp_path / "all") == list(range(begin, 120))
    export_frames(src, (0, 0, W, H), tmp_path / "part", first=50, last=61, step=4)
    assert exported(tmp_path / "part") == [begin + 50, begin + 54, begin + 58]
    src.close()


def test_times_follow_a_variable_rate(media):
    src = FrameSource(str(media / "variable rate.mp4"))
    assert np.allclose(src.times[[0, 29, 30, 59, 60]], [0, 0.58, 0.6, 3.5, 3.6], atol=0.002)
    assert src.frame_at(2.05) == 44
    assert src.span(0.6, 1.6) == (30, 39)
    assert src.span(0, src.duration) == (0, 119)
    src.close()


def test_one_second_is_one_second_of_frames(media):
    src = FrameSource(str(media / "b-frames.mp4"))
    assert src.fps == pytest.approx(30, abs=0.01)
    assert src.span(0, 1) == (0, 29)
    assert src.span(1, 1) == (30, 30)
    src.close()


def test_clone_reads_on_its_own(media):
    src = FrameSource(str(media / "b-frames.mp4"))
    other = src.clone()
    assert number(src.get_frame(100)) == 100
    assert number(other.get_frame(5)) == 5
    assert number(src.get_frame(101)) == 101
    other.close()
    assert number(src.get_frame(3)) == 3
    src.close()


def test_rotated_phone_video(media, tmp_path):
    ffmpeg("-display_rotation", "90", "-i", media / "b-frames.mp4", "-c", "copy", tmp_path / "r.mp4")
    src = FrameSource(str(tmp_path / "r.mp4"))
    assert (src.width, src.height) == (H, W)
    assert src.get_frame(7).shape == (W, H, 3)
    src.close()


def test_gif_keeps_its_own_timing(tmp_path):
    path = gif(tmp_path / "动图.gif", [picture(i) for i in range(6)], [40, 40, 200, 200, 0, 90])
    src = FrameSource(str(path))
    assert np.allclose(src.times, [0, 0.04, 0.08, 0.28, 0.48, 0.58])
    assert src.duration == pytest.approx(0.67)
    assert [number(src.get_frame(i)) for i in (5, 0, 3)] == [5, 0, 3]
    assert src.get_frame(0).shape == (H, W, 3)


def test_transparent_gif(tmp_path):
    frames = []
    for i in range(3):
        im = Image.new("RGBA", (40, 30), (0, 0, 0, 0))
        im.paste((230, 60, 40, 255), (10 + i, 10, 20 + i, 20))
        frames.append(im)
    src = FrameSource(str(gif(tmp_path / "t.gif", frames, disposal=2, transparency=0)))
    export_frames(src, (0, 0, 40, 30), tmp_path / "png")
    export_frames(src, (0, 0, 40, 30), tmp_path / "jpg", fmt="jpg")
    png = Image.open(tmp_path / "png" / "frame_0002.png")
    assert png.mode == "RGBA"
    assert png.getpixel((0, 0))[3] == 0 and png.getpixel((15, 15))[3] == 255
    corner = Image.open(tmp_path / "jpg" / "frame_0002.jpg").getpixel((0, 0))
    assert min(corner) > 245


@pytest.mark.parametrize("content, key", [(b"", "file_empty"), (b"not a video\n" * 300, "file_unreadable")])
@pytest.mark.parametrize("name", ["broken.mp4", "broken.gif"])
def test_unreadable_files(tmp_path, name, content, key):
    (tmp_path / name).write_bytes(content)
    with pytest.raises(UserError) as e:
        FrameSource(str(tmp_path / name))
    assert e.value.key == key


def test_sound_without_picture(tmp_path):
    ffmpeg("-f", "lavfi", "-i", "sine=d=1", "-c:a", "aac", tmp_path / "song.mp4")
    with pytest.raises(UserError) as e:
        FrameSource(str(tmp_path / "song.mp4"))
    assert e.value.key == "file_unreadable"


def test_half_downloaded_files(media, tmp_path):
    whole = (media / "b-frames.mp4").read_bytes()
    (tmp_path / "half.mp4").write_bytes(whole[:len(whole) // 2])
    with pytest.raises(UserError) as e:
        FrameSource(str(tmp_path / "half.mp4"))
    assert e.value.key == "file_unreadable"

    path = gif(tmp_path / "half.gif", [picture(i) for i in range(12)])
    path.write_bytes(path.read_bytes()[:path.stat().st_size // 2])
    src = FrameSource(str(path))
    assert src.truncated and 0 < src.count < 12


def test_missing_file(tmp_path):
    with pytest.raises(UserError) as e:
        FrameSource(str(tmp_path / "gone.mp4"))
    assert e.value.key == "file_missing"


def test_crop_clamps():
    f = np.arange(300, dtype=np.uint8).reshape(10, 10, 3)
    assert crop_rgb(f, 8, 8, 50, 50).shape == (2, 2, 3)
    assert crop_rgb(f, 20, 20, 5, 5).size == 0


def test_resize():
    f = np.zeros((48, 64, 3), np.uint8)
    f[:, 32:] = 255
    assert process_frame(f, (0, 0, 64, 48), (16, 12)).shape == (12, 16, 3)
    assert process_frame(f, (0, 0, 64, 48)).shape == (48, 64, 3)
    assert set(np.unique(process_frame(f, (0, 0, 64, 48), (9, 6), "sharp"))) == {0, 255}


@pytest.fixture
def clip(tmp_path):
    return FrameSource(str(gif(tmp_path / "clip.gif", [picture(i) for i in range(10)])))


def test_crop_position_and_zip(clip, tmp_path):
    out = tmp_path / "输出"
    r = export_frames(clip, (10, 10, 24, 30), out, make_zip=True)
    assert (r.saved, r.skipped) == (10, 0)
    img = Image.open(out / "frame_0002.png")
    assert img.size == (24, 30) and np.asarray(img).mean() > 200  # lowest bit of frame 1
    assert zipfile.ZipFile(r.zip_path).namelist() == sorted(os.listdir(out))


def test_only_our_images_are_replaced_or_zipped(clip, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "holiday.jpg").write_bytes(b"mine")
    export_frames(clip, (0, 0, W, H), out)
    with pytest.raises(UserError) as e:
        export_frames(clip, (0, 0, W, H), out, last=2)
    assert e.value.key == "folder_used" and e.value.info == {"n": 10}

    r = export_frames(clip, (0, 0, W, H), out, last=2, replace=True, make_zip=True)
    assert sorted(os.listdir(out)) == ["frame_0001.png", "frame_0002.png", "frame_0003.png", "holiday.jpg"]
    assert "holiday.jpg" not in zipfile.ZipFile(r.zip_path).namelist()
    assert free_folder(str(out)) == str(out) + "_2"


def test_cancel_leaves_the_folder_alone(clip, tmp_path):
    out = tmp_path / "out"
    calls = iter([False, False, False, True])
    with pytest.raises(Cancelled):
        export_frames(clip, (0, 0, W, H), out, stopping=lambda: next(calls))
    assert not out.exists()

    export_frames(clip, (0, 0, W, H), out, last=1)
    calls = iter([False, False, False, True])
    with pytest.raises(Cancelled):
        export_frames(clip, (0, 0, W, H), out, replace=True, stopping=lambda: next(calls))
    assert exported(out) == [0, 1]


def test_cancel_removes_the_folders_it_made(clip, tmp_path):
    (tmp_path / "mine").mkdir()
    calls = iter([False, False, False, True])
    with pytest.raises(Cancelled):
        export_frames(clip, (0, 0, W, H), tmp_path / "mine" / "new" / "out", stopping=lambda: next(calls))
    assert os.listdir(tmp_path / "mine") == []


def test_disk_runs_full(clip, tmp_path, monkeypatch):
    out = tmp_path / "out"
    export_frames(clip, (0, 0, W, H), out, last=1)
    real, written = exporter.encode, []

    def encode(img, ext):
        written.append(1)
        if len(written) > 4:
            raise OSError(errno.ENOSPC, "No space left on device")
        return real(img, ext)

    monkeypatch.setattr(exporter, "encode", encode)
    with pytest.raises(UserError) as e:
        export_frames(clip, (0, 0, W, H), out, replace=True)
    assert e.value.key == "disk_full"
    assert exported(out) == [0, 1]


def test_too_little_space_is_noticed_early(clip, tmp_path, monkeypatch):
    monkeypatch.setattr(shutil, "disk_usage", lambda p: shutil._ntuple_diskusage(1000, 900, 100))
    with pytest.raises(UserError) as e:
        export_frames(clip, (0, 0, W, H), tmp_path / "out")
    assert e.value.key == "disk_too_small" and e.value.info["free"] == 100
    assert not (tmp_path / "out").exists()


def test_folder_problems(clip, tmp_path):
    (tmp_path / "taken").write_text("a file")
    with pytest.raises(UserError) as e:
        export_frames(clip, (0, 0, W, H), tmp_path / "taken")
    assert e.value.key == "folder_is_file"
    assert exporter.explain(PermissionError(errno.EACCES, "no"), "x").key == "folder_denied"
    assert exporter.explain(FileNotFoundError(errno.ENOENT, "no"), "x").key == "folder_missing"
    with pytest.raises(UserError) as e:
        export_frames(clip, (0, 0, W, H), os.path.join(tmp_path, "a" * 300))
    assert e.value.key == "folder_missing"
    assert exporter.explain(OSError(errno.EIO, "I/O error"), "x").key == "export_failed"


def test_skip_similar(tmp_path):
    grey = [0, 0, 0, 0, 128, 128, 128, 255, 255, 255]
    # Pillow merges identical GIF frames
    frames = [np.full((48, 64, 3), g, np.uint8) for g in grey]
    for i, f in enumerate(frames):
        f[0, i] = (255, 0, 0)
    src = FrameSource(str(gif(tmp_path / "held.gif", frames)))
    r = export_frames(src, (0, 0, 64, 48), tmp_path / "out", skip_similar=2.0)
    assert (r.saved, r.skipped) == (3, 7)
    assert sorted(os.listdir(tmp_path / "out")) == ["frame_0001.png", "frame_0002.png", "frame_0003.png"]


def test_loop_period():
    ramp = ((np.arange(20) * 12).reshape(20, 1) * np.ones((1, 4))).astype(np.int16)
    assert find_loop_period(np.vstack([ramp, ramp])) == 20
    noloop = ((np.arange(30) * 12).reshape(30, 1) * np.ones((1, 4))).astype(np.int16)
    assert find_loop_period(noloop) is None
    assert find_loop_period(np.full((10, 4), 50, np.int16)) == 1


def test_loop_needs_two_rounds():
    turn = np.arange(61)[:, None] / 30 + np.arange(8) / 8
    sigs = (100 + 80 * np.sin(2 * np.pi * turn)).astype(np.int16)
    assert [find_loop_period(sigs[:n]) for n in (57, 58, 59, 60, 61)] == [None, None, None, 30, 30]


def test_loop_is_judged_inside_the_box(tmp_path):
    frames = []
    for i in range(24):
        a = np.zeros((60, 120, 3), np.uint8)
        a[10:50, 5 + (i % 8) * 5:15 + (i % 8) * 5] = 255
        a[:, 60 + i * 2:] = 200
        frames.append(a)
    src = FrameSource(str(gif(tmp_path / "two.gif", frames)))
    assert find_loop_period(collect_signatures(src, (0, 0, 60, 60))) == 8
    assert find_loop_period(collect_signatures(src)) is None
