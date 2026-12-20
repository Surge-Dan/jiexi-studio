"""Suggest sections from the same task table an assistant reads offline."""
from pathlib import Path
import re
import sys

ENTRY = Path(__file__).resolve().parents[1] / "SKILL.md"


def routes():
    for line in ENTRY.read_text(encoding="utf8").splitlines():
        row = re.match(r"^\| ([^|]+) \| \[.+?\]\((references/[^)]+)\)", line)
        if row:
            yield row[2], row[1].casefold().split("、")


def suggest(request):
    # Keep positive tasks on either side of a negative clause.
    clauses = re.split(r"[，。；\n,;]|(?=只要|只给|只改|只做|改为)", request.casefold())
    kept = []
    for clause in clauses:
        if clause.rstrip().endswith(("先不动", "保持原样", "不改", "不变")):
            continue
        kept.append(re.split(r"不需要|不用|先别|别给|不要|无需|别做|不改|不写",
                             clause, maxsplit=1)[0])
    text = " ".join(kept)
    hits = []
    for path, words in routes():
        matches = [(text.index(w), -len(w), w) for w in words if w in text]
        if matches:
            start, length, word = min(matches)
            hits.append((start, length, path, word))
    return [(p, w) for _, _, p, w in sorted(hits)] or [("references/quick-start.md", "尚未定位")]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    for path, why in suggest(" ".join(sys.argv[1:])):
        print(f"{path}  {why}")
