import json
import array
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from zipfile import ZipFile


ROOT = Path(__file__).resolve().parents[1]
CONFIGURED_FFMPEG = os.environ.get("JIE_XI_FFMPEG")
FFMPEG = shutil.which(CONFIGURED_FFMPEG or "ffmpeg")
if CONFIGURED_FFMPEG and not FFMPEG:
    raise RuntimeError("JIE_XI_FFMPEG does not point to an available FFmpeg executable")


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

    def test_final_renders_display_aspect_and_delayed_audio(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            subprocess.run([
                FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=white:s=160x120:r=25:d=2",
                "-vf", "setsar=2", "-c:v", "libx264", str(root / "picture.mp4"),
            ], check=True)
            subprocess.run([
                FFMPEG, "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=1",
                str(root / "sound.wav"),
            ], check=True)
            project = root / "project.json"
            project.write_text(json.dumps({
                "title": "Delivery test", "items": [{"id": "S1", "kind": "shot"}],
                "timeline": [
                    {"shot": "S1", "track": "video", "start_ms": 0, "end_ms": 2000, "path": "picture.mp4"},
                    {"shot": "S1", "track": "audio", "start_ms": 500, "end_ms": 1500, "path": "sound.wav"},
                ],
            }), encoding="utf-8")
            output = root / "final.mp4"
            result = self.cli("preview.py", project, output, "--final", "--ffmpeg", FFMPEG,
                              "--width", 160, "--height", 120)
            self.assertEqual(result["placeholder_ranges_ms"], [])
            video = subprocess.check_output([
                FFMPEG, "-v", "error", "-i", str(output), "-map", "0:v:0",
                "-pix_fmt", "gray", "-f", "rawvideo", "-",
            ])
            self.assertEqual(len(video), 50 * 160 * 120)
            self.assertLess(video[5 * 160 + 80], 16, "wide source should be letterboxed")
            self.assertGreater(video[60 * 160 + 80], 230)
            audio = array.array("h", subprocess.check_output([
                FFMPEG, "-v", "error", "-i", str(output), "-map", "0:a:0", "-ac", "1",
                "-ar", "48000", "-f", "s16le", "-",
            ]))
            self.assertAlmostEqual(len(audio) / 48000, 2.0, delta=0.025)
            self.assertLess(max(map(abs, audio[:20000])), 16)
            self.assertGreater(max(map(abs, audio[30000:40000])), 1000)
            self.assertLess(max(map(abs, audio[80000:])), 16)

    def test_ffmpeg_loads_graph_longer_than_windows_command_line(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            output = folder / "compact.mp4"
            sys.path.insert(0, str(ROOT / "scripts"))
            try:
                from preview import run_render
                run_render([
                    FFMPEG, "-v", "error", "-f", "lavfi", "-i", "color=white:s=48x48:d=0.2",
                    "-filter_complex", "[0:v]" + " " * 34000 + "null[v]",
                    "-map", "[v]", "-c:v", "libx264", str(output),
                ], folder)
            finally:
                sys.path.pop(0)
            self.assertGreater(output.stat().st_size, 0)
            self.assertEqual(list(folder.iterdir()), [output])
