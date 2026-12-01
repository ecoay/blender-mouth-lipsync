"""Compose a viseme contact sheet from render_views.py PNGs (no Blender needed).

python3 compose_sheet.py ./renders visemes.png rest,Open,Ah,B_M_P,EE,F_V,Oh,W_OO,mouthSmile front,34 4 "Visemes"
"""
import sys
from PIL import Image, ImageDraw, ImageFont


def main():
    if len(sys.argv) < 6:
        raise SystemExit(
            "usage: compose_sheet.py DIR OUT.png keys,csv views,csv COLS [title]"
        )
    folder, out, keys_s, views_s, cols_s, *rest = sys.argv[1:]
    keys = keys_s.split(",")
    views = views_s.split(",")
    cols = int(cols_s)
    title = rest[0] if rest else ""
    ims = {(k, v): Image.open(f"{folder}/{k}__{v}.png").convert("RGB") for k in keys for v in views}
    w, h = ims[(keys[0], views[0])].size
    cw = w * len(views)
    lab = 30
    rows = (len(keys) + cols - 1) // cols
    top = 40 if title else 0
    sheet = Image.new("RGB", (cw * cols, (h + lab) * rows + top), (25, 25, 25))
    draw = ImageDraw.Draw(sheet)
    try:
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 20)
        title_font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 26)
    except Exception:
        font = title_font = ImageFont.load_default()
    if title:
        draw.text((10, 6), title, fill=(255, 255, 255), font=title_font)
    for i, k in enumerate(keys):
        r, c = divmod(i, cols)
        x0 = c * cw
        y0 = top + r * (h + lab)
        draw.text((x0 + 8, y0 + 4), k, fill=(255, 230, 120), font=font)
        for j, v in enumerate(views):
            sheet.paste(ims[(k, v)], (x0 + j * w, y0 + lab))
    sheet.save(out)
    print("SHEET", out, sheet.size)


if __name__ == "__main__":
    main()
