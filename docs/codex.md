# 在自己电脑上用 Codex 跑这套流程

分工先说清：**人只负责装三个软件，剩下的 Codex 干。**
Blender 的界面你一次都不用打开，Codex 写脚本让它无头运行，
建模、材质、灯光、相机、渲染全在脚本里。你用大白话说要什么就行。

规矩和流程不在这份文件里，在 `AGENT.md`；Codex 的入口是仓库根目录的
`AGENTS.md`，它打开仓库就会读。这份只管一件事：把机器装通，
并且证明它通了。

## 人要装的三个软件

### 1. Blender（官方版，别装来路不明的整合包）

去 https://www.blender.org/download/ ：

- **Windows**：下载 `.msi` 安装包，一路下一步。默认装到
  `C:\Program Files\Blender Foundation\Blender 4.x\`，不用配 PATH，
  工具会自己找到，装了多个版本它取最新的。
- **Mac**：选对芯片再下，Apple Silicon（M1 以后）和 Intel 是两个包，
  下错了能打开但渲染慢得离谱。`.dmg` 打开把 Blender 拖进「应用程序」。

显卡驱动顺手更到官方最新版（NVIDIA / AMD 官网下，别只靠 Windows 更新，
系统自带驱动常缺 CUDA/OptiX，症状是 Blender 明明有独显却只用 CPU 渲）。
Mac 不用管驱动，Metal 是系统自带的。

装在非默认位置（比如 D 盘便携包）也行，告诉 Codex 设一个环境变量：

```powershell
# Windows PowerShell，永久生效（新开窗口才认）
[Environment]::SetEnvironmentVariable("SKETCH2ROOM_BLENDER", "D:\Blender\blender.exe", "User")
```

```bash
# Mac / Linux，写进 ~/.zshrc
export SKETCH2ROOM_BLENDER="/Applications/Blender.app/Contents/MacOS/Blender"
```

### 2. Python 3.10 以上

- **Windows**：https://www.python.org/downloads/ 下官方安装包，
  **第一屏把「Add python.exe to PATH」勾上**，漏了这步后面全是「找不到命令」。
  装完命令用 `py`，不要用 `python3`——Windows 上的 `python3` 多半是
  微软商店的空壳，敲下去弹商店。
- **Mac**：系统自带的 Python 偏旧且不让装包，用 python.org 的包或者
  `brew install python@3.12`。命令是 `python3`。

### 3. MiSans 字体（可选，但装了平面图好看一截）

https://hyperos.mi.com/font 下载，装 Regular / Medium / Semibold 三档。
Windows 右键「安装」就行（装到当前用户目录，工具认得那个位置），
Mac 双击装进字体册。不装也能出图，工具会退到系统中文和内置兜底字体，
只是字形少一点。PDF 会把用到的字形嵌入，你装没装都不影响别人打开。

## 第一次：拿北卧室例子证明整条链是通的

顺序不能换。先证明环境，再碰自己的房间——例子跑不通是环境问题，
自己的房间跑不通还可能是数据问题，混在一起查，半天出不来。

把仓库克隆下来，在 Codex 里打开这个目录，然后让它跑下面这串
（你自己敲也行，命令是完整的）。

**Windows（PowerShell）：**

```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python run.py tools
python run.py build examples/north-bedroom/room.json
python run.py blender examples/north-bedroom/room.json --view door --width 960 --samples 44
```

PowerShell 如果拦激活脚本（执行策略），跑一次
`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned` 再激活，
或者干脆不激活，把上面的 `python` 全换成 `.venv\Scripts\python`。

**Mac（终端）：**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python run.py tools
python run.py build examples/north-bedroom/room.json
python run.py blender examples/north-bedroom/room.json --view door --width 960 --samples 44
```

跑通长什么样：

1. `tools` 每一行都有东西，`Blender` 那行打印出真实路径。
2. `build` 打印四项对账通过（1100+900+1100=3100 那几行），
   `out/north-bedroom/` 里出现平面图 PDF/PNG/DXF、`index.html`、效果图作业单。
3. `blender` 先打印同样的对账，然后 Cycles 开始滚进度。
   **盯住 `device=` 那一行**：有独显应该写 `device=GPU OPTIX/CUDA/HIP/METAL：<显卡名>`。
   960 宽 44 采样的预览，独显大概一分钟上下，CPU 几分钟，
   这是故意的低档验证，定稿再开 `--width 1600 --samples 128`。
4. 打开 `out/north-bedroom/blender-door.png` 看一眼：两张床、900 过道、
   通长书桌、窗。几何对了，整条链就通了。

3D 查看器本地看要起服务，双击 HTML 打不开是浏览器拦 ES module，不是坏了：

```bash
python -m http.server 8000 --directory out/north-bedroom
# 然后浏览器开 http://localhost:8000/
```

## 之后每间房怎么走

你把草图照片发给 Codex，剩下的顺序 `AGENT.md` 写死了：
读图 → 房间 JSON → 尺寸链验算 → 平面图 → **它把平面图发回来问你待确认的数**
→ 你答了才出正式版和渲染。那次提问不是礼貌，窗宽层高这类草图上没有的数，
它推断得再合理也可能和现场差 300 毫米。

三视角渲染（规矩在 AGENT.md 6.3）：

```bash
python run.py blender work/room.json --view door    # 主视角看全貌
python run.py blender work/room.json --view south   # 入口视角看动线
python run.py blender work/room.json --view axo     # 俯视轴测看布局
```

细调就直接说。尺寸类（「过道再宽 100」）它会改 JSON 并重过验算，
尺寸链加不平会停下来问你哪样东西让地方；风格类（「床品灰一点」）
它改参数重渲，尺寸一个数不动。约定写在 `AGENTS.md`，它知道。

## AI 重绘那一步，在 Codex 侧有什么不同

只有这一步和原来不一样。这套流程的 AI 重绘最初用的是 Muse Image，
Codex 没有这个模型。换成你能用的就行，GPT Image、即梦、Seedream 都可以，
因为锁几何靠的是底图，不是靠某个模型自觉：

1. **作业单照用。** `run.py build` 生成的效果图作业单里，底图机位、
   中英文提示词、风格卡、数量约束、逐项验收清单全齐，提示词不绑模型。
2. **门槛要重校一次。** `run.py verify` 的通过线（2px 内 ≥65% 那组数）
   是拿原模型三张人眼核对过没漂的真图校准的，数据在
   `sketch2room/verify.py` 头上。换模型后第一组图先人眼确认硬装没漂，
   再看 verify 打出的对应率：落在 70% 上下就沿用原门槛；
   明显系统性偏高或偏低（比如没漂的图只有 55%，或者漂了的图也能过），
   就按同样方法重定——没漂的三张和一张故意配错机位的反例各量一遍，
   通过线放在两组数中间，并把新模型的名字和数据写回 `verify.py` 头上。
   不许为了让一张图过关而临时改门槛。
3. **柜门扇数永远靠人眼。** 多一扇门只多一条线，覆盖率几乎不动，
   代码抓不住。作业单的清单逐项数，Codex 能看图就让它数，你再扫一眼。
4. **没绘图 API 也能做。** 作业单本来就是为这个写的：把 3D 底图和
   提示词一起拿去任何能传图的聊天产品，手动出图，拿回来再跑
   `python run.py verify 底图.png 效果图.png` 验收。手动不丢人，
   不验收才丢人。
5. **实际用的提示词要存档。** 跟作业单放一起，别只留在聊天记录里。
   这条是真教训：第一组三视角的提示词原文就没留下来，后来靠成品反推的。

## 排坑表

| 现象 | 原因和处置 |
|---|---|
| `python3` 弹出微软商店 / 找不到命令 | Windows 用 `py`，或激活虚拟环境后用 `python`。文档里的 `python3` 是 Mac/Linux 写法 |
| PowerShell 不让激活虚拟环境 | 执行策略。`Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`，或直接用 `.venv\Scripts\python` |
| `tools` 说没找到 Blender，明明装了 | 装在非默认位置，或便携包解压在 D 盘。设 `SKETCH2ROOM_BLENDER` 指向本体，见上面。设完要新开窗口 |
| 有独显，`device=` 却打印 CPU | 先查驱动：Windows 更新自带驱动常缺 CUDA/OptiX，去 NVIDIA/AMD 官网装。笔记本再查系统图形设置有没有把 Blender 指定到核显。`--device gpu` 能让它找不到独显就直接报错，方便定位 |
| 渲染慢得不像话 | 依次看：`device=` 是不是 GPU；预览是不是开大了（先 960 宽 44 采样）；笔记本有没有插电（电池模式独显降频甚至不上）；Mac 有没有下错芯片的包 |
| 渲染出来全是噪点 | 降噪器没上。官方包自带 OpenImageDenoise，输出里有 `denoiser=` 那行；Linux 系统包没编降噪器，换官网包或把 `--samples` 开到 256+ |
| 显卡显存不足，渲染中途死 | 一间小房不该爆显存，多半是 `--width` 开太大了。降到 1600，或者 `--device cpu` 出这一张 |
| 平面图中文是方块 / 字体不对 | MiSans 没装上。`run.py tools` 的中文字体行如果写 STSong-Light，就是在用兜底。装三档 MiSans，或者设 `SKETCH2ROOM_FONT` 指向 MiSans-Regular.ttf |
| 双击 `index.html` 白屏 | `file://` 被 CORS 拦。起 `python -m http.server`，发别人发 https 链接 |
| 3D 加载不出来 | three.js 走 CDN，网络到不了。生成时加 `--offline`，文件就放输出目录里 |
| 尺寸链差几十毫米 | 这不是环境坑，是数据在拦你。回去重看原图，差 50 通常是某个数读错了，或床头板含不含在床长里想错了。不要改数据凑平 |
| Codex 说它看不了图 | 当前会话/模型没视觉。读草图这步换能看图的模型；已经有 JSON 的话校验和出图能照跑，但它必须明说没和原图核对过 |

## 迁不过去的部分，说在前面

流程、规矩、工具全在仓库里，换谁干都一样。迁不过去的是陪跑：
Codex 不会半夜自己把渲染跑完再发微信叫你，也不会记得你上周说过
「柜子不要到顶」——除非这些话写进了仓库或房间 JSON。
所以一个习惯值得养成：**定下来的偏好让它写进文件**，
风格进风格卡，房间的事进 JSON 的 notes，教训进 `AGENT.md`。
写进文件的东西，换哪个 Agent 都认得。
