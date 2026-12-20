from pathlib import Path
import re
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "evals"))
from pair import pair


class BlindReview(unittest.TestCase):
    def test_reproducible_and_separate_key(self):
        with tempfile.TemporaryDirectory() as t:
            base = Path(t)
            for name in ("old", "new"):
                directory = base / name
                directory.mkdir()
                for i in range(1, 4):
                    (directory / f"{i}.md").write_text(f"{name}{i}", encoding="utf8")
            import json
            dest = base / "run"
            args = (ROOT / "evals/tasks.md", base / "old", base / "new")
            pair(*args, dest, seed=17)
            with self.assertRaises(FileExistsError):
                pair(*args, dest)
            key = json.loads((dest / "candidate.json").read_text(encoding="utf8"))
            self.assertEqual(set(key.values()), {"A", "B"})
            for n, label in key.items():
                body = dest / "blind" / n / "outputs" / f"{label}.md"
                self.assertEqual(body.read_text(encoding="utf8"), "new" + n)
            self.assertFalse(list((dest / "blind").rglob("candidate.json")))

    def test_case_bounds(self):
        # Only count measurable output constraints. Artistic judgment stays in the review.
        for folder in (ROOT / "evals").glob("round-*"):
            for n in "123":
                case = (folder / f"{n}.md").read_text(encoding="utf8")
                versions = re.split("^## [AB]$", case, flags=re.M)[1:]
                self.assertEqual(2, len(versions))
                for version in versions:
                    self.assertLessEqual(len(re.findall("[一-龥]", version)), 450)
                    if n == "3":
                        times = re.findall(r"(\d+)\s*[–—~-]\s*(\d+)秒", version)
                        spans = [(int(a), int(b)) for a, b in times]
                        self.assertEqual(3, len(spans))
                        self.assertTrue(all(a < b for a, b in spans))
                        self.assertEqual([0] + [b for a, b in spans], [a for a, b in spans] + [12])
                        self.assertNotRegex(version, r"@(?:图片|图|视频|音频)\d")
