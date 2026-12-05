import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from test_project import jiexi, sample
from preview import build_command


class WorkflowTest(unittest.TestCase):
    def test_reordering_distinct_tracks_does_not_change_a_shot(self):
        import copy
        data = sample()
        data["timeline"] = [
            {"shot": "S1", "track": "video", "start_ms": 0, "end_ms": 1000},
            {"shot": "S1", "track": "audio", "start_ms": 0, "end_ms": 1000},
        ]
        reordered = copy.deepcopy(data)
        reordered["timeline"].reverse()
        self.assertEqual(jiexi.impact(data, reordered)["timeline_changed"], [])

    def test_inspection_checks_render_format_before_decoding(self):
        from preview import check_clip
        row = {"shot": "S1", "track": "video", "start_ms": 0, "end_ms": 1000, "path": "shot.gif"}
        with self.assertRaisesRegex(ValueError, "unsupported format"):
            check_clip(row, Path("."), "ffmpeg")

    def test_subtitles_sorted_and_keep_original_words(self):
        data = sample()
        data["timeline"] = [
            {"shot": "S1", "track": "video", "start_ms": 0, "end_ms": 3000},
        ]
        data["items"].extend([
            {"id": "T2", "kind": "subtitle", "start_ms": 1120, "end_ms": 2420, "text": "你听见了吗？"},
            {"id": "T1", "kind": "subtitle", "start_ms": 20, "end_ms": 1120, "text": "门还开着。"},
        ])
        rendered = jiexi.subtitles(data)
        self.assertIn("1\n00:00:00,020 --> 00:00:01,120\n门还开着。", rendered)
        self.assertIn("2\n00:00:01,120 --> 00:00:02,420\n你听见了吗？", rendered)
        data["items"][-1]["end_ms"] = 1121
        with self.assertRaisesRegex(ValueError, "overlapping subtitles"):
            jiexi.subtitles(data)

    def test_confirmed_version_survives_draft_and_stale_confirmation(self):
        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "project.sqlite"
            jiexi.save(database, sample(), 0)
            with self.assertRaisesRegex(ValueError, "no confirmed"):
                jiexi.read(database, confirmed=True)
            jiexi.confirm(database, 1)
            draft = sample()
            draft["title"] = "新结尾"
            jiexi.save(database, draft, 1)
            with self.assertRaisesRegex(ValueError, "version changed"):
                jiexi.confirm(database, 1)
            self.assertEqual(jiexi.read(database, confirmed=True)["version"], 1)
            self.assertEqual(jiexi.read(database)["version"], 2)
            jiexi.confirm(database, 2)
            self.assertEqual(jiexi.read(database, confirmed=True)["project"], draft)

    def test_portable_media_keeps_original_bytes_and_reports_changes(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            data = sample()
            data["timeline"] = [
                {"shot": "S1", "track": "video", "start_ms": 0, "end_ms": 1000, "path": "shot.png"},
            ]
            source = base / "shot.png"
            source.write_bytes(b"original")
            archive = base / "handoff.zip"
            jiexi.freeze(data, base, archive)
            source.write_bytes(b"new edit")
            with ZipFile(archive) as package:
                package.extractall(base / "transferred")
            unpacked = base / "transferred"
            restored = jiexi.load(unpacked / "project.json")
            frozen = unpacked / restored["timeline"][0]["path"]
            self.assertEqual(frozen.read_bytes(), b"original")
            self.assertEqual(jiexi.handoff(restored, unpacked)["timeline"][0]["media"], "verified_bytes")
            self.assertEqual(jiexi.impact(data, restored)["timeline_changed"], ["S1"])
            frozen.write_bytes(b"replaced")
            self.assertEqual(jiexi.handoff(restored, unpacked)["timeline"][0]["media"], "changed")
            with self.assertRaisesRegex(ValueError, "media changed"):
                build_command(restored, unpacked, "ffmpeg", base / "rough.mp4", 540, 960)
            with self.assertRaisesRegex(ValueError, "new"):
                jiexi.freeze(data, base, archive)

    def test_tiny_empty_cut_is_quantized_and_delivery_rejects_visible_gap(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            (base / "image.png").touch()
            data = sample()
            data["timeline"] = [
                {"shot": "S1", "track": "video", "start_ms": 0, "end_ms": 1000, "path": "image.png"},
                {"shot": "S2", "track": "video", "start_ms": 1008, "end_ms": 2000, "path": "image.png"},
            ]
            args, gaps = build_command(data, base, "ffmpeg", base / "out.mp4", 540, 960, final=True)
            self.assertEqual(gaps, [])
            self.assertIn("concat=n=2", " ".join(args))
            data["timeline"][1]["start_ms"] = 1120
            with self.assertRaisesRegex(ValueError, "placeholder"):
                build_command(data, base, "ffmpeg", base / "out.mp4", 540, 960, final=True)
