"""Turn finished renders into the small files the page uses: python pack.py RENDERS WEB_FOLDER

Needs Pillow and numpy. Only for changing the artwork, never for playing.
"""
import os
import sys

import numpy as np
from PIL import Image

SRC, WEB = sys.argv[1:3]
IVORY_TOLERANCE = (.045, .16)


def load(name):
    return np.asarray(Image.open(os.path.join(SRC, name + ".png")).convert("RGBA")).astype(np.float32) / 255


def save(name, a, quality=86, size=None, path=None):
    im = Image.fromarray((np.clip(a, 0, 1) * 255 + .5).astype(np.uint8))
    if size:
        im = im.resize(size, Image.LANCZOS)
    path = path or os.path.join(WEB, "fx-" + name + ".webp")
    im.save(path, quality=quality, method=6, alpha_quality=92)
    print("%-10s %4dx%-4d %4d KB" % (name, *im.size, os.path.getsize(path) // 1024))


def lift(rgb, gain=1.14):
    """Brighten without clipping, so small sprites read clearly."""
    x = np.clip(rgb * gain, 0, None)
    return np.where(x > .8, .8 + .2 * np.tanh((x - .8) / .2), x)


def sprite(name, fade=10):
    """Drop the faint veil the shadow catcher leaves everywhere, and fade shadows out at the edges."""
    a = load(name)
    h, w = a.shape[:2]
    dark = a[..., :3].max(-1) < .06
    veil = min(.3, float(np.median(np.concatenate([a[:4, :, 3].ravel(), a[: h // 3, :3, 3].ravel()]))))
    alpha = np.where(dark, np.clip((a[..., 3] - veil) / (1 - veil), 0, 1), a[..., 3])
    if fade:
        x, y = np.arange(w), np.arange(h)[:, None]
        edge = np.clip(np.minimum(np.minimum(x, w - 1 - x), np.minimum(y, h - 1 - y)) / (fade * 1.6), 0, 1)
        alpha = np.where(dark, alpha * edge, alpha)
    a = a.copy()
    a[..., :3] = lift(a[..., :3])
    a[..., 3] = alpha
    return a


for n in range(11):
    save("loco%d" % n, sprite("loco%d" % n))
for n in ("tile", "tileflat", "stop", "clear", "cactus", "agave", "tower", "depot"):
    save(n, sprite(n))
for n, side in (("endright", 0), ("endleft", -1)):   # the end of a line fades into the track it belongs to
    a = sprite(n)
    fade_in = np.clip((np.arange(a.shape[1]) - 6) / 34, 0, 1)
    a[..., 3] *= fade_in if side == 0 else fade_in[::-1]
    save(n, a)
for n in ("car", "car2"):                           # paint.py makes one of each per train from these
    save(n, sprite(n), 95, path=os.path.join(os.path.dirname(os.path.abspath(__file__)), n + ".webp"))
for n in ["siding%d" % k for k in range(1, 10)]:
    save(n, sprite(n, 0), 80)
save("track", sprite("track", 0), 84)
save("logo", sprite("logo"), 90)
save("ground", lift(load("ground")[..., :3], 1.22), 72)
save("planks", load("planks")[..., :3], 74)
save("hero", load("hero")[..., :3], 84)
save("herosmall", load("hero")[:, 200:1500, :3], 80, (1000, round(load("hero").shape[0] * 1000 / 1300)))

# Pips: lift them off their ivory slab so they sit on any domino without a seam.
f = load("faces")[..., :3]
base = np.median(f[:, :60].reshape(-1, 3), 0)
off = np.abs(f - base).max(-1)
alpha = np.clip((off - IVORY_TOLERANCE[0]) / (IVORY_TOLERANCE[1] - IVORY_TOLERANCE[0]), 0, 1)[..., None]
colour = np.where(alpha > .02, (f - (1 - alpha) * base) / np.maximum(alpha, .02), 0)
save("pips", np.concatenate([np.clip(lift(colour), 0, 1), alpha], -1), 92)

# One soft puff of steam.
rng = np.random.default_rng(7)
n = 160
fy, fx = np.meshgrid(np.fft.fftfreq(n) * n, np.fft.fftfreq(n) * n, indexing="ij")
r = np.hypot(fx, fy)
r[0, 0] = 1
noise = np.fft.ifft2(np.fft.fft2(rng.normal(size=(n, n))) / r ** 1.7).real
noise = (noise - noise.mean()) / noise.std()
yy, xx = np.mgrid[-1:1:n * 1j, -1:1:n * 1j]
puff = np.clip((1 - np.hypot(xx, yy) * 1.25 + noise * .17) * 1.5, 0, 1) ** 1.2
shade = np.clip(.93 - yy * .1 + noise * .03, 0, 1)
save("puff", np.stack([shade, shade * .985, shade * .96, puff * .9], -1), 80)

# Billowing smoke for the title scene: many soft balls, lit by the low sun on the left.
n = 288
yy, xx = np.mgrid[-1:1:n * 1j, -1:1:n * 1j]
rgb_, a_ = np.zeros((n, n, 3)), np.zeros((n, n))
sunlit, shaded = np.array([1, .9, .78]), np.array([.56, .47, .5])
for k in range(46):
    turn, far, size = rng.uniform(0, 2 * np.pi), rng.uniform(0, 1) ** .6 * .56, rng.uniform(.2, .38)
    dx, dy = (xx - far * np.cos(turn)) / size, (yy - far * np.sin(turn) * .9) / size
    d = np.hypot(dx, dy)
    light = np.clip(.52 - .36 * dx - .3 * dy, 0, 1)[..., None]
    cover = np.clip(1 - d, 0, 1) ** 1.1 * .62
    rgb_ = rgb_ * (1 - cover[..., None]) + (shaded + (sunlit - shaded) * light) * cover[..., None]
    a_ = a_ * (1 - cover) + cover
rgb_ = rgb_ / np.maximum(a_, 1e-3)[..., None]
save("smoke", np.concatenate([np.clip(rgb_, 0, 1), (np.clip(a_ * 1.1, 0, 1) * np.clip((1 - np.hypot(xx, yy)) * 5, 0, 1))[..., None]], -1), 82)

# App icons: the engine from the title scene. Phones round the corners themselves, and may crop
# the maskable one to a circle, so it shows more of the surroundings.
scene = Image.fromarray((load("hero")[..., :3] * 255).round().astype("uint8"))
for name, box, size in (("icon-180", (475, 350, 1035, 910), 180), ("icon-192", (475, 350, 1035, 910), 192),
                        ("icon-512", (475, 350, 1035, 910), 512), ("icon-maskable", (390, 205, 1105, 920), 512)):
    small = scene.crop(box).resize((size, size), Image.LANCZOS)
    small.quantize(256, dither=Image.Dither.FLOYDSTEINBERG).save(os.path.join(sys.argv[2], name + ".png"), optimize=True)
