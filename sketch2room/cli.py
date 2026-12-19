"""命令行：check / plan / 3d / prompts / build / new / tools。

所有产出命令先校验，校验不过就不产出。这不是洁癖：尺寸链差 50mm 的图
一旦发出去，客户会照着它讨论、甚至下单，错误就固化了。
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

from . import model
from .prompts import render_brief

ROOT = Path(__file__).resolve().parent.parent
THREE_CDN = ["https://cdn.jsdelivr.net/npm/three@0.160.0/build/three.module.js",
             "https://unpkg.com/three@0.160.0/build/three.module.js"]

TEMPLATE = {
    "schema_version": 1, "unit": "mm", "name": "房间名", "slug": "room",
    "source": {"kind": "photo", "note": "输入是什么：手绘草图照片/现场量尺/户型图。客户原照片不要提交进公开仓库"},
    "room": {"width": 3000, "depth": 3000, "height": 2700, "wall_thickness": 100,
             "assumed_fields": ["height", "wall_thickness"]},
    "style": {"floor": "oak", "wall_color": "#f2ede4", "description": "原木色地板，奶白墙"},
    "dimension_chains": [
        {"id": "width", "axis": "x", "label": "总宽", "total": 3000,
         "segments": [{"label": "改成原图上标的分段", "value": 3000}]},
        {"id": "depth", "axis": "y", "label": "进深", "total": 3000,
         "segments": [{"label": "改成原图上标的分段", "value": 3000}]}],
    "openings": [{"id": "door-south", "type": "door", "wall": "south", "offset": 200,
                  "width": 800, "sill": 0, "height": 2100, "label": "门"}],
    "furniture": [],
    "spaces": [],
    "open_questions": [{"id": "q-height", "question": "层高和墙厚？", "affects": [],
                        "assumed_value": "层高 2700，墙厚 100"}],
    "confirmation": {"status": "pending"},
    "notes": ["方案确认图，不替代工厂拆单图。施工前请现场复尺。"],
}


def _load_or_die(path, *, allow_errors=False):
    try:
        room = model.load(path)
    except model.RoomError as e:
        print(f"读不了：{e}", file=sys.stderr)
        raise SystemExit(2)
    rep = model.validate(room)
    if not rep.ok and not allow_errors:
        print(rep.render(f"{room.get('name', path)} 校验不通过，没有产出："), file=sys.stderr)
        raise SystemExit(1)
    return room, rep


def _out(args, room) -> Path:
    out = Path(args.output) if args.output else Path("out") / (room.get("slug") or "room")
    out.mkdir(parents=True, exist_ok=True)
    return out


def _gate(args, room):
    """--final 才走人工确认门。草图阶段出图随便出，但图上会标方案稿。"""
    if not getattr(args, "final", False):
        return True
    problems = model.confirmation_gate(room)
    if problems:
        print("不能出正式版：", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        raise SystemExit(1)
    return False


def cmd_check(args):
    room, rep = _load_or_die(args.room, allow_errors=True)
    print(rep.render(f"{room.get('name')}  {args.room}"))
    pending = [q for q in room.get("open_questions") or [] if not q.get("resolved")]
    if pending:
        print(f"\n待确认 {len(pending)} 条（拿平面图去问人，别自己拍板）：")
        for q in pending:
            print(f"  - {q['question']}（先按「{q.get('assumed_value', '推断值')}」画）")
    conf = (room.get("confirmation") or {}).get("status", "pending")
    print(f"\n人工确认：{conf}" + ("" if conf == "confirmed" else "（--final 会被拦下，草图随便出）"))
    return 0 if rep.ok else 1


def do_plan(args, room, rep, out):
    from .plan import Plan, write_dxf, write_png
    draft = _gate(args, room)
    slug = room.get("slug") or "room"
    pdf = out / f"{slug}-平面图.pdf"
    plan = Plan(room, rep, draft=draft, paper=getattr(args, "paper", "auto"))
    scale = plan.render(pdf)
    print(f"平面图  {pdf}（1:{scale}，{plan.paper}）")
    png = out / f"{slug}-平面图.png"
    if write_png(pdf, png):
        print(f"预览图  {png}（发给客户确认就发这张）")
    else:
        print("没装 PyMuPDF，跳过 PNG：pip install pymupdf", file=sys.stderr)
    if getattr(args, "social", False):
        spdf = out / f"{slug}-平面图-社交版.pdf"
        Plan(room, rep, social=True).render(spdf)
        spng = out / f"{slug}-平面图-社交版.png"
        if write_png(spdf, spng, dpi=144):
            spdf.unlink()
            print(f"社交版  {spng}（1:1 方图，只留真实尺寸，待确认和交底文本都删了）")
        else:
            print(f"社交版  {spdf}（没装 PyMuPDF，没转 PNG）", file=sys.stderr)
    dxf = out / f"{slug}-平面图.dxf"
    write_dxf(room, dxf)
    print(f"CAD     {dxf}（1:1 mm，分图层）")
    return pdf


def do_3d(args, room, rep, out):
    _gate(args, room)
    tpl = (ROOT / "viewer" / "viewer.html").read_text(encoding="utf-8")
    data = {k: v for k, v in room.items() if not k.startswith("_")}
    sources = list(THREE_CDN)
    if getattr(args, "offline", False):
        dest = out / "three.module.js"
        if not dest.exists():
            import urllib.request
            print(f"下载 three.js 到 {dest}（MIT 许可，文件头有声明）…")
            try:
                urllib.request.urlretrieve(THREE_CDN[0], dest)
            except Exception as e:
                print(f"下载失败（{e}）。3D 先按 CDN 版生成，联网时再跑一次 --offline，"
                      f"或者自己把 three.module.js 放到 {out}/", file=sys.stderr)
        if dest.exists():
            sources = ["./three.module.js"] + sources
    html = (tpl.replace("__TITLE__", f"{room['name']} · 装修后 3D 演示")
               .replace("__ROOM_JSON__", json.dumps(data, ensure_ascii=False))
               .replace("__THREE_SOURCES__", json.dumps(sources)))
    path = out / "index.html"
    path.write_text(html, encoding="utf-8")
    print(f"3D 演示 {path}")
    print(f"        本地看：python3 -m http.server 8000 --directory {out}  然后开 http://localhost:8000/")
    print("        file:// 双击打不开（ES module 被 CORS 拦），发客户请发 https 链接")
    return path


def do_prompts(args, room, rep, out):
    path = out / f"{room.get('slug') or 'room'}-效果图作业单.md"
    path.write_text(render_brief(room, style=getattr(args, "style", "") or ""), encoding="utf-8")
    print(f"效果图  {path}（底图视角、提示词、逐张数柜门的清单都在里面）")
    return path


def find_browser():
    """无头截图用的浏览器。Windows 和 Mac 的 Chrome/Edge 默认都不进 PATH，
    只 which 的话，自检会在装了浏览器的机器上报告没找到。"""
    import os
    for name in ("chromium", "google-chrome", "chrome", "msedge", "chromium-browser"):
        if shutil.which(name):
            return shutil.which(name)
    roots = [os.environ.get(v, "") for v in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")]
    guesses = [Path(r) / p for r in roots if r for p in (
        r"Google\Chrome\Application\chrome.exe",
        r"Microsoft\Edge\Application\msedge.exe")]
    guesses += [Path("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"),
                Path("/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge"),
                Path("/Applications/Chromium.app/Contents/MacOS/Chromium")]
    return next((str(p) for p in guesses if p.is_file()), None)


def cmd_blender(args):
    """Blender 渲染。先校验再渲染：直接跑 blender/render_room.py 会绕过
    尺寸链门槛，一张几何精确但数据错了的图，比不出图更危险。"""
    import subprocess

    from .blender import BlenderNotFound, find_blender, render_command
    room, rep = _load_or_die(args.room)
    print(rep.render(f"{room.get('name')}"))
    out = Path(args.out) if args.out else (
        Path("out") / (room.get("slug") or "room") / f"blender-{args.view}.png")
    try:
        blender = find_blender()
    except BlenderNotFound as e:
        if not args.dry_run:
            print(str(e), file=sys.stderr)
            return 1
        blender = Path("blender")
        print(f"（本机还没找到 Blender，下面这条命令先按 blender 写。{e}）")
    cmd = render_command(blender, Path(args.room).resolve(), out.resolve(),
                         view=args.view, width=args.width, samples=args.samples,
                         device=args.device, blend=args.blend, seed=args.seed)
    print(" ".join(f'"{c}"' if " " in c else c for c in cmd))
    if args.dry_run:
        return 0
    out.parent.mkdir(parents=True, exist_ok=True)
    # 不捕获输出：Cycles 的进度和 device= 那行要实时给人看，
    # 渲染慢的时候，那行是判断独显到底上没上的唯一证据。
    done = subprocess.run(cmd)
    if done.returncode or not out.is_file():
        print(f"渲染没成（退出码 {done.returncode}）。上面 Blender 自己打印的原因是真的，"
              f"常见处置看 docs/codex.md 的排坑表。", file=sys.stderr)
        return 1
    print(f"Blender 渲染 {out}")
    print("下一步：自己打开这张图看一遍再给人。渲染的几何来自 JSON 不会漂，"
          "但相机挡墙、光太暗、软装穿模这类事，退出码看不出来。")
    return 0


def cmd_tools(args):
    """环境自检。缺什么先装什么，不要带着缺失往下走。"""
    print(f"python  {sys.version.split()[0]}")
    missing = []
    for mod, why in [("reportlab", "画 PDF"), ("ezdxf", "写 DXF"), ("pymupdf", "PDF 转 PNG"), ("PIL", "效果图核对"), ("numpy", "效果图核对")]:
        try:
            __import__(mod)
            print(f"{mod:9} 有（{why}）")
        except ImportError:
            print(f"{mod:9} 缺（{why}）")
            missing.append(mod)
    try:
        from .plan import _register_fonts
        print(f"中文字体  {_register_fonts()}（STSong-Light 是 reportlab 内置兜底，不装字体也能出图）")
    except ImportError:
        # 自检是新机器上的第一条命令，依赖没装时它必须把缺什么说完，
        # 不能自己先崩在字体那一行
        print("中文字体  还查不了（reportlab 没装，装完依赖再跑一次自检）")
    print(f"浏览器    {find_browser() or '没找到（3D 截图需要，或者在自己浏览器里手动截图）'}")
    from .blender import BlenderNotFound, find_blender
    try:
        print(f"Blender   {find_blender()}")
    except BlenderNotFound as e:
        # Blender 只是三条线里的一条，缺它不该让自检整体失败
        print(f"Blender   没找到（平面图和 3D 不受影响）。{e}")
    if missing:
        print(f"\n装一下：pip install {' '.join(missing)}")
        return 1
    print("\n环境齐了。跑一遍例子：python3 run.py build examples/north-bedroom/room.json")
    return 0


def main(argv=None):
    p = argparse.ArgumentParser(prog="run.py", description="手绘草图/照片 → 平面图 + 3D + 效果图作业单")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("tools", help="环境自检")
    v = sub.add_parser("verify", help="效果图几何核对：底图硬装边缘还在不在原位")
    v.add_argument("base", help="3D 底图（或 Blender 渲染）")
    v.add_argument("render", help="AI 重绘效果图")
    v.add_argument("--overlay", default="", help="顺手出轮廓叠图到这个路径")
    n = sub.add_parser("new", help="写一份空白房间 JSON 模板")
    n.add_argument("path")
    b = sub.add_parser("blender", help="Blender Cycles 渲染（自己找 Blender，先校验 JSON）")
    b.add_argument("room", help="房间 JSON 路径")
    b.add_argument("--view", default="door", choices=["door", "diag", "south", "home", "axo"],
                   help="机位。三视角默认 door + south + axo")
    b.add_argument("--out", default="", help="出图路径（默认 out/<slug>/blender-<view>.png）")
    b.add_argument("--width", type=int, default=1600)
    b.add_argument("--samples", type=int, default=128)
    b.add_argument("--device", default="auto", choices=["auto", "cpu", "gpu"],
                   help="auto 有独显用独显、没有退 CPU")
    b.add_argument("--blend", default="", help="顺手把 .blend 场景存到这个路径")
    b.add_argument("--seed", type=int, default=11)
    b.add_argument("--dry-run", action="store_true", help="只校验并打印将要跑的命令，不真渲染")
    for name, help_ in [("check", "只校验：尺寸链对账、出界、重叠、待确认"),
                        ("plan", "平面图 PDF + PNG + DXF"),
                        ("3d", "交互 3D HTML"),
                        ("prompts", "效果图作业单"),
                        ("build", "三条线全出")]:
        s = sub.add_parser(name, help=help_)
        s.add_argument("room", help="房间 JSON 路径")
        s.add_argument("-o", "--output", help="输出目录（默认 out/<slug>）")
        s.add_argument("--final", action="store_true",
                       help="出正式版。需要人工确认过且待确认项已清，否则拒绝")
        s.add_argument("--offline", action="store_true", help="把 three.js 下载到输出目录，3D 可离线看")
        s.add_argument("--style", default="", help="效果图风格描述（默认用 JSON 里的）")
        s.add_argument("--paper", choices=["auto", "a4", "a3"], default="auto",
                       help="平面图纸张。默认单间房 A4、全屋或大户型 A3")
        s.add_argument("--social", action="store_true",
                       help="另外出一张社交版平面图：1:1 方图，保留真实尺寸，删待确认和交底文本")
    args = p.parse_args(argv)

    if args.cmd == "tools":
        return cmd_tools(args)
    if args.cmd == "blender":
        return cmd_blender(args)
    if args.cmd == "verify":
        from .verify import render_report, verify
        m = verify(args.base, args.render, overlay=args.overlay or None)
        print(render_report(m, args.base, args.render))
        return 0 if m["passed"] else 1
    if args.cmd == "new":
        path = Path(args.path)
        if path.exists():
            print(f"{path} 已经存在，不覆盖", file=sys.stderr)
            return 1
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(TEMPLATE, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(f"模板写好了：{path}\n照 docs/room-json.md 填，填完先跑 check。")
        return 0
    if args.cmd == "check":
        return cmd_check(args)

    room, rep = _load_or_die(args.room)
    print(rep.render(f"{room.get('name')}"))
    out = _out(args, room)
    if args.cmd in ("plan", "build"):
        do_plan(args, room, rep, out)
    if args.cmd in ("3d", "build"):
        do_3d(args, room, rep, out)
    if args.cmd in ("prompts", "build"):
        do_prompts(args, room, rep, out)
    pending = [q for q in room.get("open_questions") or [] if not q.get("resolved")]
    if pending and not args.final:
        print(f"\n还有 {len(pending)} 条待确认。下一步是把平面图 PNG 发给人看，"
              f"逐条问清了写回 JSON，再出 --final。")
    return 0
