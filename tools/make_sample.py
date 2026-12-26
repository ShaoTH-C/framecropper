"""Rebuild the example from the silent NASA EPIC WebM linked in the README."""

import argparse
import subprocess
from pathlib import Path

import imageio_ffmpeg


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()

    # The original holds each exposure for 30 frames. Keep the ten central views.
    filters = (
        r"select=between(n\,150\,449)*eq(mod(n\,30)\,15),"
        "scale=640:360:flags=lanczos,loop=loop=-1:size=10,"
        "setpts=N/(5*TB),fps=25"
    )
    subprocess.run([
        imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-n", "-i", str(args.source),
        "-vf", filters, "-frames:v", "100", "-map_metadata", "-1", "-an",
        "-c:v", "libx264", "-threads", "2", "-crf", "16", "-g", "50",
        "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(args.output),
    ], check=True)


if __name__ == "__main__":
    main()
