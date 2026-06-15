import os

from PIL import Image, ImageDraw

S = 256
img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
d = ImageDraw.Draw(img)

d.rounded_rectangle([6, 6, S - 6, S - 6], radius=52, fill=(26, 27, 32, 255))

box = [54, 86, 202, 170]
d.rounded_rectangle(box, radius=6, outline=(0, 200, 255, 255), width=9)
for cx, cy in [(box[0], box[1]), (box[2], box[1]), (box[0], box[3]), (box[2], box[3])]:
    d.rectangle([cx - 12, cy - 12, cx + 12, cy + 12], fill=(0, 200, 255, 255))

pink = (236, 80, 170, 255)
for i, x in enumerate(range(150, 250, 26)):
    d.rectangle([x, 188, x + 18, 206], fill=pink if i % 2 == 0 else (255, 210, 60, 255))

out = os.path.join(os.path.dirname(__file__), "..", "assets")
os.makedirs(out, exist_ok=True)
path = os.path.normpath(os.path.join(out, "icon.ico"))
img.save(path, sizes=[(16, 16), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
print("wrote", path)
