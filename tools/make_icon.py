from pathlib import Path

from PIL import Image, ImageDraw

SIZES = (16, 24, 32, 48, 64, 128, 256)
INK, PAPER, PENCIL = "#23211F", "#EDEAE5", "#F0572B"
ROOT = Path(__file__).resolve().parent.parent


def draw(size):
    k = 8  # drawn large, then averaged down
    s = size * k
    img = Image.new("RGBA", (s, s))
    d = ImageDraw.Draw(img)
    u = s / 32
    d.rounded_rectangle([0, 0, s - 1, s - 1], 6.5 * u, fill=INK)
    if size >= 32:
        for x in range(5):
            for y in (2.6, 26.9):
                left = (4.1 + x * 5.2) * u
                d.rounded_rectangle([left, y * u, left + 3 * u, (y + 2.5) * u], 0.7 * u, fill="#5C5751")
        d.rectangle([4 * u, 7 * u, 28 * u, 25 * u], fill="#8D877E")
    a, b, c, e = (10, 10, 22, 22) if size >= 32 else (9, 9, 23, 23)
    d.rectangle([a * u, b * u, c * u, e * u], fill=PAPER)
    w, n = (2.4, 5.5) if size >= 32 else (3.4, 8)
    for x, sx in ((a - w, 1), (c + w, -1)):
        for y, sy in ((b - w, 1), (e + w, -1)):
            for box in ((x, y, x + sx * n, y + sy * w), (x, y, x + sx * w, y + sy * n)):
                x0, x1 = sorted((box[0], box[2]))
                y0, y1 = sorted((box[1], box[3]))
                d.rectangle([x0 * u, y0 * u, x1 * u - 1, y1 * u - 1], fill=PENCIL)
    return img.resize((size, size), Image.LANCZOS)


images = [draw(s) for s in SIZES]
images[-1].save(ROOT / "assets" / "icon.ico", sizes=[(s, s) for s in SIZES], append_images=images[:-1])
images[-1].save(ROOT / "docs" / "icon.png")
