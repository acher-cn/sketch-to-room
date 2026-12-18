"""房间 JSON -> 平面布置图（矢量 PDF + PNG + DXF）。

A3 横向，自动从 1:10/20/25/30/40/50 里挑能放下的最大比例，图上写明比例。
推断值在图上用红字标「待确认」，侧栏列尺寸对账和待确认清单——客户看图时
该知道哪些数是他给的、哪些是我们猜的。

字体：优先系统里的中文字体文件（或 SKETCH2ROOM_FONT 指定的），找不到就用
reportlab 内置的 STSong-Light CID 字体兜底，所以干净机器上不装字体也能出图。
CID 字体没有 ✓ 和 · 这些字形，图上文字避开它们。
"""
from __future__ import annotations

import os
from pathlib import Path

from .model import wall_segments

FONT_CANDIDATES = [
    os.environ.get("SKETCH2ROOM_FONT", ""),
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyh.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    os.path.expanduser("~/Library/Fonts/NotoSansCJKsc-Regular.otf"),
]
SCALES = (10, 20, 25, 30, 40, 50, 75, 100)


def _register_fonts():
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "CJK" in pdfmetrics.getRegisteredFontNames():
        return "CJK"
    for p in FONT_CANDIDATES:
        if p and Path(p).exists():
            try:
                pdfmetrics.registerFont(TTFont("CJK", p))
                return "CJK"
            except Exception:
                continue  # PostScript 轮廓的 TTC reportlab 读不了，试下一个
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    pdfmetrics.registerFontFamily("CJK", normal="STSong-Light", bold="STSong-Light")
    return "STSong-Light"


class Plan:
    def __init__(self, room, report, draft=True):
        from reportlab.lib.colors import HexColor, white
        self.room, self.report, self.draft = room, report, draft
        self.font = _register_fonts()
        c = lambda h: HexColor(h)  # noqa: E731
        self.INK, self.Z5, self.Z3, self.WHITE = c("#18181b"), c("#71717a"), c("#d4d4d8"), white
        self.WALL, self.FLOOR = c("#3f3f46"), c("#faf7f2")
        self.WOOD, self.WOOD2 = c("#e7d8c3"), c("#d9c3a5")
        self.LINEN, self.LINEN2 = c("#eef1f4"), c("#dbe2ea")
        self.ACC, self.BLUE, self.RED = c("#b45309"), c("#7d9bb3"), c("#b91c1c")
        self.CAB, self.CAB2, self.STONE = c("#cdb59a"), c("#b3946f"), c("#f0ede7")
        self.OVER = c("#a8a29e")  # 桌面/台面以上的（书架、吊柜）

        r = room["room"]
        self.W, self.D, self.t = r["width"], r["depth"], r.get("wall_thickness", 100)
        self.PW, self.PH = 420 * 72 / 25.4, 297 * 72 / 25.4  # A3 横向
        # 图幅分配：右侧 258pt 给侧栏，上下留标题和尺寸线
        avail_w, avail_h = self.PW - 258 - 120, self.PH - 210
        need_w, need_h = self.W + 1500, self.D + 1500  # 尺寸线和引出标注也要地方
        self.scale = next((s for s in SCALES
                           if need_w * (72 / 25.4) / s <= avail_w and need_h * (72 / 25.4) / s <= avail_h),
                          SCALES[-1])
        self.S = (72 / 25.4) / self.scale
        self.OX = 70 + (avail_w - self.W * self.S) / 2
        self.OY = 120 + (avail_h - self.D * self.S) / 2

    # 坐标：JSON 里 x 西->东、y 南->北，单位 mm；PDF y 向上，正好同向
    def X(self, x):
        return self.OX + x * self.S

    def Y(self, y):
        return self.OY + y * self.S

    def rect(self, x, y, w, h, fill=None, stroke="ink", lw=.7, dash=None):
        c = self.c
        c.setLineWidth(lw)
        c.setDash(dash or [])
        if fill is not None:
            c.setFillColor(fill)
        if stroke is not None:
            c.setStrokeColor(self.INK if stroke == "ink" else stroke)
        c.rect(self.X(x), self.Y(y), w * self.S, h * self.S,
               stroke=1 if stroke is not None else 0, fill=1 if fill is not None else 0)
        c.setDash([])

    def line(self, x1, y1, x2, y2, col=None, lw=.6, dash=None):
        c = self.c
        c.setStrokeColor(col or self.INK)
        c.setLineWidth(lw)
        c.setDash(dash or [])
        c.line(self.X(x1), self.Y(y1), self.X(x2), self.Y(y2))
        c.setDash([])

    def text(self, x, y, s, size=9, col=None, align="c"):
        c = self.c
        c.setFillColor(col or self.INK)
        c.setFont(self.font, size)
        fn = {"c": c.drawCentredString, "l": c.drawString, "r": c.drawRightString}[align]
        fn(self.X(x), self.Y(y), s)

    def wrap(self, s, size, width_pt):
        from reportlab.pdfbase import pdfmetrics
        lines, cur = [], ""
        for ch in s:
            if pdfmetrics.stringWidth(cur + ch, self.font, size) > width_pt and cur:
                lines.append(cur)
                cur = ch
            else:
                cur += ch
        return lines + [cur] if cur else lines

    # ---------- 家具：局部坐标 u 沿长边、v 从背面(0)到正面(depth) ----------
    def local(self, f):
        x, y, w, d, facing = f["x"], f["y"], f["width"], f["depth"], f.get("facing", "south")
        L, Dep = (w, d) if facing in ("north", "south") else (d, w)

        def pt(u, v):
            return {"south": (x + u, y + d - v), "north": (x + u, y + v),
                    "east": (x + v, y + u), "west": (x + w - v, y + u)}[facing]

        def rect(u, v, uw, vd, **kw):
            (x1, y1), (x2, y2) = pt(u, v), pt(u + uw, v + vd)
            self.rect(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1), **kw)

        def line(u1, v1, u2, v2, **kw):
            (x1, y1), (x2, y2) = pt(u1, v1), pt(u2, v2)
            self.line(x1, y1, x2, y2, **kw)

        return L, Dep, rect, line, pt

    def draw_furniture(self, f):
        kind, det = f["kind"], f.get("detail") or {}
        L, Dep, rect, line, pt = self.local(f)
        overhead = f.get("elevation", 0) >= 1000 or kind in ("upper_cabinet",)
        dash = [3, 2] if overhead else None
        if kind == "bed":
            rect(0, 0, L, Dep, fill=self.WOOD2, lw=1)
            rect(40, 60, L - 80, Dep - 100, fill=self.WHITE, lw=.5)
            rect(40, Dep * .34, L - 80, Dep * .66 - 40, fill=self.LINEN, stroke=self.Z3, lw=.5)
            for i in range(1, 4):
                line(40, Dep * .34 + i * Dep * .16, L - 40, Dep * .34 + i * Dep * .16, col=self.LINEN2, lw=.4)
            rect(L * .16, 120, L * .68, 300, fill=self.WHITE, stroke=self.Z3, lw=.6)  # 枕头
            rect(0, 0, L, 60, fill=self.WOOD2, lw=.6)  # 床头板
        elif kind in ("counter", "island", "wardrobe", "tv_stand", "vanity"):
            rect(0, 0, L, Dep, fill=self.CAB, lw=1, dash=dash)
            rect(0, 0, L, Dep - 40, fill=self.STONE, stroke=self.Z3, lw=.5) if kind in ("counter", "island") else None
            doors, drawers = det.get("doors", 0), det.get("drawers", 0)
            n = doors + drawers
            if n:
                for i in range(1, n):
                    line(i * L / n, Dep - 90, i * L / n, Dep - 6, col=self.CAB2, lw=.8)
                line(0, Dep - 90, L, Dep - 90, col=self.CAB2, lw=.6)
                for i in range(n):  # 拉手：抽屉组画三道
                    cx = (i + .5) * L / n
                    if drawers and i >= doors:
                        for k in range(3):
                            line(cx - 70, Dep - 78 + k * 26, cx + 70, Dep - 78 + k * 26, col=self.Z5, lw=.7)
                    else:
                        line(cx - 60, Dep - 48, cx + 60, Dep - 48, col=self.Z5, lw=.9)
        elif kind in ("shelf", "upper_cabinet"):
            rect(0, 0, L, Dep, fill=self.WOOD if kind == "shelf" else self.STONE,
                 stroke=self.OVER if overhead else "ink", lw=.8, dash=dash)
            n = det.get("doors") or det.get("columns", 2) * 3
            for i in range(1, n):
                line(i * L / n, 16, i * L / n, Dep - 16, col=self.CAB2, lw=.6)
        elif kind == "desk":
            rect(0, 0, L, Dep, fill=self.WOOD, lw=1)
            line(0, Dep - 28, L, Dep - 28, col=self.WOOD2, lw=.8)
        elif kind == "chair":
            rect(0, Dep * .2, L, Dep * .8, fill=self.LINEN2, stroke=self.Z5, lw=.7)
            rect(0, 0, L, Dep * .2, fill=self.BLUE, stroke=self.Z5, lw=.7)
        elif kind == "sink":
            rect(0, 0, L, Dep, fill=self.WHITE, stroke=self.Z5, lw=.7)
            rect(50, 50, L - 100, Dep - 100, fill=self.LINEN, stroke=self.Z3, lw=.5)
            cx, cy = pt(L / 2, 30)
            self.c.setStrokeColor(self.Z5)
            self.c.circle(self.X(cx), self.Y(cy), max(2.5, 26 * self.S))
        elif kind == "stove":
            rect(0, 0, L, Dep, fill=self.INK, lw=.7)
            n = det.get("burners", 2)
            for i in range(n):
                cx, cy = pt((i + .5) * L / n, Dep / 2)
                for rr in (150, 95, 45):
                    self.c.setStrokeColor(self.Z3)
                    self.c.setLineWidth(.6)
                    self.c.circle(self.X(cx), self.Y(cy), rr * self.S)
        elif kind == "fridge":
            rect(0, 0, L, Dep, fill=self.LINEN, lw=1)
            line(L / 2, Dep - 60, L / 2, Dep, col=self.Z5, lw=.8)
            line(0, Dep - 60, L, Dep - 60, col=self.Z3, lw=.5)
        elif kind == "sofa":
            rect(0, 0, L, Dep, fill=self.LINEN2, lw=1)
            rect(0, 0, L, 200, fill=self.LINEN, stroke=self.Z3, lw=.6)
            for i in (0, L - 180):
                rect(i, 0, 180, Dep, fill=self.LINEN, stroke=self.Z3, lw=.6)
        elif kind == "toilet":
            rect(0, 0, L, 160, fill=self.WHITE, stroke=self.Z5, lw=.7)
            cx, cy = pt(L / 2, Dep * .62)
            self.c.setFillColor(self.WHITE)
            self.c.setStrokeColor(self.Z5)
            self.c.ellipse(self.X(cx) - L * .4 * self.S, self.Y(cy) - Dep * .3 * self.S,
                           self.X(cx) + L * .4 * self.S, self.Y(cy) + Dep * .3 * self.S, stroke=1, fill=1)
        elif kind == "shower":
            rect(0, 0, L, Dep, fill=self.LINEN, lw=.8)
            line(0, 0, L, Dep, col=self.Z3, lw=.4)
            line(L, 0, 0, Dep, col=self.Z3, lw=.4)
        elif kind == "table":
            rect(0, 0, L, Dep, fill=self.WOOD, lw=1)
            rect(30, 30, L - 60, Dep - 60, fill=None, stroke=self.WOOD2, lw=.5)
        else:
            rect(0, 0, L, Dep, fill=self.LINEN, lw=.8, dash=dash)

    def label_furniture(self, f):
        x, y, w, d = f["x"], f["y"], f["width"], f["depth"]
        # 标签找个没被别的东西压住的位置：水槽压在地柜中间、吊柜压着西地柜，
        # 标签还放正中间就叠字了。在候选点里挑离中心最近且不落进别家矩形的
        others = [o for o in self.room.get("furniture") or [] if o is not f]
        cands = [(x + w * a, y + d * b) for a in (.5, .25, .75, .15, .85)
                 for b in (.5, .25, .75, .15, .85)]
        cands.sort(key=lambda q: (q[0] - x - w / 2) ** 2 + (q[1] - y - d / 2) ** 2)
        free = [q for q in cands if not any(
            o["x"] - 60 <= q[0] <= o["x"] + o["width"] + 60 and
            o["y"] - 60 <= q[1] <= o["y"] + o["depth"] + 60 for o in others)]
        self._label_at = free[0] if free else (x + w / 2, y + d / 2)
        if not free and f.get("elevation", 0) >= 1000:
            return  # 整件都被压住的吊柜靠虚线和说明交代，硬标只会叠字
        if min(w, d) * self.S < 13 or max(w, d) * self.S < 26:
            return  # 太小就别挤，侧栏和 JSON 里都有
        assumed = f.get("status") == "assumed"
        label = f.get("label", f["id"]) + ("（待确认）" if assumed and f["kind"] in ("shelf", "upper_cabinet") else "")
        col = self.RED if assumed and f["kind"] in ("shelf", "upper_cabinet") else self.INK
        if d > w * 1.6 and w < 750:  # 竖长的家具，字竖着排
            self.c.saveState()
            self.c.translate(self.X(self._label_at[0]), self.Y(self._label_at[1]))
            self.c.rotate(90)
            self.c.setFillColor(col)
            self.c.setFont(self.font, 9.5)
            self.c.drawCentredString(0, 3, label)
            self.c.setFont(self.font, 7.5)
            self.c.setFillColor(self.Z5)
            self.c.drawCentredString(0, -9, f"{w:.0f} × {d:.0f}")
            self.c.restoreState()
        else:
            lx, ly = self._label_at
            self.text(lx, ly + 60, label, 10, col)
            if d * self.S > 30:
                self.text(lx, ly - 130, f"{w:.0f} × {d:.0f}", 7.5, self.Z5)

    # ---------- 墙和门窗 ----------
    def wall_rect(self, wall, a, b, **kw):
        W, D, t = self.W, self.D, self.t
        box = {"north": (a, D, b - a, t), "south": (a, -t, b - a, t),
               "west": (-t, a, t, b - a), "east": (W, a, t, b - a)}[wall]
        self.rect(*box, **kw)
        return box

    def draw_walls(self):
        t = self.t
        for wall in ("north", "south", "east", "west"):
            for a, b in wall_segments(self.room, wall):
                self.wall_rect(wall, a, b, fill=self.WALL, lw=.8)
        for x, y in ((-t, -t), (self.W, -t), (-t, self.D), (self.W, self.D)):
            self.rect(x, y, t, t, fill=self.WALL, lw=.8)
        for o in self.room.get("openings") or []:
            wall, off, w = o["wall"], o["offset"], o["width"]
            horizontal = wall in ("north", "south")
            if o["type"] == "window":
                from reportlab.lib.colors import HexColor
                bx, by, bw, bh = self.wall_rect(wall, off, off + w, fill=HexColor("#dbe9f2"), lw=.7)
                for f in (.33, .66):
                    if horizontal:
                        self.line(bx, by + bh * f, bx + bw, by + bh * f, self.BLUE, .7)
                    else:
                        self.line(bx + bw * f, by, bx + bw * f, by + bh, self.BLUE, .7)
                if horizontal:
                    self.line(off + w / 2, by, off + w / 2, by + bh, self.INK, .7)
                else:
                    self.line(bx, off + w / 2, bx + bw, off + w / 2, self.INK, .7)
                label = o.get("label", "窗") + ("（窗宽待确认）" if o.get("status") == "assumed" else f" {w:.0f}")
                pos = {"north": (off + w / 2, self.D + t + 190), "south": (off + w / 2, -t - 300),
                       "west": (-t - 200, off + w / 2), "east": (self.W + t + 200, off + w / 2)}[wall]
                self.text(*pos, label, 9, self.RED if o.get("status") == "assumed" else self.Z5)
            elif o["type"] == "sliding_door":
                self._sliding(o)
            elif o["type"] == "door":
                self._door(o)
            else:  # opening：留洞加虚线
                self.wall_rect(wall, off, off + w, fill=self.WHITE, stroke=self.Z5, lw=.5, dash=[3, 2])

    def _sliding(self, o):
        from reportlab.lib.colors import HexColor
        wall, off, w, t = o["wall"], o["offset"], o["width"], self.t
        p, active = o.get("panels", 2), o.get("active_panel", 0)
        horizontal = wall in ("north", "south")
        pw = w / p
        base = {"south": -t, "north": self.D, "west": -t, "east": self.W}[wall]
        for i in range(p):
            lane = base + (t * .52 if i == active else t * .12)  # 活动扇在另一轨
            fill = HexColor("#e3edf5") if i == active else HexColor("#cdd9e4")
            if horizontal:
                self.rect(off + i * pw + 8, lane, pw - 16, t * .4, fill=fill, lw=.9)
                self.line(off + i * pw + 8, lane + t * .2, off + (i + 1) * pw - 8, lane + t * .2, self.BLUE, .6)
            else:
                self.rect(lane, off + i * pw + 8, t * .4, pw - 16, fill=fill, lw=.9)
                self.line(lane + t * .2, off + i * pw + 8, lane + t * .2, off + (i + 1) * pw - 8, self.BLUE, .6)
        label = f"{o.get('label', '推拉门')} / 走第 {active + 1} 扇" + ("（带上梁，也可降梁）" if "上梁" in (o.get("note") or "") else "")
        if wall == "south":
            self.text(off + w / 2, -t - 330, label, 9.5, self.ACC)
        elif wall == "north":
            self.text(off + w / 2, self.D + t + 200, label, 9.5, self.ACC)

    def _door(self, o):
        """平开门：门扇 + 开启弧线。弧线不是装饰，它能一眼看出门会不会撞柜子。"""
        wall, off, w = o["wall"], o["offset"], o["width"]
        hinge = {"south": (off, 0), "north": (off + w, self.D),
                 "west": (0, off + w), "east": (self.W, off)}[wall]
        closed = {"south": (off + w, 0), "north": (off, self.D),
                  "west": (0, off), "east": (self.W, off + w)}[wall]
        open_to = {"south": (off, w), "north": (off + w, self.D - w),
                   "west": (w, off + w), "east": (self.W - w, off)}[wall]
        self.line(*hinge, *open_to, col=self.INK, lw=1.2)
        c = self.c
        c.setStrokeColor(self.Z5)
        c.setLineWidth(.5)
        c.setDash([2, 2])
        p = c.beginPath()
        p.moveTo(self.X(closed[0]), self.Y(closed[1]))
        # 二次曲线近似四分之一圆
        ctrl = (hinge[0] + (closed[0] - hinge[0]) + (open_to[0] - hinge[0]),
                hinge[1] + (closed[1] - hinge[1]) + (open_to[1] - hinge[1]))
        k = .5523
        p.curveTo(self.X(closed[0] + (ctrl[0] - closed[0]) * k), self.Y(closed[1] + (ctrl[1] - closed[1]) * k),
                  self.X(open_to[0] + (ctrl[0] - open_to[0]) * k), self.Y(open_to[1] + (ctrl[1] - open_to[1]) * k),
                  self.X(open_to[0]), self.Y(open_to[1]))
        c.drawPath(p, stroke=1, fill=0)
        c.setDash([])
        if wall == "south":
            self.text(off + w / 2, -self.t - 330, f"{o.get('label', '门')} {w:.0f}", 9, self.Z5)

    # ---------- 尺寸线 ----------
    def draw_dims(self):
        chains = self.room.get("dimension_chains") or []
        for axis in ("x", "y"):
            mine = [c for c in chains if c["axis"] == axis] or [
                {"axis": axis, "segments": [{"value": self.W if axis == "x" else self.D, "label": "总长"}]}]
            for n, chain in enumerate(mine):
                segs = chain["segments"]
                pts, at = [chain.get("start", 0)], chain.get("start", 0)
                for s in segs:
                    at += s["value"]
                    pts.append(at)
                narrow = [i for i, s in enumerate(segs) if s["value"] * self.S < 30]
                labels = ["" if i in narrow else f"{s['value']:.0f}" for i, s in enumerate(segs)]
                reds = {i for i, s in enumerate(segs) if s.get("status") == "assumed"}
                if axis == "x":
                    y = -self.t - 620 - n * 380
                    for p in pts:
                        self.line(p, -self.t - 430, p, y - 420, self.Z3, .4)
                    self._dim("x", y, pts, labels, reds)
                    if n == len(mine) - 1 and len(segs) > 1:
                        self._dim("x", y - 380, [pts[0], pts[-1]], [f"{pts[-1] - pts[0]:.0f}"], set())
                    for i in narrow:
                        mid = (pts[i] + pts[i + 1]) / 2
                        self.line(mid, y, mid + 500, y - 200, self.RED, .6)
                        self.text(mid + 540, y - 260, f"{segs[i]['value']:.0f} {segs[i].get('label', '')}（请确认）",
                                  8.5, self.RED, "l")
                else:
                    x = self.W + self.t + 340 + n * 320
                    for p in pts:
                        self.line(self.W + self.t + 120, p, x + 420, p, self.Z3, .4)
                    self._dim("y", x, pts, labels, reds)
                    if n == len(mine) - 1 and len(segs) > 1:
                        self._dim("y", x + 320, [pts[0], pts[-1]], [f"{pts[-1] - pts[0]:.0f}"], set())
                    for i in narrow:
                        mid = (pts[i] + pts[i + 1]) / 2
                        self.line(x, mid, x + 470, mid, self.RED, .6)
                        self.text(x + 470, mid + 70, f"{segs[i]['value']:.0f} 请确认", 8.5, self.RED, "r")

    def _dim(self, axis, at, pts, labels, reds):
        c = self.c
        c.setStrokeColor(self.Z5)
        c.setLineWidth(.5)
        if axis == "x":
            c.line(self.X(pts[0]), self.Y(at), self.X(pts[-1]), self.Y(at))
            for p in pts:
                c.line(self.X(p) - 3, self.Y(at) - 3, self.X(p) + 3, self.Y(at) + 3)
        else:
            c.line(self.X(at), self.Y(pts[0]), self.X(at), self.Y(pts[-1]))
            for p in pts:
                c.line(self.X(at) - 3, self.Y(p) - 3, self.X(at) + 3, self.Y(p) + 3)
        for i, lab in enumerate(labels):
            if not lab:
                continue
            mid = (pts[i] + pts[i + 1]) / 2
            c.saveState()
            c.translate(self.X(mid) if axis == "x" else self.X(at),
                        self.Y(at) if axis == "x" else self.Y(mid))
            if axis == "y":
                c.rotate(90)
            c.setFillColor(self.WHITE)
            c.rect(-18, -6, 36, 12, stroke=0, fill=1)
            c.setFillColor(self.RED if i in reds else self.INK)
            c.setFont(self.font, 9.5)
            c.drawCentredString(0, -3.2, lab)
            c.restoreState()

    # ---------- 侧栏 ----------
    def sidebar(self):
        c, room = self.c, self.room
        px, width = self.PW - 252, 212
        y = self.PH - 150

        def head(s, col=None):
            nonlocal y
            c.setFillColor(col or self.INK)
            c.setFont(self.font, 11.5)
            c.drawString(px, y, s)
            y -= 20

        def para(s, size=9, col=None, lead=14.5, indent=0):
            nonlocal y
            c.setFillColor(col or self.Z5)
            c.setFont(self.font, size)
            for ln in self.wrap(s, size, width - indent):
                c.drawString(px + indent, y, ln)
                y -= lead

        head("尺寸核对")
        for chk in self.report.checks:
            para(chk)
            y -= 2
        y -= 8
        questions = [q for q in room.get("open_questions") or [] if not q.get("resolved")]
        if questions:
            head("待确认（原图未标注）", self.RED)
            for q in questions:
                para("- " + q["question"])
                if q.get("assumed_value"):
                    para(f"先按「{q['assumed_value']}」画", 8.5, indent=10)
                y -= 3
            y -= 8
        if self.report.warnings:
            head("校验提醒")
            for w in self.report.warnings[:6]:
                para("- " + w.split("：")[0], 8.5)
            y -= 8
        head("说明")
        for s in room.get("notes") or []:
            para(s)
        para("桌面或台面以上的柜子用虚线表示。红字都是推断值，不是原图上标的数。")

    def render(self, out_pdf: Path):
        from reportlab.pdfgen import canvas
        c = self.c = canvas.Canvas(str(out_pdf), pagesize=(self.PW, self.PH))
        c.setTitle(f"{self.room['name']} 平面布置图")
        W, D = self.W, self.D
        self.rect(0, 0, W, D, fill=self.FLOOR, stroke=None)
        style = (self.room.get("style") or {}).get("floor", "oak")
        from reportlab.lib.colors import HexColor
        if style == "tile":
            step = 600
            for x in range(0, int(W) + 1, step):
                self.line(x, 0, x, D, HexColor("#e6e1d8"), .5)
            for y in range(0, int(D) + 1, step):
                self.line(0, y, W, y, HexColor("#e6e1d8"), .5)
        else:
            for x in range(0, int(W), 190):
                self.line(x, 0, x, D, HexColor("#efe7db"), .4)
        for s in self.room.get("spaces") or []:
            self.rect(s["x"], s["y"], s["width"], s["depth"], fill=None, stroke=self.Z3, lw=.5, dash=[4, 3])
            self.text(s["x"] + s["width"] / 2, s["y"] + min(360, s["depth"] / 2), s.get("label", ""), 9, self.Z5)
        furn = sorted(self.room.get("furniture") or [], key=lambda f: f.get("elevation", 0))
        for f in furn:
            self.draw_furniture(f)
        self.draw_walls()
        for f in furn:
            if f["kind"] not in ("sink", "stove"):
                self.label_furniture(f)
        self.draw_dims()

        c.setStrokeColor(self.INK)
        c.setLineWidth(1.2)
        c.rect(28, 28, self.PW - 56, self.PH - 56)
        c.setFillColor(self.INK)
        c.setFont(self.font, 21)
        c.drawString(52, self.PH - 72, f"{self.room['name']}平面布置图")
        c.setFont(self.font, 10)
        c.setFillColor(self.Z5)
        src = {"real-desensitized": "根据手绘草图按标注尺寸绘制", "synthetic": "合成例子，不对应真实客户",
               "photo": "根据现场照片和量尺绘制", "measured": "根据现场量尺绘制"}.get(
            (self.room.get("source") or {}).get("kind"), "按房间 JSON 绘制")
        c.drawString(52, self.PH - 93,
                     f"{src}  /  单位 mm  /  比例 1:{self.scale}（A3 打印）  /  内空 {W:.0f} × {D:.0f}")
        if self.draft:
            c.setFillColor(self.RED)
            c.setFont(self.font, 11)
            c.drawString(52, self.PH - 114, "方案稿：还有待确认项，确认前不要照这个下单")
        # 指北针
        nx, ny = self.PW - 86, self.PH - 78
        c.setStrokeColor(self.INK)
        c.setLineWidth(.8)
        c.circle(nx, ny, 17)
        p = c.beginPath()
        p.moveTo(nx, ny + 15)
        p.lineTo(nx - 5, ny - 4)
        p.lineTo(nx, ny)
        p.lineTo(nx + 5, ny - 4)
        p.close()
        c.setFillColor(self.INK)
        c.drawPath(p, stroke=0, fill=1)
        c.setFont(self.font, 10)
        c.drawCentredString(nx, ny - 15, "北")
        # 比例尺
        sx, sy = 52, 58
        unit = 500 if self.scale <= 30 else 1000
        c.setFont(self.font, 7.5)
        for i in range(5):
            c.setFillColor(self.INK if i % 2 == 0 else self.WHITE)
            c.setStrokeColor(self.INK)
            c.setLineWidth(.6)
            c.rect(sx + i * unit * self.S, sy, unit * self.S, 6, stroke=1, fill=1)
            c.setFillColor(self.Z5)
            c.drawCentredString(sx + i * unit * self.S, sy - 11, str(i * unit))
        c.drawCentredString(sx + 5 * unit * self.S, sy - 11, str(5 * unit))
        self.sidebar()
        bx, by, bw, bh = self.PW - 252, 44, 224, 58
        c.setStrokeColor(self.INK)
        c.setLineWidth(.8)
        c.rect(bx, by, bw, bh)
        c.line(bx, by + bh / 2, bx + bw, by + bh / 2)
        c.line(bx + bw / 2, by, bx + bw / 2, by + bh)
        import datetime
        cells = [("项目", self.room["name"][:8]), ("图名", "平面布置图"),
                 ("比例", f"1:{self.scale} / A3"), ("日期", datetime.date.today().isoformat())]
        for i, (k, v) in enumerate(cells):
            cxp, cyp = bx + (i % 2) * bw / 2 + 10, by + bh - 18 - (i // 2) * bh / 2
            c.setFont(self.font, 7.5)
            c.setFillColor(self.Z5)
            c.drawString(cxp, cyp + 2, k)
            c.setFont(self.font, 10)
            c.setFillColor(self.INK)
            c.drawString(cxp + 30, cyp, v)
        c.showPage()
        c.save()
        return self.scale


def write_dxf(room, out: Path):
    import ezdxf
    doc = ezdxf.new("R2010")
    doc.units = ezdxf.units.MM
    for n, col in [("WALL", 7), ("FURNITURE", 3), ("OVERHEAD", 8),
                   ("DOOR_WINDOW", 5), ("DIM", 1), ("TEXT", 7)]:
        doc.layers.add(n, color=col)
    m = doc.modelspace()
    r = room["room"]
    W, D, t = r["width"], r["depth"], r.get("wall_thickness", 100)

    def dr(x, y, w, h, layer):
        m.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
                         close=True, dxfattribs={"layer": layer})

    def dt(x, y, s, h=90):
        m.add_text(s, height=h, dxfattribs={"layer": "TEXT"}).set_placement(
            (x, y), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)

    for wall in ("north", "south", "east", "west"):
        for a, b in wall_segments(room, wall):
            box = {"north": (a, D, b - a, t), "south": (a, -t, b - a, t),
                   "west": (-t, a, t, b - a), "east": (W, a, t, b - a)}[wall]
            dr(*box, "WALL")
    for o in room.get("openings") or []:
        off, w, wall = o["offset"], o["width"], o["wall"]
        box = {"north": (off, D, w, t), "south": (off, -t, w, t),
               "west": (-t, off, t, w), "east": (W, off, t, w)}[wall]
        if o["type"] == "sliding_door":
            p = o.get("panels", 2)
            for i in range(p):
                if wall in ("north", "south"):
                    dr(off + i * w / p + 8, box[1] + (t * .52 if i == o.get("active_panel", 0) else t * .12),
                       w / p - 16, t * .4, "DOOR_WINDOW")
                else:
                    dr(box[0] + t * .12, off + i * w / p + 8, t * .4, w / p - 16, "DOOR_WINDOW")
        else:
            dr(*box, "DOOR_WINDOW")
        dt(box[0] + box[2] / 2, box[1] + box[3] / 2 + (320 if wall == "north" else -320 if wall == "south" else 0),
           o.get("label", o["id"]) + ("(待确认)" if o.get("status") == "assumed" else ""))
    for f in room.get("furniture") or []:
        layer = "OVERHEAD" if f.get("elevation", 0) >= 1000 else "FURNITURE"
        dr(f["x"], f["y"], f["width"], f["depth"], layer)
        dt(f["x"] + f["width"] / 2, f["y"] + f["depth"] / 2,
           f"{f.get('label', f['id'])} {f['width']:.0f}x{f['depth']:.0f}"
           + ("(待确认)" if f.get("status") == "assumed" else ""), 80)
    for chain in room.get("dimension_chains") or []:
        pts, at = [chain.get("start", 0)], chain.get("start", 0)
        for s in chain["segments"]:
            at += s["value"]
            pts.append(at)
        if chain["axis"] == "x":
            for a, b in zip(pts, pts[1:]):
                m.add_linear_dim(base=(a, -t - 620), p1=(a, 0), p2=(b, 0),
                                 dxfattribs={"layer": "DIM"}).render()
            m.add_linear_dim(base=(pts[0], -t - 1000), p1=(pts[0], 0), p2=(pts[-1], 0),
                             dxfattribs={"layer": "DIM"}).render()
        else:
            for a, b in zip(pts, pts[1:]):
                m.add_linear_dim(base=(W + t + 420, a), p1=(W, a), p2=(W, b), angle=90,
                                 dxfattribs={"layer": "DIM"}).render()
            m.add_linear_dim(base=(W + t + 800, pts[0]), p1=(W, pts[0]), p2=(W, pts[-1]),
                             angle=90, dxfattribs={"layer": "DIM"}).render()
    doc.saveas(str(out))


def write_png(pdf: Path, out: Path, dpi=180) -> bool:
    try:
        import pymupdf
    except ImportError:
        try:
            import fitz as pymupdf
        except ImportError:
            return False
    doc = pymupdf.open(str(pdf))
    doc[0].get_pixmap(dpi=dpi).save(str(out))
    return True
