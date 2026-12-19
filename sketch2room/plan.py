"""房间 JSON -> 平面布置图（矢量 PDF + PNG + DXF）。

单间房 A4 横向、全屋才 A3（choose_paper），自动挑能放下的最大比例，图上写明纸张和比例。
推断值在图上用红字标「待确认」，侧栏列尺寸对账和待确认清单——客户看图时
该知道哪些数是他给的、哪些是我们猜的。

字体：统一 MiSans（小米开源字体，免费商用），Regular/Medium/Semibold 三档，
reportlab 会把用到的字形子集嵌入 PDF，手机上打开不掉字。找不到 MiSans 时
依次退到系统中文 TTF 和 reportlab 内置的 STSong-Light CID 兜底，干净机器上
不装字体也能出图（CID 字形少，图上文字避开 ✓ 这类符号）。
装 MiSans：https://hyperos.mi.com/font 下载后放进 ~/.fonts/，或者用
SKETCH2ROOM_FONT 指向 MiSans-Regular.ttf，同目录的 Medium/Semibold 会自动带上。

字号按手机定，不按 A3 打印习惯定。客户多半在微信里点开这张图，A3 幅面缩到
手机宽度只剩三分之一，9pt 的尺寸数字就成了 3px。真机反馈原话是「字体上
还是太小了」，所以现在尺寸数字 14.5pt、家具名 14.5pt、侧栏正文 11.5pt，
尺寸线的间距也改成固定 pt 不随比例缩。字大了就砍次要标注，别让字压字。
"""
from __future__ import annotations

import os
from pathlib import Path

from .model import panel_zh, wall_segments

def _misans_dirs(env=None):
    """各平台装字体的默认位置。Windows 最容易漏：右键「安装」装的是当前用户，
    落在 %LOCALAPPDATA%\\Microsoft\\Windows\\Fonts，不是 C:\\Windows\\Fonts，
    只查后者的话，人明明装了 MiSans，工具还报告没找到。"""
    env = os.environ if env is None else env
    dirs = ["~/.fonts", "~/.local/share/fonts", "~/Library/Fonts",
            "/usr/share/fonts/truetype/misans", "/usr/share/fonts/MiSans",
            "/Library/Fonts"]
    if env.get("LOCALAPPDATA"):
        dirs.append(str(Path(env["LOCALAPPDATA"]) / "Microsoft" / "Windows" / "Fonts"))
    windir = env.get("WINDIR") or env.get("SystemRoot")
    dirs.append(str(Path(windir) / "Fonts") if windir else "C:/Windows/Fonts")
    return dirs


_MISANS_DIRS = _misans_dirs()
FONT_CANDIDATES = [
    os.environ.get("SKETCH2ROOM_FONT", ""),
    *[os.path.expanduser(f"{d}/MiSans-Regular.ttf") for d in _MISANS_DIRS],
    "/usr/share/fonts/truetype/wqy/wqy-microhei.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "C:/Windows/Fonts/msyh.ttc", "C:/Windows/Fonts/msyh.ttf",
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    os.path.expanduser("~/Library/Fonts/NotoSansCJKsc-Regular.otf"),
]
SCALES = (10, 20, 25, 30, 40, 50, 75, 100)

# 纸面预设。字号是跟着纸面定的，不是反过来：第一版拿 A3 当基底，字号看着
# 正常，整页缩到手机宽度就成了灰点。单间房默认 A4，全屋才上 A3。
PAPERS = {
    "A4": dict(w=297, h=210, side=236, side_w=204, avail_dx=52, avail_dy=116,
               dim=12, furn=12, sub=9.5, lab=11, main=11.5, note=9.5, call=10.5,
               head=12.5, body=9.5, lead=14.5, title=20, subt=10.5, draft=11,
               gap=34, dim_y0=38, dim_x0=56, dim_x0_slide=80, pad_t=26, frame=20,
               ox=30, oy=28, side_y=104, door_main=44, door_sub=62, bar_y=106,
               tb_y=30, tb_h=54, north=10.5),
    "A3": dict(w=420, h=297, side=300, side_w=262, avail_dx=88, avail_dy=184,
               dim=14.5, furn=14.5, sub=11, lab=13, main=13.5, note=11.5, call=12.5,
               head=15, body=11.5, lead=17.5, title=27, subt=12.5, draft=13.5,
               gap=44, dim_y0=48, dim_x0=68, dim_x0_slide=110, pad_t=36, frame=28,
               ox=44, oy=40, side_y=136, door_main=58, door_sub=80, bar_y=132,
               tb_y=42, tb_h=66, north=12),
}
# 社交版不是把交付图裁一刀。交付图是给客户交底的：待确认清单、方案稿红字、
# 长备注都得在。社交图是在信息流里被人扫一眼的，只留房间、家具、真实尺寸
# 和必要的名头，过程性文本全删。1:1 方图，字号按信息流小图定。
SOCIAL = dict(dim=18, furn=18, sub=13, lab=15, main=16, note=13, call=15,
              title=30, subt=14.5, gap=42, dim_y0=30, dim_x0=56, dim_x0_slide=74,
              pad_t=30, frame=0, door_main=48, door_sub=62, north=12)


def choose_paper(room, paper="auto"):
    """单间房 A4，全屋或大得离谱的单间才 A3。JSON 里 scope 写 whole-home
    就认全屋；没写就按尺寸判：任一边超过 6.5 米或面积超过 32 平，A4 上
    比例会小到看不清家具，这时上 A3 是对的。--paper 能手动盖过。"""
    if paper and paper.lower() in ("a4", "a3"):
        return paper.upper()
    if (room.get("scope") or "").lower() in ("whole-home", "whole_home", "full", "全屋"):
        return "A3"
    r = room["room"]
    if max(r["width"], r["depth"]) > 6500 or r["width"] * r["depth"] > 32e6:
        return "A3"
    return "A4"


def _register_fonts():
    """注册 CJK / CJK-Medium / CJK-Bold 三档，返回正文字体名。

    找到 MiSans-Regular 就顺手带上同目录的 Medium 和 Semibold；标题和尺寸
    数字用重一点的字重，手机小屏上比单纯放大更管用。只有一档字体时三档
    都指向它，调用方不用分情况。
    """
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    if "CJK" in pdfmetrics.getRegisteredFontNames():
        return "CJK"
    for p in FONT_CANDIDATES:
        if p and Path(p).exists():
            try:
                pdfmetrics.registerFont(TTFont("CJK", p))
            except Exception:
                continue  # PostScript 轮廓的 TTC reportlab 读不了，试下一个
            for name, weights in (("CJK-Medium", ("Medium", "Regular")),
                                  ("CJK-Bold", ("Semibold", "Demibold", "Medium", "Regular"))):
                for w in weights:
                    sib = Path(p.replace("Regular", w)) if "Regular" in p else Path(p)
                    if sib.exists():
                        try:
                            pdfmetrics.registerFont(TTFont(name, str(sib)))
                            break
                        except Exception:
                            continue
            return "CJK"
    from reportlab.pdfbase.cidfonts import UnicodeCIDFont
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))
    pdfmetrics.registerFontFamily("CJK", normal="STSong-Light", bold="STSong-Light")
    return "STSong-Light"


class Plan:
    def __init__(self, room, report, draft=True, paper="auto", social=False):
        from reportlab.lib.colors import HexColor, white
        self.room, self.report, self.draft, self.social = room, report, draft, social
        self.font = _register_fonts()
        # CID 兜底只有一档；真字体才有 Medium/Semibold
        self.fmed = "CJK-Medium" if self.font == "CJK" else self.font
        self.fbold = "CJK-Bold" if self.font == "CJK" else self.font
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
        self.paper = choose_paper(room, paper)
        P = self.P = SOCIAL if social else PAPERS[self.paper]
        # 社交版 600x600pt 方图（144dpi 出 1200px）；交付版按纸张横向
        self.PW, self.PH = (600, 600) if social else (P["w"] * 72 / 25.4, P["h"] * 72 / 25.4)
        # 图幅分配：右侧给侧栏（字大了侧栏就得宽，不然一行断三次），
        # 标注占的地方按固定 pt 算——尺寸线和文字不随比例缩，房间缩了它们不缩
        chains = room.get("dimension_chains") or []
        nx = max(1, sum(c["axis"] == "x" for c in chains))
        ny = max(1, sum(c["axis"] == "y" for c in chains))
        narrow_y = any(seg["value"] < 300 for c in chains if c["axis"] == "y"
                       for seg in c["segments"])
        self.pad_r = P["dim_y0"] + ny * P["gap"] + 24 + (28 if narrow_y else 0)  # 右侧尺寸链+引出标注
        # 推拉门要画滑开状态加两行说明，南侧得多留 42pt，不然尺寸链压字
        sliding_s = any(o.get("type") == "sliding_door" and o["wall"] == "south"
                        for o in room.get("openings") or [])
        self.dim_x0 = P["dim_x0_slide"] if sliding_s else P["dim_x0"]
        self.pad_b = self.dim_x0 + nx * P["gap"] + 14  # 门标注+尺寸链+总长
        self.pad_t = P["pad_t"]  # 窗标注
        if social:
            self.pad_r = P["dim_y0"] + ny * P["gap"] + 26  # 没侧栏，右侧只给尺寸链
            avail_w, avail_h = self.PW - 36, self.PH - 104  # 顶部留名头
        else:
            avail_w, avail_h = self.PW - P["side"] - P["avail_dx"], self.PH - P["avail_dy"]
        self.scale = next((sc for sc in SCALES
                           if (self.W + 2 * self.t) * (72 / 25.4) / sc + self.pad_r + 10 <= avail_w
                           and (self.D + 2 * self.t) * (72 / 25.4) / sc + self.pad_t + self.pad_b <= avail_h),
                          SCALES[-1])
        self.S = (72 / 25.4) / self.scale
        total_w = (self.W + 2 * self.t) * self.S + self.pad_r + 10
        total_h = (self.D + 2 * self.t) * self.S + self.pad_t + self.pad_b
        ox, oy = (18, 14) if social else (P["ox"], P["oy"])
        self.OX = ox + max(0, (avail_w - total_w) / 2) + 10 + self.t * self.S
        self.OY = oy + max(0, (avail_h - total_h) / 2) + self.pad_b + self.t * self.S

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

    def text_pt(self, x, y, s, size=12, col=None, align="c", font=None, halo=False):
        """直接按页面 pt 写字。标注的位置和字号都不该随比例缩放。"""
        from reportlab.pdfbase import pdfmetrics
        c = self.c
        if halo:  # 压在尺寸线上的字垫白底，线断开一小截比字被线穿过好读
            w = pdfmetrics.stringWidth(s, font or self.font, size)
            x0 = {"c": x - w / 2, "l": x, "r": x - w}[align]
            c.setFillColor(self.WHITE)
            c.rect(x0 - 5, y - size * .32, w + 10, size * 1.25, stroke=0, fill=1)
        c.setFillColor(col or self.INK)
        c.setFont(font or self.font, size)
        {"c": c.drawCentredString, "l": c.drawString,
         "r": c.drawRightString}[align](x, y, s)

    def wrap(self, s, size, width_pt):
        from reportlab.pdfbase import pdfmetrics
        lines, cur = [], ""
        for ch in s:
            if (pdfmetrics.stringWidth(cur + ch, self.font, size) > width_pt and cur
                    and ch not in "，。？、；：）」"):  # 标点不许站行首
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
        if min(w, d) * self.S < 20 or max(w, d) * self.S < 40:
            return  # 太小就别挤，侧栏和 JSON 里都有
        assumed = f.get("status") == "assumed"
        mark = assumed and not self.social  # 社交版不挂过程标记，推断件干脆不标数
        label = f.get("label", f["id"]) + ("（待确认）" if mark and f["kind"] in ("shelf", "upper_cabinet") else "")
        col = self.RED if mark and f["kind"] in ("shelf", "upper_cabinet") else self.INK
        from reportlab.pdfbase import pdfmetrics
        # 字号先按 14.5，装不进家具宽度才往下收，下限 11——再小手机上就是灰点
        def fit(text, room_pt, size=None, font=None):
            size = size or self.P["furn"]
            while size > 9 and pdfmetrics.stringWidth(text, font or self.fmed, size) > room_pt:
                size -= .5
            return size
        sub = f"{w:.0f} × {d:.0f}"
        if d > w * 1.6 and w < 750:  # 竖长的家具，字竖着排
            self.c.saveState()
            self.c.translate(self.X(self._label_at[0]), self.Y(self._label_at[1]))
            self.c.rotate(90)
            size = fit(label, d * self.S - 10, self.P["furn"] - 1)
            self.c.setFillColor(col)
            self.c.setFont(self.fmed, size)
            self.c.drawCentredString(0, 4, label)
            if w * self.S > 46 and not (self.social and assumed):  # 宽度够才放尺寸副行
                self.c.setFont(self.font, self.P["sub"])
                self.c.setFillColor(self.Z5)
                self.c.drawCentredString(0, -13, sub)
            self.c.restoreState()
        else:
            lx, ly = self.X(self._label_at[0]), self.Y(self._label_at[1])
            size = fit(label, w * self.S - 8)
            # 尺寸副行只给够高的大件（床、书桌、岛台）。书架、椅子这类小件
            # 硬塞两行字，字就压在家具边线上，数在侧栏和待确认里都有
            show_sub = d * self.S >= 50 and min(w, d) * self.S >= 44 and not (self.social and assumed)
            self.text_pt(lx, ly + (4 if show_sub else -size * .35), label, size, col, font=self.fmed)
            if show_sub:
                self.text_pt(lx, ly - 15, sub, self.P["sub"], self.Z5)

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
                if self.social:  # 窗宽是推断就只写名字，别把猜的数发出去
                    label = o.get("label", "窗") + ("" if o.get("status") == "assumed" else f" {w:.0f}")
                else:
                    label = o.get("label", "窗") + ("（窗宽待确认）" if o.get("status") == "assumed" else f" {w:.0f}")
                pos = {"north": (self.X(off + w / 2), self.Y(self.D + t) + 13),
                       "south": (self.X(off + w / 2), self.Y(-t) - 24),
                       "west": (self.X(-t) - 10, self.Y(off + w / 2)),
                       "east": (self.X(self.W + t) + 10, self.Y(off + w / 2))}[wall]
                self.text_pt(*pos, label, self.P["lab"], self.RED if o.get("status") == "assumed" and not self.social else self.Z5,
                             align={"west": "r", "east": "l"}.get(wall, "c"), font=self.fmed)
            elif o["type"] == "sliding_door":
                self._sliding(o)
            elif o["type"] == "door":
                self._door(o)
            else:  # opening：留洞加虚线
                self.wall_rect(wall, off, off + w, fill=self.WHITE, stroke=self.Z5, lw=.5, dash=[3, 2])

    def _sliding(self, o):
        """推拉门画滑开状态，不画关闭状态。

        草图上写「走中间扇」，数据里 panels=3、active_panel=1 都对，但图上
        只画三扇关着的门加一行小字，客户看不出人从哪走。行业说法要翻译成
        图上看得见的画法：活动扇滑到固定扇后面、留出洞口，洞口和它正对的
        过道用同色虚线连起来，箭头标滑开方向，固定扇写明「固定」。
        洞口两边被家具挡住的部分照实画——中间扇 1033、过道 900，
        通行净宽就是 900，这不是画错了，是真实情况，得让客户看见。
        """
        from reportlab.lib.colors import HexColor
        wall, off, w, t = o["wall"], o["offset"], o["width"], self.t
        p, active = o.get("panels", 2), o.get("active_panel", 0)
        pw = w / p
        if wall not in ("north", "south"):  # 竖墙先按关闭状态画，例子里没这个情况
            base = {"west": -t, "east": self.W}[wall]
            for i in range(p):
                lane = base + (t * .52 if i == active else t * .12)
                self.rect(lane, off + i * pw + 8, t * .4, pw - 16,
                          fill=HexColor("#e3edf5" if i == active else "#cdd9e4"), lw=.9)
            return
        south = wall == "south"
        wy = -t if south else self.D          # 墙的外侧边（mm）
        inner = 0 if south else self.D        # 室内侧
        out = -1 if south else 1              # 朝室外的方向
        # 活动扇往哪滑：往中间扇离得近的那边，中间扇默认往西滑到固定扇后面
        slide = -1 if active > 0 else 1
        a0, a1 = off + active * pw, off + (active + 1) * pw   # 洞口
        # 洞口正对的过道（spaces 里的 aisle），通行带就画这两者的交集
        aisle = next((sp for sp in self.room.get("spaces") or []
                      if sp.get("kind") == "aisle" and sp["x"] < a1 and sp["x"] + sp["width"] > a0), None)
        if aisle:
            px0, px1 = max(a0, aisle["x"]), min(a1, aisle["x"] + aisle["width"])
        else:
            px0, px1 = a0, a1
        # 通行带：从洞口外侧伸进室内一截，虚线边，和过道同色系
        band_y = wy + out * 260 if south else wy
        band_h = 260 + t + 520
        if not south:
            band_y = self.D - 520
        self.rect(px0, band_y if south else band_y, px1 - px0, band_h if south else 520 + t + 260,
                  fill=HexColor("#eef4ea"), stroke=HexColor("#7a9a6d"), lw=.8, dash=[5, 3])
        # 固定扇在原位，活动扇画在滑开后的位置（另一轨，压在固定扇后面）
        for i in range(p):
            if i == active:
                continue
            lane = wy + t * .12
            self.rect(off + i * pw + 8, lane, pw - 16, t * .4, fill=HexColor("#cdd9e4"), lw=.9)
            self.line(off + i * pw + 8, lane + t * .2, off + (i + 1) * pw - 8, lane + t * .2, self.BLUE, .6)
            self.text_pt(self.X(off + (i + .5) * pw), self.Y(wy) + out * 24, "固定",
                         self.P["note"], self.Z5, font=self.fmed)
        s0 = a0 + slide * pw * .92
        lane = wy + t * .56
        self.rect(s0 + 8, lane, pw - 16, t * .4, fill=HexColor("#b9d2e8"), lw=1.1)
        self.line(s0 + 8, lane + t * .2, s0 + pw - 8, lane + t * .2, self.BLUE, .7)
        # 滑开箭头：画在洞口外侧，从洞口指向活动扇去的方向
        ay = self.Y(wy + out * 150)
        x_from, x_to = self.X((a0 + a1) / 2 - slide * pw * .18), self.X((a0 + a1) / 2 + slide * pw * .42)
        c = self.c
        c.setStrokeColor(self.ACC); c.setLineWidth(1.4)
        c.line(x_from, ay, x_to, ay)
        for sgn in (1, -1):
            c.line(x_to, ay, x_to - slide * 9, ay + sgn * 5)
        # 通道口标注写在通行带里
        label_y = self.Y(inner - out * 210)
        self.text_pt(self.X((px0 + px1) / 2), label_y, f"通道 {px1 - px0:.0f}",
                     self.P["lab"], HexColor("#4c6b42"), font=self.fmed)
        name = panel_zh(p, active, wall)
        beam = "" if self.social else ("（带上梁，也可降梁）" if "上梁" in (o.get("note") or "") else "")
        main = f"{o.get('label', '推拉门')}，走{name}{beam}"
        self.text_pt(self.X(off + w / 2), self.Y(wy) + out * self.P["door_main"], main, self.P["main"], self.ACC, font=self.fmed)
        if aisle and px1 - px0 < pw - 20 and not self.social:  # 交付版点明净宽；社交版通道带已经画出来了
            blocked = (pw - (px1 - px0)) / 2
            sub = (f"通道正对 {aisle['width']:.0f} 过道，通行净宽 {px1 - px0:.0f}，"
                   f"{name}两边各约 {blocked:.0f} 被床尾挡住")
            self.text_pt(self.X(off + w / 2), self.Y(wy) + out * self.P["door_sub"], sub, self.P["note"], self.Z5)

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
            self.text_pt(self.X(off + w / 2), self.Y(-self.t) - 26, f"{o.get('label', '门')} {w:.0f}", self.P["lab"], self.Z5, font=self.fmed)

    # ---------- 尺寸线 ----------
    def draw_dims(self):
        """尺寸线间距和字号都用固定 pt。房间按比例缩，标注不跟着缩——
        以前间距写在 mm 里，比例一小尺寸线就挤成一团，字还压线。"""
        chains = self.room.get("dimension_chains") or []
        for axis in ("x", "y"):
            mine = [c for c in chains if c["axis"] == axis] or [
                {"axis": axis, "segments": [{"value": self.W if axis == "x" else self.D, "label": "总长"}]}]
            for n, chain in enumerate(mine):
                segs = chain["segments"]
                pts, at = [chain.get("start", 0)], chain.get("start", 0)
                for seg in segs:
                    at += seg["value"]
                    pts.append(at)
                narrow = [i for i, seg in enumerate(segs) if seg["value"] * self.S < 42]
                labels = ["" if i in narrow else f"{seg['value']:.0f}" for i, seg in enumerate(segs)]
                reds = set() if self.social else {i for i, seg in enumerate(segs) if seg.get("status") == "assumed"}
                last = n == len(mine) - 1 and len(segs) > 1
                if axis == "x":
                    y = self.Y(-self.t) - self.dim_x0 - n * self.P["gap"]
                    y_end = y - (self.P["gap"] if last else 0) - 10
                    self.c.setStrokeColor(self.Z3); self.c.setLineWidth(.4)
                    for q in pts:  # 引出线从门标注下面起，别穿过字
                        self.c.line(self.X(q), self.Y(-self.t) - self.dim_x0 + 14, self.X(q), y_end)
                    self._dim("x", y, pts, labels, reds)
                    if last:
                        self._dim("x", y - self.P["gap"], [pts[0], pts[-1]], [f"{pts[-1] - pts[0]:.0f}"], set())
                    for i in narrow:
                        mid = self.X((pts[i] + pts[i + 1]) / 2)
                        red = segs[i].get("status") == "assumed" and not self.social
                        self.c.setStrokeColor(self.RED if red else self.Z5); self.c.setLineWidth(.7)
                        self.c.line(mid, y, mid + 30, y - 22)
                        self.text_pt(mid + 36, y - 26,
                                     f"{segs[i]['value']:.0f} {segs[i].get('label', '')}" + ("（请确认）" if red else ""),
                                     self.P["call"], self.RED if red else self.INK, "l", font=self.fmed, halo=True)
                else:
                    x = self.X(self.W + self.t) + self.P["dim_y0"] + n * self.P["gap"]
                    x_end = x + (self.P["gap"] if last else 0) + 10
                    self.c.setStrokeColor(self.Z3); self.c.setLineWidth(.4)
                    for q in pts:
                        self.c.line(self.X(self.W + self.t) + 8, self.Y(q), x_end, self.Y(q))
                    self._dim("y", x, pts, labels, reds)
                    if last:
                        self._dim("y", x + self.P["gap"], [pts[0], pts[-1]], [f"{pts[-1] - pts[0]:.0f}"], set())
                    for i in narrow:
                        mid = self.Y((pts[i] + pts[i + 1]) / 2)
                        red = segs[i].get("status") == "assumed" and not self.social
                        self.c.setStrokeColor(self.RED if red else self.Z5); self.c.setLineWidth(.7)
                        self.c.line(x, mid, x + 16, mid)
                        # 引出字垫白底压在总长线旁，线断一小截没关系，数读得清要紧。
                        # 确认过的窄段（北卧室那个 120）只写黑字数，别还挂着请确认
                        self.text_pt(x + 20, mid - 4.5,
                                     f"{segs[i]['value']:.0f}" + (" 请确认" if red else ""),
                                     self.P["dim"] - 1 if not red else self.P["call"], self.RED if red else self.INK,
                                     "l", font=self.fmed, halo=True)

    def _dim(self, axis, at, pts, labels, reds):
        """at 是页面 pt（x 链的 y 或 y 链的 x），pts 是 mm。"""
        from reportlab.pdfbase import pdfmetrics
        c = self.c
        c.setStrokeColor(self.Z5)
        c.setLineWidth(.6)
        if axis == "x":
            c.line(self.X(pts[0]), at, self.X(pts[-1]), at)
            for q in pts:
                c.line(self.X(q) - 4.5, at - 4.5, self.X(q) + 4.5, at + 4.5)
        else:
            c.line(at, self.Y(pts[0]), at, self.Y(pts[-1]))
            for q in pts:
                c.line(at - 4.5, self.Y(q) - 4.5, at + 4.5, self.Y(q) + 4.5)
        for i, lab in enumerate(labels):
            if not lab:
                continue
            mid = (pts[i] + pts[i + 1]) / 2
            c.saveState()
            c.translate(self.X(mid) if axis == "x" else at,
                        at if axis == "x" else self.Y(mid))
            if axis == "y":
                c.rotate(90)
            w = pdfmetrics.stringWidth(lab, self.fmed, self.P["dim"])
            c.setFillColor(self.WHITE)
            c.rect(-w / 2 - 5, -self.P["dim"] * .65, w + 10, self.P["dim"] * 1.3, stroke=0, fill=1)
            c.setFillColor(self.RED if i in reds else self.INK)
            c.setFont(self.fmed, self.P["dim"])
            c.drawCentredString(0, -self.P["dim"] * .35, lab)
            c.restoreState()

    # ---------- 侧栏 ----------
    def sidebar(self):
        c, room = self.c, self.room
        px, width = self.PW - self.P["side"], self.P["side_w"]
        y = self.PH - self.P["side_y"]

        def head(s, col=None):
            nonlocal y
            c.setFillColor(col or self.INK)
            c.setFont(self.fbold, self.P["head"])
            c.drawString(px, y, s)
            y -= self.P["head"] + 9

        def para(s, size=None, col=None, lead=None, indent=0, font=None):
            size = size or self.P["body"]; lead = lead or self.P["lead"]
            nonlocal y
            c.setFillColor(col or self.Z5)
            c.setFont(font or self.font, size)
            for ln in self.wrap(s, size, width - indent):
                c.drawString(px + indent, y, ln)
                y -= lead

        head("尺寸核对")
        for chk in self.report.checks:
            para(chk, col=self.INK)
            y -= 3
        y -= 12
        questions = [q for q in room.get("open_questions") or [] if not q.get("resolved")]
        if questions:
            head("待确认（原图未标注）", self.RED)
            for q in questions:
                para("- " + q["question"], col=self.INK)
                if q.get("assumed_value"):
                    para(f"先按「{q['assumed_value']}」画", self.P["body"] - .5, indent=12)
                y -= 5
            y -= 12
        # room.height 这类字段名警告不进客户图：待确认里已经用人话问过了，
        # 侧栏再列一遍英文名只会占地方。重叠之类的真警告保留
        warns = [w for w in self.report.warnings if not w.startswith("room.")]
        if warns:
            head("校验提醒")
            for w in warns[:6]:
                para("- " + w.split("：")[0], self.P["body"] - .5)
            y -= 12
        head("说明")
        for s in room.get("notes") or []:
            para(s)
        if any(f.get("elevation", 0) >= 1000 or f["kind"] == "upper_cabinet"
               for f in room.get("furniture") or []):
            para("台面以上的柜子用虚线表示。")
        para("红字都是推断值，不是原图上标的数。")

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
            self.text_pt(self.X(s["x"] + s["width"] / 2), self.Y(s["y"] + s["depth"] / 2), s.get("label", ""), self.P["lab"], self.Z5, font=self.fmed)
        furn = sorted(self.room.get("furniture") or [], key=lambda f: f.get("elevation", 0))
        for f in furn:
            self.draw_furniture(f)
        self.draw_walls()
        for f in furn:
            if f["kind"] not in ("sink", "stove"):
                self.label_furniture(f)
        self.draw_dims()

        if self.social:
            c.setFillColor(self.INK)
            c.setFont(self.fbold, self.P["title"])
            c.drawString(30, self.PH - 48, f"{self.room['name']}平面图")
            c.setFont(self.font, self.P["subt"])
            c.setFillColor(self.Z5)
            c.drawString(30, self.PH - 74,
                         f"内空 {W:.0f} × {D:.0f}  /  单位 mm  /  比例 1:{self.scale}")
            nx, ny = self.PW - 52, self.PH - 46
            c.setStrokeColor(self.INK); c.setLineWidth(.8); c.circle(nx, ny, 18)
            p = c.beginPath()
            p.moveTo(nx, ny + 16); p.lineTo(nx - 5, ny - 4); p.lineTo(nx, ny)
            p.lineTo(nx + 5, ny - 4); p.close()
            c.setFillColor(self.INK); c.drawPath(p, stroke=0, fill=1)
            c.setFont(self.fmed, self.P["north"]); c.drawCentredString(nx, ny - 16, "北")
            c.showPage(); c.save()
            return self.scale
        c.setStrokeColor(self.INK)
        c.setLineWidth(1.2)
        fr = self.P["frame"]
        c.rect(fr, fr, self.PW - 2 * fr, self.PH - 2 * fr)
        c.setFillColor(self.INK)
        c.setFont(self.fbold, self.P["title"])
        c.drawString(self.P["frame"] + 18, self.PH - self.P["frame"] - 30, f"{self.room['name']}平面布置图")
        c.setFont(self.font, self.P["subt"])
        c.setFillColor(self.Z5)
        src = {"real-desensitized": "根据手绘草图按标注尺寸绘制", "synthetic": "合成例子，不对应真实客户",
               "photo": "根据现场照片和量尺绘制", "measured": "根据现场量尺绘制"}.get(
            (self.room.get("source") or {}).get("kind"), "按房间 JSON 绘制")
        c.drawString(self.P["frame"] + 18, self.PH - self.P["frame"] - 50,
                     f"{src}  /  单位 mm  /  比例 1:{self.scale}（{self.paper} 打印）  /  内空 {W:.0f} × {D:.0f}")
        if self.draft:
            c.setFillColor(self.RED)
            c.setFont(self.fmed, self.P["draft"])
            c.drawString(self.P["frame"] + 18, self.PH - self.P["frame"] - 68, "方案稿：还有待确认项，确认前不要照这个下单")
        # 指北针
        nx, ny = self.PW - self.P["frame"] - 34, self.PH - self.P["frame"] - 30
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
        c.setFont(self.fmed, self.P["north"])
        c.drawCentredString(nx, ny - 15, "北")
        # 比例尺放侧栏底部，不跟下方尺寸链抢地方
        sx, sy = self.PW - self.P["side"], self.P["bar_y"]
        unit = 500 if self.scale <= 30 else 1000
        c.setFont(self.font, self.P["note"])
        nseg = max(2, min(5, int((self.P["side_w"] - 12) / (unit * self.S))))  # 侧栏就这么宽，别画出图框
        for i in range(nseg):
            c.setFillColor(self.INK if i % 2 == 0 else self.WHITE)
            c.setStrokeColor(self.INK)
            c.setLineWidth(.6)
            c.rect(sx + i * unit * self.S, sy, unit * self.S, 7, stroke=1, fill=1)
            c.setFillColor(self.Z5)
            c.drawCentredString(sx + i * unit * self.S, sy - 15, str(i * unit))
        c.drawCentredString(sx + nseg * unit * self.S, sy - 15, str(nseg * unit))
        self.sidebar()
        bx, by, bw, bh = self.PW - self.P["side"], self.P["tb_y"], self.P["side_w"], self.P["tb_h"]
        c.setStrokeColor(self.INK)
        c.setLineWidth(.8)
        c.rect(bx, by, bw, bh)
        c.line(bx, by + bh / 2, bx + bw, by + bh / 2)
        c.line(bx + bw / 2, by, bx + bw / 2, by + bh)
        import datetime
        cells = [("项目", self.room["name"].split("（")[0][:8]), ("图名", "平面布置图"),
                 ("比例", f"1:{self.scale} / {self.paper}"), ("日期", datetime.date.today().isoformat())]
        for i, (k, v) in enumerate(cells):
            cxp, cyp = bx + (i % 2) * bw / 2 + 9, by + bh - 17 - (i // 2) * bh / 2
            c.setFont(self.font, self.P["note"] - 1)
            c.setFillColor(self.Z5)
            c.drawString(cxp, cyp + 2, k)
            from reportlab.pdfbase import pdfmetrics
            size = self.P["main"]
            while size > 9.5 and pdfmetrics.stringWidth(v, self.fmed, size) > bw / 2 - 38:
                size -= .5
            c.setFont(self.fmed, size)
            c.setFillColor(self.INK)
            c.drawString(cxp + 28, cyp, v)
        c.showPage()
        c.save()
        return self.scale


def write_dxf(room, out: Path):
    import ezdxf
    doc = ezdxf.new("R2010")
    doc.units = ezdxf.units.MM
    # DXF 嵌不了字体，只能写引用名。对方机器装了 MiSans 就按 MiSans 显示，
    # 没装 CAD 会自己回退到默认中文字体，尺寸和位置不受影响
    doc.styles.add("MISANS", font="MiSans-Regular.ttf")
    dimstyle = doc.dimstyles.get("Standard")
    dimstyle.dxf.dimtxsty = "MISANS"
    dimstyle.dxf.dimtxt = 120  # 1:1 mm，120 高在 1:20 出图上约 17pt，手机看 DXF 预览也够大
    for n, col in [("WALL", 7), ("FURNITURE", 3), ("OVERHEAD", 8),
                   ("DOOR_WINDOW", 5), ("DIM", 1), ("TEXT", 7)]:
        doc.layers.add(n, color=col)
    m = doc.modelspace()
    r = room["room"]
    W, D, t = r["width"], r["depth"], r.get("wall_thickness", 100)

    def dr(x, y, w, h, layer):
        m.add_lwpolyline([(x, y), (x + w, y), (x + w, y + h), (x, y + h)],
                         close=True, dxfattribs={"layer": layer})

    def dt(x, y, s, h=125):
        m.add_text(s, height=h, dxfattribs={"layer": "TEXT", "style": "MISANS"}).set_placement(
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
           + ("(待确认)" if f.get("status") == "assumed" else ""), 110)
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
