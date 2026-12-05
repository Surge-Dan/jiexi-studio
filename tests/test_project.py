import copy
import importlib.util
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("jiexi", Path(__file__).resolve().parents[1] / "scripts/project.py")
sys_path = str(Path(spec.origin).parent)
import sys
sys.path.insert(0, sys_path)
jiexi = importlib.util.module_from_spec(spec)
spec.loader.exec_module(jiexi)


def sample():
    return {"title": "夜班代收处", "items": [
        {"id": "F1", "kind": "fact", "text": "第二集公开寄件人", "approved": True},
        {"id": "S1", "kind": "shot", "text": "柜台特写", "depends": [{"id": "F1", "fields": ["text"]}]},
        {"id": "S2", "kind": "shot", "text": "门厅远景"},
        {"id": "C1", "kind": "candidate", "text": "已选柜台镜头", "depends": [{"id": "S1"}]},
    ], "timeline": []}


class ProjectTest(unittest.TestCase):
    def test_revision_and_stale_write(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "project.sqlite"
            self.assertEqual(jiexi.save(path, sample(), 0), 1)
            edited = sample()
            edited["items"][0]["text"] = "第一集公开寄件人"
            self.assertEqual(jiexi.save(path, edited, 1), 2)
            with self.assertRaisesRegex(ValueError, "version"):
                jiexi.save(path, sample(), 1)
            self.assertEqual(jiexi.read(path, 1)["project"], sample())
            self.assertEqual(jiexi.read(path)["project"], edited)

    def test_dependency_fields_and_transitive_impact(self):
        old = sample()
        after = copy.deepcopy(old)
        after["items"][0]["approved"] = False
        self.assertEqual(jiexi.impact(old, after)["impacted"], [])
        after["items"][0]["text"] = "第一集公开寄件人"
        result = jiexi.impact(old, after)
        self.assertEqual([x["id"] for x in result["impacted"]], ["S1", "C1"])
        self.assertEqual(result["unaffected"], ["S2"])

    def test_invalid_dependency_and_timeline(self):
        data = sample()
        data["items"][1]["depends"] = [{"id": "C1"}]
        with self.assertRaisesRegex(ValueError, "cycle"):
            jiexi.validate(data)
        data = sample()
        data["timeline"] = [{"shot": "S1", "track": "video", "start_ms": 0, "end_ms": 4200,
                             "path": "a.mp4", "source_ms": 1000, "duration_ms": 4000}]
        with self.assertRaisesRegex(ValueError, "source range"):
            jiexi.validate(data)

    def test_failed_commit_preserves_approved_version(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "project.sqlite"
            jiexi.save(path, sample(), 0)
            changed = sample()
            changed["items"][1]["depends"] = [{"id": "unknown"}]
            with self.assertRaises(ValueError):
                jiexi.save(path, changed, 1)
            self.assertEqual(jiexi.read(path)["version"], 1)

    def test_preview_uses_gaps_and_audio_start_position(self):
        from preview import build_command
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            (base / "voice.wav").touch()
            data = sample()
            data["timeline"] = [
                {"shot": "S1", "track": "video", "start_ms": 1000, "end_ms": 3000},
                {"shot": "S1", "track": "audio", "start_ms": 1500, "end_ms": 2500, "path": "voice.wav"},
            ]
            args, placeholders = build_command(data, base, "ffmpeg", base / "preview.mp4", 360, 640)
            graph = args[args.index("-filter_complex") + 1]
            self.assertIn("adelay=1500:all=1", graph)
            self.assertIn("concat=n=2", graph)
            self.assertEqual(placeholders, [[0, 1000], [1000, 3000]])

    def test_preview_rejects_unavailable_or_nonlocal_input(self):
        from preview import build_command
        with tempfile.TemporaryDirectory() as root:
            base = Path(root)
            data = sample()
            data["timeline"] = [
                {"shot": "S1", "track": "video", "start_ms": 0, "end_ms": 1000, "path": "missing.mp4"}
            ]
            with self.assertRaisesRegex(ValueError, "missing media"):
                build_command(data, base, "ffmpeg", base / "preview.mp4", 360, 640)

    def test_timeline_change_reaches_edit_dependency(self):
        old = sample()
        old["timeline"] = [{"shot": "S1", "track": "video", "start_ms": 0, "end_ms": 1000}]
        new = copy.deepcopy(old)
        new["timeline"][0]["end_ms"] = 1200
        changes = jiexi.impact(old, new)
        self.assertEqual(changes["timeline_changed"], ["S1"])
        self.assertEqual(changes["impacted"], [{"id": "C1", "via": "S1"}])


if __name__ == "__main__":
    unittest.main()
