import subprocess

import imageio_ffmpeg
import numpy as np
from PIL import Image

W, H = 320, 96

VFR = ["-vf", "settb=1/1000,setpts='if(lt(N,30),N*20,if(lt(N,60),600+(N-30)*100,3600+(N-60)*33))'",
       "-fps_mode", "passthrough", "-enc_time_base", "1/1000"]
SHARED_STAMPS = VFR[:4]  # the encoder rounds to 1/30 s here


def picture(n):
    a = np.full((H, W, 3), 90, np.uint8)
    for bit in range(10):
        a[10:40, 10 + bit * 30:34 + bit * 30] = 235 if n >> bit & 1 else 16
    a[56:84, (n * 7) % 280:(n * 7) % 280 + 30] = (220, 120, 40)
    return a


def number(img):
    img = np.asarray(img)
    return sum(1 << b for b in range(10) if img[20:30, 18 + b * 30:26 + b * 30].mean() > 125)


def video(path, *args, n=120, rate="30"):
    cmd = [imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
           "-s", f"{W}x{H}", "-r", rate, "-i", "-", *args, str(path)]
    subprocess.run(cmd, input=b"".join(picture(i).tobytes() for i in range(n)), check=True)
    return path


def ffmpeg(*args):
    subprocess.run([imageio_ffmpeg.get_ffmpeg_exe(), "-y", "-v", "error", *map(str, args)], check=True)


def gif(path, pictures, durations=100, **kw):
    frames = [Image.fromarray(p) if isinstance(p, np.ndarray) else p for p in pictures]
    frames[0].save(path, save_all=True, append_images=frames[1:], duration=durations, loop=0, **kw)
    return path
