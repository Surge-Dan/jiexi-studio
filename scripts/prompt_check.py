"""Check a single plain-text generation unit against the creator's supplied constraints."""
import argparse
import re
import sys
from pathlib import Path

ASSET = re.compile(r"@(?:图片|图|视频|音频)[0-9]+")


def framing_notes(body):
    """Flag a possible line-of-sight conflict, never reject a camera choice."""
    notes = []
    for unit in re.split(r"[\n；]|切到|转为|切至", body):
        flat_view = re.search(r"(?<!不)(?<!避免)(?<!不要)(?:低机位|贴地|贴桌|平贴|齐平|贴着桌面)", unit)
        surface = re.search(r"摊开|摊着|平摊|铺开|平放|桌面上|地面上|平铺", unit)
        detail = re.search(r"图案|屏幕|照片|墨影|人影|纸上|地图|字迹|表盘|书页|图纸|画中|纸面", unit)
        if flat_view and surface and detail and not re.search(r"俯拍|俯视|俯角|斜俯|举起|竖起|立起|倾斜", unit):
            notes.append(f"构图待核：{flat_view[0]}拍平放的物件可能只剩窄边。"
                         "若要看清表面细节，试稍抬机位俯拍，或改变物件角度。")
            break
    return notes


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
    for note in framing_notes(body):
        print(note)
    return int(bool(problems))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
