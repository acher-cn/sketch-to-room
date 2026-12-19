"""校验门槛的回归测试。跑法：python3 -m unittest discover -s tests

测的不是画得好不好看，是门槛还拦不拦得住：尺寸链差 50、家具重叠、出界、
没人确认就出正式版。这些要是哪天被改松了，工具就没意义了。
"""
import copy
import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sketch2room import model  # noqa: E402
from sketch2room.plan import choose_paper  # noqa: E402
from sketch2room.prompts import countable, render_brief  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = sorted((ROOT / "examples").glob("*/room.json"))


def load(name):
    return model.load(ROOT / "examples" / name / "room.json")


class Examples(unittest.TestCase):
    def test_examples_pass(self):
        self.assertEqual(len(EXAMPLES), 2)
        for path in EXAMPLES:
            rep = model.validate(model.load(path))
            self.assertTrue(rep.ok, f"{path}: {rep.errors}")
            self.assertGreaterEqual(len(rep.checks), 2)

    def test_north_bedroom_numbers(self):
        room = load("north-bedroom")
        self.assertEqual((room["room"]["width"], room["room"]["depth"]), (3100, 2650))
        checks = " ".join(model.validate(room).checks)
        self.assertIn("1100 + 900 + 1100 = 3100", checks)
        self.assertIn("2000 + 120 + 530 = 2650", checks)

    def test_no_client_photos(self):
        """客户原照片不进仓库。这条测试是提醒，不是形式主义。"""
        for path in EXAMPLES:
            room = model.load(path)
            self.assertIn(room["source"]["kind"], ("real-desensitized", "synthetic"))
        stray = [p for p in (ROOT / "examples").rglob("*")
                 if p.suffix.lower() in (".jpg", ".jpeg", ".heic", ".webp")]
        self.assertEqual(stray, [])


class Gates(unittest.TestCase):
    def setUp(self):
        self.room = load("north-bedroom")

    def test_chain_off_by_50_is_refused(self):
        room = copy.deepcopy(self.room)
        room["dimension_chains"][0]["segments"][1]["value"] = 850
        rep = model.validate(room)
        self.assertFalse(rep.ok)
        self.assertTrue(any("加不平" in e and "-50" in e for e in rep.errors), rep.errors)

    def test_overlap_is_refused_but_declared_overlap_passes(self):
        room = copy.deepcopy(self.room)
        chair = next(f for f in room["furniture"] if f["id"] == "chair")
        chair["y"] = 1900  # 推进书桌底下
        self.assertFalse(model.validate(room).ok)
        chair["allow_overlap"] = True
        chair["note"] = "椅子推进桌下，有意的"
        rep = model.validate(room)
        self.assertTrue(rep.ok, rep.errors)
        self.assertTrue(any("allow_overlap" in w for w in rep.warnings))

    def test_shelf_on_desk_is_not_overlap(self):
        """三维检查：书架离地 750 压在书桌上，不该报错。"""
        self.assertTrue(model.validate(self.room).ok)

    def test_out_of_bounds(self):
        room = copy.deepcopy(self.room)
        room["furniture"][0]["width"] = 3200
        self.assertTrue(any("出界" in e for e in model.validate(room).errors))

    def test_opening_beyond_wall(self):
        room = copy.deepcopy(self.room)
        room["openings"][0]["offset"] = 2500
        self.assertTrue(any("超出" in e for e in model.validate(room).errors))

    def test_chain_node_without_edge_warns(self):
        room = copy.deepcopy(self.room)
        room["dimension_chains"][0]["segments"] = [
            {"label": "a", "value": 1000}, {"label": "b", "value": 2100}]
        rep = model.validate(room)
        self.assertTrue(any("分界点" in w for w in rep.warnings), rep.warnings)

    def test_final_needs_a_human(self):
        problems = model.confirmation_gate(self.room)
        self.assertEqual(len(problems), 2)  # 没确认 + 待确认没清
        room = copy.deepcopy(self.room)
        room["confirmation"] = {"status": "confirmed", "by": "客户", "date": "2026-12-19"}
        self.assertEqual(len(model.confirmation_gate(room)), 1)
        for q in room["open_questions"]:
            q["resolved"] = "accepted-as-assumed"
        self.assertEqual(model.confirmation_gate(room), [])


class RenderBrief(unittest.TestCase):
    def test_counts_come_from_json(self):
        kitchen = load("kitchen-synthetic")
        text = " ".join(countable(kitchen))
        self.assertIn("柜门 4 扇", text)
        self.assertIn("灶头 2 个", text)
        north = " ".join(countable(load("north-bedroom")))
        self.assertIn("推拉门 3 扇", north)
        self.assertIn("床 2 件", north)

    def test_brief_says_what_the_image_cannot_prove(self):
        brief = render_brief(load("north-bedroom"))
        for phrase in ("布局完全照图 1", "逐张验收", "意向图", "待确认", "120"):
            self.assertIn(phrase, brief)

    def test_wall_segments(self):
        room = load("north-bedroom")
        self.assertEqual(model.wall_segments(room, "south"), [])       # 通宽推拉门
        self.assertEqual(model.wall_segments(room, "north"), [(0, 850), (2250, 3100)])


class Outputs(unittest.TestCase):
    """真的出图。依赖没装就跳过，装了就必须跑通两个例子。"""

    def test_build_both_examples(self):
        try:
            import ezdxf  # noqa: F401
            import reportlab  # noqa: F401
        except ImportError:
            self.skipTest("没装 requirements")
        import tempfile
        from sketch2room.plan import Plan, write_dxf, write_png
        with tempfile.TemporaryDirectory() as tmp:
            for path in EXAMPLES:
                room = model.load(path)
                rep = model.validate(room)
                out = Path(tmp) / room["slug"]
                out.mkdir()
                scale = Plan(room, rep).render(out / "plan.pdf")
                self.assertIn(scale, (10, 20, 25, 30, 40, 50, 75, 100))
                write_dxf(room, out / "plan.dxf")
                write_png(out / "plan.pdf", out / "plan.png")
                for f in ("plan.pdf", "plan.dxf"):
                    self.assertGreater((out / f).stat().st_size, 2000, f"{room['slug']} {f}")
                doc = ezdxf.readfile(out / "plan.dxf")
                self.assertTrue({"WALL", "FURNITURE", "DIM"} <= {layer.dxf.name for layer in doc.layers})

    def test_viewer_gets_the_json(self):
        import tempfile
        from types import SimpleNamespace

        from sketch2room.cli import do_3d
        room = load("kitchen-synthetic")
        with tempfile.TemporaryDirectory() as tmp:
            args = SimpleNamespace(final=False, offline=False)
            html = do_3d(args, room, model.validate(room), Path(tmp)).read_text(encoding="utf-8")
        self.assertNotIn("__ROOM_JSON__", html)
        self.assertIn(json.dumps("counter-north"), html)
        self.assertIn("3800", html)


if __name__ == "__main__":
    unittest.main()


class ViewerLessons(unittest.TestCase):
    """2026-12-19 真机反馈的回归：摇杆不许回来，书不许再做共面的书口/装饰带，
    尺寸模式必须藏装饰。细节见 AGENT.md 6.1。"""
    html = (ROOT / "viewer" / "viewer.html").read_text(encoding="utf-8")

    def test_no_joystick_walk(self):
        for gone in ("bWalk", "moveWalk", "joy=", "走进去',", "id=\"stick\""):
            self.assertNotIn(gone, self.html)

    def test_dims_mode_hides_decor(self):
        self.assertIn("decor.forEach(o=>o.visible=!on)", self.html)
        self.assertIn("goView(on?'dims':'home')", self.html)

class Paper(unittest.TestCase):
    def test_single_room_is_a4(self):
        self.assertEqual(choose_paper(load("north-bedroom")), "A4")

    def test_whole_home_is_a3(self):
        room = load("north-bedroom"); room["scope"] = "whole-home"
        self.assertEqual(choose_paper(room), "A3")
        room = load("north-bedroom"); room["room"]["width"] = 9000
        self.assertEqual(choose_paper(room), "A3")
        self.assertEqual(choose_paper(room, "a4"), "A4")

class StyleAndVerify(unittest.TestCase):
    def test_brief_carries_style_card_and_group_flow(self):
        from sketch2room.prompts import STYLE_CARD
        brief = render_brief(load("north-bedroom"))
        self.assertIn(STYLE_CARD, brief)
        self.assertIn("先只出主视角", brief)
        self.assertIn("保留剖切", brief)
        self.assertIn("run.py verify", brief)

    def test_verify_passes_same_image_rejects_shifted(self):
        import tempfile
        from PIL import Image, ImageDraw
        from sketch2room.verify import verify
        with tempfile.TemporaryDirectory() as d:
            base = Image.new("L", (800, 500), 240)
            dr = ImageDraw.Draw(base)
            for x in range(100, 800, 150):
                dr.rectangle([x, 80, x + 90, 420], fill=90)
            base.save(f"{d}/base.png")
            base.save(f"{d}/same.png")
            shifted = Image.new("L", (800, 500), 240)
            shifted.paste(base, (60, 0))
            shifted.save(f"{d}/shifted.png")
            self.assertTrue(verify(f"{d}/base.png", f"{d}/same.png")["passed"])
            self.assertFalse(verify(f"{d}/base.png", f"{d}/shifted.png")["passed"])
