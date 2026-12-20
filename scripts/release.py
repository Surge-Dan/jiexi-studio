"""Prepare a pinned snapshot or export a confirmed cut for human review."""
import argparse
import json
import math
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
from zipfile import ZipFile

import project
from media import resolve_clip


def requirements(data):
    items = project.validate(data)
    if "delivery" not in data:
        raise ValueError("declare delivery before pinning")
    spec = data["delivery"]
    rows = data.get("timeline", [])
    if not any(r["track"] == "video" for r in rows):
        raise ValueError("missing video")
    audio = [r for r in rows if r["track"] != "video"]
    if bool(audio) != (spec["audio"] != "silent"):
        raise ValueError("audio tracks disagree with delivery")
    if spec["audio"] == "dialogue":
        lines = {key for key, r in items.items() if r["kind"] == "dialogue" and not r.get("omit_audio")}
        covered = {r.get("line") for r in audio if r["track"] == "audio-dialogue"
                   or r["track"].startswith("audio-dialogue-")}
        if not lines or lines - covered:
            raise ValueError(f"missing dialogue recording: {sorted(lines - covered)}")
    if spec["subtitles"]:
        return project.subtitles(data)


def pin(source, output):
    if source.resolve().parent != output.parent.resolve():
        raise ValueError("keep the pinned snapshot beside its source")
    data = project.load(source)
    requirements(data)
    for row in data["timeline"]:
        if not row.get("path"):
            raise ValueError(f"placeholder: {row['shot']}")
        file = resolve_clip(row, source.resolve().parent)
        row["sha256"] = project.digest(file)
    project.write_new_text(output, project.encode(data))
    return {"snapshot": str(output), "next": "save, review and confirm"}


def check_sound(movie):
    # Reject digital silence. This cannot tell dialogue from a tone or music.
    result = subprocess.run(["ffmpeg", "-v", "error", "-nostdin", "-xerror", "-i", str(movie),
                             "-map", "0:a:0", "-af",
                             "astats=metadata=1:reset=0,ametadata=print:key=lavfi.astats.Overall.Peak_level:file=-",
                             "-f", "null", "-"], check=True, capture_output=True, text=True,
                            encoding="utf-8", errors="replace")
    peaks = [line.split("=", 1)[1] for line in result.stdout.splitlines()
             if line.startswith("lavfi.astats.Overall.Peak_level=")]
    if not peaks or not math.isfinite(float(peaks[-1])):
        raise ValueError("audio missing or digitally silent")
    return float(peaks[-1])


def deliver(db, source, output, version):
    confirmed = project.read(db, confirmed=True)
    data = project.load(source)
    if confirmed["version"] != version or project.encode(confirmed["project"]) != project.encode(data):
        raise ValueError("use the exact confirmed snapshot and version")
    srt = requirements(data)
    width, height = data["delivery"].get("width", 540), data["delivery"].get("height", 960)
    if any(not r.get("sha256") for r in data["timeline"]):
        raise ValueError("pin all media before confirmation")
    if output.exists():
        raise ValueError("choose a new output directory")
    with tempfile.TemporaryDirectory(dir=output.parent) as folder:
        work = Path(folder)
        # Render the exact verified bytes. Keep whole source files out of the delivery folder.
        archive = work / "internal.zip"
        project.freeze(data, source.resolve().parent, archive)
        with ZipFile(archive) as package:
            package.extractall(work)
        out = work / "out"
        out.mkdir()
        movie = out / "cut.mp4"
        subprocess.run([sys.executable, str(Path(__file__).with_name("preview.py")),
                        str(work / "project.json"), str(movie), "--final",
                        "--width", str(width), "--height", str(height)],
                       check=True, stdout=subprocess.DEVNULL)
        streams = json.loads(subprocess.check_output([
            "ffprobe", "-v", "error", "-show_entries", "stream=codec_type,duration,width,height",
            "-of", "json", str(movie)]))["streams"]
        video = [s for s in streams if s["codec_type"] == "video"]
        audio = [s for s in streams if s["codec_type"] == "audio"]
        expected = max(r["end_ms"] for r in data["timeline"]) / 1000
        if (len(video) != 1 or len(audio) != int(data["delivery"]["audio"] != "silent")
                or (video[0]["width"], video[0]["height"]) != (width, height)
                or any(abs(float(s["duration"]) - expected) > .05 for s in video + audio)):
            raise ValueError("rendered streams or duration disagree with project")
        peak = check_sound(movie) if audio else None
        if srt:
            (out / "cut.srt").write_text(srt, encoding="utf-8")
        manifest = {"status": "awaiting_human_review", "version": version,
                    "snapshot_sha256": project.digest(source), "delivery": data["delivery"],
                    "streams": streams, "audio_peak_dbfs": peak,
                    "media": [r["sha256"] for r in data["timeline"]],
                    "files": {p.name: project.digest(p) for p in out.iterdir()}}
        (out / "manifest.json").write_text(project.encode(manifest), encoding="utf-8")
        if project.read(db, confirmed=True)["version"] != version or project.load(source) != data:
            raise ValueError("snapshot changed during rendering")
        out.rename(output)
    return manifest


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    lock = commands.add_parser("pin")
    pack = commands.add_parser("deliver")
    pack.add_argument("db", type=Path)
    pack.add_argument("--expected", type=int, required=True)
    for sub in (lock, pack):
        sub.add_argument("source", type=Path)
        sub.add_argument("output", type=Path)
    args = parser.parse_args()
    try:
        result = (pin(args.source, args.output) if args.action == "pin" else
                  deliver(args.db, args.source, args.output, args.expected))
        print(project.encode(result))
    except (ValueError, KeyError, OSError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
