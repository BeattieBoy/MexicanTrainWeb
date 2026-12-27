"""blender -b -P artwork/render.py -- OUT_FOLDER JOB [JOB ...]"""
import os
import random
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from kit import *                                                   # noqa: F401,F403
import kit

OUT, JOBS = sys.argv[sys.argv.index("--") + 1], sys.argv[sys.argv.index("--") + 2:]
QUICK = os.environ.get("QUICK")
PX = 96                                 # pixels per unit for sprites on the table
LOCO_COLORS = ["#b81e14", "#1f62ad", "#dd8412", "#6f3aa0", "#138a80", "#bd3a7c", "#667a1c", "#7d4a2a", "#e6bf12", "#4e5a66"]


def out(name):
    return os.path.join(os.path.abspath(OUT), name + ".png")


def start(samples=128, **kw):
    reset(24 if QUICK else samples, **kw)
    daylight()


def loco(i):
    start()
    if i == 10:
        locomotive("#0f7a43", cab="#c3271c", mexican=True)
    else:
        locomotive(LOCO_COLORS[i])
    catcher()
    shoot(out("loco%d" % i), -.15, 5.55, -.45, 2.3, PX)


def cars():
    start()
    flatcar(False)
    domino(None, None, True, DOMINO_AT)
    catcher()
    shoot(out("car"), -1.18, 1.18, -.45, 1.75, PX)
    start()
    flatcar(True)
    domino(None, None, False, DOMINO_AT)
    catcher()
    shoot(out("car2"), -.69, .69, -.45, 2.75, PX)


def faces():
    """One slab with every half carved into it: upright halves on the lower row, turned ones above."""
    start(256)
    cell = .86
    g = group("slab", (0, 0, 0))
    g.rotation_euler = (-TILT, 0, 0)
    slab = box(-1, 16 * cell + 1, 0, .3, -1, 2 * cell + 1, ivory(), 0, g)
    slab.data.polygons.foreach_set("use_smooth", [False] * len(slab.data.polygons))
    slab.modifiers.clear()
    cutters = []
    for v in range(1, 16):
        for row, flat in enumerate((False, True)):
            cutters += pip_cutters(v, v * cell - .07, row * cell - .07, flat, parent=g)
    cut(slab, cutters)
    shoot(out("faces"), 0, 16 * cell, 0, 2 * cell, 128 / cell)


def tiles():
    """A loose domino for the hand."""
    start()
    domino(None, None, False, (0, 0, .02))
    catcher()
    shoot(out("tile"), -.62, .62, -.14, 2.12, 128)
    start()
    domino(None, None, True, (0, 0, .02))
    catcher()
    shoot(out("tileflat"), -1.12, 1.12, -.14, 1.12, 64)


def track():
    start()
    line_of_track(Straight(-8, 16), wrap=16, density=0)
    rocks, rnd, pile = stones(8), random.Random(3), Pile()
    for i in range(int(8 * 1000)):
        y = rnd.gauss(0, .5)
        if abs(y) > 1.05:
            continue
        x, size, src, seed = rnd.uniform(0, 8), rnd.uniform(.025, .06), rnd.choice(rocks), rnd.random()
        lift = .045 * max(0, 1 - max(0, abs(y) - .55) / .4) - .02
        for k in (-8, 0, 8):                        # repeat exactly, so the strip tiles
            pile.add(src, (x + k, y, lift), size, random.Random(seed))
    pile.build()
    catcher()
    shoot(out("track"), 0, 8, -.6, .62, PX)


def siding(k):
    """The switch and climbing track for a fork, k rows of the board high."""
    start()
    rise = 2.75 * k
    long = switch_length(rise * 2)
    print("SWITCH", k, "length %.4f" % long)            # fancy.css uses 4.013 + 1.1691k
    switch(rise * 2, 3.3)
    catcher()
    shoot(out("siding%d" % k), -.2, long + .4, -.6, rise + .62, PX)


def signals():
    for name, clear in (("stop", False), ("clear", True)):
        start()
        semaphore(clear)
        catcher()
        shoot(out(name), -.35, 1.2, -.25, 2.4, PX)


def props():
    rnd = random.Random(2)
    start()
    cactus(1, 3)
    boulder(.22, (.55, -.2, .08), 1)
    tuft(.3, (-.45, -.15, 0), rnd)
    catcher()
    shoot(out("cactus"), -.85, .95, -.35, 2.1, PX)
    start()
    agave(.62, 1)
    boulder(.26, (-.72, .1, .1), 5)
    boulder(.13, (-.5, -.3, .04), 6)
    tuft(.34, (.65, .2, 0), rnd)
    catcher()
    shoot(out("agave"), -1.1, 1.1, -.45, .95, PX)
    start()
    water_tower()
    catcher()
    shoot(out("tower"), -1.05, 1.35, -.75, 3.1, PX)
    start()
    depot()
    catcher()
    shoot(out("depot"), -1.9, 2.1, -.6, 2.05, PX)


def periodic(n, beta, seed, sx=1.0, sy=1.0):
    """Cloudy noise that repeats seamlessly, 0..1."""
    r = np.random.default_rng(seed)
    fy, fx = np.meshgrid(np.fft.fftfreq(n) * n * sy, np.fft.fftfreq(n) * n * sx, indexing="ij")
    f = np.hypot(fx, fy)
    f[0, 0] = 1
    a = np.fft.ifft2(np.fft.fft2(r.normal(size=(n, n))) / f ** beta).real
    a = (a - a.mean()) / a.std()
    return np.clip(.5 + a / 5, 0, 1)


def as_image(name, arr, color=True):
    n = arr.shape[0]
    rgba = np.ones((n, n, 4), np.float32)
    rgba[..., :3] = arr if arr.ndim == 3 else arr[..., None]
    im = bpy.data.images.new(name, n, n, float_buffer=True)
    im.colorspace_settings.name = "Linear Rec.709" if color else "Non-Color"
    im.pixels.foreach_set(rgba.ravel())
    im.pack()
    return im


def desert(px, py, low="#8a4f2f", high="#c98a55", name="desert"):
    """Sandy ground that repeats every px by py units."""
    n = 1024
    a = .65 * periodic(n, 1.7, 1) + .35 * periodic(n, .8, 2)
    a = np.clip((a - .25) / .5, 0, 1)[..., None]
    lo, hi = np.array(rgb(low)[:3]), np.array(rgb(high)[:3])
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = .95
    tc, mp, c, h, bp = (nt.nodes.new("ShaderNode" + k) for k in ("TexCoord", "Mapping", "TexImage", "TexImage", "Bump"))
    mp.inputs["Scale"].default_value = (1 / px, 1 / py, 1)
    c.image, h.image = as_image(name + "c", lo + (hi - lo) * a), as_image(name + "h", .6 * periodic(n, 1.4, 3) + .4 * periodic(n, .6, 4), False)
    bp.inputs["Strength"].default_value, bp.inputs["Distance"].default_value = .55, .25
    nt.links.new(tc.outputs["Object"], mp.inputs[0])
    for t in (c, h):
        nt.links.new(mp.outputs[0], t.inputs[0])
    nt.links.new(c.outputs[0], b.inputs["Base Color"])
    nt.links.new(h.outputs[0], bp.inputs["Height"])
    nt.links.new(bp.outputs[0], b.inputs["Normal"])
    return m


def ground():
    start(transparent=False)
    w, d = 1024 / PX, 2048 / PX
    bpy.ops.mesh.primitive_plane_add(size=120)
    bpy.context.object.data.materials.append(desert(w, d))
    rocks, rnd, pile = stones(8), random.Random(8), Pile()

    def everywhere(make, x, y):
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                X, Y = x + i * w, y + j * d
                if -1 < X < w + 1 and -2 < Y < d + 2:
                    make(X, Y)
    for _ in range(420):
        s, q, src = rnd.random(), min(.1, .018 / rnd.uniform(.12, 1)), rnd.choice(rocks)
        everywhere(lambda X, Y: pile.add(src, (X, Y, 0), q, random.Random(s)), rnd.uniform(0, w), rnd.uniform(0, d))
    pile.build()
    for _ in range(34):
        s, q, c = rnd.random(), rnd.uniform(.12, .26), rnd.choice(["#a08a48", "#7f8a48", "#b59a58"])
        everywhere(lambda X, Y: tuft(q, (X, Y, 0), random.Random(s), c), rnd.uniform(0, w), rnd.uniform(0, d))
    shoot(out("ground"), 0, w, 0, w, PX)


def planks():
    """Station platform boards behind the player's own tiles."""
    start(transparent=False)
    m = bpy.data.materials.new("board")
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Roughness"].default_value = .62
    b.inputs["Coat Weight"].default_value = .12
    tc, info, add, mp, n, fine, ramp, bp, mix = (nt.nodes.new("ShaderNode" + k) for k in (
        "TexCoord", "ObjectInfo", "VectorMath", "Mapping", "TexNoise", "TexNoise", "ValToRGB", "Bump", "Mix"))
    nt.links.new(tc.outputs["Object"], add.inputs[0])
    nt.links.new(info.outputs["Color"], add.inputs[1])
    nt.links.new(add.outputs[0], mp.inputs[0])
    mp.inputs["Scale"].default_value = (.5, 6, 6)
    n.inputs["Scale"].default_value, n.inputs["Detail"].default_value, n.inputs["Distortion"].default_value = 1.6, 8, 1.2
    fine.inputs["Scale"].default_value, fine.inputs["Detail"].default_value = 9, 4
    for t in (n, fine):
        nt.links.new(mp.outputs[0], t.inputs["Vector"])
    ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = .3, rgb("#40220f")
    ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = .72, rgb("#8f5628")
    nt.links.new(n.outputs["Fac"], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], b.inputs["Base Color"])
    nt.links.new(fine.outputs["Fac"], bp.inputs["Height"])
    bp.inputs["Strength"].default_value, bp.inputs["Distance"].default_value = .35, .02
    nt.links.new(bp.outputs[0], b.inputs["Normal"])
    rnd = random.Random(5)
    for row in range(8):
        joint, color = rnd.uniform(0, 8), (rnd.uniform(0, 40), rnd.uniform(0, 40), rnd.uniform(0, 40), 1)
        for i in (-1, 0, 1):
            for j in (-1, 0, 1):
                x, y = joint + 8 * i, row + 8 * j
                if not -2 <= y <= 10:
                    continue
                o = box(x + .012, x + 7.988, y + .02, y + .98, -.2, 0, m, .025)
                o.color = color
                for nx in (.14, 7.86):
                    for ny in (.25, .75):
                        ball(.035, (x + nx, y + ny, 0), iron(), (1, 1, .4))
    shoot(out("planks"), 0, 8, 0, 4, 128)


def logo():
    start(256)
    L = bpy.data.lights.new("strip", "AREA")
    L.shape, L.size, L.size_y, L.energy = "RECTANGLE", 14, 2, 170
    o = bpy.data.objects.new("strip", L)
    bpy.context.collection.objects.link(o)
    o.location = (-2, -9, 8)
    o.rotation_euler = (math.radians(48), 0, 0)
    g = group("logo")
    g.rotation_euler = (-TILT, 0, 0)                # face the camera
    font = bpy.data.fonts.load(os.environ["LOGO_FONT"])
    layers = [(.13, .16, .12, mat("deep", "#6e130c", 0, .35, .8)), (.09, .06, -.1, mat("goldpaint", "#f0b03c", .55, .25, .6)), (.04, .06, -.2, mat("red", "#c3221a", .1, .25, 1)),
              (.012, .05, -.3, mat("face", "#fbeecb", 0, .22, .9))]
    for text, size, z, gap in (("MEXICAN", 1.9, 1.72, 1.09), ("TRAIN", 2.05, .2, 1.1)):
        for offset, depth, y, m in layers:
            cu = bpy.data.curves.new(text, "FONT")
            cu.body, cu.font, cu.size, cu.align_x, cu.space_character = text, font, size, "CENTER", gap
            cu.offset, cu.extrude, cu.bevel_depth, cu.bevel_resolution, cu.resolution_u = 0, depth, offset, 5, 24
            t = bpy.data.objects.new(text, cu)
            bpy.context.collection.objects.link(t)
            t.location, t.rotation_euler, t.parent = (0, y, z), (math.pi / 2, 0, 0), g
            cu.materials.append(m)
    for s in (-1, 1):                               # brass rails either side of TRAIN
        for z in (.68, .9, 1.12):
            cyl(.045, 1.0, (s * 3.95, -.1, z), "X", brass(), .01, 24, g)
            ball(.075, (s * 4.45, -.1, z), gold(), parent=g)
    shoot(out("logo"), -4.75, 4.75, -.35, 3.5, 128)


def steam(points):
    """Real volumetric steam: soft balls of noisy density."""
    for i, (p, r, k) in enumerate(points):
        bpy.ops.mesh.primitive_uv_sphere_add(radius=1, location=p, segments=24, ring_count=12)
        o = bpy.context.object
        o.scale = (r, r, r * .85)
        m = bpy.data.materials.new("steam%d" % i)
        m.use_nodes = True
        nt = m.node_tree
        nt.nodes.remove(nt.nodes["Principled BSDF"])
        tc, ln, n, a, mul, vol = (nt.nodes.new("ShaderNode" + x) for x in ("TexCoord", "VectorMath", "TexNoise", "MapRange", "Math", "VolumePrincipled"))
        ln.operation, mul.operation = "LENGTH", "MULTIPLY_ADD"
        mp = nt.nodes.new("ShaderNodeMapping")
        mp.inputs["Location"].default_value = (i * 3.1, 0, 0)
        nt.links.new(tc.outputs["Object"], ln.inputs[0])
        nt.links.new(tc.outputs["Object"], mp.inputs[0])
        nt.links.new(mp.outputs[0], n.inputs["Vector"])
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = 2.2, 5
        # density = clamp(noise*1.6 - distance) * k
        mul.inputs[1].default_value = 1.9
        neg = nt.nodes.new("ShaderNodeMath")
        neg.operation, neg.inputs[1].default_value = "MULTIPLY", -1.15
        nt.links.new(ln.outputs["Value"], neg.inputs[0])
        nt.links.new(n.outputs["Fac"], mul.inputs[0])
        nt.links.new(neg.outputs[0], mul.inputs[2])
        a.inputs[1].default_value, a.inputs[2].default_value, a.inputs[4].default_value = .1, .8, k
        nt.links.new(mul.outputs[0], a.inputs[0])
        nt.links.new(a.outputs[0], vol.inputs["Density"])
        vol.inputs["Color"].default_value = (.97, .95, .93, 1)
        vol.inputs["Anisotropy"].default_value = .2
        nt.links.new(vol.outputs[0], nt.nodes["Material Output"].inputs["Volume"])
        o.data.materials.append(m)


def mesa(x, y, w, h, color, seed):
    """Flat-topped butte with strata, worn by noise."""
    rnd, n = np.random.default_rng(seed), 160
    ang = np.linspace(0, 2 * math.pi, n, endpoint=False)
    wob = sum(rnd.uniform(.02, .09) * np.cos(k * ang + rnd.uniform(0, 6)) for k in range(2, 26))
    prof = [(1.75, 0), (1.45, .16), (1.2, .33), (1.06, .42), (1.04, .52), (1.0, .56), (1.01, .72), (.96, .76), (.97, .95), (.93, 1), (.4, 1.02), (.001, 1.02)]
    verts = [(w * (r + (wob[i] if r > .5 else 0) * (1 if r < 1.2 else .6)) * math.cos(a), w * .6 * (r + (wob[i] if r > .5 else 0)) * math.sin(a), h * z) for r, z in prof for i, a in enumerate(ang)]
    faces = [(j * n + i, j * n + (i + 1) % n, (j + 1) * n + (i + 1) % n, (j + 1) * n + i) for j in range(len(prof) - 1) for i in range(n)]
    me = bpy.data.meshes.new("mesa")
    me.from_pydata(verts, [], faces)
    o = bpy.data.objects.new("mesa", me)
    bpy.context.collection.objects.link(o)
    o.location = (x, y, -.3)
    return finish(o, mat("mesa" + color, color, 0, 1, bump=.8, scale=.35, vary=.28, stretch=(.25, .25, 5)), smooth=False)


def hero():
    clock = [time.time()]

    def lap(what):
        print("LAP %-10s %.1fs" % (what, time.time() - clock[0]), flush=True)
        clock[0] = time.time()

    sc = reset(32 if QUICK else 192, transparent=False)
    sc.cycles.volume_bounces, sc.cycles.max_bounces = 3, 8
    # Evening sky for the camera and reflections
    w = sc.world = bpy.data.worlds.new("dusk")
    w.use_nodes = True
    nt = w.node_tree
    tc, sep, ramp = (nt.nodes.new("ShaderNode" + k) for k in ("TexCoord", "SeparateXYZ", "ValToRGB"))
    e = ramp.color_ramp.elements
    e[0].position, e[0].color = 0, rgb("#ffd58a")
    e[1].position, e[1].color = .75, rgb("#2b5f86")
    for p, c in ((.05, "#ffc67c"), (.12, "#f79a60"), (.2, "#e0777a"), (.31, "#94709c"), (.45, "#54709e")):
        e.new(p).color = rgb(c)
    clouds, cr, mix, mp = (nt.nodes.new("ShaderNode" + k) for k in ("TexNoise", "ValToRGB", "MixRGB", "Mapping"))
    mp.inputs["Scale"].default_value = (1.3, 1.3, 11)
    clouds.inputs["Scale"].default_value, clouds.inputs["Detail"].default_value = 1.5, 7
    cr.color_ramp.elements[0].position, cr.color_ramp.elements[1].position = .52, .74
    cr.color_ramp.elements[1].color = (.75, .75, .75, 1)
    mix.inputs[2].default_value = rgb("#ffd3a0")
    L = nt.links.new
    L(tc.outputs["Generated"], sep.inputs[0]); L(sep.outputs[2], ramp.inputs[0]); L(tc.outputs["Generated"], mp.inputs[0])
    L(mp.outputs[0], clouds.inputs["Vector"]); L(clouds.outputs["Fac"], cr.inputs[0]); L(cr.outputs[0], mix.inputs[0])
    L(ramp.outputs[0], mix.inputs[1]); L(mix.outputs[0], nt.nodes["Background"].inputs[0])
    nt.nodes["Background"].inputs[1].default_value = .85
    sun = bpy.data.lights.new("sun", "SUN")
    sun.energy, sun.angle, sun.color = 4.2, math.radians(1.5), (1, .74, .46)
    o = bpy.data.objects.new("sun", sun)
    sc.collection.objects.link(o)
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = Vector((-.95, -.75, .5)).to_track_quat("Z", "Y")
    # Land
    bpy.ops.mesh.primitive_grid_add(x_subdivisions=300, y_subdivisions=300, size=160, location=(20, 60, 0))
    land = bpy.context.object
    n = periodic(301, 2.2, 11)
    for v in land.data.vertices:
        X, Y = v.co.x + 20, v.co.y + 60
        i, j = int(round((v.co.x + 80) / 160 * 300)), int(round((v.co.y + 80) / 160 * 300))
        v.co.z = (n[j, i] - .5) * 5 * min(1, max(0, (abs(Y) - 2.2) / 14)) - .01
    finish(land, desert(9, 9, "#9a5a34", "#d79a62", "sand"))
    for x, y, ww, h, c, s in ((34, 74, 12, 11, "#c0603a", 1), (66, 92, 15, 15, "#c97a58", 2), (8, 104, 10, 9.5, "#cf8463", 3), (96, 84, 12, 9, "#c4714e", 4), (46, 118, 26, 12, "#cf9480", 5), (-14, 118, 12, 8, "#d39a86", 6)):
        mesa(x, y, ww, h, c, s)
    for o in sc.objects:
        o["done"] = 1
    lap("land")
    # Train and track
    line_of_track(Straight(-14, 34), density=420)
    freeze()
    lap("track")
    for v in range(1, 16):
        mat("pip%d" % v, PIPS[v], 0, .6)                # matte: glossy bowls mirror the sky at this angle
    locomotive("#b81e14")
    cu = bpy.data.curves.new("n", "FONT")
    cu.body, cu.size, cu.align_x, cu.align_y, cu.extrude = "12", .5, "CENTER", "CENTER", .008
    cu.font = bpy.data.fonts.load(os.environ["LOGO_FONT"])
    cu.materials.append(mat("number", "#7c1a10", 0, .4))
    t = bpy.data.objects.new("n", cu)
    bpy.context.collection.objects.link(t)
    t.location, t.rotation_euler = (4.6, -.545, .98), (math.pi / 2, 0, 0)
    freeze()
    lap("engine")
    x = 6.55
    for a, b in ((12, 9), (9, 9), (9, 4), (4, 6), (6, 6), (6, 1), (1, 10), (10, 3), (3, 3), (3, 7)):
        d = a == b
        half = .69 if d else 1.18
        x += 0 if x < 6.6 else half
        flatcar(d).location.x = x
        domino(a, b, not d, (x, DOMINO_AT[1], DOMINO_AT[2]))
        x += half
        freeze()
    lap("wagons")
    steam([((.85, .0, 2.5), .28, 5), ((1.05, .05, 2.95), .42, 4), ((1.45, .1, 3.4), .58, 3), ((2.05, .2, 3.8), .72, 2.3), ((2.8, .35, 4.15), .9, 1.7), ((3.8, .5, 4.45), 1.1, 1.2), ((5.0, .7, 4.7), 1.3, .8), ((.6, -.75, .3), .3, 2.2), ((.95, -1.0, .28), .38, 1.4)])
    for o in sc.objects:
        o["done"] = 1
    # Lineside
    d = depot(); d.location, d.scale = (10.2, 5.4, 0), (1.5,) * 3
    t = water_tower(); t.location, t.scale = (17.5, 6.5, 0), (1.35,) * 3
    s = semaphore(True); s.location = (-1.1, 2.6, 0)
    freeze()
    lap("buildings")
    for i, (x, y, k) in enumerate(((-3.4, 4.6, 1.3), (3.4, 7.5, 1.2), (19.5, 6.5, 1.5), (26, 12, 1.8), (-7, 15, 1.7), (9.5, 14, 1.4), (-1.0, 22, 1.6), (17, 21, 1.6), (31, 24, 1.8))):
        cactus(k, i, loc=(x, y, 0))
    freeze()
    rnd = random.Random(6)
    for i, (x, y, k) in enumerate(((-3.4, -1.9, .55), (2.9, -2.5, .5), (7.6, -2.3, .6), (-1.9, 3.1, .7), (1.7, 3.6, .7), (15.8, -1.9, .6))):
        agave(k, i, (x, y, 0), ["#6f9a7a", "#7f9a62"][i % 2])
        freeze()
    lap("plants")
    for i in range(26):
        x, y = rnd.uniform(-8, 26), rnd.choice([-1, 1]) * rnd.uniform(1.7, 9)
        if y < 0 and y < -3.4:
            continue
        boulder(rnd.uniform(.1, .42), (x, y, .03), i, rnd.choice(["#b0714c", "#c08a62", "#96583a"]))
    for i in range(420):
        x, y = rnd.uniform(-9, 32), rnd.choice([-1, 1, 1]) * rnd.uniform(1.35, 24)
        if y > -4:
            tuft(rnd.uniform(.16, .42), (x, y, 0), rnd, rnd.choice(["#c2a255", "#8f9450", "#d6b56a", "#7c8a4a"]))
    freeze()
    lap("scrub")
    cam = bpy.data.cameras.new("hero")
    cam.lens, cam.clip_end = 34, 600
    cam.dof.use_dof, cam.dof.focus_distance, cam.dof.aperture_fstop = True, 12.2, 1.4
    o = bpy.data.objects.new("hero", cam)
    sc.collection.objects.link(o)
    o.location = (-4.6, -11.0, 2.5)
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = (Vector((4.3, 0, 2.35)) - o.location).to_track_quat("-Z", "Y")
    sc.camera = o
    sc.render.resolution_x, sc.render.resolution_y = (1000, 418) if QUICK else (2200, 920)
    sc.render.filepath = out("hero")
    bpy.ops.render.render(write_still=True)
    lap("render")


for job in JOBS:
    if job.startswith("loco"):
        loco(int(job[4:]))
    elif job.startswith("siding"):
        siding(int(job[6:]))
    else:
        globals()[job]()
