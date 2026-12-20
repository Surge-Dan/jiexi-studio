from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import project
import route
import scene


class Handoff(unittest.TestCase):
    board = (ROOT / "examples" / "door.md").read_text(encoding="utf8")

    def test_subtitles_and_impact(self):
        first = scene.draft(self.board)
        self.assertIn("00:00:03,400 --> 00:00:05,200\n妈，还有饭吗？", project.subtitles(first))
        self.assertFalse(any("path" in row for row in first["timeline"]))
        self.assertEqual(3, sum(item["kind"] == "asset" for item in first["items"]))
        changed = scene.draft(self.board.replace("妈，还有饭吗？", "妈，吃过了吗？"))
        tasks = {r["id"] for r in project.impact(first, changed)["review"]}
        self.assertTrue({"Shot_S02", "Sub_S02", "Voice_S02"} <= tasks)
        self.assertNotIn("Shot_S01", tasks)
        self.assertNotIn("Voice_S03", tasks)

    def test_reject_bad_drafts(self):
        for old, new in [("0.4-2.2", "0.4-3.6"), ("|女儿|", "||"), ("S03", "S01"),
                         ("3.5", "3.0001"), ("探头", "看|听"), ("3.5", "0")]:
            with self.subTest(new=new), self.assertRaises(ValueError):
                scene.draft(self.board.replace(old, new))

    def test_no_timing_and_literal_bar(self):
        draft = scene.draft(self.board.replace("0.4-2.2", "").replace("探头", r"看\|听"))
        self.assertEqual(1, len(draft["review_notes"]))
        self.assertIn("看|听", project.validate(draft)["Shot_S02"]["text"])
        bare = "\n".join(s.rsplit("|", 2)[0] + "|" if s.startswith("|") else s
                         for s in self.board.splitlines())
        self.assertEqual(2, len(scene.draft(bare)["review_notes"]))

    def test_routes(self):
        cases = {
            "接着上次做": ["workbench"],
            "这场戏不成立": ["craft"],
            "这一集怎么接下一集": ["08-story-and-series"],
            "听不出谁是谁，台词像背稿": ["writing"],
            "柜台两个人左右反了": ["staging"],
            "武侠追逐拆镜": ["staging", "11-production-guide"],
            "即梦提示词，别给配乐": ["11-production-guide"],
            "不写分镜，只改对白": ["writing"],
            "不要改对白只给分镜": ["11-production-guide"],
            "对白不改，只调音乐": ["sound"],
            "不用写剧本只要BGM": ["sound"],
            "粗剪音乐抢戏": ["09-edit-and-review", "sound"],
            "改了台词字幕怎么办": ["delivery", "writing"],
            "导出MP4": ["10-project-tools"],
            "我卡住了": ["quick-start"],
        }
        for request, expected in cases.items():
            with self.subTest(request=request):
                self.assertEqual([Path(p).stem for p, word in route.suggest(request)], expected)
