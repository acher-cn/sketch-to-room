"""跨平台找到 Blender 本体，并拼出无头渲染命令。

为什么要有这一层：Blender 官方安装器在 Windows 上默认不进 PATH，
Mac 上它躲在 .app 包里。让不会软件的人去抄
`C:\\Program Files\\Blender Foundation\\Blender 4.5\\blender.exe`
这种带版本号的路径，换台机器、升一次级就失效，Agent 还容易把
版本号猜错。所以路径探测放代码里，文档只说「装好就行，剩下的
它自己找」。

查找顺序：
1. 环境变量 SKETCH2ROOM_BLENDER（也认通用的 BLENDER_PATH）。指了就
   只认它，指错了报错说清，不悄悄退回去用别的版本。
2. PATH 里的 blender。
3. 各平台官方安装器的默认位置，装了多个版本取版本号最大的。

这个模块只拼命令不跑渲染，方便测试和 --dry-run。真正执行在 cli.py。
"""
from __future__ import annotations

import os
import platform
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RENDER_SCRIPT = ROOT / "blender" / "render_room.py"
ENV_VARS = ("SKETCH2ROOM_BLENDER", "BLENDER_PATH")
VIEWS = ("door", "diag", "south", "home", "axo")


class BlenderNotFound(Exception):
    pass


def _version_key(path: Path):
    """从路径里抠版本号排序，Blender 4.5 要排在 Blender 4.2 和无版本号前面。"""
    nums = re.findall(r"(\d+)\.(\d+)", str(path))
    return tuple(int(n) for pair in nums for n in pair) or (0,)


def _windows_candidates(env) -> list[Path]:
    roots = []
    for var in ("ProgramFiles", "ProgramFiles(x86)", "ProgramW6432"):
        if env.get(var):
            roots.append(Path(env[var]))
    roots += [Path(r"C:\Program Files"), Path(r"C:\Program Files (x86)")]
    found = []
    for root in dict.fromkeys(roots):
        base = root / "Blender Foundation"
        # 官方安装器：Blender Foundation\Blender 4.5\blender.exe，
        # 老版本和便携包也可能是 Blender Foundation\Blender\blender.exe
        found += sorted(base.glob("Blender*/blender.exe"), key=_version_key, reverse=True)
        found.append(root / "Steam" / "steamapps" / "common" / "Blender" / "blender.exe")
    if env.get("LOCALAPPDATA"):
        local = Path(env["LOCALAPPDATA"])
        found += sorted((local / "Programs").glob("Blender*/blender.exe"),
                        key=_version_key, reverse=True)
    return found


def _mac_candidates(env) -> list[Path]:
    apps = [Path("/Applications"), Path(env.get("HOME") or "~").expanduser() / "Applications"]
    found = []
    for apps_dir in apps:
        found += sorted(apps_dir.glob("Blender*.app/Contents/MacOS/Blender"),
                        key=_version_key, reverse=True)
    found += [Path("/opt/homebrew/bin/blender"), Path("/usr/local/bin/blender")]
    return found


def _linux_candidates(env) -> list[Path]:
    home = Path(env.get("HOME") or "~").expanduser()
    found = [Path("/usr/bin/blender"), Path("/usr/local/bin/blender"),
             Path("/snap/bin/blender"), home / ".local" / "bin" / "blender"]
    for base in (Path("/opt"), home):
        found += sorted(base.glob("blender*/blender"), key=_version_key, reverse=True)
    return found


def candidates(system=None, env=None) -> list[Path]:
    """按平台列出默认安装位置（不保证存在），测试可以直接喂 system 和 env。"""
    system = (system or platform.system()).lower()
    env = os.environ if env is None else env
    if system.startswith("win"):
        return _windows_candidates(env)
    if system == "darwin":
        return _mac_candidates(env)
    return _linux_candidates(env)


def find_blender(env=None, system=None, which=shutil.which, exists=None) -> Path:
    env = os.environ if env is None else env
    exists = exists or (lambda p: Path(p).is_file())
    for var in ENV_VARS:
        value = (env.get(var) or "").strip()
        if value:
            path = Path(value).expanduser()
            # 允许指到安装目录，少一个抄错文件名的机会
            if path.is_dir():
                for name in ("blender.exe", "Blender", "blender"):
                    if (path / name).is_file():
                        return path / name
            if exists(path):
                return path
            raise BlenderNotFound(
                f"{var} 指的是 {value}，但那里没有 Blender 可执行文件。"
                f"改对路径，或者删掉这个环境变量让工具自己找。")
    on_path = which("blender")
    if on_path:
        return Path(on_path)
    for path in candidates(system=system, env=env):
        if exists(path):
            return path
    raise BlenderNotFound(
        "没找到 Blender。去 https://www.blender.org/download/ 装官方版"
        "（Windows 选 .msi，Mac 选 Apple Silicon 或 Intel 对应的 .dmg），"
        "装完不用配 PATH，再跑一次 `run.py tools` 就该能认出来。"
        "装在非默认位置的话，设环境变量 SKETCH2ROOM_BLENDER 指向 blender.exe / Blender 本体。")


def render_command(blender, room, out, view="door", width=1600, samples=128,
                   device="auto", blend="", seed=11) -> list[str]:
    """拼无头渲染命令。参数用列表传，Windows 路径里的空格和中文都不会被 shell 吃掉。"""
    if view not in VIEWS:
        raise ValueError(f"视角只能是 {'/'.join(VIEWS)}，收到的是 {view}")
    cmd = [str(blender), "-b", "--factory-startup", "-noaudio",
           "--python", str(RENDER_SCRIPT), "--",
           "--room", str(room), "--out", str(out), "--view", view,
           "--width", str(width), "--samples", str(samples),
           "--device", device, "--seed", str(seed)]
    if blend:
        cmd += ["--blend", str(blend)]
    return cmd
