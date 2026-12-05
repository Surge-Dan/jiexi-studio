import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

from test_project import jiexi, sample
from preview import build_command


class WorkflowTest(unittest.TestCase):
    def test_concurrent_drafts_leave_one_new_head_and_keep_confirmed_version(self):
        from concurrent.futures import ThreadPoolExecutor
        from threading import Barrier

        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "project.sqlite"
            jiexi.save(database, sample(), 0)
            jiexi.confirm(database, 1)
            barrier = Barrier(4)

            def write_draft(index):
                draft = sample()
                draft["title"] = f"试稿 {index}"
                barrier.wait(timeout=10)
                try:
                    return jiexi.save(database, draft, 1)
                except ValueError as exc:
                    self.assertIn("version changed", str(exc))
                    return None

            with ThreadPoolExecutor(max_workers=4) as pool:
                results = list(pool.map(write_draft, range(4)))
            self.assertEqual(results.count(2), 1)
            self.assertEqual(jiexi.read(database)["version"], 2)
            self.assertEqual(jiexi.read(database, confirmed=True)["version"], 1)

    def test_text_export_never_overwrites_an_existing_file(self):
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            output = folder / "剪辑字幕.srt"
            jiexi.write_new_text(output, "第一版\n")
            with self.assertRaises(FileExistsError):
                jiexi.write_new_text(output, "重导出")
            self.assertEqual(output.read_text(encoding="utf-8"), "第一版\n")
            self.assertEqual(list(folder.iterdir()), [output])

    def test_invalid_project_types_have_actionable_errors(self):
        for invalid in ([], {}, None):
            with self.subTest(invalid=invalid):
                data = sample()
                data["items"][0]["kind"] = invalid
                with self.assertRaisesRegex(ValueError, "kind.*F1"):
                    jiexi.validate(data)
                data = sample()
                data["timeline"] = [{"shot": invalid}]
                with self.assertRaisesRegex(ValueError, "point to a shot"):
                    jiexi.validate(data)

    def test_revision_database_handles_are_closed_deterministically(self):
        from unittest.mock import patch
        from sqlite3 import Connection, connect
        opened = []

        def track(path, *args, **kwargs):
            connection = connect(path, *args, **kwargs)
            opened.append(connection)
            return connection

        with tempfile.TemporaryDirectory() as directory:
            database = Path(directory) / "project.sqlite"
            with patch.object(jiexi.sqlite3, "connect", side_effect=track):
                jiexi.save(database, sample(), 0)
                jiexi.confirm(database, 1)
                jiexi.read(database, confirmed=True)
                with self.assertRaisesRegex(ValueError, "version changed"):
                    jiexi.save(database, sample(), 0)
            self.assertTrue(all(isinstance(connection, Connection) for connection in opened))
            try:
                for connection in opened:
                    with self.assertRaisesRegex(jiexi.sqlite3.ProgrammingError, "closed"):
                        connection.execute("SELECT 1")
            finally:
                for connection in opened:
                    connection.close()

    def test_read_rejects_nonfinite_json_consistently(self):
        with tempfile.TemporaryDirectory() as directory:
            input_file = Path(directory) / "draft.json"
            for number in ("NaN", "Infinity", "-Infinity", "1e9999"):
                with self.subTest(number=number):
                    input_file.write_text(
                        '{"title":"scene","items":[],"note":' + number + '}', encoding="utf-8",
                    )
                    with self.assertRaisesRegex(ValueError, "non-finite"):
                        jiexi.load(input_file)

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
        reordered["timeline"][0]["source_ms"] = 0
        self.assertEqual(jiexi.impact(data, reordered)["timeline_changed"], [])

    def test_render_command_stores_large_filter_graph_outside_windows_arguments(self):
        import subprocess
        from unittest.mock import patch
        from preview import run_render
        with tempfile.TemporaryDirectory() as directory:
            folder = Path(directory)
            graph = "filter graph " * 4000

            def run(args, **kwargs):
                self.assertNotIn(graph, args)
                if "-/filter_complex" in args:
                    return subprocess.CompletedProcess(args, 1, None,
                                                       "Unrecognized option '/filter_complex'.")
                index = args.index("-filter_complex_script")
                self.assertEqual(Path(args[index + 1]).read_text(encoding="utf-8"), graph)
                return subprocess.CompletedProcess(args, 0)

            with patch("preview.subprocess.run", side_effect=run) as call:
                run_render(["ffmpeg", "-filter_complex", graph, "out.mp4"], folder)
                self.assertEqual(call.call_count, 2)
            self.assertEqual(list(folder.iterdir()), [])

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
