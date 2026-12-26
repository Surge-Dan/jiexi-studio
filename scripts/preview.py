"""Assemble a local rough-cut MP4 with explicit audio tracks and marked visual gaps."""

import argparse
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from media import IMAGES, check_clip, resolve_clip, seconds
from project import digest, encode, load, publish_file, validate

WINDOWS_ARGUMENT_BUDGET = 30000


def check_source_ranges(data, base, ffmpeg):
    # Only combine adjacent, frame-aligned ranges of the same video stream.
    pending = {}
    verified = set()
    for row in data.get("timeline", []):
        if not row.get("path"):
            continue
        key = (row["path"], row["track"] == "video")
        start = row.get("source_ms", 0)
        span = row["end_ms"] - row["start_ms"]
        signature = (key, start, span)
        if signature in verified:
            continue
        verified.add(signature)
        prev = pending.get(key)
        if prev:
            end = prev.get("source_ms", 0) + prev["end_ms"] - prev["start_ms"]
            if (key[1] and Path(row["path"]).suffix.lower() not in IMAGES
                    and prev.get("source_ms", 0) % 40 == 0 and end == start and start % 40 == span % 40 == 0 and span >= 80):
                prev["end_ms"] += span
                continue
            check_clip(prev, base, ffmpeg)
        pending[key] = dict(row)
    for row in pending.values():
        check_clip(row, base, ffmpeg)


def build_command(data, base, ffmpeg, target, width, height, *, final=False):
    validate(data)
    if any(d < 16 or d > 4096 or d % 2 for d in (width, height)):
        raise ValueError("preview size must be even, between 16 and 4096")
    timeline = data.get("timeline", [])
    if not timeline:
        raise ValueError("preview needs a timeline")
    if final and any(not row.get("path") for row in timeline):
        raise ValueError("final render has a placeholder track entry")
    total = max(row["end_ms"] for row in timeline)
    args = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-xerror",
            "-filter_complex_threads", "1"]
    filters, visual, audio, placeholders = [], [], [], []
    input_count = 0

    hashes = {}

    def media(row):
        nonlocal input_count
        file = resolve_clip(row, base)
        if "sha256" in row and file not in hashes:
            hashes[file] = digest(file)
        if "sha256" in row and hashes[file] != row["sha256"]:
            raise ValueError(f"media changed: {row['shot']} / {row['track']}")
        options = ["-loop", "1"] if file.suffix.lower() in IMAGES else []
        start = row.get("source_ms", 0)
        span = row["end_ms"] - row["start_ms"]
        args.extend(["-protocol_whitelist", "file,pipe", *options,
                     "-ss", seconds(start), "-t", seconds(span), "-i", str(file)])
        index = input_count
        input_count += 1
        return index

    def video(start, end, row=None):
        label = f"v{len(visual)}"
        span = seconds(end - start)
        frames = (end * 25 + 500) // 1000 - (start * 25 + 500) // 1000
        if frames < 1:
            if row is None:
                return
            raise ValueError(f"video segment shorter than one preview frame: {row['shot']}")
        if row and row.get("path"):
            index = media(row)
            # Fit display aspect ratio into the canvas before converting to square pixels.
            fit = (f"scale=w='max(2,trunc(min({width},{height}*dar)/2)*2)':"
                   f"h='max(2,trunc(min({height},{width}/dar)/2)*2)'")
            filters.append(f"[{index}:v]setpts=PTS-STARTPTS,fps=25,"
                           f"{fit},"
                           f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,"
                           f"tpad=stop_mode=clone:stop_duration=0.04,trim=end_frame={frames},"
                           f"format=yuv420p[{label}]")
        else:
            placeholders.append([start, end])
            filters.append(f"color=c=0x342039:s={width}x{height}:r=25:d={span},"
                           f"drawbox=x=0:y=0:w=iw:h=ih:c=0xFFB352:t=8,"
                           f"tpad=stop_mode=clone:stop_duration=0.04,trim=end_frame={frames},"
                           f"format=yuv420p[{label}]")
        visual.append(f"[{label}]")

    cursor = 0
    for row in sorted((r for r in timeline if r["track"] == "video"), key=lambda r: r["start_ms"]):
        if cursor < row["start_ms"]:
            video(cursor, row["start_ms"])
        video(row["start_ms"], row["end_ms"], row)
        cursor = row["end_ms"]
    if cursor < total:
        video(cursor, total)
    if not visual:
        raise ValueError("preview needs at least one visual frame")
    if final and placeholders:
        raise ValueError("final render has a visible placeholder gap")
    for row in sorted(timeline, key=lambda clip: (clip["track"], clip["start_ms"])):
        if row["track"] == "video" or not row.get("path"):
            continue
        index = media(row)
        label = f"a{len(audio)}"
        filters.append(f"[{index}:a]aresample=48000,aformat=channel_layouts=stereo,"
                       f"asetpts=PTS-STARTPTS,adelay={row['start_ms']}:all=1[{label}]")
        audio.append(f"[{label}]")
    filters.append(f"{''.join(visual)}concat=n={len(visual)}:v=1:a=0[vout]")
    args.extend(["-filter_complex", ";".join(filters + (
        [f"{''.join(audio)}amix=inputs={len(audio)}:normalize=0,alimiter=limit=0.95:latency=1,apad[aout]"]
        if audio else [])), "-map", "[vout]"])
    if audio:
        args.extend(["-map", "[aout]", "-c:a", "aac"])
    args.extend(["-t", seconds(total), "-c:v", "libx264", "-pix_fmt", "yuv420p", "-movflags", "+faststart",
                 str(target)])
    return args, placeholders


def argument_length(command):
    return len(subprocess.list2cmdline(command).encode("utf-16-le")) // 2


def run_render(command, directory):
    if argument_length(command) <= WINDOWS_ARGUMENT_BUDGET:
        subprocess.run(command, check=True)
        return

    index = command.index("-filter_complex")
    with tempfile.TemporaryDirectory(dir=directory) as scratch:
        graph = Path(scratch) / "filters.txt"
        graph.write_text(command[index + 1], encoding="utf-8")
        compact = [*command[:index], "-/filter_complex", str(graph), *command[index + 2:]]
        if os.name == "nt" and argument_length(compact) > WINDOWS_ARGUMENT_BUDGET:
            raise ValueError("too many media inputs for one Windows render; use shorter paths or render by scene")
        result = subprocess.run(compact, capture_output=True, encoding="utf-8", errors="replace")
        if result.returncode and "Unrecognized option '/filter_complex'" in result.stderr:
            compact[index] = "-filter_complex_script"
            result = subprocess.run(compact, capture_output=True, encoding="utf-8", errors="replace")
        if result.returncode:
            raise ValueError(result.stderr.strip() or f"FFmpeg exited with status {result.returncode}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("project", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg")
    parser.add_argument("--width", type=int, default=540)
    parser.add_argument("--height", type=int, default=960)
    parser.add_argument("--final", action="store_true", help="reject media placeholders and visible gaps")
    args = parser.parse_args()
    try:
        ffmpeg = shutil.which(args.ffmpeg or "ffmpeg")
        if not ffmpeg:
            raise ValueError("FFmpeg not found; pass --ffmpeg or use the edit plan instead")
        output = args.output.resolve()
        if output.suffix.lower() != ".mp4" or output.exists():
            raise ValueError("output must be a new .mp4 file")
        with tempfile.TemporaryDirectory(dir=output.parent) as work:
            partial = Path(work) / "preview.mp4"
            data = load(args.project)
            base = args.project.resolve().parent
            command, placeholders = build_command(data, base, ffmpeg,
                                                  partial, args.width, args.height, final=args.final)
            check_source_ranges(data, base, ffmpeg)
            run_render(command, output.parent)
            if not partial.is_file() or partial.stat().st_size == 0:
                raise ValueError("FFmpeg did not return a preview")
            publish_file(partial, output)
        silent_slots = [{k: row[k] for k in ("track", "start_ms", "end_ms")}
                        for row in data.get("timeline", []) if row["track"] != "video" and not row.get("path")]
        print(encode({"preview": str(output), "placeholder_ranges_ms": placeholders,
                      "missing_audio_slots": silent_slots}))
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
