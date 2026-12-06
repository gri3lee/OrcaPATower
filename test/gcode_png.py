"""Tiny dependency-free G-code rasterizer for checking the PA tower.
usage: python gcode_png.py file.gcode out.png [mode]
mode top: top view of layers 1-3 (skirt grey, digits+walls red)
mode side: front view (X-Z) of all extrusions, seams marked blue
"""
import math
import struct
import sys
import zlib


def parse(path):
    segs, x, y, z, typ = [], None, None, 0.0, ""
    seam_starts = []
    for line in open(path, encoding="utf-8"):
        if line.startswith(";TYPE:"):
            typ = line[6:].strip()
        elif line.startswith("G1 "):
            d = {t[0]: float(t[1:]) for t in line[3:].split() if t[0] in "XYZEF"}
            if "Z" in d:
                z = d["Z"]
            nx, ny = d.get("X", x), d.get("Y", y)
            if d.get("E", 0) > 0 and x is not None and ("X" in d or "Y" in d):
                segs.append((x, y, nx, ny, z, typ))
            elif "E" not in d and ("X" in d) and typ.endswith("wall"):
                seam_starts.append((nx, ny, z))
            x, y = nx, ny
    return segs, seam_starts


def png(path, w, h, px):
    raw = b"".join(b"\x00" + bytes(px[r * w * 3:(r + 1) * w * 3]) for r in range(h))
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", zlib.compress(raw, 6)) + chunk(b"IEND", b""))


def main():
    src, out = sys.argv[1], sys.argv[2]
    mode = sys.argv[3] if len(sys.argv) > 3 else "top"
    segs, seams = parse(src)
    W = H = 900
    px = bytearray([255] * (W * H * 3))

    def dot(X, Y, c, r=1):
        for dx in range(-r, r + 1):
            for dy in range(-r, r + 1):
                xi, yi = int(X) + dx, int(Y) + dy
                if 0 <= xi < W and 0 <= yi < H:
                    i = (yi * W + xi) * 3
                    px[i:i + 3] = bytes(c)

    def line(X1, Y1, X2, Y2, c, r=1):
        n = int(max(abs(X2 - X1), abs(Y2 - Y1))) + 1
        for k in range(n + 1):
            t = k / n
            dot(X1 + (X2 - X1) * t, Y1 + (Y2 - Y1) * t, c, r)

    if mode == "top":
        zs = sorted({s[4] for s in segs})[:3]
        sel = [s for s in segs if s[4] in zs]
        xs = [s[0] for s in sel] + [s[2] for s in sel]
        ys = [s[1] for s in sel] + [s[3] for s in sel]
        cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
        sc = 0.92 * W / max(max(xs) - min(xs), max(ys) - min(ys))
        for x1, y1, x2, y2, z, typ in sel:
            c = (190, 190, 190) if z == zs[0] or z == zs[1] else (200, 30, 30)
            line(W / 2 + (x1 - cx) * sc, H / 2 - (y1 - cy) * sc, W / 2 + (x2 - cx) * sc, H / 2 - (y2 - cy) * sc, c,
                 1 if c[0] == 190 else 2)
        for x, y, z in seams:
            if z == zs[2]:
                dot(W / 2 + (x - cx) * sc, H / 2 - (y - cy) * sc, (20, 60, 220), 4)
    else:
        xs = [s[0] for s in segs]
        zs = [s[4] for s in segs]
        cx = (min(xs) + max(xs)) / 2
        sc = 0.92 * H / max(max(zs), max(xs) - min(xs))
        for x1, y1, x2, y2, z, typ in segs[::3]:
            if y1 > 110 + 0 and typ.endswith("wall"):   # back half hidden: draw front half only
                continue
            line(W / 2 + (x1 - cx) * sc, H - 20 - z * sc, W / 2 + (x2 - cx) * sc, H - 20 - z * sc, (150, 150, 150), 0)
        for x, y, z in seams:
            if y <= 110:
                dot(W / 2 + (x - cx) * sc, H - 20 - z * sc, (20, 60, 220), 2)
    png(out, W, H, px)


main()
