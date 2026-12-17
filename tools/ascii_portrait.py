#!/usr/bin/env python3
"""
Turns a portrait photo into the "hollow" neofetch-style ASCII portraits used in the
profile card: same size (25 rows x 38 cols) and character style as Andrew6rant's card.

    python tools/ascii_portrait.py path/to/photo.jpg --preview preview.png

Like the reference, there are two portraits:
  assets/ascii_light.txt  light mode: dark hair/beard = dense @$%, skin is hollow
  assets/ascii_dark.txt   dark mode:  inverted, lit skin = dense %kjM, hair/beard hollow

today.py puts them into light_mode.svg / dark_mode.svg. You only need to run this
again if you change the photo. The photo is NOT stored in the repo and GitHub
Actions never needs it. Hand-editing the .txt files afterwards is fine too.

Requires (local only, not in CI): opencv-python, numpy, pillow
"""
import argparse
import os
import zlib

import cv2
import numpy as np

ROWS, COLS = 25, 38
CELL_W, CELL_H = 9.6, 20.0   # Consolas 16px @ 109% size-adjust, 20px line height
HERE = os.path.dirname(os.path.abspath(__file__))

# Density ramps (empty -> dense), several glyphs per level for the hand-made texture
# of the reference art. Light-mode art leans on @$&, dark-mode art on %kjM, like the reference.
LIGHT_LEVELS = [" ", "'`.,", ":;!'|", "|!l;'", "|lL|i", "lLF$|", "$l&$T", "$@$&M", "@$@$@", "@@g@$"]
DARK_LEVELS = [" ", "'`.,", ":;!'|", "|!ij;", "jilk|", "kjlmk[", "%kmHk", "%%M%H", "@%NM@", "@@g@N"]


def segment(img):
    """Separate the person from the background with GrabCut (no ML model download needed)."""
    h, w = img.shape[:2]
    sx, sy = w / 1088, h / 1088       # coordinates below were tuned on the 1088x1088 photo
    S = lambda x, y: (int(x * sx), int(y * sy))
    mask = np.full((h, w), cv2.GC_BGD, np.uint8)
    cv2.rectangle(mask, S(105, 185), S(1050, 1088), cv2.GC_PR_BGD, -1)
    cv2.ellipse(mask, S(565, 430), S(150, 220), 0, 0, 360, cv2.GC_PR_FGD, -1)
    cv2.rectangle(mask, S(200, 700), S(1000, 1088), cv2.GC_PR_FGD, -1)
    cv2.ellipse(mask, S(560, 450), S(100, 170), 0, 0, 360, cv2.GC_FGD, -1)
    cv2.rectangle(mask, S(350, 800), S(850, 1088), cv2.GC_FGD, -1)
    bgm, fgm = np.zeros((1, 65)), np.zeros((1, 65))
    cv2.grabCut(img, mask, None, bgm, fgm, 8, cv2.GC_INIT_WITH_MASK)
    m = np.where((mask == 1) | (mask == 3), 255, 0).astype(np.uint8)
    m[: int(990 * sy), : int(180 * sx)] = 0  # door frame at the left edge of the photo
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    _, lab, st, _ = cv2.connectedComponentsWithStats(m)
    k = 1 + np.argmax(st[1:, cv2.CC_STAT_AREA])
    return np.where(lab == k, 255, 0).astype(np.uint8)


def pick(chars, r, c):
    return chars[zlib.crc32(f"{r},{c}".encode()) % len(chars)]


def edge_char(angle, r, c):
    """Outline glyph chosen by the direction the edge runs."""
    a = angle % 180
    if a < 22.5 or a >= 157.5:
        return pick("||!|", r, c)
    if a < 67.5:
        return pick("/r/", r, c)
    if a < 112.5:
        return pick(",.,_'`", r, c)
    return pick("\\\\L", r, c)


def prepare(img, mask, crop):
    x0, y0, x1, y1 = crop
    img, mask = img[y0:y1, x0:x1], mask[y0:y1, x0:x1]
    gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    gray = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(gray)
    W, H = int(COLS * CELL_W), int(ROWS * CELL_H)
    gray = cv2.resize(gray, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    mask = cv2.resize(mask, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    return gray, mask


def to_ascii(gray, mask, invert):
    """invert=False: dark pixels -> dense (light mode). invert=True: bright -> dense (dark mode)."""
    levels = DARK_LEVELS if invert else LIGHT_LEVELS
    blur = cv2.GaussianBlur(gray, (5, 5), 0)
    gx, gy = cv2.Sobel(blur, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(blur, cv2.CV_32F, 0, 1, ksize=3)
    mag = np.hypot(gx, gy)
    mx, my = cv2.Sobel(mask, cv2.CV_32F, 1, 0, ksize=3), cv2.Sobel(mask, cv2.CV_32F, 0, 1, ksize=3)

    lines = []
    for r in range(ROWS):
        row = ""
        for c in range(COLS):
            ys, ye = int(r * CELL_H), int((r + 1) * CELL_H)
            xs, xe = int(c * CELL_W), int((c + 1) * CELL_W)
            cell = np.s_[ys:ye, xs:xe]
            cover = mask[cell].mean()
            if cover < 0.15:                     # background is dropped entirely
                row += " "
                continue
            v = gray[cell].mean()
            if invert:
                d = np.clip((v - 0.28) / 0.48, 0, 1) ** 1.1
            else:
                d = np.clip((0.60 - v) / 0.42, 0, 1) ** 0.9
            lvl = int(round(d * (len(levels) - 1)))
            if cover < 0.7:                      # silhouette outline
                ang = np.degrees(np.arctan2(my[cell].mean(), mx[cell].mean()))
                row += edge_char(ang, r, c) if lvl < 6 else pick(levels[min(lvl, 7)], r, c)
            elif lvl <= 1 and mag[cell].mean() > (0.24 if invert else 0.16):   # feature lines inside hollow areas
                ang = np.degrees(np.arctan2(gy[cell].mean(), gx[cell].mean()))
                row += edge_char(ang, r, c)
            else:
                row += pick(levels[lvl], r, c)
        lines.append(row.rstrip())
    return lines


def preview(art, path):
    from PIL import Image, ImageDraw, ImageFont
    try:
        font = ImageFont.truetype("consola.ttf", 16)
    except OSError:
        font = ImageFont.load_default()
    w, h = int(COLS * CELL_W) + 30, int(ROWS * CELL_H) + 30
    im = Image.new("RGB", (w * 2, h))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w, h], fill="#161b22")
    d.rectangle([w, 0, 2 * w, h], fill="#f6f8fa")
    for i, line in enumerate(art["dark"]):
        d.text((15, 15 + i * CELL_H), line, font=font, fill="#c9d1d9")
    for i, line in enumerate(art["light"]):
        d.text((w + 15, 15 + i * CELL_H), line, font=font, fill="#24292f")
    im.save(path)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("photo")
    ap.add_argument("--outdir", default=os.path.join(HERE, "..", "assets"))
    ap.add_argument("--preview", help="also save a PNG preview of both portraits")
    # crop box (x0 y0 x1 y1) in 1088x1088 photo coordinates: head + shoulders, framed like the reference
    ap.add_argument("--crop", type=int, nargs=4, default=[335, 182, 801, 820])
    a = ap.parse_args()

    img = cv2.imread(a.photo)
    if img is None:
        raise SystemExit(f"cannot read {a.photo}")
    s = img.shape[1] / 1088
    gray, mask = prepare(img, segment(img), [int(v * s) for v in a.crop])
    art = {"light": to_ascii(gray, mask, invert=False), "dark": to_ascii(gray, mask, invert=True)}

    os.makedirs(a.outdir, exist_ok=True)
    for mode, lines in art.items():
        with open(os.path.join(a.outdir, f"ascii_{mode}.txt"), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        print(f"--- {mode} ---\n" + "\n".join(lines))
    if a.preview:
        preview(art, a.preview)


if __name__ == "__main__":
    main()
