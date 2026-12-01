"""Validate, version and hand off a local short-drama project."""

import argparse
import json
from pathlib import Path
import re
import sqlite3
import sys
from collections import defaultdict, deque

KINDS = {"episode", "scene", "fact", "character", "asset", "shot", "dialogue",
         "subtitle", "audio", "candidate", "edit", "job", "issue"}
ID = re.compile(r"[A-Za-z][A-Za-z0-9_.-]{0,63}")


def unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON field: {key}")
        result[key] = value
    return result


def load(path):
    with Path(path).open(encoding="utf-8-sig") as stream:
        return json.load(stream, object_pairs_hook=unique_object)


def encode(data):
    return json.dumps(data, ensure_ascii=False, indent=2, allow_nan=False)


def validate(data):
    if not isinstance(data, dict) or not isinstance(data.get("title"), str) or not data["title"].strip():
        raise ValueError("project title is required")
    if not isinstance(data.get("items"), list):
        raise ValueError("items must be a list")
    items = {}
    for item in data["items"]:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not ID.fullmatch(item["id"]):
            raise ValueError("invalid item id")
        key = item["id"]
        if key in items or item.get("kind") not in KINDS:
            raise ValueError(f"duplicate id or invalid kind: {key}")
        if "approved" in item and type(item["approved"]) is not bool:
            raise ValueError(f"approved must be boolean: {key}")
        items[key] = item

    children = defaultdict(list)
    counts = dict.fromkeys(items, 0)
    for key, item in items.items():
        edges = item.get("depends", [])
        if not isinstance(edges, list):
            raise ValueError(f"depends must be a list: {key}")
        parents = set()
        for edge in edges:
            if not isinstance(edge, dict) or not isinstance(edge.get("id"), str) or edge["id"] not in items:
                raise ValueError(f"unknown dependency: {key}")
            parent = edge["id"]
            fields = edge.get("fields")
            if fields is not None and (not isinstance(fields, list) or not fields or
                                       not all(isinstance(f, str) and f in items[parent] for f in fields)):
                raise ValueError(f"invalid dependency fields: {key} -> {parent}")
            if parent in parents:
                raise ValueError(f"duplicate dependency: {key} -> {parent}")
            parents.add(parent)
            children[parent].append(key)
            counts[key] += 1
    ready = deque(k for k, degree in counts.items() if degree == 0)
    seen = 0
    while ready:
        seen += 1
        for child in children[ready.popleft()]:
            counts[child] -= 1
            if counts[child] == 0:
                ready.append(child)
    if seen != len(items):
        raise ValueError("dependency cycle")

    timeline = data.get("timeline", [])
    if not isinstance(timeline, list):
        raise ValueError("timeline must be a list")
    tracks = defaultdict(list)
    for clip in timeline:
        if not isinstance(clip, dict) or clip.get("shot") not in items or items[clip["shot"]]["kind"] != "shot":
            raise ValueError("timeline row must point to a shot")
        track = clip.get("track")
        if not isinstance(track, str) or not (track == "video" or re.fullmatch(r"audio(?:-[A-Za-z0-9_-]+)?", track)):
            raise ValueError("track must be video, audio or audio-NAME")
        start, end, source = (clip.get("start_ms"), clip.get("end_ms"), clip.get("source_ms", 0))
        if any(type(t) is not int or t < 0 for t in (start, end, source)) or end <= start:
            raise ValueError("invalid timeline range")
        if "path" in clip and (not isinstance(clip["path"], str) or not clip["path"].strip()):
            raise ValueError("invalid media path")
        duration = clip.get("duration_ms")
        if duration is not None and (type(duration) is not int or source + end - start > duration):
            raise ValueError(f"source range exceeds recorded duration: {clip['shot']}")
        tracks[track].append((start, end))
    for track, intervals in tracks.items():
        intervals.sort()
        if any(left[1] > right[0] for left, right in zip(intervals, intervals[1:])):
            raise ValueError(f"overlapping timeline rows: {track}")
    return items


def save(path, data, expected):
    validate(data)
    snapshot = encode(data)
    with sqlite3.connect(path) as db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS revisions (version INTEGER PRIMARY KEY, snapshot TEXT NOT NULL)")
        current = db.execute("SELECT COALESCE(MAX(version), 0) FROM revisions").fetchone()[0]
        if expected != current:
            raise ValueError(f"version changed: expected {expected}, found {current}")
        db.execute("INSERT INTO revisions VALUES (?, ?)", (current + 1, snapshot))
    return current + 1


def read(path, version=None):
    if not Path(path).is_file():
        raise ValueError(f"project database missing: {path}")
    with sqlite3.connect(path) as db:
        if version is None:
            row = db.execute("SELECT * FROM revisions ORDER BY version DESC LIMIT 1").fetchone()
        else:
            row = db.execute("SELECT * FROM revisions WHERE version = ?", (version,)).fetchone()
    if not row:
        raise ValueError("version not found")
    return {"version": row[0], "project": json.loads(row[1])}


def impact(before, after):
    old, new = validate(before), validate(after)
    changes = {}
    for key in sorted(old.keys() | new.keys()):
        a, b = old.get(key, {}), new.get(key, {})
        fields = sorted(f for f in a.keys() | b.keys() if f not in a or f not in b or a[f] != b[f])
        if fields:
            changes[key] = fields
    def timeline_by_shot(data):
        groups = defaultdict(list)
        for row in data.get("timeline", []):
            groups[row["shot"]].append(row)
        return groups

    old_timeline, new_timeline = timeline_by_shot(before), timeline_by_shot(after)
    timeline = sorted(k for k in old_timeline.keys() | new_timeline.keys()
                      if old_timeline[k] != new_timeline[k])
    edges = defaultdict(list)
    for items in (old, new):
        for key, item in items.items():
            for edge in item.get("depends", []):
                edges[edge["id"]].append((key, edge.get("fields")))
    queue = deque((key, fields) for key, fields in changes.items())
    queue.extend((key, None) for key in timeline)
    propagated = {}
    while queue:
        key, fields = queue.popleft()
        for child, picks in edges[key]:
            if child not in propagated and (fields is None or picks is None or set(picks).intersection(fields)):
                propagated[child] = key
                queue.append((child, None))
    return {
        "project_fields": sorted(k for k in before.keys() | after.keys()
                                 if k not in {"items", "timeline"} and before.get(k) != after.get(k)),
        "changed": changes,
        "timeline_changed": timeline,
        "impacted": [{"id": key, "via": parent} for key, parent in propagated.items()
                     if key in new and key not in changes],
        "unaffected": sorted(new.keys() - changes.keys() - propagated.keys() - set(timeline)),
    }


def handoff(data, base):
    items = validate(data)
    clips = []
    for clip in sorted(data.get("timeline", []), key=lambda row: (row["start_ms"], row["track"])):
        state = "placeholder"
        if clip.get("path"):
            state = "present" if (base / clip["path"]).is_file() else "missing"
        clips.append({**clip, "media": state})
    groups = defaultdict(list)
    for item in items.values():
        groups[item["kind"]].append(item)
    return {"title": data["title"], "timeline": clips, "items_by_kind": dict(groups)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for name in ("validate", "handoff"):
        sub.add_parser(name).add_argument("project", type=Path)
    compare = sub.add_parser("impact")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    commit = sub.add_parser("save")
    commit.add_argument("db", type=Path)
    commit.add_argument("project", type=Path)
    commit.add_argument("--expected", type=int, required=True)
    show = sub.add_parser("show")
    show.add_argument("db", type=Path)
    show.add_argument("--version", type=int)
    show.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "validate":
            result = {"valid": True, "items": len(validate(load(args.project)))}
        elif args.action == "handoff":
            result = handoff(load(args.project), args.project.resolve().parent)
        elif args.action == "impact":
            result = impact(load(args.before), load(args.after))
        elif args.action == "save":
            result = {"version": save(args.db, load(args.project), args.expected)}
        else:
            result = read(args.db, args.version)
            if args.output:
                with args.output.open("x", encoding="utf-8") as stream:
                    stream.write(encode(result["project"]) + "\n")
        print(encode(result))
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
