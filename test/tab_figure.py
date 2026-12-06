"""Annotated picture of the tab in front of the base disk (docs/tab_legend.png).
usage: python tab_figure.py tower.gcode out.png
"""
import sys

from PIL import Image, ImageDraw, ImageFont

sys.path.insert(0, __file__.rsplit("\\", 1)[0].rsplit("/", 1)[0])
from gcode_png import parse  # noqa: E402

SS = 3                      # supersampling
W, H = 1520, 820            # final size
FONT = "segoeui.ttf"
FONT_B = "segoeuib.ttf"


def main():
    src, out = sys.argv[1], sys.argv[2]
    segs, _ = parse(src)
    zs = sorted({s[4] for s in segs})[:3]
    sel = [s for s in segs if s[4] in zs]
    xs = [s[0] for s in sel] + [s[2] for s in sel]
    ys = [s[1] for s in sel] + [s[3] for s in sel]
    cx = (min(xs) + max(xs)) / 2
    y_front = min(ys)

    # view: the tab and the front part of the disk, on the left side of the picture
    view_w, view_h = 64.0, 40.0           # mm
    vx0, vy0 = cx - view_w / 2, y_front - 3.0
    pw, ph = 780, int(780 * view_h / view_w)
    ox, oy = 40, (H - ph) // 2 + 10
    sc = pw / view_w

    img = Image.new("RGB", (W * SS, H * SS), (250, 250, 248))
    d = ImageDraw.Draw(img)

    def P(x, y):
        return ((ox + (x - vx0) * sc) * SS, (oy + ph - (y - vy0) * sc) * SS)

    d.rectangle([ox * SS, oy * SS, (ox + pw) * SS, (oy + ph) * SS], fill=(40, 42, 46))
    for x1, y1, x2, y2, z, typ in sel:
        if z == zs[2]:
            continue
        d.line([P(x1, y1), P(x2, y2)], fill=(95, 110, 125), width=int(0.42 * sc * SS * 0.75))
    for x1, y1, x2, y2, z, typ in sel:
        if z != zs[2]:
            continue
        d.line([P(x1, y1), P(x2, y2)], fill=(255, 200, 40), width=int(0.42 * sc * SS))
    # clip the drawing to the view
    mask = Image.new("L", img.size, 0)
    ImageDraw.Draw(mask).rectangle([ox * SS, oy * SS, (ox + pw) * SS, (oy + ph) * SS], fill=255)
    bg = Image.new("RGB", img.size, (250, 250, 248))
    img = Image.composite(img, bg, mask)
    d = ImageDraw.Draw(img)

    f_t = ImageFont.truetype(FONT_B, 34 * SS)
    f_k = ImageFont.truetype(FONT_B, 30 * SS)
    f_s = ImageFont.truetype(FONT, 22 * SS)
    f_n = ImageFont.truetype(FONT, 19 * SS)
    d.text((40 * SS, 22 * SS), "Tab: adaptive PA triplet  /  Бірка: трійка для adaptive PA", font=f_t,
           fill=(30, 30, 30))

    # positions of the fields on the tab (mm): the text is centred; read them from the strokes
    txt = [s for s in sel if s[4] == zs[2] and s[1] < y_front + 12 and s[3] < y_front + 12]
    tx = [s[0] for s in txt] + [s[2] for s in txt]
    ty = [s[1] for s in txt] + [s[3] for s in txt]
    y_mid = (min(ty) + max(ty)) / 2
    top = [s for s in txt if min(s[1], s[3]) > y_mid]
    bot = [s for s in txt if max(s[1], s[3]) < y_mid]
    t0, t1 = min(min(s[0], s[2]) for s in top), max(max(s[0], s[2]) for s in top)
    b0, b1 = min(min(s[0], s[2]) for s in bot), max(max(s[0], s[2]) for s in bot)
    ty_top = max(max(s[1], s[3]) for s in top)
    ty_bot = min(min(s[1], s[3]) for s in bot)
    L = t1 - t0
    # field centres along the top line "P___,F12.07,A2500" (fractions of its length)
    fields = [
        ("P___", t0 + L * 0.12, ty_top, "PA of the best band — write it in",
         "PA найкращого пояса — допишіть"),
        ("F", t0 + L * 0.50, ty_top, "Flow: volumetric flow of the outer wall, mm³/s",
         "Flow: об'ємна витрата зовнішньої стінки, мм³/с"),
        ("A", t0 + L * 0.85, ty_top, "Acceleration of the outer wall, mm/s²",
         "Прискорення зовнішньої стінки, мм/с²"),
        ("S", (b0 + b1) / 2, ty_bot, "Speed of the outer wall, mm/s",
         "Швидкість зовнішньої стінки, мм/с"),
    ]
    lx = ox + pw + 40
    rows = [150, 290, 430, 600]
    for (key, fx, fy, en, ua), ry in zip(fields, rows):
        ax, ay = P(fx, fy)
        bx, by = (lx - 12) * SS, (ry + 18) * SS
        d.line([(ax, ay), (bx, by)], fill=(220, 70, 50), width=3 * SS)
        d.ellipse([ax - 6 * SS, ay - 6 * SS, ax + 6 * SS, ay + 6 * SS], fill=(220, 70, 50))
        d.text((lx * SS, ry * SS), key, font=f_k, fill=(220, 70, 50))
        d.text(((lx + 92) * SS, (ry + 4) * SS), en, font=f_s, fill=(30, 30, 30))
        d.text(((lx + 92) * SS, (ry + 34) * SS), ua, font=f_s, fill=(90, 90, 90))

    note = ("Orca → filament → Adaptive pressure advance measurements:  PA,Flow,Acceleration  "
            "e.g. 0.04,12.07,2500")
    d.text((40 * SS, (H - 46) * SS), note, font=f_n, fill=(60, 60, 60))
    img.resize((W, H), Image.LANCZOS).save(out)


if __name__ == "__main__":
    main()
