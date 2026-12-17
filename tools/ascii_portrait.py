#!/usr/bin/env python3
"""
Turns a portrait photo into the "hollow" neofetch-style ASCII portraits used in the
profile card: same size (25 rows x 38 cols) and character set as Andrew6rant's card.

    python tools/ascii_portrait.py path/to/photo.jpg --preview preview.png

Like the reference, there are two portraits:
  assets/ascii_light.txt  light mode: dark hair/beard dense, skin hollow, features drawn as lines
  assets/ascii_dark.txt   dark mode:  inverted, lit skin dense, dark features carved out

How: the background is removed (GrabCut), the photo is turned into an "ink" map
(tone + facial feature lines + silhouette outline), and for every character cell the
glyph whose rendered SHAPE best matches that patch is chosen. That keeps eyes, nose
and mouth recognisable at this tiny size.

today.py puts the .txt files into light_mode.svg / dark_mode.svg. Re-run this only if
you change the photo. The photo is NOT stored in the repo and GitHub Actions never
needs it. Hand-editing the .txt files afterwards is fine too.

Requires (local only, not in CI): opencv-python, numpy, pillow, and the Consolas font.
"""
import argparse
import os

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROWS, COLS = 25, 38
CW, CH = 19, 40                     # cell size at 2x (9.6 x 20 px in the SVG)
CHARS = " !\"#$%&'*+,-./:;=@BFHLMNTW[\\]^`bdghijklmnprwxy{|}~"   # the reference art's characters
HERE = os.path.dirname(os.path.abspath(__file__))

PARAMS = {
    "light": dict(invert=False, edge_w=0.8, blur_s=1.2, mean_w=3.0, tone_lo=0.60, tone_span=0.40, gamma=0.9),
    "dark": dict(invert=True, edge_w=0.5, blur_s=1.2, mean_w=3.0, tone_lo=0.18, tone_span=0.55, gamma=0.9),
}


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
    cv2.setRNGSeed(0)                 # GrabCut is randomised: fix the seed so runs are repeatable
    bgm, fgm = np.zeros((1, 65)), np.zeros((1, 65))
    cv2.grabCut(img, mask, None, bgm, fgm, 8, cv2.GC_INIT_WITH_MASK)
    m = np.where((mask == 1) | (mask == 3), 255, 0).astype(np.uint8)
    m[: int(990 * sy), : int(180 * sx)] = 0  # door frame at the left edge of the photo
    m = cv2.morphologyEx(m, cv2.MORPH_OPEN, np.ones((7, 7), np.uint8))
    m = cv2.morphologyEx(m, cv2.MORPH_CLOSE, np.ones((15, 15), np.uint8))
    _, lab, st, _ = cv2.connectedComponentsWithStats(m)
    k = 1 + np.argmax(st[1:, cv2.CC_STAT_AREA])
    return np.where(lab == k, 255, 0).astype(np.uint8)


def glyphs():
    font = ImageFont.truetype("consola.ttf", 35)   # 16px * 109% size-adjust, at 2x
    G = []
    for ch in CHARS:
        im = Image.new("L", (CW, CH), 0)
        ImageDraw.Draw(im).text((0, 3), ch, font=font, fill=255)
        G.append(np.asarray(im, np.float32) / 255)
    return np.stack(G)


def to_ascii(img, mask, crop, invert, edge_w, blur_s, mean_w, tone_lo, tone_span, gamma):
    x0, y0, x1, y1 = crop
    W, H = COLS * CW, ROWS * CH
    g = cv2.cvtColor(img[y0:y1, x0:x1], cv2.COLOR_BGR2GRAY)
    g = cv2.createCLAHE(clipLimit=3.0, tileGridSize=(8, 8)).apply(g)
    g = cv2.resize(g, (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255
    m = cv2.resize(mask[y0:y1, x0:x1], (W, H), interpolation=cv2.INTER_AREA).astype(np.float32) / 255

    # dark ridges = facial feature lines (eyelids, brows, nostrils, lips, jaw)
    dog = cv2.GaussianBlur(g, (0, 0), 6) - cv2.GaussianBlur(g, (0, 0), 1.6)
    ridge = np.clip((dog - 0.025) / 0.06, 0, 1)
    outline = np.clip(cv2.morphologyEx(m, cv2.MORPH_GRADIENT, np.ones((5, 5), np.uint8)), 0, 1)

    if invert:   # dark mode: lit skin dense, dark features carved out
        tone = np.clip((g - tone_lo) / tone_span, 0, 1) ** gamma
        ink = np.clip(tone - ridge * edge_w, 0, 1)
    else:        # light mode: dark hair/beard dense, skin hollow, features drawn as lines
        tone = np.clip((tone_lo - g) / tone_span, 0, 1) ** gamma
        ink = np.clip(tone + ridge * edge_w, 0, 1)
    ink = np.clip(ink * (m > 0.5) + outline * 0.6, 0, 1)

    G = glyphs()
    dens = G.reshape(len(G), -1).mean(1)
    scale = dens.max()
    Gb = np.stack([cv2.GaussianBlur(x, (0, 0), blur_s) for x in G]) / scale   # densest glyph ~ 1
    T = cv2.GaussianBlur(ink, (0, 0), blur_s)

    lines = []
    for r in range(ROWS):
        row = ""
        for c in range(COLS):
            cell = np.s_[r * CH:(r + 1) * CH, c * CW:(c + 1) * CW]
            if m[cell].mean() < 0.1:              # background is dropped entirely
                row += " "
                continue
            P = T[cell]
            d = ((Gb - P) ** 2).reshape(len(G), -1).sum(1)          # shape match
            d += mean_w * P.size * (dens / scale - P.mean()) ** 2   # tone match
            row += CHARS[int(np.argmin(d))]
        lines.append(row.rstrip())
    return lines


def preview(art, path):
    try:
        font = ImageFont.truetype("consola.ttf", 16)
    except OSError:
        font = ImageFont.load_default()
    w, h = int(COLS * 9.6) + 30, ROWS * 20 + 30
    im = Image.new("RGB", (w * 2, h))
    d = ImageDraw.Draw(im)
    d.rectangle([0, 0, w, h], fill="#161b22")
    d.rectangle([w, 0, 2 * w, h], fill="#f6f8fa")
    for i, line in enumerate(art["dark"]):
        d.text((15, 15 + i * 20), line, font=font, fill="#c9d1d9")
    for i, line in enumerate(art["light"]):
        d.text((w + 15, 15 + i * 20), line, font=font, fill="#24292f")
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
    mask = segment(img)
    crop = [int(v * s) for v in a.crop]
    art = {mode: to_ascii(img, mask, crop, **p) for mode, p in PARAMS.items()}

    os.makedirs(a.outdir, exist_ok=True)
    for mode, lines in art.items():
        with open(os.path.join(a.outdir, f"ascii_{mode}.txt"), "w", encoding="utf-8", newline="\n") as f:
            f.write("\n".join(lines) + "\n")
        print(f"--- {mode} ---\n" + "\n".join(lines))
    if a.preview:
        preview(art, a.preview)


if __name__ == "__main__":
    main()
