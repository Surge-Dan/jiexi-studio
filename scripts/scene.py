"""Convert an assistant's Markdown shot table into an unapproved project draft."""
import argparse
import hashlib
from pathlib import Path
import re
import sys

import project

COLUMNS = ["镜号", "秒数", "画面", "素材", "说话人", "台词"]
RANGE = "对白秒段"


def ms(value):
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]{1,3})?", value):
        raise ValueError(f"无效的秒数 {value}")
    whole, _, part = value.partition(".")
    return int(whole) * 1000 + int(part.ljust(3, "0"))


def rows(markdown):
    lines = [s.strip() for s in markdown.splitlines() if s.strip()]
    if len(lines) < 4 or not lines[0].startswith("# "):
        raise ValueError("需要场次标题和分镜表")
    table = []
    for line in lines[1:]:
        if not line.startswith("|") or not line.endswith("|"):
            raise ValueError("分镜表外有未识别的正文")
        table.append([x.strip().replace(r"\|", "|") for x in re.split(r"(?<!\\)\|", line[1:-1])])
    header, bars, *body = table
    if header not in (COLUMNS, COLUMNS + [RANGE]) or len(bars) != len(header) or not all(
            re.fullmatch(r":?-{3,}:?", b) for b in bars):
        raise ValueError("请核对分镜表头和分隔行")
    if any(len(row) != len(header) for row in body):
        raise ValueError("分镜列数不一致，正文竖线请写成 \\|")
    return lines[0][2:].strip(), body


def draft(markdown):
    title, body = rows(markdown)
    items = [{"id": "Scene", "kind": "scene", "text": title}]
    timeline, seen, warnings = [], set(), []
    clock = 0

    def register(kind, name):
        key = kind + "_" + hashlib.sha256(name.encode()).hexdigest()[:16]
        if key not in seen:
            items.append(dict(id=key, kind=kind, text=name))
            seen.add(key)
        return key

    for key, duration, action, assets, speaker, text, *span in body:
        length = ms(duration)
        if not project.ID.fullmatch(key) or not action or length <= 0:
            raise ValueError(f"请核对镜号、画面和时长 {key}")
        shot = "Shot_" + key
        refs = dict.fromkeys(a.strip() for a in assets.split("、") if a.strip() not in ("", "-"))
        parents = [{"id": "Scene"}] + [{"id": register("asset", a)} for a in refs]
        items.append(dict(id=shot, kind="shot", text=action, depends=parents))
        timeline.append(dict(shot=shot, track="video", start_ms=clock, end_ms=clock + length))
        interval = span[0] if span else ""
        if bool(speaker) != bool(text) or (interval and not text):
            raise ValueError(f"{key} 说话人、台词和对白秒段不匹配")
        if text:
            start, end = 0, length
            if interval:
                bounds = interval.split("-")
                if len(bounds) != 2:
                    raise ValueError(f"{key} 对白秒段格式错误")
                start, end = map(ms, bounds)
                if not 0 <= start < end <= length:
                    raise ValueError(f"{key} 对白超出镜头")
            else:
                warnings.append(f"{key} 暂用整镜时长，录音后校时")
            person = register("character", speaker)
            line = "Line_" + key
            items.append(dict(id=line, kind="dialogue", text=text, speaker=speaker,
                              depends=[{"id": shot}, {"id": person}]))
            timing = dict(start_ms=clock + start, end_ms=clock + end, line=line)
            items.append(dict(id="Sub_" + key, kind="subtitle", text=text, verbatim=True,
                              depends=[{"id": line, "fields": ["text"]}], **timing))
            items.append(dict(id="Voice_" + key, kind="audio", text=text,
                              depends=[{"id": line}], **timing))
            timeline.append(dict(shot=shot, track="audio", **timing))
        clock += length
    data = dict(title=title, items=items, timeline=timeline, review_notes=warnings)
    project.validate(data)
    return data


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("board", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        data = draft(args.board.read_text(encoding="utf-8-sig"))
        project.write_new_text(args.output, project.encode(data))
        print(project.encode({"draft": str(args.output), "review": data["review_notes"]}))
    except (ValueError, OSError) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
