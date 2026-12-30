"""Lamps for the evening: python lights.py WEB_FOLDER

Reads depot.webp, endleft.webp and endright.webp next to this file: the station and the barriers as
rendered, with their lamps lit. Writes the station by day (fx-depot, dark glass) and at dusk
(fx-depotnight), the barriers with the lamp out (fx-endleft, fx-endright), and the lights the page
lays over things at dusk: fx-lights (any locomotive's cab windows and headlight) and fx-lantern (the
barrier's lamp). Needs Pillow and numpy.
"""
import os
import sys
import numpy as np
from PIL import Image, ImageDraw, ImageFilter

HERE = os.path.dirname(os.path.abspath(__file__))
WEB = sys.argv[1]


def blur(a, r):
    return np.asarray(Image.fromarray((np.clip(a, 0, 1) * 255).astype("uint8")).filter(ImageFilter.GaussianBlur(r)), float) / 255


def save(rgb, alpha, name):
    out = np.dstack([np.clip(rgb, 0, 1), np.clip(alpha, 0, 1)])
    Image.fromarray((out * 255).round().astype("uint8"), "RGBA").save(os.path.join(WEB, name), quality=88, method=6)


def station():
    a = np.asarray(Image.open(os.path.join(HERE, "depot.webp")).convert("RGBA"), float) / 255
    rgb, alpha = a[..., :3], a[..., 3]
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    glass = np.clip((np.minimum(r, g) - b - .30) / .12, 0, 1)
    glass = np.asarray(Image.fromarray((glass * 255).astype("uint8")).filter(ImageFilter.MaxFilter(3)), float) / 255
    glass *= np.clip((r - .45) / .2, 0, 1)                       # not the dark bars
    keep = np.zeros_like(glass)
    for x in (69, 122, 209, 261):
        keep[119:163, x:x + 35] = 1
    glass *= keep
    y = np.linspace(0, 1, 50)[:, None, None]
    pane = np.zeros_like(rgb)
    pane[115:165] = np.array([.40, .53, .58]) * (1 - y) + np.array([.16, .22, .27]) * y      # sky in the glass
    save(rgb * (1 - glass[..., None]) + pane * glass[..., None], alpha, "fx-depot.webp")

    grey = rgb.mean(2, keepdims=True)
    night = (grey * .25 + rgb * .75) * np.array([.44, .40, .52])
    spill = blur(glass, 9) * 1.5 + blur(glass, 24) * 1.3
    night = night + rgb * spill[..., None] * np.array([1.0, .72, .34]) * .8
    lit = np.array([1, .86, .42]) * (.9 + .1 * blur(glass, 3)[..., None])
    night = night * (1 - glass[..., None]) + lit * glass[..., None]
    halo = blur(glass, 7) * .75
    night = night + (np.array([1, .74, .32]) - night) * (halo * (1 - glass) * .55)[..., None]
    save(night, alpha, "fx-depotnight.webp")


def locomotive():
    w, h, k = 547, 264, 4
    im = Image.new("L", (w * k, h * k))
    d = ImageDraw.Draw(im)
    for x in (277.5, 313.5):                                     # the two cab windows, inside their brass frames
        d.rounded_rectangle([x * k, 112.5 * k, (x + 25) * k, 143 * k], 10 * k, fill=255)
        d.rectangle([x * k, 126 * k, (x + 25) * k, 143 * k], fill=255)
    glass = np.asarray(im.resize((w, h), Image.LANCZOS), float) / 255
    yy, xx = np.mgrid[0:h, 0:w]
    lamp = np.hypot(xx - 48, yy - 81)
    glow = np.clip(1 - lamp / 46, 0, 1) ** 2 * .85
    core = np.clip((11 - lamp) / 4, 0, 1)
    warm = blur(glass, 9) * .6
    alpha = np.maximum.reduce([glass * .98, warm, glow, core])
    tone = np.clip(1 - (yy - 112) / 70, .55, 1)[..., None]
    rgb = np.ones((h, w, 3)) * np.array([1, .78, .36])
    rgb = rgb * (1 - glass[..., None]) + np.array([1, .84, .36]) * (.8 + .2 * tone) * glass[..., None]
    near = (xx < 110)[..., None]
    rgb = np.where(near, np.array([1, .90, .58]) * (1 - core[..., None]) + np.array([1, .99, .90]) * core[..., None], rgb)
    save(rgb, alpha, "fx-lights.webp")


def barriers():
    for side, x in (("left", 118), ("right", 98)):
        a = np.asarray(Image.open(os.path.join(HERE, "end%s.webp" % side)).convert("RGBA"), float) / 255
        rgb, alpha = a[..., :3], a[..., 3]
        lens = np.clip((rgb[..., 0] - .6) / .25, 0, 1)
        keep = np.zeros_like(lens)
        keep[67:88, x - 10:x + 11] = 1
        lens = np.where(keep * (alpha > .5) > 0, lens, 0)
        save(rgb * (1 - lens[..., None]) + rgb * np.array([.42, .32, .36]) * lens[..., None], alpha, "fx-end%s.webp" % side)
        if side == "left":                                       # 96 pixels around the middle of the lens
            yy, xx = np.mgrid[0:96, 0:96]
            part = lens[76 - 48:76 + 48, x - 48:x + 48]
            glow = np.clip(1 - np.hypot(xx - 48, yy - 48) / 46, 0, 1) ** 1.8 * .5
            tone = np.array([1, .36, .16]) * (1 - part[..., None]) + np.array([1, .56, .30]) * part[..., None]
            save(tone, np.maximum(glow, part * .9), "fx-lantern.webp")


if __name__ == "__main__":
    station()
    barriers()
    locomotive()
