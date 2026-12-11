"""把生成的源图整理成 Windows 多尺寸 ICO。"""
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "assets" / "icon_src.png"
OUT = ROOT / "assets" / "app.ico"

img = Image.open(SRC).convert("RGBA")

# 去掉生成图外圈的柔光晕：把低透明度像素直接抹掉，再按内容裁切
alpha = img.getchannel("A").point(lambda v: 0 if v < 26 else v)
img.putalpha(alpha)
box = img.getbbox()
img = img.crop(box)

# 补成正方形并留一点边距
side = max(img.size)
pad = int(side * 0.02)
canvas = Image.new("RGBA", (side + pad * 2, side + pad * 2), (0, 0, 0, 0))
canvas.paste(img, ((canvas.width - img.width) // 2, (canvas.height - img.height) // 2))
canvas = canvas.resize((1024, 1024), Image.LANCZOS)

canvas.save(OUT, format="ICO", sizes=[(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)])
canvas.resize((256, 256), Image.LANCZOS).save(ROOT / "assets" / "app.png")

print("icon ok:", OUT, OUT.stat().st_size, "bytes, source crop", box)