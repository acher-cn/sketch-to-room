"""效果图几何核对：底图的硬装边缘，在重绘图里还找不找得到。

提示词是请求，这一步是验收。模型答应「不改结构」不算数，得量。

量法：两张图统一到 800px 宽，各自抽强边缘。对底图的每个边缘像素，
算它离重绘图最近的边缘有多远（多源 BFS）。布局没漂时，墙线、窗框、
柜体分界、门扇线都该在原位几像素内；柜子挪了、窗换了墙、房间被
画宽敞，对应那批边缘就找不到对应，覆盖率立刻掉下来。

门槛是拿北卧室三视角真图校准的（2026-12-19，Muse Image 重绘，
逐项人眼核对过没漂的三张）：

    主视角    2px 内 76.3%   6px 内 83.0%   中位距离 0
    推拉门    2px 内 74.9%   6px 内 85.0%   中位距离 1
    俯视轴测  2px 内 76.9%   6px 内 87.5%   中位距离 0
    拿 Blender 渲染当底图比主视角重绘：81.3% / 95.1%，两条线对得上
    反例（主视角底图配推拉门效果图） 2px 内 27.3%，6px 内 45.5%

所以通过线定在 2px 内 ≥65%、6px 内 ≥78%、中位 ≤2px。留了余量，
因为软装（被子垂边、枕头形变）和光影本来就会让一部分底图边缘消失，
那不是漂移。这个脚本验的是硬装轮廓还在不在原位，验不了柜门扇数
（多一扇门只多一条线，覆盖率几乎不动），扇数还得照作业单逐项数。
"""
from __future__ import annotations

from collections import deque
from pathlib import Path

PASS_2PX = 0.65
PASS_6PX = 0.78
PASS_MEDIAN = 2.0


def _edges(path, width=800, threshold=28, size=None):
    import numpy as np
    from PIL import Image
    im = Image.open(path).convert("L")
    if size is None:
        size = (width, round(im.height * width / im.width))
    a = np.asarray(im.resize(size)).astype(float)
    gx = np.zeros_like(a); gy = np.zeros_like(a)
    gx[:, 1:-1] = a[:, 2:] - a[:, :-2]
    gy[1:-1] = a[2:] - a[:-2]
    return np.hypot(gx, gy) > threshold, size, im.size


def _distance(mask):
    import numpy as np
    h, w = mask.shape
    d = np.full((h, w), 10 ** 6, int)
    d[mask] = 0
    q = deque(zip(*np.where(mask)))
    while q:
        y, x = q.popleft()
        for yy, xx in ((y-1, x), (y+1, x), (y, x-1), (y, x+1)):
            if 0 <= yy < h and 0 <= xx < w and d[yy, xx] > d[y, x] + 1:
                d[yy, xx] = d[y, x] + 1
                q.append((yy, xx))
    return d


def verify(base, render, overlay=None) -> dict:
    """返回指标字典；overlay 给路径就顺手出轮廓叠图（红=底图边缘）。"""
    import numpy as np
    B, size, orig_b = _edges(base)
    R, _, orig_r = _edges(render, threshold=22, size=size)
    aspect = abs(orig_b[0]/orig_b[1] - orig_r[0]/orig_r[1]) / (orig_b[0]/orig_b[1])
    d = _distance(R)[B]
    m = {
        "base_edges": int(B.sum()),
        "within_2px": float((d <= 2).mean()),
        "within_6px": float((d <= 6).mean()),
        "median_px": float(np.median(d)),
        "aspect_diff": float(aspect),
    }
    m["passed"] = (m["within_2px"] >= PASS_2PX and m["within_6px"] >= PASS_6PX
                   and m["median_px"] <= PASS_MEDIAN and aspect < 0.03)
    if overlay:
        from PIL import Image
        im = Image.open(render).convert("RGB").resize(size)
        a = np.asarray(im).copy()
        a[B] = (220, 30, 30)
        Image.fromarray(a).save(overlay)
        m["overlay"] = str(overlay)
    return m


def render_report(m: dict, base, render) -> str:
    verdict = "过（硬装轮廓在原位）" if m["passed"] else "不过，打回重出，别修图凑"
    return "\n".join([
        f"底图   {Path(base).name}",
        f"效果图 {Path(render).name}",
        f"底图强边缘 {m['base_edges']} 个像素（800px 宽口径）",
        f"2px 内找到对应  {m['within_2px']:.1%}（门槛 ≥{PASS_2PX:.0%}）",
        f"6px 内找到对应  {m['within_6px']:.1%}（门槛 ≥{PASS_6PX:.0%}）",
        f"中位距离 {m['median_px']:.0f}px（门槛 ≤{PASS_MEDIAN:.0f}），长宽比差 {m['aspect_diff']:.1%}",
        f"结论：{verdict}。",
        "提醒：这只验硬装轮廓。柜门扇数、软装、风格一致性还得人眼数，清单在作业单里。",
    ])
