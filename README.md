<div align="center">

<img src="docs/icon.png" width="104" alt="">

**FrameCropper**

Cut the same rectangle out of every frame of a video or GIF and save numbered images

[![MIT license](https://img.shields.io/badge/license-MIT-blue)](LICENSE)

<p><picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/demo-dark.webp">
  <img src="docs/demo-light.webp" width="900" alt="A box is drawn around the sails of a windmill, Find loop shortens the range to 30 frames, and 30 images are saved">
</picture></p>

</div>

FrameCropper is a desktop program that turns one part of a clip into an image sequence, for example for a sprite or a 160 × 50 pixel display. The recording above ends in these 30 files, a quarter turn of the sails:

<img src="docs/frames.webp" width="900" alt="30 square pictures of the windmill, the sails 3 degrees further in each">

## Features

- Draw the box with the mouse or type it in pixels, with a free, fixed or custom ratio
- Lock the size and move only the position, by 1 or 10 pixels with the arrow keys
- Find loop: looks for the frame where the motion inside the box starts over and sets the range to one round
- Resize to a set width or height, Lanczos or nearest neighbor
- Save every nth frame, or skip frames that look like the last one saved
- PNG or JPG, also packed as a zip; transparent GIFs stay transparent in PNG
- Play the range at 0.25× to 4× and step through single frames
- English and Chinese, light and dark

## Install

```
git clone https://github.com/ShaoTH-C/framecropper.git
cd framecropper
pip install -r requirements.txt
python run.py
```

With Anaconda, let conda install everything. The pip version of Qt does not start next to Anaconda's `icuuc.dll`.

```
conda env create -f environment.yml
conda activate framecrop
python run.py
```

On Windows, `FrameCropper.bat` starts the program without a console window, and `powershell -ExecutionPolicy Bypass -File tools\make_shortcut.ps1` puts a shortcut to it on the desktop.

## Supported formats

`MP4`, `MOV`, `MKV`, `WebM`, `AVI`, `M4V`, `WMV`, `FLV`, `MPG`, `TS` and animated `GIF`. Pictures with non-square pixels, as on DVDs, are saved the way they are stored.

## Keyboard shortcuts

| Key | |
|---|---|
| `Ctrl+O`, `Ctrl+E` | Open, export |
| `Space` | Play or pause |
| `,` `.` | One frame back or forward |
| `I` `O` | Start or end the range at the current frame |
| Arrow keys, with `Shift` | Move the box by 1 pixel, by 10 |
| `Left` `Right`, `PageUp` `PageDown`, `Home` `End` | On the film strip: 1 frame back or forward, 10 frames, start or end of the range |

## How it works

Frames are looked up by timestamp, not by number. In a 120-frame H.264 clip with a keyframe every 25 frames that changes its frame rate twice, OpenCV's own `CAP_PROP_POS_FRAMES` returned a wrong picture for 28 of 40 random frames, up to 14 frames off. FrameCropper returned the right one 40 times.

Find loop shrinks the box to 32 × 32 grey pixels in every frame, compares the range with itself at each shift up to half its length, and takes the first shift where the picture has moved away and come back. The range has to hold at least two rounds and at most 10,000 frames.

The export writes `frame_0001.png`, `frame_0002.png` and so on to a temporary folder and moves them over when the last one is done, so a cancelled export leaves nothing behind.
