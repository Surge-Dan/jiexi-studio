"""Check a single plain-text generation unit against the creator's supplied constraints."""
import argparse
import re
import sys
from pathlib import Path

ASSET = re.compile(r"@(?:图片|图|视频|音频)[0-9]+")


def check(body, assets=(), lines=(), limit=None):
    if not isinstance(body, str):
        raise ValueError("提示词应为文本")
    if limit is not None and (type(limit) is not int or limit <= 0):
        raise ValueError("字符上限必须为正整数")
    if not isinstance(assets, (tuple, list)) or any(
            not isinstance(a, str) or not ASSET.fullmatch(a) for a in assets):
        raise ValueError("请提供素材编号列表")
    if not isinstance(lines, (tuple, list)) or any(
            not isinstance(s, str) or not s.strip() for s in lines):
        raise ValueError("请提供非空台词列表")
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
    try:
        body = args.file.read_text(encoding="utf-8-sig")
        problems = check(body, args.asset, args.line, args.limit)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    print(f"正文{len(body)}字符，按换行符LF计。")
    for issue in problems:
        print(issue)
    return int(bool(problems))


if __name__ == "__main__":
    sys.exit(main())
