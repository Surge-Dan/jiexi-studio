import json
from pathlib import Path
import re
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from prompt_check import check, framing_notes
from takes import conform, sound_sheet


def example(name):
    return json.loads((ROOT / "examples" / "cuts" / (name + ".json")).read_text(encoding="utf8"))


class CreationTest(unittest.TestCase):
    def test_camera_notes_are_advisory(self):
        shot = "贴桌拍摄，桌面上平铺地图，图案清晰。"
        self.assertTrue(framing_notes(shot))
        self.assertFalse(check(shot))
        for prompt in ("略带俯角的低机位，桌面上平铺地图，图案清晰。", "低机位，人物奔跑。", "低机位拍鞋，切到平放的照片。",
                       "避免低机位，拍清摊开的书页。", "贴地拍摄，举起平放的照片。"):
            self.assertFalse(framing_notes(prompt))

    def test_offline_routes(self):
        entry = (ROOT / "SKILL.md").read_text(encoding="utf8")
        for name in ["writing", "staging", "sound", "08-story-and-series", "11-production-guide"]:
            self.assertIn(f"(references/{name}.md)", entry)
        for path in [ROOT / "SKILL.md", *(ROOT / "references").glob("*.md")]:
            for rel in re.findall(r"\]\(([^)]+)\)", path.read_text(encoding="utf8")):
                if "://" not in rel and not rel.startswith("#"):
                    target = (path.parent / rel.split("#")[0]).resolve()
                    self.assertTrue(ROOT in target.parents and target.is_file(), (path, rel))

    def test_voice_follows_the_edit(self):
        book = example("letter")
        for key, window in [("A", [6000, 8800]), ("B", [7000, 9700])]:
            data, _ = conform(book, key)
            sheet = sound_sheet(book["takes"][key], data)
            self.assertEqual([window], sheet["keep_clear_ms"])

    def test_protect_only_foreground(self):
        book = example("letter")
        plan = book["takes"]["A"]
        plan["cues"].extend([
            dict(at="Letter", role="music", ms=9000, text="底乐"),
            dict(at="Case", role="effect", offset=-300, ms=500, text="门响", protect=True),
            dict(at="Case", role="silence", offset=3000, ms=1000, text="静默"),
        ])
        data, _ = conform(book, "A")
        self.assertEqual([[5700, 8800], [9000, 10000]], sound_sheet(plan, data)["keep_clear_ms"])
        plan["cues"][0]["role"] = "typo"
        with self.assertRaises(ValueError):
            sound_sheet(plan, data)

    def test_shot_prompt_review(self):
        book = example("fan")
        cut = book["takes"]["A"]["cuts"][2]
        cut.update(assets=["@图片1"], lines=["别动。"], limit=3, prompt="@图片2静止")
        notes = conform(book, "A")[0]["review_notes"]
        self.assertEqual(3, sum("Fan 第1次" in note for note in notes))
        cut.update(prompt="@图片1别动。", limit=10)
        self.assertFalse(conform(book, "A")[0]["review_notes"])
        with self.assertRaises(ValueError):
            check("台词", lines="台词")

    def test_prompt(self):
        self.assertEqual([], check("回家。\n🎬", limit=5))
        self.assertTrue(check("回家。\n🎬", limit=4))
        self.assertTrue(check("  "))
        self.assertEqual([], check("进门，停下。"))
        self.assertEqual(["未登记素材@图片12"], check("@图片1与@图片12", ["@图片1"]))
        self.assertEqual([], check("@音频1", ["@音频1"]))
        self.assertTrue(check("走吧。", lines=["走吧。"] * 2))
        self.assertTrue(check("走吧。好。", lines=["好。", "走吧。"]))
        self.assertEqual([], check("走吧。好。", lines=["走吧。", "好。"]))
