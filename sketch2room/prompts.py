"""房间 JSON -> 效果图作业单（Markdown）。

这条线不调任何图像 API。作业单把「不许漂移的东西」从 JSON 里数出来写死，
配上可直接粘贴的提示词和逐张验收清单，拿去任何一个能传图的聊天产品里都能做，
有 API key 的话照着同样的约束调图生图接口也一样。

为什么不能只给文字：实测结论是换材质可靠、凭文字长精确柜体不可靠。
模型会把四扇门画成五扇、把岛台挪个位置、把窗户开到另一面墙上，而且画得
越好看越不容易发现。所以布局必须由 3D 截图锁住，文字只管材质和氛围。
"""
from __future__ import annotations

from .model import panel_zh

WALL_ZH = {"north": "北墙", "south": "南墙", "east": "东墙", "west": "西墙"}
KIND_ZH = {"bed": "床", "desk": "书桌", "shelf": "书架", "chair": "椅子", "counter": "地柜",
           "island": "岛台", "upper_cabinet": "吊柜", "wardrobe": "衣柜", "fridge": "冰箱",
           "sofa": "沙发", "table": "桌子", "sink": "水槽", "stove": "灶具", "washer": "洗衣机",
           "toilet": "马桶", "shower": "淋浴", "vanity": "浴室柜", "tv_stand": "电视柜",
           "generic": "家具"}


# 风格卡：2026-12-19 北卧室三视角定下来的默认风格，用户看过成品说
# 「以后就按照这种风格去做」。原文提示词没留档，这段是按作业单模板
# 加成品图反推重建的，重建依据和逐项说明在 docs/style-card.md。
# 用法是整段原样带进每张图的提示词，一个字别改：三张一组里改一句
# 材质描述，床品就可能换个蓝。
STYLE_CARD = (
    "暖奶油白墙面，细腻哑光乳胶漆；浅原木色橡木地板，长条板顺过道方向铺，"
    "木纹清晰但不抢眼；定制木作（书架、书桌、床头板、床架）统一浅橡木色，"
    "和地板同色系略浅一档，平板无造型，细木纹；床品是雾蓝灰纯色棉麻被套，"
    "白枕头、白床单，被子平整铺好、垂边不超过床沿；椅子雾蓝灰布面，和床品同色；"
    "门窗框深色细框，推拉门长虹玻璃。上午十点左右的自然光从窗户斜进来，"
    "暖中性色温，阴影柔和真实，窗外是虚化的城市楼群和绿树，不过曝。"
    "真实室内摄影，24mm 左右广角，横平竖直。生活气息克制：书架上有书、"
    "桌面最多一盏台灯几本书，不要绿植墙、装饰画、抱枕堆和样板间陈设。"
)

# 机位专属约束。通用约束管不住机位特有的翻车，这几句是实测补的。
VIEW_CONSTRAINTS = {
    "door": "主视角：窗户和它两侧的柜体是画面中心，窗外景色虚化，不要把窗画大。",
    "entry": "入口视角：门扇分界和通道位置是这张图的主角，门扇数、活动扇位置不许变，不要把门改成平开门或洞口。",
    "axo": "俯视轴测：保留剖切，不要把淡出的墙和天花补回来，不要给房间加屋顶；剖切面和底座保持干净的模型感。",
}


def countable(room: dict) -> list[str]:
    """效果图上数得出来、也最容易画错的东西。验收时逐条数。"""
    items = []
    from collections import Counter
    kinds = Counter(f["kind"] for f in room.get("furniture") or [])
    for kind, n in sorted(kinds.items()):
        if n > 1 or kind in ("bed", "fridge", "island", "sofa"):
            items.append(f"{KIND_ZH.get(kind, kind)} {n} 件")
    for f in room.get("furniture") or []:
        det = f.get("detail") or {}
        if det.get("doors"):
            items.append(f"「{f.get('label', f['id'])}」({f['id']}) 柜门 {det['doors']} 扇"
                         + (f"，抽屉组 {det['drawers']} 组" if det.get("drawers") else ""))
        if det.get("burners"):
            items.append(f"灶头 {det['burners']} 个")
        if det.get("columns"):
            items.append(f"「{f.get('label', f['id'])}」({f['id']}) {det['columns']} 列 × {det.get('rows', '?')} 层")
    for o in room.get("openings") or []:
        if o["type"] == "sliding_door":
            items.append(f"{WALL_ZH[o['wall']]}推拉门 {o.get('panels', 2)} 扇，走{panel_zh(o.get('panels', 2), o.get('active_panel', 0), o['wall'])}")
        elif o["type"] == "window":
            items.append(f"{WALL_ZH[o['wall']]}窗户 1 扇（宽 {o['width']}，窗台 {o.get('sill', 900)}）"
                         + ("，窗宽待确认" if o.get("status") == "assumed" else ""))
        elif o["type"] == "door":
            items.append(f"{WALL_ZH[o['wall']]}平开门 1 扇")
    return items


def layout_lines(room: dict) -> list[str]:
    r = room["room"]
    lines = [f"房间内空 {r['width']} × {r['depth']} mm，层高 {r.get('height', 2700)}。"]
    for chain in room.get("dimension_chains") or []:
        lines.append(f"{chain.get('label', chain['axis'])}："
                     + "、".join(f"{s.get('label', '')} {s['value']}" for s in chain["segments"])
                     + f"，合计 {chain.get('total', sum(s['value'] for s in chain['segments']))}。")
    for f in room.get("furniture") or []:
        lines.append(f"{f.get('label', f['id'])}（{f['id']}）{f['width']}×{f['depth']}×{f.get('height', 750)}"
                     + (f"，离地 {f['elevation']}" if f.get("elevation") else "")
                     + f"，正面朝{WALL_ZH[f.get('facing', 'south')][0]}"
                     + ("（推断值）" if f.get("status") == "assumed" else ""))
    return lines


def render_brief(room: dict, style: str = "") -> str:
    name = room["name"]
    style = style or (room.get("style") or {}).get("card") or STYLE_CARD
    counts = countable(room)
    count_text = "；".join(counts)
    view_text = "\n".join(f"- `{k}`：{v}" for k, v in VIEW_CONSTRAINTS.items())
    pending = [q for q in room.get("open_questions") or [] if not q.get("resolved")]
    out = f"""# {name} · 效果图作业单

由 `run.py prompts` 从房间 JSON 生成。JSON 改了就重新生成，别手改这份作业单里的数字。

**先说清楚这张图能证明什么。** 效果图定感觉，平面图定尺寸。图上柜门多一扇、
过道看着比实际宽，都是模型顺手干的，不代表方案变了。交付时要跟客户明说，
也不要拿效果图去下单。

## 第 1 步：截 3D 底图（布局靠它锁住）

先 `python3 run.py 3d <room.json> -o out`，起个静态服务打开，或者直接用链接加参数截图：

| 视角 | 链接参数 | 用途 |
|---|---|---|
| 主视角（门口人眼） | `?view=door&ui=0&still=1` | 看全貌，客户第一眼看到的样子 |
| 入口视角 | `?view=entry&ui=0&still=1` | 看动线：站在门对面回头看门扇和通道，轴测里门墙被剖切，只有这张能证明门 |
| 俯视轴测 | `?view=axo&ui=0&still=1` | 看布局：娃娃屋剖切，一张看清家具占多少、过道剩多少。别拿正俯视 top 当效果图，窗会像天窗 |
| 自选角度 | 打开页面拖到想要的角度，用浏览器截图 | 只有三视角答不出的问题才加第四张（L 型柜体拐过去那面） |

三视角是默认套餐，每张答一个不同的问题。俯视轴测的提示词要多写一句
「保留剖切，不要把淡出的墙和天花补回来」，不写模型会好心把房间修完整。

底图要求：白天、关掉尺寸标注、家具齐全、不要裁掉墙角。底图丑没关系，
它的任务是把墙、窗、柜体的位置和数量钉死。

有现场毛坯照片的话可以另走一条：照片换材质。注意毛坯照片纹理太少，
大白墙加水泥地，模型很容易整面墙重画、把窗户挪走。照片那条只适合看
「这面墙刷这个颜色什么感觉」，柜体布局还是以 3D 底图为准。

## 第 2 步：准备参考图（可选，但很有用）

- 客户看中的柜门、台面、地板、床品的产品图，一样一张，白底或场景图都行。
- 传图顺序写进提示词里：「图 1 是布局底图，图 2 是柜门样式，图 3 是地板」。
  不写顺序，模型会把产品图当布局。
- 产品图只借材质和样式。产品图里的柜子有几扇门跟我们无关，这句要在提示词里明说。

## 第 3 步：提示词

### 中文版（国内聊天产品直接粘贴）

> 图 1 是这个房间的 3D 布局图，请把它渲染成真实的室内摄影照片。
> **布局完全照图 1，不要改动任何结构**：墙、窗户和门的位置不变，家具的位置、
> 大小和数量不变，不要增加也不要删除家具，不要把房间画得比实际宽敞。
> 具体数量必须对：{count_text}。
> 风格：{style}。自然光从窗户进来，白天，真实的阴影和反射，
> 生活气息但整洁，不要样板间的空旷感。
> 相机位置和视角与图 1 一致，广角不要超过 24mm 的畸变。
> 不要出现文字、尺寸标注、水印、人物。

给了产品参考图时再加一句：

> 图 2 起是材质和样式参考，只借用它们的颜色、纹理和款式，
> 不要照抄参考图里的房间布局和柜体数量。

### English（图生图接口或海外产品）

> Turn image 1, a 3D layout render of this room, into a photorealistic interior
> photograph. Keep the layout exactly as in image 1: same walls, window and door
> positions, same furniture in the same places at the same sizes and counts.
> Do not add or remove furniture, do not make the room look larger than it is.
> Style: {style}. Daylight through the window, realistic shadows and reflections,
> lived-in but tidy. Same camera position and framing as image 1.
> No text, no dimension labels, no watermark, no people.

图生图接口的参数方向：结构约束开到偏高（denoise / strength 中低档，或开
depth / canny 控制），一次出 4 张挑。约束太低布局就飘，太高会把 3D 的
塑料感一起留下来。先从中间档试，宁可多试两轮。

机位专属约束，对应那张图把那句加进提示词：

{view_text}

## 第 3.5 步：三张一组怎么保风格统一

三张分开抽，风格必然各走各的：床品三个蓝、地板三个色温。顺序固定下来：

1. **先只出主视角，定风格。** 这张过了几何核对、风格看着对，才有资格当后两张的参考。
2. **后两张每张都带主视角成品当风格参考图**（模型支持多图时）：「图 1 是这张的布局底图，图 2 是同一间房已经定稿的主视角，材质、颜色、光线时段完全照图 2，只换机位，不要照抄图 2 的构图。」不支持多图的，就靠风格卡原样带，抽卡次数要多备。
3. **同一组共用同一张风格卡、同一个光线时段。** 风格卡在提示词里整段原样出现，别为某一张顺手改词。客户要换风格，就整组换卡重出，不许一张新两张旧。
4. **交付前三张并排看。** 逐项对：墙面、地板、木作、床品的颜色是不是一个色，床的样式（床头板、床架、被子铺法）是不是同一张床，光线方向和色温是不是同一个上午。有一张出戏就只重抽那张，参考图还是主视角定稿。

参考图说明：北卧室那组三视角成品就是这张风格卡的实物样本。以后做新房间、模型支持多图时，可以把北卧室主视角当风格参考喂进去（只借材质和光线，布局以新房间底图为准，这句要写进提示词）。

## 第 4 步：逐张验收（这步不能省，画得好看不算数）

先跑代码核对，再人眼数。代码那步：

```
python3 run.py verify 底图.png 效果图.png --overlay 核对图.png
```

它量底图的硬装边缘在效果图里还找不找得到（800px 口径，2px 内 ≥65%、
6px 内 ≥78%、中位距离 ≤2px，门槛是北卧室三视角真图校准的）。
不过就打回重出，不要修图凑。过了也不等于全对：多一扇柜门只多一条线，
代码抓不住，软装和风格它更不懂。下面的清单照样逐条数。


把效果图和 3D 底图并排看，逐条数。有一条对不上，这张就只能当意向图，
要么重抽，要么在交付说明里写明哪里不准。

"""
    for c in counts:
        out += f"- [ ] 数：{c}\n"
    out += """- [ ] 窗户和门还在原来的墙上，位置没挪，窗外不是离谱的风景
- [ ] 过道和通道的宽窄感跟平面图一致，没被画宽敞
- [ ] 没有多出来的家具、吊灯、绿植墙、装饰画占掉柜子的位置
- [ ] 柜门拉手方向、抽屉位置跟底图一致
- [ ] 透视正常：墙角是直的，台面不弯，门框不歪
- [ ] 没有文字、水印、奇怪的插座和开关（模型爱乱画插座）
- [ ] 材质是客户选的那种，不是模型自己换的高级感配色

常见翻车和处置：

| 现象 | 怎么办 |
|---|---|
| 柜门扇数不对 | 别修图，重抽。提示词里把扇数单独再强调一遍，或提高结构约束 |
| 房间变宽敞了 | 底图视角太广角。换门口人眼视角，提示词加「不要把房间画得比实际大」 |
| 窗户跑到另一面墙 | 毛坯照片那条线的通病。回到 3D 底图，别在照片上较劲 |
| 多了不存在的家具 | 提示词里列全家具清单并写「除此之外不要任何家具」 |
| 塑料感重 | 结构约束太高。降一档，或者先出图再单独跑一遍材质增强 |

## 布局事实（提示词里的数字都来自这里）

"""
    out += "\n".join(f"- {ln}" for ln in layout_lines(room))
    if pending:
        out += "\n\n## 还没确认的事（效果图里按推断画的，要告诉客户）\n\n"
        out += "\n".join(f"- {q['question']}（先按「{q.get('assumed_value', '推断值')}」画）" for q in pending)
    out += """

## 交付时怎么说

「这是按平面图尺寸渲染的效果参考，布局和柜体数量我逐项核对过，
材质和软装是示意。尺寸以平面图为准，还有 X 项待你确认，确认前别照效果图下单。」

如果有哪张没过验收但你觉得好看想给客户看，标明「意向图，布局不准」。
不标，就是拿一张错图让客户做决定。
"""
    return out
