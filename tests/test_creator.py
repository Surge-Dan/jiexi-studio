import copy
from pathlib import Path
import sys
import tempfile
import shutil
import subprocess
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import project
import takes
import release


class CreatorTests(unittest.TestCase):
    def setUp(self):
        self.data = project.load(ROOT / "examples/turning-point.json")
        self.book = project.load(ROOT / "examples/cuts/letter.json")

    def test_missing_subtitle(self):
        self.data["items"].pop(7)
        with self.assertRaisesRegex(ValueError, "missing subtitles: D2"):
            project.subtitles(self.data)
        self.data["items"][5]["subtitle_exemption"] = "刻意保留画外低语"
        project.subtitles(self.data)

    def test_merged_translation(self):
        self.data["items"].pop(7)
        cue = self.data["items"][6]
        del cue["line"]
        cue.update(verbatim=False, lines=["D1", "D2"], text="She waits, then acts.")
        self.assertIn("then acts", project.subtitles(self.data))
        cue["lines"].append("missing")
        with self.assertRaises(ValueError):
            project.validate(self.data)

    def test_size_errors(self):
        for size in ({"width": 720}, {"width": 721, "height": 1280}, {"width": 0, "height": 0}):
            self.data["delivery"].update(size)
            with self.assertRaisesRegex(ValueError, "width"):
                project.validate(self.data)

    def test_paraphrase_inherits_fact(self):
        before = self.data
        before["items"] += [dict(kind="scene", id="next", text="此后她不必藏了", facts=["F49"]),
                            dict(kind="shot", id="later", depends=[{"id": "next"}])]
        after = copy.deepcopy(before)
        after["items"][0]["text"] = "改为暂不透露"
        report = project.impact(before, after)
        self.assertTrue({"next", "later"} <= {r["id"] for r in report["review"]})

    def test_review_log(self):
        with tempfile.TemporaryDirectory() as tmp:
            db = Path(tmp)/"history.sqlite"
            self.data["delivery"]["item_review"] = True
            project.save(db, self.data, 0)
            project.confirm(db, 1)
            self.data["items"][5]["text"] = self.data["items"][7]["text"] = "她自己决定。"
            project.save(db, self.data, 1)
            result = project.review(db)
            with self.assertRaisesRegex(ValueError, "each task"):
                project.confirm(db, 2, result["token"])
            choices = {t["id"]: {"action":"keep", "why":"试读仅用于占位"} for t in result["tasks"]}
            choices["T2"] = {"action":"fixed", "why":"逐字字幕已同步"}
            project.confirm(db, 2, result["token"], choices)
            project.save(db, self.data, 2)
            self.assertEqual(project.decisions(db, 2)["decisions"], choices)
            self.assertEqual(project.read(db, confirmed=True)["version"], 2)

    def test_handoff_and_carry(self):
        self.data.update(style=["不要配乐"], continuity={"谁知道": "观众"})
        ctx = project.handoff(self.data, ROOT)["context"]
        for key in ("style", "continuity", "source", "delivery"):
            self.assertEqual(ctx[key], self.data[key])

    def test_cases(self):
        for file in (ROOT/"examples/cuts").glob("*.json"):
            book = project.load(file)
            a, b = [takes.conform(book, v)[0] for v in ("A", "B")]
            delta = takes.compare(a, b)
            self.assertTrue(delta["picture_changes"])
            self.assertTrue(delta["sound_changed"])
            self.assertEqual(a["items"][:4], b["items"][:4])
            self.assertEqual(a["timeline"][-1]["end_ms"], 10000)
            if file.stem == "fan":
                self.assertTrue(delta["method_changed"])
            if file.stem == "letter":
                self.assertEqual(delta["picture_changes"]["Letter"], [[[0,2500,0]],[[7000,10000,0]]])

    def test_salvage_bounds(self):
        self.book["pool"]["Home"].update(usable_in=1200, usable_out=3200, path="source.mp4")
        row = takes.conform(self.book, "A")[0]["timeline"][1]
        self.assertEqual(row["source_ms"], 1200)
        with self.assertRaisesRegex(ValueError, "outside usable"):
            takes.conform(self.book, "B")

    def test_no_early_reveal_and_state_continuity(self):
        self.book["pool"]["Home"]["after"] = {"纸":"收好"}
        self.book["pool"]["Help"]["before"] = {"纸":"已展开"}
        self.book["takes"]["B"]["cues"][0].update(reveals="Letter", offset=-200)
        issues = takes.conform(self.book, "B")[0]["review_notes"]
        self.assertEqual(len(issues), 2)

    def test_locked_wording(self):
        self.book["locked_text"] = ["不得改写"]
        with self.assertRaisesRegex(ValueError, "original wording"):
            takes.conform(self.book, "A")

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_silent_audio(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder)/"silent.wav"
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "anullsrc=d=1", str(path)], check=True)
            with self.assertRaisesRegex(ValueError, "digitally silent"):
                release.check_sound(path)

    @unittest.skipUnless(shutil.which("ffmpeg"), "requires FFmpeg")
    def test_salvage_pixels(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i",
                            "color=red:s=80x80:d=1,colorchannelmixer=rr=1[a];color=blue:s=80x80:d=1[b];[a][b]concat=n=2:v=1:a=0",
                            str(root/"take.mp4")], check=True)
            book = dict(title="select second half", pool={"S":{"path":"take.mp4", "text":"blue",
                        "usable_in":1000, "usable_out":2000}}, takes={"A":{"intent":"blue", "check":"blue",
                        "cuts":[{"id":"S", "ms":1000}]}})
            data = takes.conform(book, "A")[0]
            project.write_new_text(root/"cut.json", project.encode(data))
            subprocess.run([sys.executable, str(ROOT/"scripts/preview.py"), "cut.json", "cut.mp4",
                            "--width", "80", "--height", "80", "--final"], cwd=root,
                           check=True, stdout=subprocess.DEVNULL)
            pixels = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(root/"cut.mp4"),
                                              "-vf", "scale=1:1", "-pix_fmt", "rgb24", "-f", "rawvideo", "-"])
            self.assertEqual(len(pixels), 25*3)
            self.assertTrue(all(x > 220 for x in pixels[2::3]))
            self.assertTrue(all(x < 20 for x in pixels[::3]))
