from pathlib import Path
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import project
import series_memory as memory
from serial import append


def book():
    seed = project.load(ROOT / "evals/serial/seed.json")
    return dict(title=seed.pop("title"), items=[], serial=dict(seed, episodes=[]))


def part(i, **more):
    return dict(episode=i, summary=f"事件{i}", text="陆淮：东西留下。", **more)


class SeriesTest(unittest.TestCase):
    def test_memory(self):
        data = book()
        a = part(1, plant={"线": dict(detail="落在印上", due=3)}, set={"原件": "在"})
        append(data, a)
        b = part(2, causes=[1], before={"原件": "在"}, learn={"陆@线": "亲见"})
        self.assertEqual(append(data, b)["due"], ["线"])
        c = part(3, causes=[2], uses=["陆@线"], pay={"线": "撤指控"})
        info = append(data, c)
        self.assertFalse(info["open"])
        self.assertFalse(memory.replay(data["serial"], 2)["known"])
        self.assertEqual(info["paid"]["线"][0], 3)
        with self.assertRaises(ValueError):
            append(data, part(4, pay={"线": "第二次"}))
        self.assertEqual(len(data["items"]), 3)
        self.assertEqual(len(data["serial"]["episodes"]), 3)
        edit = memory.revise(data["serial"], dict(a, set={"原件": "毁"}))
        self.assertEqual(edit["check_causes"], [2, 3])
        self.assertIn("E2", edit["conflicts"][0])
        minor = memory.revise(data["serial"], dict(a, text="润色"))
        self.assertFalse(minor["conflicts"] or minor["check_causes"])
        self.assertTrue(minor["check_prose"])

    def test_eight_episode_fixture(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("trial", ROOT / "evals/serial/replay.py")
        trial = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(trial)
        with tempfile.TemporaryDirectory() as tmp:
            import contextlib
            import io
            with contextlib.redirect_stdout(io.StringIO()):
                series = trial.build(Path(tmp) / "trial.sqlite")
            result = trial.final_cut(series)
            info = memory.replay(result)
            self.assertFalse(info["warnings"] or info["conflicts"])
            self.assertEqual(info["known"]["陆淮@青丝验换纸"][0], 5)
            self.assertEqual(memory.replay(result, 7)["due"], ["青丝验换纸"])
            self.assertIn("他沿线撕去底纸。", memory.replay(result, 5)["check_props"])

    def test_unknown_and_premature(self):
        for kwargs in (dict(uses=["陆@线"]), dict(before={"纸": "存在"}), dict(causes=[1]),
                       dict(learn={"陆@": "见过"}), dict(pay={"未埋": "已收"}), dict(typo=True)):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                append(book(), part(1, **kwargs))

    def test_feedback(self):
        data = book()
        initial = memory.replay(data["serial"])
        self.assertEqual(initial["style"]["voices"]["苏云绮"]["count"], 4)
        self.assertTrue(memory.drift("苏云绮：今天我把前因后果从头到尾给你仔细讲清楚。", initial["style"]))
        edit = dict(title=data["title"], author="试写甲", samples=[
            dict(source="另写样稿·廊下", text="陆淮：不必。", status="accepted")])
        with self.assertRaises(ValueError):
            memory.feedback(data, dict(edit, author="另一人"))
        self.assertEqual(memory.feedback(data, edit)["style"]["voices"]["陆淮"]["count"], 3)
        self.assertEqual(memory.feedback(data, edit)["style"]["voices"]["陆淮"]["count"], 3)
        def decision(n):
            return memory.guidance(data["serial"], n)[0]["decision"]
        self.assertEqual([decision(n) for n in (5, 6, 7)], ["keep", "avoid", "keep"])

    def test_confirmed_snapshot(self):
        data = book()
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp) / "show.sqlite"
            project.save(db, data, 0)
            project.confirm(db, 1)
            append(data, part(1))
            project.save(db, data, 1)
            self.assertFalse(project.read(db, confirmed=True)["project"]["items"])
            with self.assertRaises(ValueError):
                project.save(db, data, 1)
            project.confirm(db, 2)
            with self.assertRaisesRegex(ValueError, "confirmed version changed"):
                project.save(db, data, 2, confirmed_base=1)

    def test_concrete_prop_and_voice(self):
        data = book()
        a = part(1, set={"纸": "碎"})
        a["text"] = "她撕碎了纸。"
        self.assertEqual(append(data, a)["check_props"], ["她撕碎了纸。"])
        with self.assertRaisesRegex(ValueError, "完整"):
            append(data, part(2, before={"纸": "完整"}))
        result = memory.feedback(data, dict(title=data["title"], author="试写甲", choices=[
            dict(who="全剧", source="审稿", rule="去掉", decision="avoid", phrase="撕碎")]))
        self.assertIn("撕碎", result["warnings"][0])

    def test_long_replay(self):
        episodes = [part(1, plant={"物": dict(detail="物", due=100)})]
        episodes.extend(part(i, causes=[i-1]) for i in range(2, 121))
        series = dict(book()["serial"], episodes=episodes)
        self.assertEqual(memory.replay(series, 100)["due"], ["物"])
        self.assertIn("已过预计兑现集", memory.replay(series)["warnings"][0])
        self.assertEqual(len(memory.revise(series, dict(episodes[0], summary="前因改变"))["check_causes"]), 119)

    def test_handoff(self):
        import series_memory
        series = book()["serial"]
        a = part(1, set={"物件": "完整"}, plant={"线": dict(detail="伏笔", due=2)})
        a["text"] = "一\n二\n三\n撕掉底纸\n交出碎纸\n收针"
        series["episodes"] = [a]
        info = series_memory.focus(memory.replay(series), ["陆淮"])
        self.assertEqual(info["last_beats"][-2:], ["交出碎纸", "收针"])
        self.assertNotIn("一", info["last_beats"])
        self.assertIn("线", info["open"])
        self.assertEqual(info["omitted"]["state"], 1)

    def test_raw_edit_cannot_bypass_replay(self):
        data = book()
        append(data, part(1))
        data["items"][0]["text"] = "前后不符"
        with self.assertRaises(ValueError):
            project.validate(data)
