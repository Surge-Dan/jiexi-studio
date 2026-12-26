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


def suggest(request, project=None):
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
    series = (project or {}).get("serial", {})
    if (re.search(r"接着写第|续写第|怎么知道|如何得知|我的风格|谁知道", text)
            or (series.get("episodes") and re.search("接着写|继续|下一集|续写", text))):
        hits.append((-1, 0, "references/serial.md", "连续创作"))
    if re.search("太平了|抓人|没张力", text):
        text += " 戏不成立"
    if re.search("拆.{0,6}镜头", text):
        text += " 分镜"
    if re.search("哪种划算|试错|生成记录|重生成", text):
        text += " 预算"
    for path, words in routes():
        matches = [(text.index(w), -len(w), w) for w in words if w in text]
        if matches and not any(p == path for _,_,p,_ in hits):
            start, length, word = min(matches)
            hits.append((start, length, path, word))
    return [(p, w) for _, _, p, w in sorted(hits)] or [("references/quick-start.md", "尚未定位")]


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    import argparse
    import project
    parser = argparse.ArgumentParser()
    parser.add_argument("--db")
    parser.add_argument("request", nargs="+")
    args = parser.parse_args()
    data = project.read(args.db, confirmed=True)["project"] if args.db else None
    for path, why in suggest(" ".join(args.request), data):
        print(f"{path}  {why}")
