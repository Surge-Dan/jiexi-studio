"""Validate, version and hand off a local short-drama project."""

import argparse
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shutil
import sqlite3
import sys
import tempfile
import zlib
from collections import defaultdict, deque
from contextlib import closing
from copy import deepcopy
from zipfile import ZIP_DEFLATED, ZipFile

from media import check_clip
from revision import check_links, check_verbatim, check_coverage, review_tasks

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
        return json.load(stream, object_pairs_hook=unique_object,
                         parse_float=finite_number, parse_constant=finite_number)


def finite_number(value):
    number = float(value)
    if not math.isfinite(number):
        raise ValueError(f"non-finite JSON number: {value}")
    return number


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
        kind = item.get("kind")
        if not isinstance(kind, str) or kind not in KINDS:
            raise ValueError(f"invalid kind: {key}")
        if key in items:
            raise ValueError(f"duplicate id: {key}")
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
        shot = clip.get("shot") if isinstance(clip, dict) else None
        if not isinstance(shot, str) or shot not in items or items[shot]["kind"] != "shot":
            raise ValueError("timeline row must point to a shot")
        track = clip.get("track")
        if not isinstance(track, str) or not (track == "video" or re.fullmatch(r"audio(?:-[A-Za-z0-9_-]+)?", track)):
            raise ValueError("track must be video, audio or audio-NAME")
        start, end, source = (clip.get("start_ms"), clip.get("end_ms"), clip.get("source_ms", 0))
        if any(type(t) is not int or t < 0 for t in (start, end, source)) or end <= start:
            raise ValueError("invalid timeline range")
        if "path" in clip and (not isinstance(clip["path"], str) or not clip["path"].strip()):
            raise ValueError("invalid media path")
        if "sha256" in clip and (not clip.get("path") or not isinstance(clip["sha256"], str)
                                 or not re.fullmatch(r"[0-9a-f]{64}", clip["sha256"])):
            raise ValueError("media sha256 requires a path and a valid digest")
        duration = clip.get("duration_ms")
        if duration is not None and (type(duration) is not int or source + end - start > duration):
            raise ValueError(f"source range exceeds recorded duration: {clip['shot']}")
        tracks[track].append((start, end))
    for track, intervals in tracks.items():
        intervals.sort()
        if any(left[1] > right[0] for left, right in zip(intervals, intervals[1:])):
            raise ValueError(f"overlapping timeline rows: {track}")
    check_links(data, items)
    if "serial" in data:
        from series_memory import validate_serial
        validate_serial(data, items)
    return items


def pack(db, data):
    """Immutable records shared across versions. A manifest is independently readable."""
    if "serial" not in data:
        return encode(data)
    db.execute("CREATE TABLE IF NOT EXISTS chunks (id INTEGER PRIMARY KEY, digest TEXT UNIQUE, body BLOB)")
    def refs(rows):
        ids = []
        for row in rows:
            raw = encode(row).encode()
            key = hashlib.sha256(raw).hexdigest()
            hit = db.execute("SELECT id FROM chunks WHERE digest=?", (key,)).fetchone()
            ids.append(hit[0] if hit else db.execute(
                "INSERT INTO chunks(digest,body) VALUES (?,?)", (key, zlib.compress(raw))).lastrowid)
        return ids
    data["items"] = refs(data["items"])
    series = data["serial"]
    series["episodes"] = refs(series["episodes"])
    return zlib.compress(encode(data).encode())


def unpack(db, raw):
    if isinstance(raw, str):
        return json.loads(raw)
    data = json.loads(zlib.decompress(raw))
    ids = data["items"] + data["serial"]["episodes"]
    records = {}
    for start in range(0, len(ids), 500):
        batch = ids[start:start+500]
        marks = ",".join("?" for _ in batch)
        for key, body in db.execute(f"SELECT id,body FROM chunks WHERE id IN ({marks})", batch):
            records[key] = zlib.decompress(body)
    if set(ids) != records.keys():
        raise ValueError("missing revision records")
    data["items"] = [json.loads(records[k]) for k in data["items"]]
    series = data["serial"]
    series["episodes"] = [json.loads(records[k]) for k in series["episodes"]]
    return data


def save(path, data, expected, *, confirmed_base=None):
    validate(data)
    data = deepcopy(data)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS revisions (version INTEGER PRIMARY KEY, snapshot TEXT NOT NULL)")
        current = db.execute("SELECT COALESCE(MAX(version), 0) FROM revisions").fetchone()[0]
        if expected != current:
            raise ValueError(f"version changed: expected {expected}, found {current}")
        if confirmed_base is not None:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='confirmation'").fetchone():
                raise ValueError("missing confirmed base")
            base = db.execute("SELECT version FROM confirmation WHERE id=1").fetchone()
            if not base or base[0] != confirmed_base:
                raise ValueError("confirmed version changed")
        if current and "delivery" in data:
            previous = unpack(db, db.execute("SELECT snapshot FROM revisions WHERE version=?", (current,)).fetchone()[0])
            old = validate(previous)
            for item in data["items"]:
                prior = old.get(item["id"])
                if prior and item.get("approved") and {**prior, "approved": True} != item:
                    item["approved"] = False
        db.execute("INSERT INTO revisions VALUES (?, ?)", (current + 1, pack(db, data)))
    return current + 1


def review(path):
    latest = read(path)
    try:
        base = read(path, confirmed=True)
    except ValueError as exc:
        if str(exc) != "no confirmed version":
            raise
        base = {"version": 0, "project": {"title": "initial", "items": []}}
    diff = impact(base["project"], latest["project"])
    if "serial" in latest["project"]:
        from series_memory import changed_scenes
        diff["review"].extend(changed_scenes(base["project"].get("serial", {}), latest["project"]["serial"]))
    payload = encode([base["version"], latest, diff["review"]]).encode()
    return {"base": base["version"], "version": latest["version"], "tasks": diff["review"],
            "token": hashlib.sha256(payload).hexdigest()[:20]}


def decisions(path, version):
    with closing(sqlite3.connect(Path(path).resolve().as_uri() + "?mode=ro", uri=True)) as db:
        if not db.execute("SELECT 1 FROM sqlite_master WHERE name='review_log'").fetchone():
            return {}
        row = db.execute("SELECT detail FROM review_log WHERE version=?", (version,)).fetchone()
        return json.loads(row[0]) if row else {}


def confirm(path, expected, reviewed=None, choices=None):
    if not Path(path).is_file():
        raise ValueError(f"project database missing: {path}")
    with closing(sqlite3.connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        current = db.execute("SELECT MAX(version) FROM revisions").fetchone()[0]
        if current is None or expected != current:
            raise ValueError(f"version changed: expected {expected}, found {current}")
        data = unpack(db, db.execute("SELECT snapshot FROM revisions WHERE version=?", (current,)).fetchone()[0])
        prose = False
        if "serial" in data:
            validate(data)
            from series_memory import changed_scenes
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='confirmation'").fetchone():
                row = db.execute("SELECT snapshot FROM revisions JOIN confirmation USING(version) WHERE confirmation.id=1").fetchone()
                if row:
                    old = unpack(db, row[0]).get("serial", {})
                    prose = any(changed_scenes(old, data["serial"]))
        if prose or "delivery" in data or choices is not None or reviewed is not None:
            checked = review(path)
            if checked["tasks"] and reviewed != checked["token"]:
                raise ValueError("pending revision tasks: run review before confirming")
            spec = data.get("delivery", {})
            ids = {task["id"] for task in checked["tasks"]}
            if prose or choices is not None or (spec.get("item_review", False) and ids):
                if not isinstance(choices, dict) or set(choices) != ids:
                    raise ValueError("record a decision for each task: " + ", ".join(sorted(ids)))
                for key, choice in choices.items():
                    if (not isinstance(choice, dict) or choice.get("action") not in ("fixed", "keep")
                            or not isinstance(choice.get("why"), str) or not choice["why"].strip()):
                        raise ValueError(f"unresolved review: {key}")
            check_verbatim(validate(data))
            if spec.get("subtitles") is True:
                subtitles(data)
            db.execute("CREATE TABLE IF NOT EXISTS review_log (version INTEGER PRIMARY KEY, detail TEXT NOT NULL)")
            db.execute("INSERT OR IGNORE INTO review_log VALUES (?, ?)",
                       (current, encode({**checked, "decisions": choices or {}})))
        db.execute("CREATE TABLE IF NOT EXISTS confirmation (id INTEGER PRIMARY KEY CHECK (id = 1), version INTEGER NOT NULL)")
        db.execute("INSERT OR REPLACE INTO confirmation VALUES (1, ?)", (current,))
    return current


def read(path, version=None, *, confirmed=False):
    if version is not None and confirmed:
        raise ValueError("choose a version or the confirmed version")
    if not Path(path).is_file():
        raise ValueError(f"project database missing: {path}")
    uri = Path(path).resolve().as_uri() + "?mode=ro"
    with closing(sqlite3.connect(uri, uri=True)) as db:
        if confirmed:
            table = db.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'confirmation'").fetchone()
            pointer = db.execute("SELECT version FROM confirmation WHERE id = 1").fetchone() if table else None
            if not pointer:
                raise ValueError("no confirmed version")
            version = pointer[0]
        if version is None:
            row = db.execute("SELECT * FROM revisions ORDER BY version DESC LIMIT 1").fetchone()
        else:
            row = db.execute("SELECT * FROM revisions WHERE version = ?", (version,)).fetchone()
        if not row:
            raise ValueError("version not found")
        return {"version": row[0], "project": unpack(db, row[1])}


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
        for row in sorted(data.get("timeline", []), key=lambda clip: (clip["track"], clip["start_ms"])):
            groups[row["shot"]].append({
                "source_ms": 0, **row,
            })
        return groups

    old_timeline, new_timeline = timeline_by_shot(before), timeline_by_shot(after)
    timeline = sorted(k for k in old_timeline.keys() | new_timeline.keys()
                      if old_timeline[k] != new_timeline[k])
    edges = defaultdict(list)
    for items in (old, new):
        for key, item in items.items():
            for edge in item.get("depends", []):
                edges[edge["id"]].append((key, edge.get("fields")))
            for fact in item.get("facts", []):
                edges[fact].append((key, None))
    queue = deque((key, fields) for key, fields in changes.items())
    queue.extend((key, None) for key in timeline)
    propagated = {}
    while queue:
        key, fields = queue.popleft()
        for child, picks in edges[key]:
            if child not in propagated and (fields is None or picks is None or set(picks).intersection(fields)):
                propagated[child] = key
                queue.append((child, None))
    result = {
        "project_fields": sorted(k for k in before.keys() | after.keys()
                                 if k not in {"items", "timeline"}
                                 and (k not in before or k not in after or before[k] != after[k])),
        "changed": changes,
        "timeline_changed": timeline,
        "impacted": [{"id": key, "via": parent} for key, parent in propagated.items()
                     if key in new and key not in changes],
        "unaffected": sorted(new.keys() - changes.keys() - propagated.keys() - set(timeline)),
    }
    result["review"] = review_tasks(before, after, result)
    flagged = {r["id"] for r in result["review"]}
    result["unaffected"] = [key for key in result["unaffected"] if key not in flagged]
    return result


def digest(path):
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            sha.update(block)
    return sha.hexdigest()


def publish_file(temporary, output):
    if os.name == "nt":
        os.rename(temporary, output)
    else:
        os.link(temporary, output)


def write_new_text(output, text):
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        temporary = Path(scratch) / "export.txt"
        temporary.write_text(text, encoding="utf-8")
        publish_file(temporary, output)


def freeze(data, base, output):
    """Capture timeline media with portable paths in a new archive."""
    validate(data)
    if output.suffix.lower() != ".zip" or output.exists():
        raise ValueError("output must be a new .zip file")
    snapshot = deepcopy(data)
    with tempfile.TemporaryDirectory(dir=output.parent) as scratch:
        work = Path(scratch)
        package = work / "handoff.zip"
        inputs = {}
        names = set()
        with ZipFile(package, "w", ZIP_DEFLATED) as archive:
            for row in snapshot.get("timeline", []):
                if not row.get("path"):
                    continue
                source = (base / row["path"]).resolve()
                if not source.is_file() or source == output.resolve():
                    raise ValueError(f"missing media: {row['shot']} / {row['track']}")
                if source not in inputs:
                    staged = work / "media"
                    shutil.copyfile(source, staged)
                    checksum = digest(staged)
                    suffix = source.suffix.lower()
                    if not re.fullmatch(r"\.[a-z0-9]{1,10}", suffix):
                        suffix = ""
                    entry = f"media/{checksum}{suffix}"
                    if entry not in names:
                        archive.write(staged, entry)
                        names.add(entry)
                    inputs[source] = (entry, checksum)
                entry, checksum = inputs[source]
                if row.get("sha256", checksum) != checksum:
                    raise ValueError(f"media changed: {row['shot']} / {row['track']}")
                row.update(path=entry, sha256=checksum)
            archive.writestr("project.json", encode(snapshot) + "\n")
        publish_file(package, output)
    return {"archive": str(output), "media_files": len(names)}


def handoff(data, base, ffmpeg=None):
    items = validate(data)
    clips = []
    for clip in sorted(data.get("timeline", []), key=lambda row: (row["start_ms"], row["track"])):
        state = "placeholder"
        if clip.get("path"):
            source = base / clip["path"]
            state = "present_unchecked" if source.is_file() else "missing"
            if state == "present_unchecked" and "sha256" in clip:
                state = "verified_bytes" if digest(source) == clip["sha256"] else "changed"
        entry = {**clip, "media": state}
        if ffmpeg and state in {"present_unchecked", "verified_bytes"}:
            try:
                check_clip(clip, base, ffmpeg)
            except (ValueError, OSError) as exc:
                entry.update(media="unusable", detail=str(exc))
            else:
                entry["decodable"] = True
        clips.append(entry)
    groups = defaultdict(list)
    for item in items.values():
        groups[item["kind"]].append(item)
    return {"title": data["title"], "timeline": clips, "items_by_kind": dict(groups),
            "context": {k: v for k, v in data.items() if k not in ("title", "items", "timeline")}}


def subtitles(data):
    items = validate(data)
    check_verbatim(items)
    check_coverage(data, items)
    duration = max((row["end_ms"] for row in data.get("timeline", [])), default=0)
    cues = []
    for item in data["items"]:
        if item["kind"] != "subtitle":
            continue
        start, end, line = (item.get(field) for field in ("start_ms", "end_ms", "text"))
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= duration:
            raise ValueError(f"invalid subtitle range: {item['id']}")
        if not isinstance(line, str):
            raise ValueError(f"subtitle text is required: {item['id']}")
        lines = line.splitlines()
        if not lines or not all(part.strip() for part in lines):
            raise ValueError(f"subtitle contains an empty line: {item['id']}")
        cues.append((start, end, item["id"], "\n".join(lines)))
    cues.sort()
    if any(left[1] > right[0] for left, right in zip(cues, cues[1:])):
        raise ValueError("overlapping subtitles")
    if not cues:
        raise ValueError("no timed subtitle items")

    def timestamp(ms):
        hours, remainder = divmod(ms, 3600000)
        minutes, remainder = divmod(remainder, 60000)
        seconds, fraction = divmod(remainder, 1000)
        return f"{hours:02}:{minutes:02}:{seconds:02},{fraction:03}"

    return "\n\n".join(f"{index}\n{timestamp(start)} --> {timestamp(end)}\n{line}"
                       for index, (start, end, _, line) in enumerate(cues, 1)) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("validate").add_argument("project", type=Path)
    hand = sub.add_parser("handoff")
    hand.add_argument("project", type=Path)
    hand.add_argument("--ffmpeg", nargs="?", const="ffmpeg")
    bundle = sub.add_parser("freeze")
    bundle.add_argument("project", type=Path)
    bundle.add_argument("output", type=Path)
    srt = sub.add_parser("subtitles")
    srt.add_argument("project", type=Path)
    srt.add_argument("output", type=Path)
    compare = sub.add_parser("impact")
    compare.add_argument("before", type=Path)
    compare.add_argument("after", type=Path)
    commit = sub.add_parser("save")
    commit.add_argument("db", type=Path)
    commit.add_argument("project", type=Path)
    commit.add_argument("--expected", type=int, required=True)
    approve = sub.add_parser("confirm")
    approve.add_argument("db", type=Path)
    approve.add_argument("--expected", type=int, required=True)
    approve.add_argument("--reviewed")
    approve.add_argument("--decisions", type=Path)
    resume = sub.add_parser("resume")
    resume.add_argument("db", type=Path)
    resume.add_argument("--version", type=int)
    sub.add_parser("review").add_argument("db", type=Path)
    show = sub.add_parser("show")
    show.add_argument("db", type=Path)
    selection = show.add_mutually_exclusive_group()
    selection.add_argument("--version", type=int)
    selection.add_argument("--confirmed", action="store_true")
    show.add_argument("--output", type=Path)
    args = parser.parse_args()
    try:
        if args.action == "validate":
            result = {"valid": True, "items": len(validate(load(args.project)))}
        elif args.action == "handoff":
            ffmpeg = shutil.which(args.ffmpeg) if args.ffmpeg else None
            if args.ffmpeg and not ffmpeg:
                raise ValueError("FFmpeg not found")
            result = handoff(load(args.project), args.project.resolve().parent, ffmpeg)
        elif args.action == "freeze":
            result = freeze(load(args.project), args.project.resolve().parent, args.output.resolve())
        elif args.action == "subtitles":
            content = subtitles(load(args.project))
            write_new_text(args.output, content)
            result = {"subtitles": str(args.output)}
        elif args.action == "impact":
            result = impact(load(args.before), load(args.after))
        elif args.action == "save":
            result = {"version": save(args.db, load(args.project), args.expected)}
        elif args.action == "review":
            result = review(args.db)
        elif args.action == "resume":
            base = read(args.db, args.version, confirmed=args.version is None)
            result = {**base, "latest": read(args.db)["version"],
                      "selection": "confirmed" if args.version is None else "historical",
                      "review": decisions(args.db, base["version"])}
        elif args.action == "confirm":
            result = {"confirmed_version": confirm(args.db, args.expected, args.reviewed,
                      load(args.decisions) if args.decisions else None)}
        else:
            result = read(args.db, args.version, confirmed=args.confirmed)
            if args.output:
                write_new_text(args.output, encode(result["project"]) + "\n")
        print(encode(result))
    except (ValueError, OSError, sqlite3.Error, TypeError, KeyError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
