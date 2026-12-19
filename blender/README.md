# Blender 渲染：尺寸严格的那张图

`render_room.py` 读房间 JSON，在 Blender 里按真实尺寸建场景，用 Cycles 出图。
墙、窗、推拉门扇数、书架格数、过道宽度都来自 JSON，所以这张图的几何不会漂——
它跟平面图是同一份数据画的。床品褶皱、书的颜色、窗外楼群是软装示意，
不在 JSON 里。

```bash
python run.py blender examples/north-bedroom/room.json --view door
```

别直接跑渲染脚本。`run.py blender` 会自己找到 Blender 本体
（Windows 官方安装器不进 PATH，Mac 的躲在 .app 里，路径探测在
`sketch2room/blender.py`），而且**先过尺寸链校验再渲染**——
直接跑脚本能绕过门槛，一张几何精确但数据错了的图比不出图更危险。
`--dry-run` 只校验并打印将要跑的命令。安装和排坑看 `docs/codex.md`。

- `--view door`（门口朝窗，默认）、`diag`（斜角）、`south`（窗边朝门，看推拉门）、
  `home`（剖切全景）、`axo`（俯视轴测娃娃屋，跟查看器 `?view=axo` 同机位）。
  三视角默认 door + south 一类反向机位 + axo，规矩在 AGENT.md 6.3
- `--width 1280 --samples 44` 是无显卡时的实用档；`--blend out/room.blend` 顺手存场景
- `--device auto`（默认）有独显用独显，OptiX/CUDA/HIP/Metal 依次试，没有才退 CPU。
  输出里 `device=` 那行写明实际用的卡；有独显却打印 CPU，先查官方驱动

## 三条路线怎么分工

| | 尺寸 | 画面 | 成本 |
|---|---|---|---|
| three.js 查看器 | 对 | 糙，塑料感 | 秒开，客户自己转 |
| Blender Cycles | 对 | 真光影，但材质做多像取决于脚本 | 无显卡一间小房十来分钟 |
| AI 拿底图重绘 | 实测贴得很紧，但没人能保证 | 最像照片 | 一分钟，要逐张核对 |

推荐组合：平面图下单、查看器讲布局、Blender 出一张「尺寸我敢负责」的图，
AI 重绘只当氛围参考，而且必须拿底图轮廓叠着核对过再发客户。

AI 那条我们实测过（北卧室，门口和推拉门两个机位各一张）：给足约束时
窗框、床头板、门扇分界跟底图差 0–5 像素，床宽和过道的像素比 363:297，
正好是 1100:900。漂的是软装——被子垂过床沿，让过道前景看着比 900 窄；
它还自己加了台灯和书。所以结论不是「AI 不准别用」，而是「硬装轮廓这次
锁住了，软装和下一次抽卡都不保证，核对这步省不掉」。

## 无头环境的坑（都真踩过）

- **EEVEE 无头直接崩**，缺 `libEGL.so.1`。没显卡就老实 Cycles CPU。
- **Debian/Ubuntu 的 blender 包没编降噪器**，`denoiser` 枚举是空的，
  室内图只能靠堆采样。去 blender.org 下官方包，OpenImageDenoise 是现成的，
  44 次采样就干净。
- 小窗室内是 Cycles 最难的场景，光从一个小口进。脚本把漫反射反弹砍到 3、
  开了自适应采样和间接光钳制；没有这几项，4 核机器上 960 宽 48 采样要 11 分钟，
  有了以后 640 宽预览约 2 分钟、1280 宽成图十来分钟。
- 面积光本身会被相机看见，不关 `visible_camera` 就是窗外糊一块白板。
- Principled 的 Alpha 在 Cycles 里不等于透光，玻璃要单独搭 Transparent 混合。

目标人群不会用 Blender 界面没关系：Agent 写脚本跑无头渲染，人只看图。
脚本一次写好，每间房换一份 JSON 就能复用，成本不在人身上，在渲染时间上。
