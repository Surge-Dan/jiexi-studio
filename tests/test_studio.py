import sys
import unittest
import json
import sqlite3
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/"scripts"))
import plan
import preview
import project
import route
import serial
import series_memory as sm


class Studio(unittest.TestCase):
    def setUp(self):
        self.tmp = TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.db = Path(self.tmp.name)/"test.db"
        self.data = dict(title="书", items=[], serial=dict(author="甲", samples=[], episodes=[]))
        serial.append(self.data, dict(episode=1, summary="交卷", text="陆淮：我很担心。", set={"原件状态":"完整"}))
        serial.append(self.data, dict(episode=2, summary="取卷", text="验卷。", causes=[1], before={"原件状态":"完整"}))

    def test_review_and_history(self):
        d = self.data
        with sqlite3.connect(self.db) as db:
            db.execute("CREATE TABLE revisions(version INTEGER PRIMARY KEY, snapshot TEXT NOT NULL)")
            db.execute("INSERT INTO revisions VALUES (1,?)", (project.encode(d),))
        project.confirm(self.db, 1)
        ep = d["serial"]["episodes"][0]
        d["items"][0]["text"] = ep["text"] = "陆淮烧毁原件。"
        project.save(self.db, d, 1)
        self.assertEqual(project.read(self.db)["project"], d)
        self.assertNotEqual(project.read(self.db, 1)["project"], d)
        review = project.review(self.db)
        self.assertEqual(review["tasks"][-1]["evidence"][0]["check_state"], [2])
        with self.assertRaises(ValueError):
            project.confirm(self.db, 2)
        with self.assertRaises(ValueError):
            project.confirm(self.db, 2, review["token"])
        choices = {t["id"]:dict(action="keep", why="假动作") for t in review["tasks"]}
        project.confirm(self.db, 2, review["token"], choices)
        self.assertEqual(project.decisions(self.db, 2)["decisions"], choices)

    def test_feedback(self):
        d = self.data
        old = d["serial"]["episodes"][0]
        new = dict(old, text="他悄悄往她手里塞了个暖炉。")
        edit, = sm.revise(d["serial"], new)["edit_candidates"]
        d["serial"]["episodes"][0] = new
        d["items"][0]["text"] = new["text"]
        edit.update(why="关心藏在动作里", source="首场")
        result = sm.feedback(d, dict(title="书", author="甲", edits=[edit]))
        self.assertTrue(result["style"]["edits"][0]["dialogue_to_action"])
        self.assertTrue(sm.drift(old["text"], result["style"]))
        back = sm.feedback(d, dict(title="书", author="甲", samples=[dict(edit,status="rejected")]))
        self.assertFalse(back["style"]["edits"])
        self.assertIn("陆淮", sm.lines("陆淮（低声）：等等。"))

    def test_budget(self):
        info = sm.replay(self.data["serial"])
        info["known"] = {f"甲@事{i}":[i,"亲见"] for i in range(300)}
        info["open"] = {"线":{"due":5,"episode":1}}
        x = sm.focus(info, ["甲","事0"])
        self.assertIn("线",x["open"])
        self.assertIn("甲@事0",x["known"])
        self.assertLess(len(project.encode(x)),5000)
        self.assertEqual(len(sm.focus(info, [], None)["known"]),300)

    def test_ranges(self):
        data = dict(timeline=[dict(track="video",path="a.mp4",source_ms=i,start_ms=0,end_ms=200)
                              for i in (0,200,200,600)])
        with patch("preview.check_clip") as inspect:
            preview.check_source_ranges(data,Path("."),"ffmpeg")
            self.assertEqual(inspect.call_count,2)
            self.assertEqual(inspect.call_args_list[0].args[0]["end_ms"],400)

    def test_intent(self):
        self.assertIn("serial",route.suggest("接着写",self.data)[0][0])
        self.assertIn("11-production",route.suggest("别改剧情，只帮我把这段拆成六个镜头")[0][0])

    def test_new_scene(self):
        project.save(self.db, self.data, 0)
        project.confirm(self.db, 1)
        ep = dict(episode=3, summary="清场", text="他烧掉原件。", causes=[2])
        self.assertTrue(serial.append(self.data, ep)["check_events"])
        project.save(self.db, self.data, 1)
        with self.assertRaises(ValueError):
            project.confirm(self.db, 2)
        ep["set"] = {"原件状态":"灰烬"}
        project.save(self.db, self.data, 2)
        project.confirm(self.db, 3)

    def test_plan(self):
        d = project.load(ROOT/"examples/plan.json")
        a,b = plan.compare(d)
        self.assertEqual(a["history_estimate"],"24.00")
        self.assertIsNone(b["history_estimate"])
        d["available"] = []
        with self.assertRaises(ValueError):
            plan.compare(d)
