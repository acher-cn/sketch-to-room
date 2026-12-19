"""房间 JSON 的读取与校验。JSON 是唯一真相，平面图、3D、效果图提示词都只读它。

校验分两级：
- error（硬门槛）：尺寸链加不平、家具出界/重叠、洞口超出墙面等。有 error 就不产出。
- warning：推断值没写依据、尺寸链的节点对不上任何家具边缘、通道偏窄等。可以产出，
  但必须进报告。

设计意图和 mxl2jianpu 的小节时值门槛一样：算术对不上就停下来，不要为了让图画出来
去改数据。尺寸链差 50mm 意味着读图读错了一个数，画得再漂亮也是错的。
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

SCHEMA_VERSION = 1
KINDS = {
    "bed", "desk", "shelf", "chair", "counter", "island", "upper_cabinet",
    "wardrobe", "fridge", "sofa", "table", "sink", "stove", "washer",
    "toilet", "shower", "vanity", "tv_stand", "generic",
}
WALLS = ("north", "south", "east", "west")


def panel_zh(panels, active, wall="south"):
    """活动扇用行业说法，不用「第 2 扇」这种要数的说法。客户说的是走中间扇，
    图上和报告里就写走中间扇，数扇数是机器的事。"""
    if panels == 3 and active == 1:
        return "中间扇"
    if panels == 2:
        return ("西扇" if active == 0 else "东扇") if wall in ("north", "south") else ("南扇" if active == 0 else "北扇")
    if active == 0:
        return "西扇" if wall in ("north", "south") else "南扇"
    if active == panels - 1:
        return "东扇" if wall in ("north", "south") else "北扇"
    return "中间扇"
FACING = ("north", "south", "east", "west")
STATUSES = ("confirmed", "assumed")


@dataclass
class Report:
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)  # 通过的对账，交付报告要引用

    @property
    def ok(self) -> bool:
        return not self.errors

    def render(self, title: str = "") -> str:
        lines = [title] if title else []
        lines += [f"  对账通过  {c}" for c in self.checks]
        lines += [f"  警告      {w}" for w in self.warnings]
        lines += [f"  错误      {e}" for e in self.errors]
        lines.append(
            f"  结论      {'通过' if self.ok else '不通过'}"
            f"（{len(self.checks)} 项对账，{len(self.warnings)} 警告，{len(self.errors)} 错误）"
        )
        return "\n".join(lines)


class RoomError(ValueError):
    pass


def load(path: str | Path) -> dict:
    path = Path(path)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RoomError(f"找不到 {path}")
    except json.JSONDecodeError as e:
        raise RoomError(f"{path} 不是合法 JSON：第 {e.lineno} 行 {e.msg}")
    if not isinstance(data, dict):
        raise RoomError(f"{path} 顶层必须是对象")
    data["_path"] = str(path)
    return data


def _num(rep, obj, key, where, *, positive=True, default=None):
    v = obj.get(key, default)
    if v is None:
        rep.errors.append(f"{where} 缺 {key}")
        return 0
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        rep.errors.append(f"{where}.{key} 必须是数字（mm），现在是 {v!r}")
        return 0
    if positive and v <= 0:
        rep.errors.append(f"{where}.{key} 必须 > 0，现在是 {v}")
    return v


def _status(rep, obj, where):
    s = obj.get("status", "confirmed")
    if s not in STATUSES:
        rep.errors.append(f"{where}.status 只能是 confirmed/assumed，现在是 {s!r}")
    if s == "assumed" and not obj.get("note"):
        rep.warnings.append(f"{where} 是推断值但没写 note：推断依据要写下来，否则没人知道该不该信")
    return s


def validate(room: dict) -> Report:
    rep = Report()
    if room.get("schema_version") != SCHEMA_VERSION:
        rep.errors.append(
            f"schema_version 必须是 {SCHEMA_VERSION}，现在是 {room.get('schema_version')!r}"
        )
    if room.get("unit", "mm") != "mm":
        rep.errors.append("unit 只支持 mm。别在 JSON 里混厘米和米，混了必错")
    for k in ("name", "room"):
        if not room.get(k):
            rep.errors.append(f"缺 {k}")

    r = room.get("room") or {}
    W = _num(rep, r, "width", "room")
    D = _num(rep, r, "depth", "room")
    H = _num(rep, r, "height", "room", default=2700)
    _num(rep, r, "wall_thickness", "room", default=100)
    if not (W and D):
        return rep
    if W > 20000 or D > 20000:
        rep.warnings.append(f"房间 {W}×{D} mm 大得不像单间：是不是把厘米写成了毫米，或者该拆成多个房间")
    for f in r.get("assumed_fields", []):
        rep.warnings.append(f"room.{f} = {r.get(f)} 是推断值（待确认）")

    ids: dict[str, str] = {}

    def claim_id(obj, where):
        i = obj.get("id")
        if not i:
            rep.errors.append(f"{where} 缺 id（改图和讨论都要靠 id 指认）")
            return where
        if i in ids:
            rep.errors.append(f"id 重复：{i}（{ids[i]} 和 {where}）")
        ids[i] = where
        return i

    furniture = room.get("furniture") or []
    openings = room.get("openings") or []
    chains = room.get("dimension_chains") or []
    spaces = room.get("spaces") or []

    # ---- 家具 ----
    boxes = []
    for n, f in enumerate(furniture):
        where = f"furniture[{f.get('id', n)}]"
        fid = claim_id(f, where)
        kind = f.get("kind", "generic")
        if kind not in KINDS:
            rep.warnings.append(f"{where}.kind={kind!r} 不认识，按 generic 方块画（可用：{'/'.join(sorted(KINDS))}）")
            f["kind"] = "generic"
        if f.get("facing", "south") not in FACING:
            rep.errors.append(f"{where}.facing 只能是 north/south/east/west")
        _status(rep, f, where)
        x = _num(rep, f, "x", where, positive=False)
        y = _num(rep, f, "y", where, positive=False)
        w = _num(rep, f, "width", where)
        d = _num(rep, f, "depth", where)
        h = _num(rep, f, "height", where, default=750)
        z = f.get("elevation", 0)
        if x < 0 or y < 0 or x + w > W or y + d > D:
            rep.errors.append(
                f"{where}「{f.get('label', fid)}」出界：占 x {x}..{x + w}、y {y}..{y + d}，"
                f"房间只有 {W}×{D}。要么尺寸读错了，要么它就不该放这儿"
            )
        if z + h > H:
            rep.errors.append(f"{where} 顶到 {z + h}，超过层高 {H}")
        boxes.append((fid, f, x, y, z, x + w, y + d, z + h))

    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            a, b = boxes[i], boxes[j]
            ox = min(a[5], b[5]) - max(a[2], b[2])
            oy = min(a[6], b[6]) - max(a[3], b[3])
            oz = min(a[7], b[7]) - max(a[4], b[4])
            if ox > 1 and oy > 1 and oz > 1:
                if a[1].get("allow_overlap") or b[1].get("allow_overlap"):
                    rep.warnings.append(f"{a[0]} 与 {b[0]} 重叠 {ox:.0f}×{oy:.0f}×{oz:.0f}，已声明 allow_overlap，放行")
                else:
                    rep.errors.append(
                        f"{a[0]}「{a[1].get('label')}」与 {b[0]}「{b[1].get('label')}」在三维里重叠 "
                        f"{ox:.0f}×{oy:.0f}×{oz:.0f} mm。真重叠就是读错了；椅子推进桌下这类有意的，"
                        f"给其中一个加 \"allow_overlap\": true 并在 note 写明"
                    )

    # ---- 门窗 ----
    for n, o in enumerate(openings):
        where = f"openings[{o.get('id', n)}]"
        claim_id(o, where)
        _status(rep, o, where)
        wall = o.get("wall")
        if wall not in WALLS:
            rep.errors.append(f"{where}.wall 只能是 north/south/east/west")
            continue
        if o.get("type") not in ("window", "door", "sliding_door", "opening"):
            rep.errors.append(f"{where}.type 只能是 window/door/sliding_door/opening")
        length = W if wall in ("north", "south") else D
        off = _num(rep, o, "offset", where, positive=False)
        w = _num(rep, o, "width", where)
        sill = o.get("sill", 0 if o.get("type") != "window" else 900)
        h = o.get("height", 2100)
        if off < 0 or off + w > length:
            rep.errors.append(f"{where} 超出{wall}墙：offset {off} + width {w} > 墙长 {length}")
        if sill + h > H:
            rep.errors.append(f"{where} 顶到 {sill + h}，超过层高 {H}")
        if o.get("type") == "sliding_door":
            p = o.get("panels", 2)
            a = o.get("active_panel", 0)
            if not (1 <= p <= 6):
                rep.errors.append(f"{where}.panels={p} 不合理")
            if not (0 <= a < p):
                rep.errors.append(f"{where}.active_panel={a} 不在 0..{p - 1}")
            rep.checks.append(f"{o.get('label', where)}：{p} 扇均分，每扇 {w / p:.0f} mm，走{panel_zh(p, a, wall)}")

    # ---- 尺寸链：本仓库的硬门槛 ----
    edges = {"x": {0, W}, "y": {0, D}}
    for _, f, x, y, _z, x2, y2, _z2 in boxes:
        edges["x"].update((x, x2))
        edges["y"].update((y, y2))
    for o in openings:
        axis = "x" if o.get("wall") in ("north", "south") else "y"
        edges[axis].update((o.get("offset", 0), o.get("offset", 0) + o.get("width", 0)))

    if not chains:
        rep.warnings.append("没有 dimension_chains：没人能验算你的读图对不对，至少给横竖各一条")
    seen_axes = set()
    for n, c in enumerate(chains):
        where = f"dimension_chains[{c.get('id', n)}]"
        axis = c.get("axis")
        if axis not in ("x", "y"):
            rep.errors.append(f"{where}.axis 只能是 x/y")
            continue
        seen_axes.add(axis)
        segs = c.get("segments") or []
        if not segs:
            rep.errors.append(f"{where} 没有 segments")
            continue
        total = c.get("total", W if axis == "x" else D)
        room_len = W if axis == "x" else D
        if not c.get("partial") and total != room_len:
            rep.errors.append(
                f"{where} 是全长尺寸链但 total={total}，房间{axis}向是 {room_len}。"
                f"局部链请加 \"partial\": true"
            )
        s = 0
        for k, seg in enumerate(segs):
            v = _num(rep, seg, "value", f"{where}.segments[{k}]")
            _status(rep, seg, f"{where}.segments[{k}]「{seg.get('label', '')}」")
            s += v
        expr = " + ".join(str(seg.get("value")) for seg in segs)
        label = c.get("label", where)
        if s != total:
            rep.errors.append(
                f"尺寸链「{label}」加不平：{expr} = {s}，应为 {total}，差 {s - total:+}。"
                f"回去重看原图是哪个数读错了，不要改数据凑平"
            )
        else:
            rep.checks.append(f"{label}：{expr} = {total}")
        # 节点对账：链上每个分界点都该落在某件家具/洞口的边缘上
        at = c.get("start", 0)
        for seg in segs[:-1]:
            at += seg.get("value", 0)
            if at not in edges[axis]:
                rep.warnings.append(
                    f"尺寸链「{label}」在 {axis}={at} 有分界点，但没有任何家具或门窗的边缘落在那儿。"
                    f"要么链写错了，要么家具坐标写错了"
                )
    for axis, zh in (("x", "横向"), ("y", "进深")):
        if chains and axis not in seen_axes:
            rep.warnings.append(f"缺{zh}尺寸链：{zh}读错了没人发现得了")

    # ---- 通道/留空 ----
    for s in spaces:
        where = f"spaces[{s.get('id', s.get('label'))}]"
        w = _num(rep, s, "width", where)
        d = _num(rep, s, "depth", where)
        narrow = min(w, d)
        if s.get("kind", "aisle") == "aisle" and narrow < 600:
            rep.warnings.append(f"通道「{s.get('label')}」净宽只有 {narrow}：600 以下人侧身都费劲，确认客户知道")
        elif s.get("kind", "aisle") == "aisle":
            rep.checks.append(f"通道「{s.get('label')}」净宽 {narrow}")

    # ---- 待确认 ----
    questions = room.get("open_questions") or []
    assumed = [f.get("id") for f in furniture + openings if f.get("status") == "assumed"]
    if assumed and not questions:
        rep.warnings.append(f"有推断值 {assumed} 但 open_questions 是空的：推断了什么就要问什么")
    for q in questions:
        if not q.get("question"):
            rep.errors.append(f"open_questions[{q.get('id')}] 缺 question")
    return rep


def confirmation_gate(room: dict) -> list[str]:
    """--final 的门。草图阶段随便出图，但图上会盖「待确认」；要出正式版，
    人必须确认过，且待确认项必须清掉或逐条标注已接受。"""
    problems = []
    conf = room.get("confirmation") or {}
    if conf.get("status") != "confirmed":
        problems.append(
            "confirmation.status 不是 confirmed。把平面图 PNG 和待确认清单发给人看，"
            "对方点头后再写 {\"status\": \"confirmed\", \"by\": \"谁\", \"date\": \"YYYY-MM-DD\"}。"
            "Agent 不能替人确认尺寸"
        )
    open_q = [q for q in room.get("open_questions") or [] if not q.get("resolved")]
    if open_q:
        problems.append(
            "还有 %d 条待确认没解决：%s。逐条问清后写 resolved（答案写进 answer），"
            "或明确写 \"resolved\": \"accepted-as-assumed\" 表示客户接受按推断走"
            % (len(open_q), "；".join(q.get("question", "?") for q in open_q))
        )
    return problems


def assumed_items(room: dict) -> list[dict]:
    return [i for i in (room.get("furniture") or []) + (room.get("openings") or [])
            if i.get("status") == "assumed"]


def wall_segments(room: dict, wall: str) -> list[tuple[float, float]]:
    """一面墙扣掉洞口之后剩下的实墙段 [(start, end), ...]，坐标沿墙长方向。"""
    r = room["room"]
    length = r["width"] if wall in ("north", "south") else r["depth"]
    holes = sorted((o["offset"], o["offset"] + o["width"])
                   for o in room.get("openings") or [] if o["wall"] == wall)
    segs, cur = [], 0
    for a, b in holes:
        if a > cur:
            segs.append((cur, a))
        cur = max(cur, b)
    if cur < length:
        segs.append((cur, length))
    return segs
