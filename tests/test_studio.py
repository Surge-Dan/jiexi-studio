import hashlib
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import studio
from prompt_check import check


class StudioTest(unittest.TestCase):
    def test_bind_and_verify(self):
        with tempfile.TemporaryDirectory() as temp:
            source = Path(temp) / "source"
            root = Path(temp) / "studio"
            (source / "references").mkdir(parents=True)
            with self.assertRaises(FileNotFoundError):
                studio.bind(source, root)
            digest = hashlib.sha256()
            first = source / "SKILL.md"
            names = sorted(set(studio.ROUTES.values()))
            self.assertEqual(35, len(names))
            for file in [first] + [source / "references" / (s + ".md") for s in names]:
                data = ("## 选读\n" + "正文\n" * 350 + "## 收尾\n").encode()
                file.write_bytes(data)
                digest.update(file.name.encode() + hashlib.sha256(data).digest())
            (source / "other.py").write_bytes(b"")
            with self.assertRaises(ValueError):
                studio.bind(source, root)
            self.assertFalse(root.exists())
            with patch.object(studio, "EDITION", digest.hexdigest()):
                studio.bind(source, root)
                studio.bind(source, root)
                studio.bind(root=root)
                self.assertFalse((root / "other.py").exists())
                self.assertFalse((root / "SKILL.md").exists())
                index = (root / "index.md").read_text(encoding="utf8")
                for name in names:
                    self.assertIn(f"(references/{name}.md)", index)
                    self.assertIn("352–352", (root / "contents" / (name + ".md")).read_text(encoding="utf8"))
                (root / "source-guide.md").write_bytes(b"local")
                with self.assertRaises(ValueError):
                    studio.bind(source, root)
                self.assertEqual(b"local", (root / "source-guide.md").read_bytes())

    def test_prompt(self):
        self.assertEqual([], check("回家。\n🎬", limit=5))
        self.assertTrue(check("回家。\n🎬", limit=4))
        self.assertTrue(check("  "))
        self.assertEqual([], check("进门，停下。"))
        self.assertEqual(["未登记素材@图片12"], check("@图片1与@图片12", ["@图片1"]))
        self.assertEqual([], check("@音频1", ["@音频1"]))
        self.assertTrue(check("走吧。", lines=["走吧。"] * 2))
        self.assertTrue(check("走吧。好。", lines=["好。", "走吧。"]))
        self.assertEqual([], check("走吧。好。", lines=["走吧。", "好。"]))
