"""3D model kit for the fancy graphics. Runs inside Blender 4.5 (see artwork/README.md).

Units: 1 = one square half of a domino. X runs along the track, trains face -X.
The game camera is orthographic, 30 degrees above the horizon, so a point's height on
screen is z*cos(30) + y*sin(30). Dominoes lean back 30 degrees and so face it exactly.
"""
import math
import random

import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector

TILT = math.radians(30)
RAIL = 0.16                     # height of the rail head
PIPS = [None, "#1f86cf", "#1d8a4c", "#cc2f24", "#84522a", "#1c3f95", "#cf9400", "#c03a7b", "#0f8a8a",
        "#6a3aa6", "#de6412", "#4f7f16", "#565f69", "#9c1748", "#0a5f7b", "#1d1a19"]
COLUMNS = ["000", "010", "101", "111", "202", "212", "303", "313", "323", "333", "424", "434", "444",
           "535", "545", "555"]


# ---- materials ------------------------------------------------------------
def rgb(hexcode):
    c = [int(hexcode[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    return tuple(x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in c) + (1,)


_mats = {}


def mat(name, color="#808080", metal=0.0, rough=0.5, coat=0.0, bump=0.0, scale=20.0, glow=0.0,
        vary=0.0, stretch=(1, 1, 1), sss=0.0):
    if name in _mats:
        return _mats[name]
    m = _mats[name] = bpy.data.materials.new(name)
    m.use_nodes = True
    nt = m.node_tree
    b = nt.nodes["Principled BSDF"]
    b.inputs["Base Color"].default_value = rgb(color)
    b.inputs["Metallic"].default_value = metal
    b.inputs["Roughness"].default_value = rough
    b.inputs["Coat Weight"].default_value = coat
    b.inputs["Coat Roughness"].default_value = 0.08
    b.inputs["Subsurface Weight"].default_value = sss
    if glow:
        b.inputs["Emission Color"].default_value = rgb(color)
        b.inputs["Emission Strength"].default_value = glow
    if bump or vary:
        tc, mp = nt.nodes.new("ShaderNodeTexCoord"), nt.nodes.new("ShaderNodeMapping")
        n = nt.nodes.new("ShaderNodeTexNoise")
        n.inputs["Scale"].default_value, n.inputs["Detail"].default_value = scale, 6
        mp.inputs["Scale"].default_value = stretch
        nt.links.new(tc.outputs["Object"], mp.inputs[0])
        nt.links.new(mp.outputs[0], n.inputs["Vector"])
        if bump:
            bp = nt.nodes.new("ShaderNodeBump")
            bp.inputs["Strength"].default_value, bp.inputs["Distance"].default_value = bump, 0.03
            nt.links.new(n.outputs["Fac"], bp.inputs["Height"])
            nt.links.new(bp.outputs[0], b.inputs["Normal"])
        if vary:
            ramp, base = nt.nodes.new("ShaderNodeValToRGB"), rgb(color)
            ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[1].position = .3, .7
            ramp.color_ramp.elements[0].color = tuple(c * (1 - vary) for c in base[:3]) + (1,)
            ramp.color_ramp.elements[1].color = tuple(min(1, c * (1 + vary)) for c in base[:3]) + (1,)
            nt.links.new(n.outputs["Fac"], ramp.inputs[0])
            nt.links.new(ramp.outputs[0], b.inputs["Base Color"])
    return m


def black(): return mat("black", "#17181a", 0.3, 0.38, 0.3, bump=.05, scale=60)
def iron(): return mat("iron", "#2a2b2e", 0.8, 0.45, bump=.15, scale=40)
def steel(): return mat("steel", "#c9ccd0", 1, 0.22)
def brass(): return mat("brass", "#e0a83c", 1, 0.2)
def gold(): return mat("gold", "#f0bb4a", 1, 0.14)
def wood(): return mat("wood", "#8a5a33", 0, .6, bump=.4, scale=9, vary=.45, stretch=(1, 9, 9))
def dark_wood(): return mat("dark_wood", "#4a2f1e", 0, .7, bump=.5, scale=9, vary=.5, stretch=(9, 1, 9))
def ivory(): return mat("ivory", "#f3e4c2", 0, 0.24, 0.5, sss=0.04)
def cream(): return mat("cream", "#f6e7c4", 0, 0.3, 0.6)


# ---- shapes ---------------------------------------------------------------
def finish(o, m, bevel=0.0, smooth=True, parent=None):
    o.data.materials.clear()
    o.data.materials.append(m)
    if bevel:
        b = o.modifiers.new("b", "BEVEL")
        b.width, b.segments, b.limit_method = bevel, 3, "ANGLE"
    if smooth:
        o.data.polygons.foreach_set("use_smooth", [True] * len(o.data.polygons))
        o.data.update()
        bpy.context.view_layer.objects.active = o
        for x in bpy.context.selected_objects:
            x.select_set(False)
        o.select_set(True)
        if bevel:
            w = o.modifiers.new("w", "WEIGHTED_NORMAL")
            w.keep_sharp = True
        else:
            bpy.ops.object.shade_smooth_by_angle(angle=math.radians(40))
    if parent:
        o.parent = parent
    return o


def box(x0, x1, y0, y1, z0, z1, m, bevel=0.012, parent=None):
    bpy.ops.mesh.primitive_cube_add(size=1, location=((x0 + x1) / 2, (y0 + y1) / 2, (z0 + z1) / 2))
    o = bpy.context.object
    o.scale = (x1 - x0, y1 - y0, z1 - z0)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return finish(o, m, bevel, parent=parent)


AXIS = {"X": (0, math.pi / 2, 0), "Y": (math.pi / 2, 0, 0), "Z": (0, 0, 0)}


def cyl(r, length, loc, axis, m, bevel=0.0, verts=48, parent=None, r2=None):
    bpy.ops.mesh.primitive_cone_add(vertices=verts, radius1=r, radius2=r if r2 is None else r2, depth=length,
                                    location=loc, rotation=AXIS[axis])
    return finish(bpy.context.object, m, bevel, parent=parent)


def ball(r, loc, m, scale=(1, 1, 1), parent=None):
    bpy.ops.mesh.primitive_uv_sphere_add(radius=r, location=loc, segments=32, ring_count=16)
    o = bpy.context.object
    o.scale = scale
    return finish(o, m, parent=parent)


def ring(r, thick, loc, axis, m, parent=None):
    bpy.ops.mesh.primitive_torus_add(major_radius=r, minor_radius=thick, location=loc, rotation=AXIS[axis],
                                     major_segments=64, minor_segments=12)
    return finish(bpy.context.object, m, parent=parent)


def rod(a, b, r, m, parent=None):
    a, b = Vector(a), Vector(b)
    o = cyl(r, (b - a).length, (a + b) / 2, "Z", m, verts=16, parent=parent)
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = (b - a).to_track_quat("Z", "Y")
    return o


def lathe(profile, loc, m, parent=None, steps=48):
    """Spin [(radius, height)] about the vertical axis."""
    verts, faces, n = [], [], len(profile)
    for s in range(steps):
        a = 2 * math.pi * s / steps
        verts += [(r * math.cos(a), r * math.sin(a), h) for r, h in profile]
        for i in range(n - 1):
            p, q = s * n + i, (s + 1) % steps * n + i
            faces.append((p, q, q + 1, p + 1))
    me = bpy.data.meshes.new("lathe")
    me.from_pydata(verts, [], faces)
    o = bpy.data.objects.new("lathe", me)
    bpy.context.collection.objects.link(o)
    o.location = loc
    return finish(o, m, parent=parent)


def prism(points, y0, y1, m, bevel=0.0, parent=None):
    """Extrude an outline drawn in the XZ plane between two depths."""
    n = len(points)
    verts = [(x, y0, z) for x, z in points] + [(x, y1, z) for x, z in points]
    faces = [tuple(range(n)), tuple(range(2 * n - 1, n - 1, -1))]
    faces += [(i, i + n, (i + 1) % n + n, (i + 1) % n) for i in range(n)]
    me = bpy.data.meshes.new("prism")
    me.from_pydata(verts, [], faces)
    o = bpy.data.objects.new("prism", me)
    bpy.context.collection.objects.link(o)
    bpy.context.view_layer.objects.active = o
    for x in bpy.context.selected_objects:
        x.select_set(False)
    o.select_set(True)
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.mesh.normals_make_consistent(inside=False)
    bpy.ops.object.mode_set(mode="OBJECT")
    return finish(o, m, bevel, parent=parent)


def cut(o, cutters):
    """Carve shapes out of an object, keeping each cutter's material on the cut."""
    for x in bpy.context.selected_objects:
        x.select_set(False)
    for c in cutters:
        c.select_set(True)
    bpy.context.view_layer.objects.active = cutters[0]
    if len(cutters) > 1:
        bpy.ops.object.join()
    c = cutters[0]
    mod = o.modifiers.new("cut", "BOOLEAN")
    mod.object, mod.operation, mod.solver, mod.material_mode = c, "DIFFERENCE", "EXACT", "TRANSFER"
    first = 1 if o.modifiers[0].type == "BEVEL" else 0      # round the edges, then carve
    while list(o.modifiers).index(mod) > first:
        bpy.context.view_layer.objects.active = o
        bpy.ops.object.modifier_move_up(modifier=mod.name)
    c.hide_render = True
    c.hide_viewport = False
    c.display_type = "WIRE"


def group(name, loc=(0, 0, 0)):
    e = bpy.data.objects.new(name, None)
    bpy.context.collection.objects.link(e)
    e.location = loc
    return e


def freeze():
    """Merge everything built so far into one mesh. Blender slows down badly with thousands of objects."""
    bpy.context.view_layer.update()
    fresh = [o for o in bpy.context.scene.objects if o.type == "MESH" and not o.get("done")]
    show = [o for o in fresh if not o.hide_render]
    for o in bpy.context.selected_objects:
        o.select_set(False)
    for o in show:
        if o.data.users > 1:
            o.data = o.data.copy()
        o.select_set(True)
    bpy.context.view_layer.objects.active = show[0]
    bpy.ops.object.convert(target="MESH")
    bpy.ops.object.parent_clear(type="CLEAR_KEEP_TRANSFORM")
    bpy.ops.object.join()
    bpy.context.object["done"] = 1
    for o in fresh:
        try:
            if o.hide_render:
                bpy.data.objects.remove(o)
        except ReferenceError:
            pass                                    # already merged away
    for o in [o for o in bpy.context.scene.objects if o.type == "EMPTY"]:
        bpy.data.objects.remove(o)


# ---- dominoes -------------------------------------------------------------
def pip_spots(v):
    """Centres in 0..1 across and up one half, for an upright domino."""
    out = []
    for c, n in enumerate(int(x) for x in COLUMNS[v]):
        for i in range(n):
            y = .5 if n == 1 else .165 + .67 * i / (n - 1)
            if v in (2, 3):
                y = (.835, .5, .165)[c]
            if v == 8 and c == 1:
                y = .67 if i else .33
            if v == 10 and c == 1:
                y = .61 if i else .39
            out.append(((.22, .5, .78)[c], 1 - y))
    return out


def pip_radius(v):
    return .062 if v > 12 else .074 if v > 9 else .09


def pip_cutters(v, x, z, flat, y=0.0, scale=1.0, parent=None):
    """Shallow bowls for one half whose lower left corner is (x, z) on the plane y."""
    m = mat("pip%d" % v, PIPS[v] or "#000000", 0, .28, .7) if v else None
    out, r = [], pip_radius(v)
    for px, pz in pip_spots(v):
        if flat:                                    # upright half turned on its side
            px, pz = 1 - pz, 1 - px
        o = ball(r * 1.18, (x + px * scale, y - r * .62, z + pz * scale), m, parent=parent)
        out.append(o)
    return out


def domino(a, b, flat, loc, lean=TILT, parent=None):
    """Bottom centre of the front face at loc. Without pips when a is None."""
    w, h, t = (2, 1, .24) if flat else (1, 2, .24)
    g = group("domino", loc)
    g.rotation_euler = (-lean, 0, 0)
    if parent:
        g.parent = parent
    e = .018
    body = box(-w / 2 + e, w / 2 - e, 0, t * .62, e, h - e, ivory(), .085, g)
    box(-w / 2 + e, w / 2 - e, t * .60, t, e, h - e, mat("ebony", "#2b1a14", 0, .3, .5), .085, g)
    cutters = []
    groove = mat("groove", "#8c7a58", 0, .5)
    if flat:
        cutters.append(box(-.012, .012, -.02, .02, .12, .88, groove, 0, g))
    else:
        cutters.append(box(-.38, .38, -.02, .02, .988, 1.012, groove, 0, g))
    if a is not None:
        if flat:
            cutters += pip_cutters(a, -1, 0, True, parent=g) + pip_cutters(b, 0, 0, True, parent=g)
        else:
            cutters += pip_cutters(a, -.5, 1, False, parent=g) + pip_cutters(b, -.5, 0, False, parent=g)
    cut(body, cutters)
    pin = ball(.052, (0, -.004, .5 if flat else 1), gold(), (1, .45, 1), g)
    pin.name = "pin"
    return g


# ---- rolling stock --------------------------------------------------------
def wheel(r, loc, spokes, parent, face=None):
    g = group("wheel", loc)
    g.parent = parent
    face = face or mat("wheelred", "#a8241b", 0, .35, .5)
    ring(r - .035, .035, (0, 0, 0), "Y", steel(), g)
    ring(r - .075, .03, (0, 0, 0), "Y", face, g)
    cyl(r * .2, .1, (0, 0, 0), "Y", face, .01, 24, g)
    cyl(r * .1, .13, (0, 0, 0), "Y", brass(), .005, 16, g)
    if spokes:
        for i in range(spokes):
            a = 2 * math.pi * i / spokes
            rod((0, 0, 0), ((r - .07) * math.cos(a), 0, (r - .07) * math.sin(a)), .018, face, g)
        cyl(r - .05, .015, (0, .05, 0), "Y", black(), 0, 32, g)
    else:
        cyl(r - .05, .05, (0, .01, 0), "Y", face, .01, 32, g)
    return g


def truck(x, parent, r=.17, wheelbase=.42):
    for s in (-1, 1):
        for dx in (-wheelbase / 2, wheelbase / 2):
            wheel(r, (x + dx, s * .42, RAIL + r), 0, parent, iron())
    box(x - wheelbase / 2 - .1, x + wheelbase / 2 + .1, -.52, -.47, RAIL + r - .045, RAIL + r + .045, iron(), .015, parent)
    for dx in (-wheelbase / 2, wheelbase / 2):
        cyl(.05, .04, (x + dx, -.53, RAIL + r), "Y", brass(), .008, 20, parent)


def flatcar(double, parent=None):
    """Wagon centred on x=0 with an easel for one domino."""
    g = group("car")
    if parent:
        g.parent = parent
    n = .54 if double else 1.03
    red = mat("carred", "#8f2a1e", 0, .45, .3, bump=.08, scale=30)
    box(-n, n, -.5, -.43, .5, .62, red, .012, g)
    box(-n, n, .43, .5, .5, .62, red, .012, g)
    box(-n, -n + .07, -.5, .5, .5, .62, red, .012, g)
    box(n - .07, n, -.5, .5, .5, .62, red, .012, g)
    k = 7 if double else 13
    for i in range(k):
        x0 = -n + 2 * n * i / k
        box(x0 + .006, x0 + 2 * n / k - .006, -.5, .5, .62, .665, wood(), .006, g)
    if double:
        truck(0, g, .16, .52)
    else:
        truck(-.62, g, .16, .4)
        truck(.62, g, .16, .4)
    for s in (-1, 1):
        rod((s * n, 0, .5), (s * (n + .15), 0, .5), .035, iron(), g)
    # Brass lip and corner clips that hold the domino.
    w = .5 if double else 1
    box(-w + .05, w - .05, -.42, -.36, .665, .74, brass(), .012, g)
    for s in (-1, 1):
        rod((s * (w - .2), .42, .66), (s * (w - .2), .30 if not double else .5, 1.15 if not double else 1.5), .028, brass(), g)
    return g


DOMINO_AT = (0, -.34, .69)


def locomotive(color, trim="#e0a83c", cab=None, mexican=False):
    g = group("loco")
    paint = mat("paint" + color, color, .25, .3, .9)
    cabp = mat("paint" + (cab or color), cab or color, .25, .3, .9)
    blk, br = black(), brass()
    z = 1.08                                        # boiler centre line
    # Frame, wheels, motion
    box(.5, 3.62, -.24, .24, .42, .56, blk, .02, g)
    for s in (-1, 1):
        for x in (.72, 1.16):
            wheel(.18, (x, s * .42, RAIL + .18), 8, g)
        for x in (1.86, 2.68):
            wheel(.37, (x, s * .42, RAIL + .37), 12, g)
        cyl(.17, .5, (.94, s * .44, .62), "X", paint, .02, parent=g)
        for x in (.68, 1.2):
            cyl(.18, .04, (x, s * .44, .62), "X", br, .01, parent=g)
        box(1.72, 2.82, s * .52 - .02, s * .52 + .02, .37, .45, steel(), .012, g)
        rod((1.2, s * .5, .62), (1.55, s * .5, .62), .025, steel(), g)
        rod((1.5, s * .56, .6), (2.68, s * .56, .41), .03, steel(), g)
        for x in (1.86, 2.68):
            cyl(.06, .05, (x, s * .56, .41), "Y", br, .01, 20, g)
        box(1.3, 2.7, s * .33 if s > 0 else -.55, .55 if s > 0 else -.33, .8, .835, paint, .008, g)
        box(1.3, 2.7, s * .55 - .012, s * .55 + .012, .785, .85, br, .006, g)
        arc = [(x + .45 * math.cos(t), RAIL + .37 + .45 * math.sin(t)) for x in (1.86, 2.68) for t in np.linspace(math.pi * .97, .03 * math.pi, 14)]
        for p, q in zip(arc, arc[1:]):
            rod((p[0], s * .5, p[1]), (q[0], s * .5, q[1]), .022, br, g)
    # Boiler
    cyl(.41, 1.75, (1.85, 0, z), "X", paint, 0, 96, g)
    cyl(.425, .5, (.78, 0, z), "X", blk, .02, 96, g)
    for x in (1.05, 1.45, 1.9, 2.35):
        ring(.415, .02, (x, 0, z), "X", br, g)
    if mexican:
        for x, c in ((1.25, "#f4ead2"), (1.67, "#c8281e"), (2.12, "#f4ead2")):
            cyl(.418, .16, (x, 0, z), "X", mat("band" + c, c, 0, .3, .9), 0, 96, g)
    cyl(.36, .05, (.515, 0, z), "X", blk, .02, 64, g)
    ring(.36, .02, (.5, 0, z), "X", br, g)
    cyl(.12, .06, (.47, 0, z), "X", br, .015, 32, g)
    # Funnel
    lathe([(.19, 0), (.15, .06), (.125, .14), (.125, .34), (.17, .42), (.29, .62), (.295, .68), (.22, .8), (.2, .84), (.17, .84), (.17, .7)],
          (.8, 0, z + .38), blk, g)
    ring(.292, .022, (.8, 0, z + 1.03), "Z", br, g)
    ring(.2, .02, (.8, 0, z + 1.22), "Z", br, g)
    # Headlamp
    box(.36, .66, -.09, .09, z + .42, z + .46, br, .01, g)
    box(.38, .62, -.13, .13, z + .46, z + .74, paint, .025, g)
    cyl(.105, .05, (.365, 0, z + .6), "X", br, .01, 32, g)
    cyl(.085, .02, (.335, 0, z + .6), "X", mat("lamp", "#ffd27a", glow=1.6), 0, 32, g)
    lathe([(.11, 0), (.05, .05), (.05, .1), (.07, .12), (0, .15)], (.5, 0, z + .74), br, g)
    # Bell, sand dome, steam dome, whistle
    for s in (-1, 1):
        rod((1.22, s * .12, z + .38), (1.22, s * .1, z + .7), .018, br, g)
    rod((1.22, -.12, z + .7), (1.22, .12, z + .7), .018, br, g)
    lathe([(.105, 0), (.1, .03), (.07, .09), (.055, .16), (.02, .2), (0, .2)], (1.22, 0, z + .48), gold(), g)
    lathe([(.2, 0), (.17, .05), (.16, .2), (.17, .24), (.13, .31), (.05, .35), (0, .36)], (1.62, 0, z + .36), paint, g)
    ring(.165, .016, (1.62, 0, z + .57), "Z", br, g)
    lathe([(.23, 0), (.19, .05), (.17, .12), (.17, .3), (.19, .33), (.17, .4), (.09, .47), (.03, .49), (.03, .55), (0, .56)],
          (2.12, 0, z + .35), gold(), g)
    rod((2.42, 0, z + .38), (2.42, 0, z + .66), .02, br, g)
    cyl(.035, .1, (2.42, 0, z + .68), "Z", br, .008, 16, g)
    for s in (-1, 1):
        rod((.62, s * .47, z + .2), (2.62, s * .47, z + .2), .015, br, g)
        for x in (.7, 1.3, 1.9, 2.5):
            rod((x, s * .39, z + .15), (x, s * .47, z + .2), .013, br, g)
    # Cab
    body = box(2.62, 3.5, -.52, .52, .62, 1.78, cabp, .02, g)
    holes = [box(2.72, 3.4, -.46, .46, .7, 1.75, mat("cabin", "#3a2418", 0, .8), 0, g)]
    for x0 in (2.73, 3.1):
        arch = [(x0, 1.2), (x0 + .29, 1.2), (x0 + .29, 1.52)] + \
               [(x0 + .145 + .145 * math.cos(t), 1.52 + .1 * math.sin(t)) for t in np.linspace(.2, math.pi - .2, 9)] + [(x0, 1.52)]
        for s in (-1, 1):
            holes.append(prism(arch, s * .6, s * .4, mat("frame", "#e8c27a", 0, .5)))
            holes[-1].parent = g
            pts = arch + arch[:1]
            for p, q in zip(pts, pts[1:]):
                rod((p[0], s * .525, p[1]), (q[0], s * .525, q[1]), .016, br, g)
    cut(body, holes)
    box(2.7, 3.42, -.532, -.52, .72, 1.08, mat("panel" + color, trim, .9, .3), .004, g)
    box(2.725, 3.395, -.54, -.528, .745, 1.055, cabp, .004, g)
    n = 14
    roof = [(2.48 + (3.68 - 2.48) * 0, 0)]
    top, under = [], []
    for i in range(n + 1):
        y = -.64 + 1.28 * i / n
        h = 1.98 - .5 * (y / .64) ** 2 * .42
        top.append((y, h + .06))
        under.append((y, h))
    pr = prism([(y, zz) for y, zz in top] + [(y, zz) for y, zz in reversed(under)], -.62, .62, blk, .012)
    pr.rotation_euler = (0, 0, math.pi / 2)         # outline was drawn across the cab
    pr.location = (3.07, 0, 0)
    pr.parent = g
    for x in (2.46, 3.68):
        for a, b_ in zip(top, top[1:]):
            rod((x, a[0], a[1] - .03), (x, b_[0], b_[1] - .03), .018, br, g)
    # Pilot (cowcatcher)
    box(.42, .56, -.5, .5, .5, .62, paint, .02, g)
    for i in range(11):
        y = -.48 + .096 * i
        rod((.46, y, .52), (.02 + abs(y) * .55, y, RAIL + .02), .024, mat("pilot", "#b3251b", .1, .35, .6), g)
    for s in (-1, 1):
        rod((.02, 0, RAIL + .02), (.29, s * .49, RAIL + .02), .028, br, g)
    # Tender, with a plate for the engine number
    box(3.86, 5.34, -.24, .24, .42, .54, blk, .02, g)
    box(3.84, 5.36, -.52, .52, .54, .62, blk, .015, g)
    tank = box(3.9, 5.3, -.5, .5, .62, 1.36, paint, .04, g)
    cut(tank, [box(3.98, 5.0, -.42, .42, 1.12, 1.6, blk, 0, g)])
    for y in (-.5, .5):
        rod((3.92, y, 1.37), (5.28, y, 1.37), .025, br, g)
    for x in (3.92, 5.28):
        rod((x, -.5, 1.37), (x, .5, 1.37), .025, br, g)
    box(4.24, 4.96, -.522, -.5, .7, 1.28, br, .02, g)
    box(4.275, 4.925, -.54, -.515, .735, 1.245, cream(), .015, g)
    if mexican:
        for x, c in ((3.98, "#f4ead2"), (4.09, "#c8281e"), (5.02, "#c8281e"), (5.13, "#f4ead2")):
            box(x, x + .1, -.507, -.5, .66, 1.32, mat("band" + c, c, 0, .3, .9), .002, g)
    rnd = random.Random(4)
    coal = mat("coal", "#101012", 0, .6, 0, bump=.6, scale=12)
    for _ in range(170):
        x, y = rnd.uniform(4.0, 4.98), rnd.uniform(-.4, .4)
        h = 1.14 + .32 * (1 - (abs(x - 4.45) / .6) ** 2) * (1 - (y / .55) ** 2)
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=1, radius=rnd.uniform(.05, .095), location=(x, y, h),
                                              rotation=[rnd.uniform(0, 6) for _ in range(3)])
        finish(bpy.context.object, coal, smooth=False, parent=g)
    truck(4.25, g, .17, .42)
    truck(4.98, g, .17, .42)
    rod((3.6, 0, .5), (3.9, 0, .5), .04, iron(), g)
    rod((5.36, 0, .5), (5.52, 0, .5), .035, iron(), g)
    return g


# ---- track ----------------------------------------------------------------
def stones(count, seed=1):
    """A few lumpy rocks to instance."""
    rnd, out = random.Random(seed), []
    for i in range(count):
        bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=1, location=(0, 0, -50))
        o = bpy.context.object
        for v in o.data.vertices:
            v.co *= rnd.uniform(.72, 1.12)
        o.data.transform(Matrix.Diagonal((1, rnd.uniform(.7, 1), rnd.uniform(.55, .85), 1)))
        c = rnd.choice(["#8d8176", "#a3958a", "#7a6e66", "#b3a598", "#94806c"])
        finish(o, mat("stone%d" % i, c, 0, .9, bump=.4, scale=3, vary=.2), smooth=False)
        o.hide_render = True
        out.append(o)
    return out


def scatter(src, loc, size, rnd, parent=None, squash=1):
    o = bpy.data.objects.new("i", src.data)
    bpy.context.collection.objects.link(o)
    o.location, o.scale = loc, (size, size, size * squash)
    o.rotation_euler = (rnd.uniform(0, 6), rnd.uniform(0, 6), rnd.uniform(0, 6))
    o.parent = parent
    return o


class Pile:
    """Thousands of stones as a few big meshes: one object each would crawl."""

    def __init__(self):
        self.items = {}

    def add(self, src, loc, size, turn):
        r = Euler([turn.uniform(0, 6) for _ in range(3)]).to_matrix()
        self.items.setdefault(src.name, []).append((np.array(r) * size, np.array(loc)))

    def build(self):
        for name, items in self.items.items():
            src = bpy.data.objects[name]
            n, f = len(src.data.vertices), len(src.data.polygons)
            co, tri = np.empty(n * 3), np.empty(f * 3, int)
            src.data.vertices.foreach_get("co", co)
            src.data.polygons.foreach_get("vertices", tri)
            co, tri, k = co.reshape(-1, 3), tri.reshape(-1, 3), len(items)
            verts = np.concatenate([co @ r.T + p for r, p in items])
            faces = (tri[None] + (np.arange(k) * n)[:, None, None]).reshape(-1, 3)
            me = bpy.data.meshes.new("pile")
            me.vertices.add(len(verts))
            me.vertices.foreach_set("co", verts.ravel())
            me.loops.add(faces.size)
            me.loops.foreach_set("vertex_index", faces.ravel())
            me.polygons.add(len(faces))
            me.polygons.foreach_set("loop_start", np.arange(0, faces.size, 3))
            me.update(calc_edges=True)
            me.materials.append(src.data.materials[0])
            bpy.context.collection.objects.link(bpy.data.objects.new("pile", me))


def line_of_track(path, tie_gap=.5, rocks=None, density=230, seed=3, wrap=None):
    """Track along path(s) -> (x, y), s in units of length from path.s0 to path.s1."""
    rnd = random.Random(seed)
    s0, s1 = path.s0, path.s1
    rocks = rocks or stones(8)
    rust, head = mat("rust", "#6b3f28", .6, .6, bump=.2, scale=30, vary=.3), mat("railhead", "#d5d8dc", 1, .18)

    def frame(s):
        a, b = path(s - .01), path(s + .01)
        d = Vector((b[0] - a[0], b[1] - a[1], 0)).normalized()
        return Vector((*path(s), 0)), d, Vector((-d.y, d.x, 0))

    n = round((s1 - s0) / tie_gap)
    for i in range(n):
        s = s0 + (i + .5) * tie_gap
        p, d, side = frame(s)
        k = random.Random(seed * 100 + (i % wrap if wrap else i))
        o = box(-.105, .105, -.74 + k.uniform(-.03, .03), .74 + k.uniform(-.03, .03), -.02, .075, dark_wood(), .015)
        o.location += p
        o.rotation_euler = (0, 0, math.atan2(d.y, d.x) + k.uniform(-.02, .02))
        for y in (-.42, .42):
            for e in (-.055, .055):
                q = p + side * (y + e)
                box(q.x - .02, q.x + .02, q.y - .02, q.y + .02, .07, .1, iron(), .004)
    steps = max(2, int((s1 - s0) / (.1 if path.curved else 50)) + 1)
    for y in (-.42, .42):
        for (w, z0, z1, m) in ((.055, .075, .092, rust), (.016, .09, .135, rust), (.03, .13, RAIL, head)):
            verts, faces = [], []
            for i in range(steps):
                p, d, side = frame(s0 + (s1 - s0) * i / (steps - 1))
                for dy, z in ((-w, z0), (w, z0), (w, z1), (-w, z1)):
                    q = p + side * (y + dy)
                    verts.append((q.x, q.y, z))
                if i:
                    b = 4 * i
                    faces += [(b - 4 + j, b - 4 + (j + 1) % 4, b + (j + 1) % 4, b + j) for j in range(4)]
            me = bpy.data.meshes.new("rail")
            me.from_pydata(verts, [], faces)
            o = bpy.data.objects.new("rail", me)
            bpy.context.collection.objects.link(o)
            finish(o, m, .004 if not path.curved else 0)
    total, pile = int(density * (s1 - s0)), Pile()
    for i in range(total):
        s, y = rnd.uniform(s0, s1), rnd.gauss(0, .47)
        if abs(y) > 1.05:
            continue
        p, d, side = frame(s)
        q = p + side * y
        lift = .045 * max(0, 1 - max(0, abs(y) - .55) / .4)
        size = rnd.uniform(.03, .062)
        turn = random.Random(i)
        pile.add(rnd.choice(rocks), (q.x, q.y, lift - .02), size, turn)
    pile.build()


class Straight:
    curved = False

    def __init__(self, a, b):
        self.s0, self.s1 = a, b

    def __call__(self, s):
        return s, 0.0


# A railway switch. The siding leaves the main line on an arc, climbs, and levels off on a second arc.
SWITCH_TOE, SWITCH_R, SWITCH_MAX = .45, 2.2, math.radians(78)


def switch_length(rise):
    """How far along the main line the siding needs to climb `rise` units of ground."""
    arc = SWITCH_R * (1 - math.cos(SWITCH_MAX))
    return SWITCH_TOE + 2 * SWITCH_R * math.sin(SWITCH_MAX) + (rise - 2 * arc) / math.tan(SWITCH_MAX)


def siding_route(rise, before=1.0, after=1.5):
    """Centre line of the siding as points and unit normals."""
    arc = SWITCH_R * (1 - math.cos(SWITCH_MAX))
    mid = (rise - 2 * arc) / math.sin(SWITCH_MAX)
    bend = SWITCH_R * SWITCH_MAX
    step = .01
    s = np.arange(-before - SWITCH_TOE, 2 * bend + mid + after, step)
    turn = np.interp(s, [0, bend, bend + mid, 2 * bend + mid], [0, SWITCH_MAX, SWITCH_MAX, 0])
    x = np.cumsum(np.cos(turn)) * step - before - step
    y = np.cumsum(np.sin(turn)) * step
    return np.stack([x, y], 1), np.stack([-np.sin(turn), np.cos(turn)], 1), turn


def rail(points, taper=0.0, thin=.25):
    """One rail along (x, y) points, ground to a blade over the first `taper` units."""
    pts = np.asarray(points, float)
    if len(pts) > 60:
        pts = pts[np.unique(np.linspace(0, len(pts) - 1, len(pts) // 4).astype(int))]
    d = np.gradient(pts, axis=0)
    d /= np.linalg.norm(d, axis=1)[:, None]
    side = np.stack([-d[:, 1], d[:, 0]], 1)
    along = np.concatenate([[0], np.cumsum(np.linalg.norm(np.diff(pts, axis=0), axis=1))])
    fit = np.interp(along, [0, taper], [thin, 1]) if taper else np.ones(len(pts))
    rust, head = mat("rust", "#6b3f28", .6, .6, bump=.2, scale=30, vary=.3), mat("railhead", "#d5d8dc", 1, .18)
    for w, z0, z1, m in ((.055, .075, .092, rust), (.016, .09, .135, rust), (.03, .13, RAIL, head)):
        verts, faces = [], []
        for i, (p, n) in enumerate(zip(pts, side)):
            for dy, z in ((-w, z0), (w, z0), (w, z1), (-w, z1)):
                q = p + n * dy * fit[i]
                verts.append((q[0], q[1], z))
            if i:
                b = 4 * i
                faces += [(b - 4 + j, b - 4 + (j + 1) % 4, b + (j + 1) % 4, b + j) for j in range(4)]
        last = len(verts) - 4
        faces += [(3, 2, 1, 0), (last, last + 1, last + 2, last + 3)]
        me = bpy.data.meshes.new("rail")
        me.from_pydata(verts, [], faces)
        o = bpy.data.objects.new("rail", me)
        bpy.context.collection.objects.link(o)
        finish(o, m)


def tie(x, y0, y1, angle=0.0, origin=(0, 0), seats=(), seed=0):
    k = random.Random(seed)
    o = box(-.105, .105, y0 + k.uniform(-.03, .03), y1 + k.uniform(-.03, .03), -.02, .075, dark_wood(), .015)
    o.location += Vector((x + origin[0], origin[1], 0))
    if angle:
        mid = (y0 + y1) / 2
        o.location = Vector((x + origin[0] - math.sin(angle) * mid, origin[1] + math.cos(angle) * mid, .0275))
        o.rotation_euler = (0, 0, angle)
    for y in seats:                                 # steel plates under the rails
        box(x - .075, x + .075, y - .1, y + .1, .072, .082, iron(), .004)


def switch(rise, trunk_end):
    """Turnout for a siding that ends up `rise` units behind the main line."""
    g = .42
    pts, nrm, turn = siding_route(rise)
    near, far = pts - nrm * g, pts + nrm * g
    toe = int(np.argmin(np.abs(pts[:, 0] - SWITCH_TOE)))
    frog = toe + int(np.argmax(near[toe:, 1] >= g))
    fx, slope = near[frog, 0], turn[frog]
    straight = lambda x0, x1, y: np.stack([np.linspace(x0, x1, 40), np.full(40, y)], 1)
    # Stock rails run straight through; the two between them are the moving blades.
    rail(straight(-1, trunk_end, -g))
    rail(far)
    blade = straight(SWITCH_TOE, fx - .17, g)
    blade[:, 1] -= np.interp(blade[:, 0], [SWITCH_TOE, SWITCH_TOE + .8], [.1, 0])   # standing open
    rail(blade, .55)
    closed = near[toe:frog - 16].copy()
    closed[:, 1] += np.interp(np.arange(len(closed)) * .01, [0, .5], [.045, 0])     # tight to the stock rail
    rail(closed, .55)
    # Frog: a solid V where the rails cross, wings beside it, check rails opposite.
    rail(straight(fx + .05, trunk_end, g))
    rail(near[frog + 5:])
    c, s = math.cos(slope), math.sin(slope)
    me = bpy.data.meshes.new("frog")
    top = [(fx - .03, g - .02), (fx + .4, g - .03), (fx + .4, g + .03), (fx + .22, g + .05), (fx + .4 * c + .03 * s, g + .4 * s - .03 * c), (fx + .4 * c - .03 * s, g + .4 * s + .03 * c), (fx - .04, g + .02)]
    n = len(top)
    me.from_pydata([(x, y, .08) for x, y in top] + [(x, y, RAIL + .002) for x, y in top], [],
                   [tuple(range(n, 2 * n))] + [(i, (i + 1) % n, (i + 1) % n + n, i + n) for i in range(n)])
    o = bpy.data.objects.new("frog", me)
    bpy.context.collection.objects.link(o)
    finish(o, mat("railhead", "#d5d8dc", 1, .18), smooth=False)
    e = np.linspace(0, 1, 14)
    flare = .07 * np.clip((e - .7) / .3, 0, 1)
    rail(np.stack([fx - .17 + .1 * np.minimum(1, e * 4) + e * .42 * c, g + .02 + e * .42 * s + .1 * np.minimum(1, e * 4) * .6 + flare], 1))
    q = near[frog - 16]
    rail(np.stack([q[0] + (fx - .02 - q[0]) * np.minimum(1, e * 4) + e * .46, q[1] + (g - .12 - q[1]) * np.minimum(1, e * 4) - flare], 1))
    e = np.linspace(-1, 1, 22)
    bow = .06 * np.clip((np.abs(e) - .6) / .4, 0, 1)
    rail(np.stack([fx + .5 * e, -g + .105 + bow], 1))
    span = np.clip(frog + (e * 50).astype(int), 0, len(far) - 1)
    rail(far[span] - nrm[span] * (.105 + bow)[:, None])
    # Long shared ties under the switch, then each track on its own.
    gap, x, i = .42, -1.05, 0
    own = toe + int(np.argmax(pts[toe:, 1] > 1.75))
    while x < trunk_end:
        k = int(np.argmin(np.abs(far[:, 0] - x) + (far[:, 1] > 3) * 9))
        reach = far[k, 1] + .32 if SWITCH_TOE < x < pts[own, 0] - .1 else .74
        head = abs(x - SWITCH_TOE - .1) < gap       # the pair that carries the switch stand
        tie(x, -.74, 1.55 if head else min(reach, 2.35), seats=(-g, g), seed=i)
        x, i = x + gap, i + 1
    for j in range(own, len(pts), 46):
        tie(0, -.74, .74, turn[j], pts[j], seed=j)
    # Stretcher bars, throw rod and stand
    t = SWITCH_TOE
    for dx in (.07, .5):
        box(t + dx, t + dx + .05, -g + .03, g - .06, .085, .105, steel(), .004)
    box(t + .07, t + .12, g - .1, 1.3, .08, .1, steel(), .004)
    y = 1.32
    box(t - .12, t + .32, y - .16, y + .16, .075, .12, iron(), .012)
    box(t, t + .2, y - .1, y + .1, .12, .34, black(), .02)
    rod((t + .1, y, .3), (t + .1, y, 1.32), .028, black())
    disc = mat("target", "#d3261b", 0, .3, .8)
    cyl(.19, .02, (t + .1, y - .02, 1.22), "Y", disc, .004, 40)
    cyl(.095, .024, (t + .1, y - .022, 1.22), "Y", cream(), .004, 32)
    ball(.05, (t + .1, y, 1.45), brass())
    rod((t + .16, y - .1, .26), (t + .62, y - .16, .52), .024, steel())
    ball(.062, (t + .64, y - .163, .53), disc)
    # A full bed of ballast, so the plain track drawn beneath never shows through
    rnd, rocks, pile = random.Random(9), stones(8), Pile()
    bed = mat("bed", "#7d7067", 0, 1, bump=.8, scale=30, vary=.3)
    box(-1, trunk_end, -.8, .8, -.03, .004, bed, 0)
    ribbon = np.concatenate([pts[toe::12] - nrm[toe::12] * .78, (pts[toe::12] + nrm[toe::12] * .78)[::-1]])
    m, half = len(ribbon), len(ribbon) // 2
    me = bpy.data.meshes.new("bed")
    me.from_pydata([(px, py, .003) for px, py in ribbon], [], [(a, a + 1, m - 2 - a, m - 1 - a) for a in range(half - 1)])
    o = bpy.data.objects.new("bed", me)
    bpy.context.collection.objects.link(o)
    finish(o, bed, smooth=False)
    for a in range(int(1000 * (trunk_end + 1 + len(pts) * .01))):
        v_ = rnd.gauss(0, .5)
        if abs(v_) > 1.05:
            continue
        if rnd.random() < (trunk_end + 1) / (trunk_end + 1 + len(pts) * .01):
            px, py = rnd.uniform(-1, trunk_end), v_
        else:
            r = rnd.randrange(toe, len(pts))
            px, py = pts[r] + nrm[r] * v_
        lift = .045 * max(0, 1 - max(0, abs(v_) - .55) / .4) - .02
        pile.add(rnd.choice(rocks), (px, py, lift), rnd.uniform(.025, .06), random.Random(a))
    pile.build()


# ---- lineside -------------------------------------------------------------
def semaphore(clear):
    """Signal at x=0: red arm level for stop, green arm dropped for clear."""
    g = group("signal")
    box(-.16, .16, -.16, .16, 0, .12, mat("concrete", "#a59a8a", 0, .9, bump=.4), .02, g)
    post = mat("post", "#ece2cc", 0, .4, .4, bump=.05)
    cyl(.05, 2.25, (0, 0, 1.2), "Z", post, 0, 24, g, r2=.038)
    cyl(.056, .5, (0, 0, .36), "Z", black(), 0, 24, g)
    lathe([(.07, 0), (.03, .03), (.03, .06), (.06, .11), (.03, .17), (0, .24)], (0, 0, 2.32), gold(), g)
    for i in range(7):                              # ladder
        rod((.1, .02, .3 + i * .23), (.22, .02, .3 + i * .23), .01, iron(), g)
    for x in (.1, .22):
        rod((x, .02, .1), (x, .02, 1.85), .012, iron(), g)
    arm = group("arm", (0, -.09, 2.0))
    arm.parent = g
    arm.rotation_euler = (0, math.radians(48 if clear else 0), 0)
    c = mat("armgreen", "#159a4b", 0, .3, .8) if clear else mat("armred", "#d3261b", 0, .3, .8)
    prism([(.05, -.1), (.98, -.13), (.9, 0), (.98, .13), (.05, .1)], -.018, .018, c, .006, arm)
    prism([(.68, -.121), (.8, -.125), (.8, .125), (.68, .121)], -.022, .022, cream(), .002, arm)
    cyl(.17, .05, (-.02, .02, 0), "Y", black(), .012, 32, arm)
    lit = mat("lampgreen", "#22e070", glow=1.8) if clear else mat("lampred", "#ff3a20", glow=1.8)
    ball(.105, (-.02, -.015, 0), lit, (1, .5, 1), arm)
    ring(.12, .02, (-.02, -.02, 0), "Y", brass(), arm)
    return g


def buffer_stop(d):
    """The end of a line: rails, gravel and a timber bumper. Trains arrive from the left (d=1) or the right (d=-1)."""
    rnd, red = random.Random(11), mat("bufferred", "#c2281c", 0, .42, .4, bump=.12, scale=26)
    white = mat("bufferwhite", "#f0e4ca", 0, .45, .3, bump=.12, scale=26)

    def bx(x0, x1, *rest, **kw):
        return box(min(d * x0, d * x1), max(d * x0, d * x1), *rest, **kw)

    for y in (-.42, .42):
        rail([(d * x, y) for x in ((-3, -2, -1, 0, 1.02) if d > 0 else (1.02, 0, -1, -2, -3))])
    for i in range(9):                              # ties: the last few carry the bumper
        x = .95 - .5 * i
        o = bx(x - .105, x + .105, -.74 + rnd.uniform(-.03, .03), .74 + rnd.uniform(-.03, .03), -.02, .075, dark_wood(), .015)
        o.rotation_euler = (0, 0, rnd.uniform(-.02, .02))
        for y in (-.42, .42):
            for s in (-.055, .055):
                bx(x - .02, x + .02, y + s - .02, y + s + .02, .07, .1, iron(), .004)
    timber = mat("timber", "#75492a", 0, .65, bump=.45, scale=8, vary=.4, stretch=(9, 9, 1))
    for y in (-.42, .42):
        bx(.2, .44, y - .12, y + .12, .15, 1.09, timber, .016)      # a post on each rail
        bx(.17, .47, y - .15, y + .15, .13, .19, iron(), .01)
        bx(.17, .47, y - .15, y + .15, 1.08, 1.13, iron(), .012)
        bx(.185, .455, y - .135, y + .135, .42, .47, iron(), .008)
        # The brace behind it, down to an iron shoe on the last tie
        brace = prism([(d * .42, .93), (d * .42, .70), (d * .90, .16), (d * 1.08, .16)], y - .085, y + .085, timber, .012)
        bx(.86, 1.12, y - .12, y + .12, .12, .2, iron(), .01)
        for x, z in ((.32, .3), (.32, .9), (.54, .68), (.9, .27)):
            cyl(.026, .03, (d * x, y - (.12 if x < .5 else .085) - .005, z), "Y", iron(), .006, 6)
    for k in range(5):                              # the beam a runaway train would meet
        y0 = -.8 + .32 * k
        bx(-.03, .2, y0, y0 + .321, .42, .8, red if k % 2 == 0 else white, .016 if k in (0, 4) else .003)
    for y in (-.42, .42):                           # sprung iron buffers
        cyl(.055, .14, (d * -.09, y, .59), "X", iron(), .008, 24)
        cyl(.135, .04, (d * -.17, y, .59), "X", black(), .014, 32)
    # A red lantern on a crossbar between the posts
    bx(.27, .37, -.5, .5, 1.12, 1.18, iron(), .01)
    cyl(.1, .05, (d * .32, 0, 1.2), "Z", black(), .01, 24)
    cyl(.078, .17, (d * .32, 0, 1.31), "Z", mat("lampred", "#ff3a20", glow=1.8), .02, 24)
    for a in range(4):
        t = math.pi / 4 + a * math.pi / 2
        rod((d * .32 + .09 * math.cos(t), .09 * math.sin(t), 1.21), (d * .32 + .09 * math.cos(t), .09 * math.sin(t), 1.41), .009, brass())
    lathe([(.115, 0), (.1, .03), (.045, .1), (.04, .13), (0, .14)], (d * .32, 0, 1.4), black())
    ring(.045, .01, (d * .32, 0, 1.57), "Y", brass())
    rocks, pile = stones(8), Pile()
    for i in range(6200):
        x, y = rnd.uniform(-3, 2), rnd.gauss(0, .5)
        # Past the last tie the gravel rounds off and thins out
        over = max(0, x - .95) / .5
        if abs(y) > 1.05 * math.sqrt(max(0, 1 - over ** 2)) or rnd.random() < over * .55:
            continue
        lift = .045 * max(0, 1 - max(0, abs(y) - .55) / .4) * (1 - over) - .02
        pile.add(rnd.choice(rocks), (d * x, y, lift), rnd.uniform(.025, .06), rnd)
    pile.build()


def cactus(h=1.0, seed=0, parent=None, loc=(0, 0, 0)):
    """Ribbed saguaro."""
    g = group("cactus", loc)
    g.scale = (h, h, h)
    if parent:
        g.parent = parent
    rnd = random.Random(seed)
    green = mat("cactus", "#4f7d3a", 0, .6, bump=.2, scale=25, vary=.25, sss=.05)

    def limb(points, r):
        ribs, rows = 13, []
        for i, p in enumerate(points):
            q = points[min(i + 1, len(points) - 1)]
            o = points[max(i - 1, 0)]
            d = (Vector(q) - Vector(o)).normalized()
            u = d.cross(Vector((0, 1, 0))).normalized()
            v = d.cross(u)
            t = i / (len(points) - 1)
            rad = r * (.86 + .14 * math.sin(t * 3)) * math.sqrt(max(0.0, 1 - max(0, (t - .86) / .14) ** 2))
            rows.append([Vector(p) + (u * math.cos(a) + v * math.sin(a)) * rad * (1 + .13 * math.cos(a * ribs))
                         for a in np.linspace(0, 2 * math.pi, ribs * 6, endpoint=False)])
        k = len(rows[0])
        verts = [tuple(v) for row in rows for v in row]
        faces = [(i * k + j, i * k + (j + 1) % k, (i + 1) * k + (j + 1) % k, (i + 1) * k + j)
                 for i in range(len(rows) - 1) for j in range(k)]
        me = bpy.data.meshes.new("limb")
        me.from_pydata(verts, [], faces)
        o = bpy.data.objects.new("limb", me)
        bpy.context.collection.objects.link(o)
        finish(o, green, parent=g)

    limb([(0, 0, 2.2 * t) for t in np.linspace(0, 1, 24)], .19)
    for s in (-1, 1):
        z, out, up = rnd.uniform(.7, 1.15), rnd.uniform(.42, .56), rnd.uniform(.6, .95)
        bend = [(s * .12, 0, z)] + [(s * (out - .22 * math.cos(a)), 0, z + .02 + .22 * (1 - math.cos(a)) * .0 + .22 * math.sin(a) * .9)
                                     for a in np.linspace(.6, math.pi / 2, 5)]
        x, _, zz = bend[-1]
        limb(bend + [(x, 0, zz + up * t) for t in np.linspace(.08, 1, 14)], .115)
    for i in range(3):
        a = rnd.uniform(0, 6)
        ball(.05, (.1 * math.cos(a), .1 * math.sin(a), 2.17), mat("bloom", "#f3d9ea", 0, .6), parent=g)
    return g


def agave(size=.5, seed=0, loc=(0, 0, 0), color="#6f9a7a"):
    g, rnd = group("agave", loc), random.Random(seed)
    m = mat("agave" + color, color, 0, .5, vary=.15, scale=5)
    for i in range(34):
        a, lift = i * 2.39996, .25 + 1.15 * i / 34
        L = size * rnd.uniform(.85, 1.1) * (1 - .25 * i / 34)
        d, side = Vector((math.cos(a) * math.cos(lift), math.sin(a) * math.cos(lift), math.sin(lift))), Vector((-math.sin(a), math.cos(a), 0))
        up = side.cross(d) * -1
        verts, faces = [], []
        for j, t in enumerate(np.linspace(0, 1, 7)):
            c, w = d * L * t + Vector((0, 0, L * .18 * math.sin(t * 2.6))), size * .13 * (1 - t ** 2.2) * (.7 + t)
            verts += [tuple(c - side * w + up * w * .4), tuple(c), tuple(c + side * w + up * w * .4)]
            if j:
                b = 3 * j
                faces += [(b - 3, b - 2, b + 1, b), (b - 2, b - 1, b + 2, b + 1)]
        me = bpy.data.meshes.new("leaf")
        me.from_pydata(verts, [], faces)
        o = bpy.data.objects.new("leaf", me)
        bpy.context.collection.objects.link(o)
        finish(o, m, parent=g)
    return g


def boulder(size, loc, seed=0, color="#b0714c"):
    bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=5, radius=size, location=loc)
    o, rnd = bpy.context.object, random.Random(seed)
    planes = [(Vector((rnd.gauss(0, 1), rnd.gauss(0, 1), rnd.gauss(0, .8))).normalized(), rnd.uniform(.62, .9) * size) for _ in range(16)]
    for v in o.data.vertices:
        for n, d in planes:
            k = v.co.dot(n)
            if k > d:
                v.co -= n * (k - d) * .92
        v.co.z *= .75
    return finish(o, mat("boulder" + color, color, 0, .9, bump=.7, scale=4 / size, vary=.3))


def tuft(size, loc, rnd, color="#a79a4e"):
    m = mat("grass" + color, color, 0, .8)
    verts, faces = [], []
    for i in range(26):
        a, lean, L = rnd.uniform(0, 6.28), rnd.uniform(.1, .7), size * rnd.uniform(.6, 1.1)
        d, s = Vector((math.cos(a) * lean, math.sin(a) * lean, 1)).normalized(), Vector((-math.sin(a), math.cos(a), 0)) * size * .03
        b = Vector((rnd.gauss(0, size * .1), rnd.gauss(0, size * .1), 0))
        k = len(verts)
        verts += [tuple(b - s), tuple(b + s), tuple(b + d * L + Vector((d.x, d.y, 0)) * L * .3)]
        faces.append((k, k + 1, k + 2))
    me = bpy.data.meshes.new("tuft")
    me.from_pydata(verts, [], faces)
    o = bpy.data.objects.new("tuft", me)
    bpy.context.collection.objects.link(o)
    o.location = loc
    return finish(o, m, smooth=False)


def water_tower():
    g = group("tower")
    w = wood()
    for x in (-.5, .5):
        for y in (-.5, .5):
            rod((x * 1.15, y * 1.15, 0), (x * .85, y * .85, 1.5), .055, dark_wood(), g)
    for z in (.5, 1.1):
        for y in (-.5, .5):
            rod((-.52, y, z), (.52, y, z), .03, dark_wood(), g)
    rod((-.55, -.55, .1), (.45, -.45, 1.4), .025, iron(), g)
    rod((.55, -.55, .1), (-.45, -.45, 1.4), .025, iron(), g)
    box(-.72, .72, -.72, .72, 1.5, 1.6, dark_wood(), .02, g)
    for i in range(28):
        a = 2 * math.pi * i / 28
        o = box(-.075, .075, -.03, .03, 1.6, 2.75, w, .012, g)
        o.location.x, o.location.y = .64 * math.cos(a), .64 * math.sin(a)
        o.rotation_euler = (0, 0, a + math.pi / 2)
    for z in (1.75, 2.15, 2.55):
        ring(.68, .02, (0, 0, z), "Z", iron(), g)
    cyl(.8, .55, (0, 0, 3.02), "Z", mat("roofred", "#9c3423", .2, .5, .2, bump=.2), .01, 28, g, r2=.03)
    ball(.06, (0, 0, 3.32), brass(), parent=g)
    rod((0, -.6, 1.75), (0, -1.15, 1.35), .06, iron(), g)
    return g


def depot():
    """Small adobe station with a tiled roof and lit windows."""
    g = group("depot")
    adobe = mat("adobe", "#e3a566", 0, .9, bump=.35, scale=6, vary=.1)
    box(-1.7, 1.7, -.95, .75, 0, .16, mat("platform", "#a98d6c", 0, .8, bump=.3), .02, g)
    wall = finish(box(-1.4, 1.4, -.45, .65, .16, 1.5, adobe, 0, g), adobe, smooth=False, parent=g)
    glass = mat("window", "#ffb640", glow=1.3)
    holes = []
    for x in (-1.0, 1.0, -.45, .45):
        arch = [(x - .16, .65), (x + .16, .65), (x + .16, 1.02)] + [(x + .16 * math.cos(t), 1.02 + .14 * math.sin(t)) for t in np.linspace(.2, 2.94, 7)] + [(x - .16, 1.02)]
        holes.append(prism(arch, -.6, -.36, adobe))
        holes[-1].parent = g
        box(x - .16, x + .16, -.38, -.36, .65, 1.2, glass, 0, g)
        box(x - .012, x + .012, -.4, -.37, .65, 1.2, dark_wood(), 0, g)
        box(x - .16, x + .16, -.4, -.37, .9, .925, dark_wood(), 0, g)
    door = [(-.17, .16), (.17, .16), (.17, 1.05)] + [(.17 * math.cos(t), 1.05 + .15 * math.sin(t)) for t in np.linspace(.2, 2.94, 7)] + [(-.17, 1.05)]
    holes.append(prism(door, -.6, -.38, adobe))
    holes[-1].parent = g
    box(-.17, .17, -.4, -.37, .16, 1.2, mat("door", "#1d7a78", 0, .5, .3), 0, g)
    cut(wall, holes)
    tile_ = mat("rooftile", "#b9492c", 0, .7, bump=.15, vary=.25, scale=3)
    for side in (-1, 1):
        for i in range(27):
            x = -1.56 + .12 * i
            rod((x, .1, 2.02), (x, .1 + side * .92, 1.42), .068, tile_, g)
    rod((-1.62, .1, 2.06), (1.62, .1, 2.06), .075, tile_, g)
    gable = [(-.42, 1.45), (.62, 1.45), (.1, 1.95)]
    for x in (-1.36, 1.3):
        o = prism(gable, 0, .06, adobe)
        o.rotation_euler, o.location, o.parent = (0, 0, math.pi / 2), (x + .06, 0, 0), g
    for x in (-1.5, -.75, .75, 1.5):
        rod((x, -.82, .16), (x, -.72, 1.42), .04, dark_wood(), g)
    return g


# ---- scene set-up ---------------------------------------------------------
def reset(samples=96, transparent=True):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    _mats.clear()
    sc = bpy.context.scene
    sc.render.engine = "CYCLES"
    prefs = bpy.context.preferences.addons["cycles"].preferences
    for kind in ("OPTIX", "CUDA", "NONE"):
        try:
            prefs.compute_device_type = kind
            prefs.get_devices()
            if kind != "NONE" and any(d.type == kind for d in prefs.devices):
                for d in prefs.devices:
                    d.use = d.type == kind
                sc.cycles.device = "GPU"
                break
        except TypeError:
            continue
    sc.cycles.samples, sc.cycles.use_denoising = samples, True
    sc.cycles.denoiser = "OPENIMAGEDENOISE"
    sc.cycles.max_bounces = 6
    sc.render.film_transparent = transparent
    sc.render.image_settings.file_format = "PNG"
    sc.render.image_settings.color_mode = "RGBA"
    sc.view_settings.view_transform = "Standard"
    sc.view_settings.exposure = -.1
    return sc


def daylight(sun=2.3, sky=.62):
    sc = bpy.context.scene
    w = sc.world = bpy.data.worlds.new("w")
    w.use_nodes = True
    nt = w.node_tree
    tc, sep, ramp = (nt.nodes.new("ShaderNode" + n) for n in ("TexCoord", "SeparateXYZ", "ValToRGB"))
    mapr = nt.nodes.new("ShaderNodeMapRange")
    mapr.inputs[1].default_value = -1
    e = ramp.color_ramp.elements
    e[0].position, e[0].color = .0, rgb("#5a3d2a")
    e[1].position, e[1].color = 1, rgb("#6fa3d8")
    for p, c in ((.47, "#6b4a33"), (.53, "#ffe2b8"), (.7, "#cfe2f2")):
        e.new(p).color = rgb(c)
    nt.links.new(tc.outputs["Generated"], sep.inputs[0])
    nt.links.new(sep.outputs[2], mapr.inputs[0])
    nt.links.new(mapr.outputs[0], ramp.inputs[0])
    nt.links.new(ramp.outputs[0], nt.nodes["Background"].inputs[0])
    nt.nodes["Background"].inputs[1].default_value = sky
    L = bpy.data.lights.new("sun", "SUN")
    L.energy, L.angle, L.color = sun, math.radians(4), (1, .93, .82)
    o = bpy.data.objects.new("sun", L)
    sc.collection.objects.link(o)
    o.rotation_mode = "QUATERNION"
    o.rotation_quaternion = Vector((-.42, -.6, 1.05)).to_track_quat("Z", "Y")


def catcher():
    bpy.ops.mesh.primitive_plane_add(size=60, location=(0, 0, 0))
    bpy.context.object.is_shadow_catcher = True


def shoot(path, x0, x1, v0, v1, scale):
    """Render the window x0..x1, v0..v1 of the game view at `scale` pixels per unit."""
    sc = bpy.context.scene
    cam = bpy.data.cameras.new("c")
    cam.type, cam.ortho_scale, cam.clip_end = "ORTHO", max(x1 - x0, v1 - v0), 500
    o = bpy.data.objects.new("c", cam)
    sc.collection.objects.link(o)
    o.rotation_euler = (math.radians(60), 0, 0)
    up, back = Vector((0, .5, math.sqrt(3) / 2)), Vector((0, -math.sqrt(3) / 2, .5))
    o.location = Vector(((x0 + x1) / 2, 0, 0)) + up * (v0 + v1) / 2 + back * 60
    sc.camera = o
    sc.render.resolution_x, sc.render.resolution_y = round((x1 - x0) * scale), round((v1 - v0) * scale)
    sc.render.filepath = path
    bpy.ops.render.render(write_still=True)
