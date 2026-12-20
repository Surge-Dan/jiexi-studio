"""Conform editorial choices to a shared source list. No generation or uploads."""
import argparse
from pathlib import Path
import sys

import project
from prompt_check import check, framing_notes


def pos(n, name, minimum=0):
    if type(n) is not int or n < minimum:
        raise ValueError(f"{name}: integer milliseconds required")
    return n


def conform(book, name):
    pool, plan = book["pool"], book["takes"][name]
    clock, timeline, notes, issues = 0, [], [], []
    items = [{"kind": "shot", "id": k, "text": v["text"]} for k, v in pool.items()]
    used, starts, state = set(), {}, {}
    for cut in plan["cuts"]:
        key = cut["id"]
        if key not in pool:
            raise ValueError(f"unknown source {key}")
        source = pool[key]
        for prop, expected in source.get("before", {}).items():
            if prop in state and state[prop] != expected:
                issues.append(f"{key} 接不上 {prop}，上一段为 {state[prop]}，本段要求 {expected}")
        state.update(source.get("after", {}))
        duration = pos(cut["ms"], key, 40)
        start = pos(cut.get("in", source.get("usable_in", 0)), key)
        if start < source.get("usable_in", 0) or start + duration > source.get("usable_out", start + duration):
            raise ValueError(f"outside usable source range: {key}")
        row = dict(shot=key, track="video", start_ms=clock, end_ms=clock + duration, source_ms=start)
        if "path" in source:
            row["path"] = source["path"]
            if not source.get("verified"):
                issues.append(f"{key} 待看片确认源区间")
        if "sha256" in source:
            row["sha256"] = source["sha256"]
        timeline.append(row)
        starts.setdefault(key, []).append(clock)
        used.add(key)
        notes.append(f'{clock/1000:g}–{(clock+duration)/1000:g} 秒　{key}　{source["text"]}　{cut.get("direction", "")}')
        if cut.get("mode") == "generate" and not cut.get("prompt"):
            issues.append(f"{key} 补一条可执行的生成描述")
        if cut.get("prompt"):
            problems = check(cut["prompt"], cut.get("assets", []),
                             cut.get("lines", []), cut.get("limit"))
            problems.extend(framing_notes(cut["prompt"]))
            issues.extend(f"{key} 第{len(starts[key])}次：{p}" for p in problems)
            notes.append("试拍提示　" + cut["prompt"])
        clock += duration
    if not clock or clock != book.get("duration_ms", clock):
        raise ValueError(f"{name}: wrong duration {clock}")
    missing = set(book.get("required", [])) - used
    if missing:
        raise ValueError(f"missing locked beats: {sorted(missing)}")
    for i, cue in enumerate(plan.get("cues", [])):
        anchor = cue["at"]
        occurrence = pos(cue.get("occurrence", 1), anchor, 1)
        if anchor not in starts or occurrence > len(starts[anchor]):
            raise ValueError(f"missing cue anchor: {anchor} #{occurrence}")
        offset = cue.get("offset", 0)
        if type(offset) is not int:
            raise ValueError(f"{anchor}: integer offset required")
        t = starts[anchor][occurrence-1] + offset
        end = t + pos(cue["ms"], anchor, 1)
        if not 0 <= t < end <= clock:
            raise ValueError(f"cue outside cut: {anchor}")
        notes.append(f'{t/1000:g}–{end/1000:g} 秒　{cue["text"]}')
        items.append(dict(id=f"Cue_{i}", kind="audio", start_ms=t, end_ms=end,
                          text=cue["text"], depends=[{"id": anchor}]))
        if cue.get("path"):
            timeline.append(dict(shot=anchor, track=cue.get("track", "audio"), path=cue["path"],
                                 start_ms=t, end_ms=end, source_ms=cue.get("source_ms", 0)))
        if cue.get("reveals") and t < starts[cue["reveals"]][0]:
            issues.append(f'{anchor} 声音提前透露 {cue["reveals"]}，确认是否有意')
    for k in book.get("locked_text", []):
        if not any(c.get("text") == k for c in plan.get("cues", [])):
            raise ValueError(f"missing original wording: {k}")
    data = {k: book[k] for k in ("title", "source", "style", "continuity") if k in book}
    data.update(items=items, timeline=timeline, intent=plan["intent"], edit=plan["cuts"], end_state=state,
                check=plan["check"], review_notes=issues, unused=sorted(set(pool)-used))
    project.validate(data)
    return data, notes


def sound_sheet(plan, data):
    """Reuse the conformed event times. No inference from media files."""
    events = []
    timed = [item for item in data["items"] if item["kind"] == "audio"]
    for cue, item in zip(plan.get("cues", []), timed):
        role = cue.get("role", "speech")
        if role not in ("speech", "music", "effect", "ambience", "silence"):
            raise ValueError(f"unknown sound role: {role}")
        events.append(dict(start_ms=item["start_ms"], end_ms=item["end_ms"],
                           role=role, text=item["text"], at=cue["at"],
                           protect=role in ("speech", "silence") or cue.get("protect") is True))
    events.sort(key=lambda e: e["start_ms"])
    windows = []
    for event in events:
        if not event["protect"]:
            continue
        start, end = event["start_ms"], event["end_ms"]
        if windows and windows[-1][1] >= start:
            windows[-1][1] = max(windows[-1][1], end)
        else:
            windows.append([start, end])
    return {"events": events, "keep_clear_ms": windows}


def compare(a, b):
    def positions(d):
        result = {}
        for r in d["timeline"]:
            if r["track"] == "video":
                result.setdefault(r["shot"], []).append([r["start_ms"], r["end_ms"], r["source_ms"]])
        return result
    left, right = positions(a), positions(b)
    return {"picture_changes": {k: [left.get(k), right.get(k)] for k in sorted(left.keys() | right.keys())
                                if left.get(k) != right.get(k)},
            "sound_changed": ([i for i in a["items"] if i["kind"] == "audio"] !=
                              [i for i in b["items"] if i["kind"] == "audio"] or
                              [i for i in a["timeline"] if i["track"] != "video"] !=
                              [i for i in b["timeline"] if i["track"] != "video"]),
            "method_changed": sorted((r["id"], r.get("mode", "")) for r in a["edit"]) !=
                              sorted((r["id"], r.get("mode", "")) for r in b["edit"])}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("book", type=Path)
    parser.add_argument("take")
    parser.add_argument("--compare")
    parser.add_argument("--sound", action="store_true", help="列出声音事件和需避让的毫秒区间")
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        book = project.load(args.book)
        data, notes = conform(book, args.take)
        report = {"intent": data["intent"], "plan": notes, "check": data["check"],
                  "review": data["review_notes"], "unused": data["unused"],
                  "end_state": data["end_state"], "style": data.get("style", []),
                  "placeholders": [r["shot"] for r in data["timeline"] if not r.get("path")]}
        if args.sound:
            report["sound"] = {args.take: sound_sheet(book["takes"][args.take], data)}
        if args.compare:
            other, _ = conform(book, args.compare)
            report["delta"] = compare(data, other)
            report["compare_review"] = other["review_notes"]
            if args.sound:
                sheet = sound_sheet(book["takes"][args.compare], other)
                report["sound"][args.compare] = sheet
                report["delta"]["sound_changed"] |= sheet != report["sound"][args.take]
        if args.output:
            if args.output.parent.resolve() != args.book.resolve().parent:
                raise ValueError("keep project beside source book for relative paths")
            project.write_new_text(args.output, project.encode(data))
        print(project.encode(report))
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
