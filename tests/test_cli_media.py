import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
FFMPEG = shutil.which(os.environ.get("JIE_XI_FFMPEG", "ffmpeg"))


@unittest.skipUnless(FFMPEG, "FFmpeg required for media integration")
class MediaIntegrationTest(unittest.TestCase):
    def cli(self, script, *args, success=True):
        result = subprocess.run(
            [sys.executable, "-B", str(ROOT / "scripts" / script), *map(str, args)],
            capture_output=True, encoding="utf-8",
        )
        self.assertEqual(result.returncode == 0, success, result.stderr)
        return json.loads(result.stdout) if success else result.stderr

    def test_starter_freeze_transfer_restore_and_reject_corrupt_media(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            folder = root / "演练"
            self.cli("starter.py", folder, "--ffmpeg", FFMPEG)
            self.assertIn("今天轮到你许愿", (folder / "preview.srt").read_text(encoding="utf-8"))
            initial = folder / "project.json"
            db = folder / "project.sqlite"
            self.cli("project.py", "save", db, initial, "--expected", 0)
            self.cli("project.py", "confirm", db, "--expected", 1)
            confirmed = folder / "confirmed.json"
            self.cli("project.py", "show", db, "--confirmed", "--output", confirmed)
            archive = root / "transfer.zip"
            self.cli("project.py", "freeze", confirmed, archive)
            restored = root / "另一台设备"
            with ZipFile(archive) as package:
                package.extractall(restored)
            project = restored / "project.json"
            (folder / "card-1.bmp").write_bytes(b"corrupt")
            bad = self.cli("project.py", "handoff", initial, "--ffmpeg", FFMPEG)
            self.assertEqual(bad["timeline"][0]["media"], "unusable")
            broken = folder / "broken.mp4"
            failure = self.cli("preview.py", initial, broken, "--ffmpeg", FFMPEG, success=False)
            self.assertIn("cannot decode media", failure)
            self.assertFalse(broken.exists())
            rough = restored / "rough.mp4"
            result = self.cli("preview.py", project, rough, "--ffmpeg", FFMPEG)
            self.assertEqual(result["missing_audio_slots"][0]["start_ms"], 19200)
            subprocess.run([FFMPEG, "-v", "error", "-i", str(rough), "-f", "null", "-"], check=True)
            self.assertIn("placeholder", self.cli(
                "preview.py", project, restored / "delivery.mp4", "--final", "--ffmpeg", FFMPEG, success=False,
            ))
