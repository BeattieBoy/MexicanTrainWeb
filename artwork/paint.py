"""Paint the plain wagons in every train's color: python paint.py WEB_FOLDER

Reads car.webp (domino lying down) and car2.webp (a double, standing up) next to this file and
writes fx-carflat0..10.webp and fx-cartall0..10.webp, numbered like the locomotives; 10 is the Mexican
Train. Needs Pillow and numpy. Only for changing the artwork, never for playing.
"""
import os
import sys

import numpy as np
from PIL import Image

HERE, WEB = os.path.dirname(os.path.abspath(__file__)), sys.argv[1]
COLORS = ["#c8241a", "#246fc0", "#ee8f1a", "#7f45b5", "#17988d", "#cf4289", "#768c22", "#8a5230", "#f0ca1c", "#66747f", "#128a4c"]


def smooth(x, a, b):
    t = np.clip((x - a) / (b - a), 0, 1)
    return t * t * (3 - 2 * t)


for source, name in (("car", "carflat"), ("car2", "cartall")):
    a = np.asarray(Image.open(os.path.join(HERE, source + ".webp")).convert("RGBA")).astype(np.float32) / 255
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    top, low = a[..., :3].max(-1), a[..., :3].min(-1)
    sat = (top - low) / np.maximum(top, 1e-3)
    hue = np.where(r >= top - 1e-6, (g - b) / np.maximum(top - low, 1e-3) * 60, 180)       # degrees, for reds to yellows
    # Only the red frame: not the wooden deck or brass (yellower), the ivory (paler), or the iron and shadows (greyer, darker).
    paint = smooth(sat, .25, .42) * (1 - smooth(hue, 9, 16)) * smooth(top, .1, .22) * smooth(a[..., 3], .6, .95)
    paint[: int(a.shape[0] * (.3 if source == "car" else .5))] = 0
    light = a[..., :3] @ np.array([.35, .5, .15], np.float32)
    typical = np.median(light[paint > .8])
    shade = np.clip(light / typical, 0, 1.6)[..., None] ** .8
    for n, code in enumerate(COLORS):
        color = np.array([int(code[k:k + 2], 16) / 255 for k in (1, 3, 5)], np.float32)
        painted = np.clip(color * np.minimum(shade, 1.05) + np.maximum(shade - 1.05, 0) * .35, 0, 1)
        out = a.copy()
        out[..., :3] = a[..., :3] * (1 - paint[..., None]) + painted * paint[..., None]
        Image.fromarray((out * 255 + .5).astype(np.uint8)).save(
            os.path.join(WEB, "fx-%s%d.webp" % (name, n)), quality=88, method=6, alpha_quality=92)
