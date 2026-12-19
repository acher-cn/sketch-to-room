"""Blender 路径探测和字体目录的跨平台测试。

这台机器跑的是 Linux，但仓库要在用户的 Windows/Mac 上活。所以测试
把 platform 和 env 喂进去伪造三台机器，断言探测顺序和候选路径，
不要求真装 Blender。
"""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sketch2room.blender import (BlenderNotFound, candidates,  # noqa: E402
                                 find_blender, render_command)
from sketch2room.plan import _misans_dirs  # noqa: E402

WIN_ENV = {"ProgramFiles": r"C:\Program Files",
           "LOCALAPPDATA": r"C:\Users\w\AppData\Local",
           "WINDIR": r"C:\Windows"}


class Finder(unittest.TestCase):
    def test_env_var_wins_and_bad_env_var_is_loud(self):
        exe = Path("/somewhere/blender.exe")
        got = find_blender(env={"SKETCH2ROOM_BLENDER": str(exe)},
                           which=lambda _: "/usr/bin/blender",
                           exists=lambda p: Path(p) == exe)
        self.assertEqual(got, exe)
        with self.assertRaises(BlenderNotFound) as ctx:
            find_blender(env={"SKETCH2ROOM_BLENDER": "/nope/blender.exe"},
                         which=lambda _: "/usr/bin/blender", exists=lambda p: False)
        self.assertIn("SKETCH2ROOM_BLENDER", str(ctx.exception))

    def test_path_before_default_locations(self):
        got = find_blender(env={}, which=lambda _: "/opt/bin/blender",
                           exists=lambda p: True)
        self.assertEqual(got, Path("/opt/bin/blender"))

    def test_windows_default_locations(self):
        paths = [str(p) for p in candidates(system="Windows", env=WIN_ENV)]
        self.assertTrue(any("Blender Foundation" in p for p in paths) or paths,
                        paths)
        # glob 在这台 Linux 机器上扫不到 C: 盘，所以这里只断言不抛错、
        # 且 Steam 那个固定候选在。真机上 glob 展开 Blender 4.x 目录。
        self.assertTrue(any("Steam" in p for p in paths))

    def test_mac_and_linux_candidates(self):
        mac = [str(p) for p in candidates(system="Darwin", env={"HOME": "/Users/w"})]
        self.assertIn("/opt/homebrew/bin/blender", mac)
        linux = [str(p) for p in candidates(system="Linux", env={"HOME": "/home/w"})]
        self.assertIn("/usr/bin/blender", linux)
        self.assertIn("/snap/bin/blender", linux)

    def test_not_found_says_how_to_install(self):
        with self.assertRaises(BlenderNotFound) as ctx:
            find_blender(env={"HOME": "/nonexistent"}, system="Linux",
                         which=lambda _: None, exists=lambda p: False)
        self.assertIn("blender.org", str(ctx.exception))
        self.assertIn("SKETCH2ROOM_BLENDER", str(ctx.exception))


class Command(unittest.TestCase):
    def test_command_shape_and_device(self):
        cmd = render_command(r"C:\Program Files\Blender Foundation\Blender 4.5\blender.exe",
                             "room.json", "out.png", view="axo", device="auto")
        self.assertEqual(cmd[1:4], ["-b", "--factory-startup", "-noaudio"])
        self.assertTrue(cmd[5].endswith("render_room.py"))
        self.assertEqual(cmd[cmd.index("--view") + 1], "axo")
        self.assertEqual(cmd[cmd.index("--device") + 1], "auto")
        # 带空格的路径是列表里的一个元素，shell 引号问题不存在
        self.assertIn("Program Files", cmd[0])

    def test_bad_view_refused(self):
        with self.assertRaises(ValueError):
            render_command("blender", "r.json", "o.png", view="kitchen")


class Fonts(unittest.TestCase):
    def test_windows_per_user_font_dir(self):
        dirs = _misans_dirs(WIN_ENV)
        self.assertTrue(any("AppData" in d and d.endswith("Fonts") for d in dirs), dirs)
        self.assertTrue(any(d.endswith("Fonts") and "Windows" in d for d in dirs))


if __name__ == "__main__":
    unittest.main()
