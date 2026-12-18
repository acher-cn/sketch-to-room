# 房间 JSON 格式

一份 JSON 一间矩形房。平面图、3D、效果图作业单都只读它，
所以改尺寸只改这里，然后重新 `build`。不要去改生成的 HTML 里的数字。

坐标：原点在房间内墙西南角，`x` 西→东，`y` 南→北，单位一律毫米。
原图没标朝向就自己定一个并在 `source.note` 里写明。

## 最小可用例子

```json
{
  "schema_version": 1, "unit": "mm", "name": "次卧", "slug": "bedroom-2",
  "room": {"width": 3000, "depth": 3600, "height": 2700, "wall_thickness": 100,
           "assumed_fields": ["height", "wall_thickness"]},
  "dimension_chains": [
    {"id": "width", "axis": "x", "label": "总宽", "total": 3000,
     "segments": [{"label": "衣柜", "value": 600}, {"label": "通道", "value": 900},
                  {"label": "床", "value": 1500}]},
    {"id": "depth", "axis": "y", "label": "进深", "total": 3600,
     "segments": [{"label": "床尾通道", "value": 1600}, {"label": "床长", "value": 2000}]}],
  "openings": [{"id": "door", "type": "door", "wall": "south", "offset": 200,
                "width": 800, "height": 2100, "label": "门"}],
  "furniture": [{"id": "bed", "kind": "bed", "label": "床", "x": 1500, "y": 1600,
                 "width": 1500, "depth": 2000, "height": 450, "facing": "south"}],
  "open_questions": [], "confirmation": {"status": "pending"}
}
```

完整的看 `examples/`，北卧室那份把推断值、待确认、推拉门都演示了。

## 顶层字段

| 字段 | 说明 |
|---|---|
| `schema_version` | 必须是 1 |
| `unit` | 只能是 `mm`。混厘米和米必错，所以工具不接受别的 |
| `name` / `slug` | 名字进图面标题，slug 进文件名 |
| `source` | `kind`：`photo` / `measured` / `real-desensitized` / `synthetic`；`note` 写输入是什么、朝向怎么定的 |
| `room` | `width` `depth` `height` `wall_thickness`，都是内空。推断的字段名列进 `assumed_fields` |
| `style` | `floor`（`oak` 或 `tile`）、`wall_color`、`description`。description 会进 3D 标题和效果图提示词 |
| `dimension_chains` | 见下，硬门槛 |
| `openings` / `furniture` / `spaces` | 门窗、家具、通道 |
| `open_questions` | 待确认清单 |
| `confirmation` | `{"status": "pending"}` 或真人确认后的 `{"status": "confirmed", "by": "谁", "date": "2026-12-19"}` |
| `notes` | 进平面图侧栏的说明 |

## dimension_chains

横竖各至少一条全长链。`segments` 照原图上标的分段写，`total` 是房间那个方向的全长。
加不平，工具就不产出，并告诉你差多少。

局部链（比如只量了柜子那一段）加 `"partial": true`，可以带 `start` 表示从哪儿开始。
分段可以标 `status: "assumed"`，图上会用红字。

校验器还会检查链上的分界点：每个分界点都该落在某件家具或门窗的边缘上。
落不上就警告——要么链错了，要么家具坐标错了。

## openings

| 字段 | 说明 |
|---|---|
| `type` | `window` / `door`（平开）/ `sliding_door` / `opening`（门洞不装门） |
| `wall` | `north` `south` `east` `west` |
| `offset` | 沿墙的起点。南北墙从西边量起，东西墙从南边量起 |
| `width` `height` `sill` | 洞口宽高和窗台高。门 `sill` 是 0，窗默认 900 |
| `panels` `active_panel` | 推拉门几扇、走第几扇（从 0 数）。活动扇在 3D 里能滑开 |
| `status` `note` | `assumed` 时 note 必写依据 |

洞口上方的墙会自动补出来，所以上梁不用单独建模：门高 2300、层高 2700，
上面那 400 就是梁。

## furniture

`x` `y` 是占地的西南角，`width` 沿 x，`depth` 沿 y，`height` 是本件的高度，
`elevation` 是离地高度（吊柜 1550，桌面上的书架 750，台面上的水槽 900）。
重叠检查是三维的，所以书架压在书桌上不算重叠，椅子推进桌下算——
那种加 `"allow_overlap": true` 并在 note 写明。

`facing` 是正面朝哪：床的正面是床尾，柜子是开门那面，椅子是人坐着看的方向，
水槽和灶具跟它所在的柜子一致。

`detail` 里写数得出来的东西，平面图和 3D 按它画，效果图验收清单从它生成：
`doors`、`drawers`（抽屉组数）、`burners`、`columns`、`rows`。

| kind | 画法 |
|---|---|
| `bed` | 床架、床头板、床垫、被褥、枕头 |
| `counter` `island` | 地柜/岛台：柜门、抽屉组、踢脚、挑出的台面 |
| `upper_cabinet` `wardrobe` | 吊柜/衣柜：柜门和拉手，平面图上吊柜用虚线 |
| `shelf` | 书架：列、层、书 |
| `desk` `table` `chair` `sofa` `tv_stand` `vanity` | 桌椅沙发 |
| `fridge` `washer` `sink` `stove` `toilet` `shower` | 厨卫。sink 带龙头，stove 按 `burners` 画灶头 |
| `generic` | 不认识的东西画成方块，尺寸和标签照样对 |

## spaces 和 open_questions

`spaces` 是通道和留空，平面图上虚线框加标签，校验器会提醒净宽 600 以下的。
它不参与重叠检查。

`open_questions` 每条：`question`（问人的话）、`affects`（影响哪些 id）、
`assumed_value`（先按什么画的）。解决了就加 `resolved` 和 `answer`；
用户说按推断走，`resolved` 写 `"accepted-as-assumed"`。

## 校验器查什么

错误（不产出）：尺寸链加不平、全长链的 total 对不上房间、家具出界、三维重叠、
顶到层高以上、门窗超出墙面、id 重复、字段类型不对。

警告（能产出，但要进报告）：推断值没写依据、分界点对不上边缘、缺某个方向的链、
通道太窄、有推断值却没有待确认清单、不认识的 kind。

校验只证明算术。把书架读成衣柜、两个数一起读错但加平了，它抓不住，
所以成品必须和原图对一遍。
