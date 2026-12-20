"""Editorial checks independent of the renderer and storage layer."""
from collections import defaultdict
from bisect import bisect_right
import unicodedata


def normalized(value):
    return "".join(unicodedata.normalize("NFKC", str(value)).casefold().split())


def check_coverage(data, items):
    spec = data.get("delivery", {})
    if not spec.get("subtitles") or spec.get("subtitle_scope") == "selected":
        return
    needed = {key for key, r in items.items() if r["kind"] == "dialogue"
              and not r.get("subtitle_exemption")}
    for cue in items.values():
        if cue["kind"] == "subtitle":
            needed.discard(cue.get("line"))
            needed.difference_update(cue.get("lines", []))
    if needed:
        raise ValueError("missing subtitles: " + ", ".join(sorted(needed)))


def check_links(data, items):
    if "delivery" in data:
        spec = data["delivery"]
        if (not isinstance(spec, dict) or spec.get("audio") not in ("dialogue", "required", "silent")
                or type(spec.get("subtitles")) is not bool):
            raise ValueError("delivery needs audio (dialogue/required/silent) and subtitles (boolean)")
        if spec.get("subtitle_scope", "all") not in ("all", "selected"):
            raise ValueError("subtitle_scope must be all or selected")
        if ("width" in spec) != ("height" in spec) or any(
                type(spec[k]) is not int or spec[k] % 2 or not 16 <= spec[k] <= 4096
                for k in ("width", "height") if k in spec):
            raise ValueError("set both width and height to even integers in 16..4096")
        if "item_review" in spec and type(spec["item_review"]) is not bool:
            raise ValueError("item_review must be boolean")
    for row in [*items.values(), *data.get("timeline", [])]:
        if "subtitle_exemption" in row and (row.get("kind") != "dialogue" or
                not isinstance(row["subtitle_exemption"], str) or not row["subtitle_exemption"].strip()):
            raise ValueError("subtitle_exemption requires a reason")
        if "lines" in row and (row.get("kind") != "subtitle" or "line" in row or
                not isinstance(row["lines"], list) or not row["lines"] or
                not all(isinstance(x, str) and items.get(x, {}).get("kind") == "dialogue"
                        for x in row["lines"])):
            raise ValueError("lines must refer to dialogue items in a merged subtitle")
        if "facts" in row and (not isinstance(row["facts"], list) or not all(
                isinstance(x, str) and items.get(x, {}).get("kind") == "fact" for x in row["facts"])):
            raise ValueError("facts must refer to fact items")
        if "line" in row:
            ref = row["line"]
            if not isinstance(ref, str) or items.get(ref, {}).get("kind") != "dialogue":
                raise ValueError(f"unknown dialogue: {ref}")
        if "anchors" in row and (not isinstance(row["anchors"], list) or
                                  not all(isinstance(a, str) and a.strip() for a in row["anchors"])):
            raise ValueError("anchors must contain nonempty phrases")
        if "verbatim" in row and (type(row["verbatim"]) is not bool or
                                  row.get("kind") != "subtitle" or (row["verbatim"] and not row.get("line"))):
            raise ValueError("verbatim requires a linked subtitle")


def review_tasks(before, after, result):
    old = {r["id"]: r for r in before["items"]}
    new = {r["id"]: r for r in after["items"]}
    todo = defaultdict(list)

    def flag(key, reason):
        if reason not in todo[key]:
            todo[key].append(reason)

    def cut_index(data):
        video = sorted((r for r in data.get("timeline", []) if r["track"] == "video"),
                       key=lambda r: r["start_ms"])
        return video, [r["end_ms"] for r in video]

    def shots(index, cue):
        video, ends = index
        overlaps = []
        for i in range(bisect_right(ends, cue["start_ms"]), len(video)):
            r = video[i]
            if r["start_ms"] >= cue["end_ms"]:
                break
            overlaps.append((r["shot"], max(r["start_ms"], cue["start_ms"]),
                             min(r["end_ms"], cue["end_ms"])))
        return overlaps

    for change in result["impacted"]:
        flag(change["id"], "核对上游 " + change["via"])
    for key, fields in result["changed"].items():
        prev = old.get(key, {})
        if not prev or set(fields) == {"approved"}:
            continue
        if prev.get("approved"):
            flag(key, "已确认内容变动，重新确认")
        if prev["kind"] == "fact":
            for target, row in new.items():
                if key in row.get("facts", []) or key in old.get(target, {}).get("facts", []):
                    flag(target, f"核对事实 {key} 的表达、视角与知情范围")
            for phrase in prev.get("anchors", []) if "text" in fields else []:
                for target, row in new.items():
                    if target != key and normalized(phrase) in normalized(row.get("text", "")):
                        flag(target, f"仍含旧事实「{phrase}」，核对是否有意保留")
        if prev["kind"] == "dialogue" and "text" in fields:
            linked = [r for r in new.values() if r.get("line") == key or key in r.get("lines", [])]
            for row in linked:
                flag(row["id"], "核对新版对白 " + key)
            for edge in prev.get("depends", []):
                if new.get(edge["id"], {}).get("kind") == "shot":
                    flag(edge["id"], "看片确认口型，画外音可沿用")
            if not any(r["kind"] == "subtitle" for r in linked):
                flag(key, "未明确关联字幕，确认是否需要")
            recordings = [r for r in after.get("timeline", [])
                          if r.get("line") == key and r["track"] != "video"]
            if after.get("delivery", {}).get("audio") == "silent":
                pass
            elif not recordings:
                flag(key, "未关联录音，确认是否需要配音")
            elif any(not r.get("path") for r in recordings):
                flag(key, "录音仍是占位，按新词试读并核时")
            else:
                flag(key, "试听原录音与新词，核对时长")
    if before.get("delivery") and before.get("delivery") != after.get("delivery"):
        flag("@delivery", "交付规格改变，复核画幅、声音与字幕范围")
    if before.get("timeline") and result["timeline_changed"]:
        def by_track(data):
            return {(r["shot"], r["track"], r["start_ms"]): r for r in data.get("timeline", [])}
        a, b = by_track(before), by_track(after)
        for slot in sorted(a.keys() | b.keys()):
            if a.get(slot) != b.get(slot):
                flag(slot[0], "核对素材或时码 " + slot[1])
        left, right = cut_index(before), cut_index(after)
        for key, cue in new.items():
            if cue["kind"] not in ("subtitle", "audio") or not all(
                    type(cue.get(t)) is int for t in ("start_ms", "end_ms")):
                continue
            if shots(left, cue) != shots(right, cue):
                flag(key, "切点改变承接画面，核对跨镜时机")
    for key, row in new.items():
        if row.get("verbatim") and row.get("text") != new[row["line"]].get("text"):
            flag(key, "逐字字幕与对白不一致")
    return [{"id": key, "reasons": reasons} for key, reasons in sorted(todo.items())]


def check_verbatim(items):
    for key, row in items.items():
        if row.get("verbatim") and row.get("text") != items[row["line"]].get("text"):
            raise ValueError(f"stale verbatim subtitle: {key}")
