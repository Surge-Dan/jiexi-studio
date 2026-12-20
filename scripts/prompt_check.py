"""Check a single plain-text generation unit against the creator's supplied constraints."""
import argparse
import re
import sys
from pathlib import Path

ASSET = re.compile(r"@(?:图片|图|视频|音频)[0-9]+")


def check(body, assets=(), lines=(), limit=None):
    problems = []
    if not body.strip():
        problems.append("正文为空")
    if limit is not None and len(body) > limit:
        problems.append(f"超出{len(body)-limit}字符")
    for ref in sorted(set(ASSET.findall(body)) - set(assets)):
        problems.append(f"未登记素材{ref}")
    cursor = 0
    for line in lines:
        pos = body.find(line, cursor)
        if pos == -1:
            problems.append(f"缺少原句、次数不足或顺序不符：{line}")
        else:
            cursor = pos + len(line)
    return problems


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--asset", action="append", default=[])
    parser.add_argument("--line", action="append", default=[])
    args = parser.parse_args()
    if args.limit is not None and args.limit <= 0:
        parser.error("字符上限必须为正数")
    if any(not ASSET.fullmatch(a) for a in args.asset) or any(not s.strip() for s in args.line):
        parser.error("请检查素材编号或空台词")
    try:
        body = args.file.read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))
    problems = check(body, args.asset, args.line, args.limit)
    print(f"正文{len(body)}字符，按换行符LF计。")
    for issue in problems:
        print(issue)
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
