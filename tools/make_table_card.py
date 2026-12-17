"""
Makes the OLIVE / TABLE table card: the printed card on each table that is
  * the Vuforia IMAGE TARGET for the Unity AR app (photo-rich top part = many features)
  * an AR.js PATTERN MARKER for the web AR fallback (black square at the bottom)
  * the "menu card" class our YOLO model detects

    python -m tools.make_table_card

Outputs
  ar_unity/TargetImages/olive_table_card.jpg   upload to Vuforia Target Manager (width 0.1 m)
  web/ar/olive_marker.png + olive_marker.patt  AR.js marker (pattern ratio 0.5)
  docs/print/olive_table_card_print.png        print this at A6 (10.5 x 14.8 cm)
"""
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from common.protocol import ROOT

FOREST, TERRA, CANVAS = (23, 62, 50), (165, 76, 53), (247, 244, 237)


def font(size, serif=False):
    for name in (["georgia.ttf", "times.ttf"] if serif else ["segoeui.ttf", "arial.ttf"]):
        try:
            return ImageFont.truetype(os.path.join(os.environ.get("WINDIR", "C:/Windows"), "Fonts", name), size)
        except OSError:
            continue
    return ImageFont.load_default()


def marker(size=600):
    """AR.js-style marker: black border (25% each side), white inner area with our monogram."""
    img = Image.new("RGB", (size, size), "black")
    inner = Image.new("RGB", (size // 2, size // 2), "white")
    d = ImageDraw.Draw(inner)
    s = size // 2
    # asymmetric design so the orientation is unambiguous
    d.rectangle([s * 0.12, s * 0.12, s * 0.46, s * 0.46], fill="black")
    d.ellipse([s * 0.54, s * 0.12, s * 0.88, s * 0.46], fill="black")
    d.polygon([(s * 0.12, s * 0.88), (s * 0.29, s * 0.54), (s * 0.46, s * 0.88)], fill="black")
    d.rectangle([s * 0.6, s * 0.6, s * 0.88, s * 0.7], fill="black")
    d.rectangle([s * 0.6, s * 0.78, s * 0.76, s * 0.88], fill="black")
    img.paste(inner, (size // 4, size // 4))
    return img, inner


def patt(inner):
    """ARToolKit/AR.js .patt: 4 orientations x 3 colour channels (B, G, R) x 16 x 16 values."""
    out = []
    for k in range(4):
        im = inner.rotate(90 * k).resize((16, 16), Image.BILINEAR)  # canvas rotate(-90deg*k) == PIL rotate(+90*k)
        a = np.array(im)
        for ch in (2, 1, 0):
            out += [" ".join(f"{v:3d}" for v in a[r, :, ch]) for r in range(16)]
        out.append("")
    return "\n".join(out)


def card():
    W, H = 1050, 1480  # A6 at 254 dpi
    c = Image.new("RGB", (W, H), CANVAS)
    hero = Image.open(os.path.join(ROOT, "web", "img", "hero.jpg")).convert("RGB")
    ph = 760
    r = max(W / hero.width, ph / hero.height)
    hero = hero.resize((int(hero.width * r), int(hero.height * r)))
    hero = hero.crop(((hero.width - W) // 2, (hero.height - ph) // 2, (hero.width - W) // 2 + W, (hero.height - ph) // 2 + ph))
    c.paste(hero, (0, 0))
    d = ImageDraw.Draw(c)
    d.rectangle([0, 0, W, 110], fill=FOREST)
    d.text((48, 30), "OLIVE / TABLE", font=font(46), fill="white")
    d.text((W - 230, 36), "Table 08", font=font(36), fill=(228, 235, 227))
    # food thumbnails strip (more texture for Vuforia)
    x = 40
    for name in ["burger_card.jpg", "orange_juice.jpg", "fattoush.jpg", "hummus.jpg"]:
        p = os.path.join(ROOT, "web", "img", name)
        if os.path.exists(p):
            t = Image.open(p).convert("RGB")
            t = t.resize((230, 230)).filter(ImageFilter.SHARPEN)
            c.paste(t, (x, 780))
            x += 245
    d.text((48, 1040), "See your dish in 3D", font=font(58, serif=True), fill=FOREST)
    d.text((48, 1115), "Open a dish on the tablet, then point the AR camera", font=font(28), fill=(98, 107, 99))
    d.text((48, 1152), "at this card. Order by touch or by hand gestures.", font=font(28), fill=(98, 107, 99))
    m, inner = marker(280)
    c.paste(m, (W - 330, 1160))
    d.text((48, 1400), "A little of the Mediterranean, a warm Egyptian welcome.", font=font(24), fill=TERRA)
    return c, m, inner


def main():
    c, m, inner = card()
    paths = {"target": os.path.join(ROOT, "ar_unity", "TargetImages", "olive_table_card.jpg"),
             "marker": os.path.join(ROOT, "web", "ar", "olive_marker.png"),
             "patt": os.path.join(ROOT, "web", "ar", "olive_marker.patt"),
             "print": os.path.join(ROOT, "docs", "print", "olive_table_card_print.png"),
             "card_png": os.path.join(ROOT, "web", "ar", "olive_table_card.png")}
    for p in paths.values():
        os.makedirs(os.path.dirname(p), exist_ok=True)
    c.save(paths["target"], quality=92)
    c.save(paths["print"])
    c.save(paths["card_png"])
    big, inner_big = marker(600)
    big.save(paths["marker"])
    open(paths["patt"], "w").write(patt(inner_big))
    for k, p in paths.items():
        print(f"{k:8s} {p}")


if __name__ == "__main__":
    main()
