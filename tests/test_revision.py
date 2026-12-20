import copy
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import project
import release


class RevisionTest(unittest.TestCase):
    def setUp(self):
        self.base = project.load(ROOT / "examples/turning-point.json")
        self.data = copy.deepcopy(self.base)
        self.items = project.validate(self.data)
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.db = self.root / "demo.sqlite"

    def tasks(self):
        return {t["id"] for t in project.impact(self.base, self.data)["review"]}

    def test_fact_without_dependency_and_changed_approval(self):
        self.items["E49"].pop("depends")
        self.items["F49"]["text"] = "她从隐藏转为反抗。"
        self.assertIn("E49", self.tasks())
        project.save(self.db, self.base, 0)
        project.save(self.db, self.data, 1)
        self.assertFalse(project.read(self.db)["project"]["items"][0]["approved"])

    def test_cut_not_every_subtitle(self):
        self.data["timeline"][0]["end_ms"] = self.data["timeline"][1]["start_ms"] = 2400
        self.assertIn("T2", self.tasks())
        self.assertNotIn("T1", self.tasks())

    def test_letter_reveal(self):
        self.base = project.load(ROOT / "examples/letter.json")
        self.data = copy.deepcopy(self.base)
        self.data["items"][0]["text"] = "开场就告诉观众送信任务。"
        self.data["timeline"][0]["end_ms"] = self.data["timeline"][1]["start_ms"] = 4000
        self.assertTrue({"Opening", "End", "Caption", "Voice"} <= self.tasks())

    def test_review_and_verbatim(self):
        self.items["D2"]["text"] = "这次，做决定的是她。"
        self.assertEqual(self.tasks(), {"D2", "T2", "V2"})
        with self.assertRaisesRegex(ValueError, "stale verbatim"):
            project.subtitles(self.data)
        self.items["T2"]["verbatim"] = False
        self.assertIn("自己反抗", project.subtitles(self.data))

    def test_version_bound_review(self):
        project.save(self.db, self.base, 0)
        project.confirm(self.db, 1)
        self.items["D2"]["text"] = self.items["T2"]["text"] = "这次，做决定的是她。"
        project.save(self.db, self.data, 1)
        with self.assertRaisesRegex(ValueError, "pending"):
            project.confirm(self.db, 2)
        token = project.review(self.db)["token"]
        project.save(self.db, self.data, 2)
        with self.assertRaisesRegex(ValueError, "pending"):
            project.confirm(self.db, 3, token)
        project.confirm(self.db, 3, project.review(self.db)["token"])

    def test_missing_voice_and_intentional_silence(self):
        self.data["timeline"].pop()
        with self.assertRaisesRegex(ValueError, "D2"):
            release.requirements(self.data)
        self.data["timeline"].pop()
        self.data["delivery"]["audio"] = "silent"
        self.assertIn("她一直", release.requirements(self.data))

    def test_short_cut_blocks_confirmation(self):
        self.data["timeline"][1]["end_ms"] = self.data["timeline"][3]["end_ms"] = 4300
        project.save(self.db, self.data, 0)
        with self.assertRaisesRegex(ValueError, "subtitle range"):
            project.confirm(self.db, 1)

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "media tools required")
    def test_confirmed_delivery(self):
        self.data["delivery"].update(width=640, height=360)
        for name, source in [("tone.wav", "sine=duration=5"), ("grid.mp4", "testsrc2=s=90x160:d=5")]:
            subprocess.run(["ffmpeg", "-v", "error", "-f", "lavfi", "-i", source, str(self.root/name)], check=True)
        for row in self.data["timeline"]:
            row["path"] = "grid.mp4" if row["track"] == "video" else "tone.wav"
        source, pinned = self.root/"source.json", self.root/"pinned.json"
        project.write_new_text(source, project.encode(self.data))
        subprocess.run([sys.executable, str(ROOT / "scripts/release.py"), "pin", source.name,
                        pinned.name], cwd=self.root, check=True, stdout=subprocess.DEVNULL)
        project.save(self.db, project.load(pinned), 0)
        project.confirm(self.db, 1)
        with self.assertRaisesRegex(ValueError, "exact confirmed"):
            release.deliver(self.db, source, self.root/"wrong", 1)
        manifest = release.deliver(self.db, pinned, self.root/"cut", 1)
        self.assertEqual(set(manifest["files"]), {"cut.srt", "cut.mp4"})
        self.assertEqual(len(manifest["streams"]), 2)
        video = next(s for s in manifest["streams"] if s["codec_type"] == "video")
        self.assertEqual((video["width"], video["height"]), (640, 360))
        (self.root/"tone.wav").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "media changed"):
            release.deliver(self.db, pinned, self.root/"bad", 1)
        self.assertFalse((self.root/"bad").exists())
