#!/usr/bin/env python3
"""按房间 JSON 在 Blender 里建场景并出图：几何全部来自 JSON，渲染不会把尺寸画漂。

跟 three.js 查看器和 AI 重绘的分工：
- 查看器：客户自己转着看、点家具看尺寸，秒开，但画面糙。
- AI 重绘：最好看，但重绘后尺寸只是「大体没漂」，没人能保证。
- 这个脚本：Cycles 光线追踪，墙、窗、柜体、过道跟 JSON 逐毫米对得上，
  代价是一次渲染几分钟，而且材质做多像取决于脚本里写了多少。

家具的占地、高度、格数、扇数都读 JSON；床品褶皱、书的颜色、窗外楼群
是软装示意，不在 JSON 里，别拿它们当交付承诺。

用法（一般别直接跑这个脚本，`run.py blender` 会自己找到 Blender 并先校验 JSON）：
    blender -b --factory-startup -noaudio --python blender/render_room.py -- \
        --room examples/north-bedroom/room.json --out out/blender.png
    可选：--view door|diag|south|home|axo  --width 1600  --samples 128
          --device auto|cpu|gpu  --blend out/room.blend

渲染设备默认 auto：有独显就用独显（OptiX/CUDA/HIP/Metal 依次试），
没有才退 CPU。第一版写死 CPU 是因为它生在一台没显卡的云机器上，
把那行原样搬到有独显的电脑上，等于白白慢十倍，而且没人会发现，
只会以为 Blender 本来就这么慢。EEVEE 在无头环境通常死在 libEGL，
所以不管什么设备都走 Cycles。
"""
import argparse, json, math, random, sys
from pathlib import Path

import bpy
from mathutils import Vector

argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument("--room", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--view", default="door", choices=["door", "diag", "south", "home", "axo"])
ap.add_argument("--width", type=int, default=1600)
ap.add_argument("--samples", type=int, default=128)
ap.add_argument("--blend", default="")
ap.add_argument("--seed", type=int, default=11)
ap.add_argument("--device", default="auto", choices=["auto", "cpu", "gpu"],
                help="auto 有独显用独显、没有退 CPU；gpu 找不到独显就报错，不悄悄变慢")
args = ap.parse_args(argv)

ROOM = json.loads(Path(args.room).read_text(encoding="utf-8"))
R = ROOM["room"]
W, D, H, T = R["width"], R["depth"], R.get("height", 2700), R.get("wall_thickness", 100)
rng = random.Random(args.seed)
m = lambda v: v / 1000.0

# JSON: x 西→东, y 南→北, 原点内墙西南角, mm。Blender: 米, 原点房间中心, 北=+Y, Z 朝上。
X = lambda x: m(x - W / 2)
Y = lambda y: m(y - D / 2)

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene

# ---------------------------------------------------------------- 材质
def hex_rgb(h):
    h = h.lstrip("#")
    c = [int(h[i:i + 2], 16) / 255 for i in (0, 2, 4)]
    return tuple(v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in c) + (1,)

def material(name, color, roughness=0.8, metallic=0.0, noise=0.0, noise_scale=8.0,
             bump=0.0, alpha=1.0, sheen=0.0):
    """Principled + 可选的噪声色差/凹凸。没有外链贴图，脚本搬到哪都能跑。"""
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    nt = mat.node_tree
    bsdf = nt.nodes["Principled BSDF"]
    base = hex_rgb(color) if isinstance(color, str) else color
    bsdf.inputs["Base Color"].default_value = base
    bsdf.inputs["Roughness"].default_value = roughness
    bsdf.inputs["Metallic"].default_value = metallic
    bsdf.inputs["Alpha"].default_value = alpha
    if sheen and "Sheen Weight" in bsdf.inputs:
        bsdf.inputs["Sheen Weight"].default_value = sheen
    if alpha < 1:   # 4.0 叫 blend_method，4.2 以后改名
        if hasattr(mat, "surface_render_method"): mat.surface_render_method = 'DITHERED'
        elif hasattr(mat, "blend_method"): mat.blend_method = 'BLEND'
    if noise or bump:
        coord = nt.nodes.new("ShaderNodeTexCoord")
        tex = nt.nodes.new("ShaderNodeTexNoise")
        tex.inputs["Scale"].default_value = noise_scale
        tex.inputs["Detail"].default_value = 5.0
        tex.inputs["Roughness"].default_value = 0.75
        nt.links.new(coord.outputs["Object"], tex.inputs["Vector"])
        if noise:
            ramp = nt.nodes.new("ShaderNodeValToRGB")
            dark = tuple(v * (1 - noise) for v in base[:3]) + (1,)
            lite = tuple(min(1.0, v * (1 + noise * 0.8) + noise * 0.03) for v in base[:3]) + (1,)
            ramp.color_ramp.elements[0].position, ramp.color_ramp.elements[0].color = 0.25, dark
            ramp.color_ramp.elements[1].position, ramp.color_ramp.elements[1].color = 0.75, lite
            nt.links.new(tex.outputs["Fac"], ramp.inputs["Fac"])
            nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
        if bump:
            b = nt.nodes.new("ShaderNodeBump")
            b.inputs["Strength"].default_value = bump
            b.inputs["Distance"].default_value = 0.02
            nt.links.new(tex.outputs["Fac"], b.inputs["Height"])
            nt.links.new(b.outputs["Normal"], bsdf.inputs["Normal"])
    return mat

def wood(name, color, dark, scale=3.0, roughness=0.55):
    """波纹 + 噪声扰动的木纹。纹理走物体坐标，盒子大小变了纹理密度不变。"""
    mat = bpy.data.materials.new(name); mat.use_nodes = True
    nt = mat.node_tree; bsdf = nt.nodes["Principled BSDF"]
    bsdf.inputs["Roughness"].default_value = roughness
    coord = nt.nodes.new("ShaderNodeTexCoord")
    mapping = nt.nodes.new("ShaderNodeMapping")
    mapping.inputs["Scale"].default_value = (1.0, 1.0, 1.0)
    noise = nt.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 2.2; noise.inputs["Detail"].default_value = 4.0
    mix = nt.nodes.new("ShaderNodeMix"); mix.data_type = 'VECTOR'
    mix.inputs["Factor"].default_value = 0.14
    wave = nt.nodes.new("ShaderNodeTexWave")
    wave.wave_type = 'BANDS'; wave.bands_direction = 'X'; wave.wave_profile = 'SIN'
    wave.inputs["Scale"].default_value = scale
    wave.inputs["Distortion"].default_value = 1.6
    wave.inputs["Detail"].default_value = 2.0
    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.38
    ramp.color_ramp.elements[0].color = hex_rgb(dark)
    ramp.color_ramp.elements[1].position = 0.62
    ramp.color_ramp.elements[1].color = hex_rgb(color)
    bump = nt.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = 0.12; bump.inputs["Distance"].default_value = 0.01
    L = nt.links.new
    L(coord.outputs["Object"], mapping.inputs["Vector"])
    L(mapping.outputs["Vector"], noise.inputs["Vector"])
    L(mapping.outputs["Vector"], mix.inputs["A"])
    L(noise.outputs["Color"], mix.inputs["B"])
    L(mix.outputs["Result"], wave.inputs["Vector"])
    L(wave.outputs["Fac"], ramp.inputs["Fac"])
    L(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    L(wave.outputs["Fac"], bump.inputs["Height"])
    L(bump.outputs["Normal"], bsdf.inputs["Normal"])
    return mat

style = ROOM.get("style", {})
MAT = {
    "wall": material("墙面", style.get("wall_color", "#f2ede4"), 0.95, noise=0.05, noise_scale=14, bump=0.05),
    "ceil": material("天花", "#fbf9f4", 0.98),
    "oak": wood("橡木", "#dbbb8e", "#c9a87a", scale=22.0),
    "oak_dark": wood("橡木深", "#c6a173", "#b28d60", scale=22.0),
    "cream": material("奶白柜体", "#efe7da", 0.45, noise=0.03, noise_scale=20),
    "walnut": wood("胡桃", "#87674a", "#63482f", scale=7.0),
    "stone": material("石材", "#f1ede6", 0.22, noise=0.08, noise_scale=6),
    "black": material("黑金属", "#26262a", 0.35, metallic=0.6),
    "bronze": material("古铜", "#6e5638", 0.32, metallic=0.85),
    "chrome": material("铬", "#c9ccd0", 0.15, metallic=1.0),
    "steel": material("不锈钢", "#b9bec4", 0.35, metallic=0.7),
    "white": material("白", "#f6f4ef", 0.5),
    "glass": None,   # 下面单独搭：Principled 的 Alpha 在 Cycles 里不等于透光
    "fluted": material("长虹玻璃", "#e3e9e7", 0.42, noise=0.06, noise_scale=40, bump=0.25, alpha=0.92),
    "sheet": material("床单", "#f3efe8", 0.95, noise=0.05, noise_scale=30, bump=0.18, sheen=0.4),
    "duvet": material("蓝灰被褥", "#7e94a9", 0.96, noise=0.09, noise_scale=18, bump=0.35, sheen=0.5),
    "pillow": material("枕头", "#faf8f4", 0.95, noise=0.04, noise_scale=30, bump=0.15, sheen=0.4),
    "chair": material("椅布", "#6c8198", 0.95, noise=0.08, noise_scale=26, bump=0.25, sheen=0.4),
    "gap": material("缝", "#3d2f20", 0.9),
}
def _glass():
    mat = bpy.data.materials.new("玻璃"); mat.use_nodes = True
    nt = mat.node_tree; nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    mix = nt.nodes.new("ShaderNodeMixShader"); mix.inputs["Fac"].default_value = 0.02
    tr = nt.nodes.new("ShaderNodeBsdfTransparent")
    tr.inputs["Color"].default_value = (0.92, 0.97, 1.0, 1)
    gl = nt.nodes.new("ShaderNodeBsdfGlossy")
    gl.inputs["Color"].default_value = (0.75, 0.85, 0.92, 1); gl.inputs["Roughness"].default_value = 0.06
    nt.links.new(tr.outputs[0], mix.inputs[1]); nt.links.new(gl.outputs[0], mix.inputs[2])
    nt.links.new(mix.outputs[0], out.inputs["Surface"]); return mat
MAT["glass"] = _glass()
BOOK_MATS = [material(f"书{i}", c, 0.85, noise=0.06, noise_scale=20)
             for i, c in enumerate(["#7a4a38", "#41566a", "#97805c", "#5d6d57",
                                    "#a39a8c", "#6b4f46", "#333e4c", "#c0b096", "#8c3f3a", "#e3dccb"])]
PLANK_MATS = [wood(f"地板{i}", c, d, scale=14.0, roughness=0.5) for i, (c, d) in enumerate(
    [("#cfa87a", "#b9966a"), ("#c69e70", "#b08a5e"), ("#d6b183", "#c09a6d"), ("#c29a6c", "#ab8559")])]

# ---------------------------------------------------------------- 几何
groups = {}   # 视角要藏哪面墙，靠这个
def _finish(obj, mat, group="", bevel=0.0, smooth=False):
    if mat: obj.data.materials.append(mat)
    if bevel:
        mod = obj.modifiers.new("倒角", 'BEVEL')
        mod.width = bevel; mod.segments = 3; mod.limit_method = 'ANGLE'
        smooth = True
    if smooth:
        for p in obj.data.polygons: p.use_smooth = True
        if hasattr(obj.data, "use_auto_smooth"):
            obj.data.use_auto_smooth = True; obj.data.auto_smooth_angle = math.radians(45)
    if group: groups.setdefault(group, []).append(obj)
    return obj

def box(name, cx, cy, cz, sx, sy, sz, mat, group="", bevel=0.0, rot=(0, 0, 0)):
    bpy.ops.mesh.primitive_cube_add(location=(cx, cy, cz))
    o = bpy.context.object; o.name = name
    o.dimensions = (max(sx, 0.001), max(sy, 0.001), max(sz, 0.001))
    o.rotation_euler = rot
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    return _finish(o, mat, group, bevel=min(bevel, min(sx, sy, sz) * 0.45) if bevel else 0)

def box_mm(name, x, y, w, d, z0, h, mat, group="", bevel=0.0):
    """按 JSON 平面坐标放盒子：x,y,w,d 是占地，z0 起高，h 高，单位 mm。"""
    return box(name, X(x + w / 2), Y(y + d / 2), m(z0 + h / 2), m(w), m(d), m(h), mat, group, bevel)

def cyl(name, cx, cy, cz, r, h, mat, group="", rot=(0, 0, 0), verts=24):
    bpy.ops.mesh.primitive_cylinder_add(radius=r, depth=h, location=(cx, cy, cz), vertices=verts)
    o = bpy.context.object; o.name = name; o.rotation_euler = rot
    return _finish(o, mat, group, smooth=True)

# 地板：一块块真板子，板宽 148、长向接缝错开，底下压一层深色当缝
if style.get("floor") == "tile":
    box_mm("地砖", 0, 0, W, D, -20, 20, MAT["stone"])
else:
    box_mm("地板缝底", -T, -T, W + 2 * T, D + 2 * T, -24, 10, MAT["gap"])
    pw = 148; x = 0; i = 0
    while x < W:
        w = min(pw, W - x)
        cuts = [0, D * (0.35 + 0.3 * rng.random()), D] if D > 1500 else [0, D]
        for a, b in zip(cuts, cuts[1:]):
            box_mm("地板", x + 1.5, a + 1.5, w - 3, b - a - 3, -14, 14, PLANK_MATS[(i + (a > 0)) % 4])
        x += pw; i += 1

# 墙：按门窗洞口分段，洞口下补窗台墙、上补上梁（跟查看器同一套逻辑）
wall_box = {"north": lambda a, b: (a, D, b - a, T), "south": lambda a, b: (a, -T, b - a, T),
            "west": lambda a, b: (-T, a, T, b - a), "east": lambda a, b: (W, a, T, b - a)}
for wall in ("north", "south", "east", "west"):
    length = W if wall in ("north", "south") else D
    holes = sorted((o["offset"], o["offset"] + o["width"])
                   for o in ROOM.get("openings", []) if o["wall"] == wall)
    cur = 0
    for a, b in holes + [(length, length)]:
        if a > cur: box_mm(f"{wall}墙", *wall_box[wall](cur, a), 0, H, MAT["wall"], wall)
        cur = max(cur, b)
for x, y in ((-T, -T), (W, -T), (-T, D), (W, D)):
    box_mm("墙角", x, y, T, T, 0, H, MAT["wall"],
           "south" if y < 0 else "north")

window_lights = []
for o in ROOM.get("openings", []):
    wall = o["wall"]; horiz = wall in ("north", "south")
    sill = o.get("sill", 900 if o["type"] == "window" else 0); h = o.get("height", 2100)
    bx, by, bw, bd = wall_box[wall](o["offset"], o["offset"] + o["width"])
    if sill > 0: box_mm("窗台墙", bx, by, bw, bd, 0, sill, MAT["wall"], wall)
    if sill + h < H: box_mm("上梁", bx, by, bw, bd, sill + h, H - sill - h, MAT["wall"], wall)

    def put(name, u, n, uw, nd, z0, zh, mat, bevel=0.0):
        if horiz: return box_mm(name, o["offset"] + u, by + n, uw, nd, z0, zh, mat, wall, bevel)
        return box_mm(name, bx + n, o["offset"] + u, nd, uw, z0, zh, mat, wall, bevel)

    if o["type"] == "window":
        f = 55
        for u, uw, z0, zh in ((0, o["width"], sill, f), (0, o["width"], sill + h - f, f),
                              (0, f, sill, h), (o["width"] - f, f, sill, h),
                              (o["width"] / 2 - 22, 44, sill, h)):
            put("窗框", u, T / 2 - 35, uw, 70, z0, zh, MAT["black"])
        put("窗执手", o["width"] / 2 + 30, T / 2 - 70, 18, 30, sill + 500, 150, MAT["chrome"])
        g = put("玻璃", f, T / 2 - 5, o["width"] - 2 * f, 10, sill + f, h - 2 * f, MAT["glass"])
        g.visible_shadow = False   # 玻璃挡住太阳，室内就全靠补光了
        put("窗台板", -40, -30 if wall == "north" else 0, o["width"] + 80, T + 30, sill - 28, 28, MAT["stone"])
        window_lights.append(o)
        # 窗外：楼群 + 绿树，只为让窗户不像一块灰板
        if wall == "north":
            for i in range(30):
                bw2, bh2, dist = rng.uniform(2.0, 4.5), rng.uniform(4, 11), rng.uniform(9, 20)
                grey = rng.choice(["#93a3b4", "#8596a8", "#a2adb6", "#8d99a6", "#ada294"])
                b = box("窗外楼", rng.uniform(-8, 8), Y(D) + dist, bh2 / 2 - 2.5,
                        bw2, bw2 * 0.7, bh2, material(f"楼{i}", grey, 0.9, noise=0.22, noise_scale=30))
                b.visible_shadow = False
            for i in range(46):
                bpy.ops.mesh.primitive_ico_sphere_add(subdivisions=2, radius=rng.uniform(0.35, 0.7),
                    location=(rng.uniform(-9, 9), Y(D) + rng.uniform(6, 9), rng.uniform(-1.9, -1.4)))
                t = bpy.context.object; t.name = "窗外树"; t.visible_shadow = False
                t.scale.z = 0.75
                _finish(t, material(f"树{i}", rng.choice(["#5c7350", "#6b8260", "#4e6647"]), 1.0,
                                    noise=0.3, noise_scale=9, bump=0.6), smooth=True)
    elif o["type"] == "sliding_door":
        p = o.get("panels", 2); active = o.get("active_panel", 0); pw2 = o["width"] / p
        put("推拉门上轨", 0, T / 2 - 65, o["width"], 130, h - 45, 45, MAT["bronze"])
        put("推拉门下轨", 0, T / 2 - 65, o["width"], 130, 0, 18, MAT["steel"])
        for i in range(p):
            lane = T * 0.55 if i == active else T * 0.18; f = 45; ph = h - 70
            for u, uw, z0, zh in ((6, f, 20, ph), (pw2 - f - 6, f, 20, ph),
                                  (6, pw2 - 12, 20, f), (6, pw2 - 12, 20 + ph - f, f),
                                  (6, pw2 - 12, 20 + ph * 0.32, 34)):
                put(f"推拉门框{i+1}", i * pw2 + u, lane - 18, uw, 36, z0, zh, MAT["bronze"])
            put(f"推拉门玻璃{i+1}", i * pw2 + f + 6, lane - 6, pw2 - 2 * f - 12, 12,
                20 + f, ph - 2 * f, MAT["fluted"])
            put("拉手", i * pw2 + (pw2 - 90 if i == active else 60), lane - 45, 22, 24, 950, 320, MAT["bronze"])
    else:   # 平开门，关着画
        put("门框", 0, T / 2 - 45, 40, 90, 0, h, MAT["white"])
        put("门框", o["width"] - 40, T / 2 - 45, 40, 90, 0, h, MAT["white"])
        put("门框", 0, T / 2 - 45, o["width"], 90, h - 40, 40, MAT["white"])
        put("门扇", 30, T / 2 - 22, o["width"] - 60, 44, 10, h - 50, MAT["oak"], bevel=0.006)
        put("门把手", o["width"] - 170, T / 2 - 70, 130, 22, 1000, 24, MAT["chrome"])

# 天花 + 吸顶灯
box_mm("天花", -T, -T, W + 2 * T, D + 2 * T, H, 100, MAT["ceil"], "ceiling")
cyl("吸顶灯底", 0, 0, m(H) - 0.015, 0.30, 0.03, MAT["bronze"], "ceiling")
lamp_mat = material("灯罩", "#fbf6ea", 0.6)
bsdf = lamp_mat.node_tree.nodes["Principled BSDF"]
for key, val in (("Emission Color", (1.0, 0.88, 0.70, 1)), ("Emission", (1.0, 0.88, 0.70, 1))):
    if key in bsdf.inputs: bsdf.inputs[key].default_value = val
if "Emission Strength" in bsdf.inputs: bsdf.inputs["Emission Strength"].default_value = 0.7
bpy.ops.mesh.primitive_uv_sphere_add(radius=0.285, location=(0, 0, m(H) - 0.02), segments=32, ring_count=16)
dome = bpy.context.object; dome.name = "吸顶灯"; dome.scale.z = 0.34
_finish(dome, lamp_mat, "ceiling", smooth=True)

# ---------------------------------------------------------------- 家具
def furniture(f):
    facing = f.get("facing", "south")
    horiz = facing in ("north", "south")
    L = f["width"] if horiz else f["depth"]
    Dep = f["depth"] if horiz else f["width"]
    z_base = f.get("elevation", 0); h = f.get("height", 750); det = f.get("detail", {})
    name = f.get("label", f["id"])

    def B(u, v, uw, vd, z0, zh, mat, bevel=0.0):
        """局部坐标：u 沿长边，v 从背面(0)到正面。JSON 里 facing 是正面朝哪。"""
        if facing == "south":   x, y, w, d = f["x"] + u, f["y"] + f["depth"] - v - vd, uw, vd
        elif facing == "north": x, y, w, d = f["x"] + u, f["y"] + v, uw, vd
        elif facing == "east":  x, y, w, d = f["x"] + v, f["y"] + u, vd, uw
        else:                   x, y, w, d = f["x"] + f["width"] - v - vd, f["y"] + u, vd, uw
        return box_mm(name, x, y, w, d, z_base + z0, zh, mat, bevel=bevel)

    def C(u, v, r, z0, zh, mat):
        o = B(u - r, v - r, 2 * r, 2 * r, z0, zh, mat)   # 先借盒子算位置，再换成圆柱
        loc = tuple(o.location); bpy.data.objects.remove(o, do_unlink=True)
        return cyl(name, loc[0], loc[1], loc[2], m(r), m(zh), mat)

    def cabinet(body, door, top=False):
        B(0, 0, L, Dep - 18, 0, h - (40 if top else 0), body)
        doors = det.get("doors", max(1, round(L / 600))); dr = det.get("drawers", 0); n = doors + dr
        for i in range(n):
            u, uw = i * L / n + 5, L / n - 10
            if dr and i >= doors:
                for k in range(3):
                    B(u, Dep - 18, uw, 18, 60 + k * (h - 140) / 3, (h - 140) / 3 - 8, door, 0.004)
                    B(u + uw / 2 - 70, Dep, 140, 16, 60 + (k + 1) * (h - 140) / 3 - 46, 14, MAT["bronze"])
            else:
                B(u, Dep - 18, uw, 18, 60, h - (100 if top else 70), door, 0.004)
                B(u + uw / 2 - 70, Dep, 140, 16, h - (110 if top else 90), 14, MAT["bronze"])
        B(0, Dep - 70, L, 50, 0, 60, MAT["black"])
        if top: B(-15, -10, L + 30, Dep + 25, h - 40, 40, MAT["stone"], 0.006)

    kind = f["kind"]
    if kind == "bed":
        B(0, 30, L, Dep - 30, 40, 210, MAT["oak_dark"], 0.008)          # 床架，底下留影缝
        for u in (30, L - 90):
            for v in (60, Dep - 90): C(u + 30, v + 30, 26, 0, 50, MAT["oak_dark"])
        B(0, 0, L, 70, 0, 980, MAT["oak"], 0.01)                          # 床头板
        for i in range(1, 3):                                             # 床头板分缝
            B(i * L / 3 - 3, 68, 6, 4, 120, 820, MAT["gap"])
        B(25, 75, L - 50, Dep - 100, 250, 200, MAT["sheet"], 0.055)       # 床垫
        duvet = B(5, Dep * 0.30, L - 10, Dep * 0.70 - 5, 330, 150, MAT["duvet"], 0.07)
        # 被子只在自己占地里起伏：细分 + 噪声置换，不许垂出床沿占过道
        sub = duvet.modifiers.new("细分", 'SUBSURF'); sub.levels = sub.render_levels = 3
        tex = bpy.data.textures.new("被褥褶", 'CLOUDS'); tex.noise_scale = 0.22; tex.noise_depth = 2
        dis = duvet.modifiers.new("褶皱", 'DISPLACE')
        dis.texture = tex; dis.strength = 0.028; dis.mid_level = 0.5; dis.direction = 'Z'
        B(15, Dep * 0.30, L - 30, 170, 452, 42, MAT["sheet"], 0.02)       # 翻折的被头
        pil = B(L * 0.15, 150, L * 0.70, 330, 445, 165, MAT["pillow"], 0.08)
        s = pil.modifiers.new("细分", 'SUBSURF'); s.levels = s.render_levels = 2
    elif kind in ("desk", "table"):
        B(-10, -10, L + 20, Dep + 20, h - 40, 40, MAT["oak"], 0.008)
        for u in (30, L - 90): B(u, 20, 60, Dep - 40, 0, h - 40, MAT["oak"])
        if L > 1800: B(L / 2 - 30, 20, 60, Dep - 40, 0, h - 40, MAT["oak"])
        B(90, 10, L - 180, 30, h - 190, 150, MAT["oak_dark"])             # 背板，挡线也挡影
    elif kind == "shelf":
        cols, rows = det.get("columns", 2), det.get("rows", 4)
        B(0, 0, 26, Dep, 0, h, MAT["oak"]); B(L - 26, 0, 26, Dep, 0, h, MAT["oak"])
        B(0, 0, L, 18, 0, h, MAT["oak_dark"])
        for c in range(1, cols): B(c * L / cols - 11, 0, 22, Dep, 0, h, MAT["oak"])
        for r in range(rows + 1): B(0, 0, L, Dep, min(r * h / rows, h - 26), 26, MAT["oak"])
        for c in range(cols):
            for r in range(rows):
                u, end = c * L / cols + 46, (c + 1) * L / cols - 56
                if rng.random() < 0.14:                                   # 一摞横放的
                    for k in range(rng.randint(2, 4)):
                        B(u + 20, Dep - 235, 230, 170, r * h / rows + 26 + k * 38, 34,
                          rng.choice(BOOK_MATS), 0.004)
                    u += 300
                while u < end - 30:
                    if rng.random() < 0.15: u += rng.uniform(60, 150); continue
                    bw, bh = rng.uniform(20, 48), h / rows * rng.uniform(0.52, 0.82)
                    B(u, Dep - 205 + rng.uniform(-12, 12), bw, 165, r * h / rows + 26, bh,
                      rng.choice(BOOK_MATS), 0.003)
                    u += bw + 4
    elif kind == "chair":
        B(15, Dep * 0.16, L - 30, Dep * 0.80, 435, 80, MAT["chair"], 0.035)
        B(15, 0, L - 30, 80, 470, h - 470, MAT["chair"], 0.035)
        for u, v in ((55, 70), (L - 55, 70), (55, Dep - 60), (L - 55, Dep - 60)):
            C(u, v, 16, 0, 450, MAT["black"])
    elif kind in ("counter", "island"): cabinet(MAT["walnut"], MAT["walnut"], True)
    elif kind == "upper_cabinet": cabinet(MAT["cream"], MAT["cream"])
    elif kind == "wardrobe": cabinet(MAT["cream"], MAT["cream"])
    elif kind in ("tv_stand", "vanity"): cabinet(MAT["oak"], MAT["oak"], kind == "vanity")
    elif kind == "fridge":
        B(0, 0, L, Dep, 0, h, MAT["steel"], 0.015)
        B(L / 2 - 4, Dep - 6, 8, 8, h * 0.32, h * 0.68, MAT["black"])
        B(0, Dep - 6, L, 8, h * 0.32, 8, MAT["black"])
        for s in (-1, 1): B(L / 2 + s * 60 - 9, Dep + 14, 18, 18, h * 0.45, 520, MAT["chrome"])
    elif kind == "sofa":
        B(0, 0, L, Dep, 60, 380, MAT["chair"], 0.04); B(0, 0, L, 210, 0, h, MAT["chair"], 0.04)
        for u in (0, L - 190): B(u, 0, 190, Dep, 0, 640, MAT["chair"], 0.04)
        for i in range(3): B(210 + i * (L - 420) / 3 + 8, 230, (L - 420) / 3 - 16, Dep - 260, 440, 120, MAT["chair"], 0.05)
    elif kind == "washer":
        B(0, 0, L, Dep, 0, h, MAT["white"], 0.012)
    elif kind in ("sink", "stove", "toilet", "shower"):
        B(0, 0, L, Dep, 0, h, MAT["steel"] if kind in ("sink", "stove") else MAT["white"], 0.01)
    else:
        B(0, 0, L, Dep, 0, h, MAT["oak"], 0.008)

for f in ROOM.get("furniture", []):
    furniture(f)

# ---------------------------------------------------------------- 光
world = bpy.data.worlds.new("World"); scene.world = world; world.use_nodes = True
bg = world.node_tree.nodes["Background"]
bg.inputs["Color"].default_value = (0.68, 0.78, 0.90, 1)
bg.inputs["Strength"].default_value = 0.75

def light(name, typ, loc, energy, color=(1, 1, 1), rot=(0, 0, 0), **kw):
    data = bpy.data.lights.new(name, typ); data.energy = energy; data.color = color
    for k, v in kw.items(): setattr(data, k, v)
    o = bpy.data.objects.new(name, data); o.location = loc; o.rotation_euler = rot
    scene.collection.objects.link(o); return o

def aim(obj, target):
    obj.rotation_euler = (Vector(target) - Vector(obj.location)).to_track_quat('-Z', 'Y').to_euler()

# 太阳从窗外斜进来；没窗就从北边高处打，免得整间房只剩补光
sun = light("太阳", 'SUN', (2.5, Y(D) + 6, 6.0), 5.0, (1.0, 0.92, 0.80), angle=math.radians(3.5))
aim(sun, (-0.3, -0.4, 0.2))
for o in window_lights:
    c = o["offset"] + o["width"] / 2; sill = o.get("sill", 900); wh = o.get("height", 2100)
    if o["wall"] == "north": loc, tgt = (X(c), Y(D) + 0.45, m(sill + wh / 2)), (X(c), 0, 0.7)
    elif o["wall"] == "south": loc, tgt = (X(c), Y(0) - 0.45, m(sill + wh / 2)), (X(c), 0, 0.7)
    elif o["wall"] == "west": loc, tgt = (X(0) - 0.45, Y(c), m(sill + wh / 2)), (0, Y(c), 0.7)
    else: loc, tgt = (X(W) + 0.45, Y(c), m(sill + wh / 2)), (0, Y(c), 0.7)
    a = light("窗光", 'AREA', loc, 55, (0.92, 0.96, 1.0), shape='RECTANGLE',
              size=m(o["width"]), size_y=m(wh))
    aim(a, tgt)
    a.visible_camera = False   # 面积光本身会被相机看见，不关就是窗外糊一块白板
    a.visible_glossy = False
light("室内补光", 'POINT', (0, Y(D * 0.35), m(H) - 0.35), 10, (1.0, 0.90, 0.78), shadow_soft_size=0.4)

# ---------------------------------------------------------------- 相机
VIEWS = {
    # 门口人眼：贴着南墙正中朝窗看，跟查看器截图同一个机位，方便三条路线叠着比
    "door": dict(loc=(0, Y(25), 1.85), tgt=(0, Y(D), 0.95), fov=75, hide=[]),
    "diag": dict(loc=(X(W * 0.75), Y(20), 1.82), tgt=(X(W * 0.40), Y(D), 0.88), fov=72, hide=[]),
    "south": dict(loc=(0, Y(D - 25), 1.85), tgt=(0, Y(0), 0.95), fov=75, hide=[]),
    "home": dict(loc=(X(W) + 2.6, Y(0) - 3.0, 3.2), tgt=(0, 0, 0.35), fov=42,
                 hide=["south", "east", "ceiling"]),
    # 俯视轴测（娃娃屋）：三视角里的布局图，跟查看器 ?view=axo 同机位同剖切，
    # 方便底图、渲染、AI 重绘三张叠着比。机位按房间跨度缩放，不是写死北卧室
    "axo": dict(loc=(max(m(W), m(D)) * 1.10, -max(m(W), m(D)) * 1.32, max(m(W), m(D)) * 1.94),
                tgt=(0, 0.1, 0), fov=36, hide=["south", "east", "ceiling"], ratio=3 / 4),
}
v = VIEWS[args.view]
for g in v["hide"]:
    for o in groups.get(g, []): o.hide_render = True; o.hide_viewport = True
cam_data = bpy.data.cameras.new("相机")
cam_data.sensor_fit = 'VERTICAL'
cam_data.angle = math.radians(v["fov"])
cam_data.clip_start = 0.03; cam_data.clip_end = 80
cam = bpy.data.objects.new("相机", cam_data); cam.location = v["loc"]
scene.collection.objects.link(cam); scene.camera = cam
aim(cam, v["tgt"])

# ---------------------------------------------------------------- 渲染
def pick_device(want):
    """选 Cycles 设备，并把实际用的那张卡打印出来。

    --factory-startup 下偏好设置是空的，界面里勾没勾独显都不算数，
    必须在这里自己枚举。顺序有讲究：NVIDIA 先 OptiX（快一截）再 CUDA，
    AMD 是 HIP，Apple 是 Metal，Intel 是 oneAPI。某个后端在这台机器上
    不存在时，赋值直接抛 TypeError，枚举是动态生成的，只能真试。
    """
    if want == "cpu":
        print("[render_room] device=CPU（--device cpu 指定的）")
        return 'CPU'
    prefs = bpy.context.preferences.addons['cycles'].preferences
    for backend in ('OPTIX', 'CUDA', 'HIP', 'METAL', 'ONEAPI'):
        try:
            prefs.compute_device_type = backend
        except TypeError:
            continue
        prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type != 'CPU']
        if not gpus:
            continue
        for d in prefs.devices:
            # CPU 和 GPU 一起上通常拖后腿，慢的那块分到的砖会让整张图等它
            d.use = d in gpus
        print(f"[render_room] device=GPU {backend}：{'、'.join(d.name for d in gpus)}")
        return 'GPU'
    if want == "gpu":
        sys.exit("[render_room] --device gpu，但 Cycles 没枚举到任何独显。"
                 "先查驱动是不是官方最新版（Windows 更新自带的驱动常缺 CUDA/OptiX），"
                 "笔记本还要确认 Blender 没被系统指定到核显。想先出图就用 --device auto。")
    print("[render_room] device=CPU（没枚举到独显；有独显却看到这行，先查官方驱动）")
    return 'CPU'

scene.render.engine = 'CYCLES'
scene.cycles.device = pick_device(args.device)
scene.cycles.samples = args.samples
# Debian/Ubuntu 的 blender 包没编降噪器（denoiser 枚举是空的），官方包才有。
# 没降噪就得把 samples 开到 256 以上，室内图才不噪；有降噪 128 就够。
try:   # 枚举是动态生成的，bl_rna 里看不到，只能真赋值试
    scene.cycles.denoiser = 'OPENIMAGEDENOISE'; scene.cycles.use_denoising = True
    print("[render_room] denoiser=OpenImageDenoise")
except TypeError:
    scene.cycles.use_denoising = False
    print("[render_room] denoiser=无（Debian/Ubuntu 系统包没编，换官方包或把 samples 开到 256+）")
# 小窗室内是 Cycles 最难啃的场景：光从一个小口进，采样大半浪费。
# 反弹砍到够用为止（漫反射 3 次以后室内几乎看不出区别），自适应采样让
# 已经干净的墙面提前停。没有显卡时这两项比什么都管用。
scene.cycles.max_bounces = 6
scene.cycles.diffuse_bounces = 3
scene.cycles.glossy_bounces = 3
scene.cycles.transmission_bounces = 2
scene.cycles.transparent_max_bounces = 4
scene.cycles.use_adaptive_sampling = True
scene.cycles.adaptive_threshold = 0.02
scene.cycles.sample_clamp_indirect = 4.0
scene.cycles.caustics_reflective = False
scene.cycles.caustics_refractive = False
scene.render.resolution_x = args.width
scene.render.resolution_y = round(args.width * v.get("ratio", 2 / 3))
scene.render.resolution_percentage = 100
scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Medium High Contrast'
scene.view_settings.exposure = 0.35
out = Path(args.out); out.parent.mkdir(parents=True, exist_ok=True)
scene.render.filepath = str(out)
scene.render.image_settings.file_format = 'PNG'
if args.blend:
    Path(args.blend).parent.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.save_as_mainfile(filepath=str(Path(args.blend).resolve()))
print(f"[render_room] {ROOM['name']} {W}x{D}x{H} view={args.view} "
      f"{scene.render.resolution_x}x{scene.render.resolution_y} samples={args.samples} "
      f"objects={len(bpy.data.objects)}")
bpy.ops.render.render(write_still=True)
print(f"[render_room] done -> {out}")
