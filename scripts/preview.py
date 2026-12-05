"""Assemble a local rough-cut MP4 with explicit audio tracks and marked visual gaps."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from project import digest, encode, load, publish_file, validate

IMAGES = {".png", ".jpg", ".jpeg", ".bmp"}
VIDEOS = {".mp4", ".mov", ".mkv", ".webm"}
AUDIO = VIDEOS | {".wav", ".m4a", ".mp3", ".flac", ".aac", ".ogg"}


def seconds(ms):
    return f"{ms / 1000:.3f}"


def check_clip(row, base, ffmpeg):
    path = (base / row["path"]).resolve()
    duration = row["end_ms"] - row["start_ms"]
    video = row["track"] == "video"
    image = path.suffix.lower() in IMAGES
    formats = IMAGES | VIDEOS if video else AUDIO
    if path.suffix.lower() not in formats or not path.is_file():
        raise ValueError(f"missing media or unsupported format: {row['shot']} / {path.name}")
    if image:
        if not video or row.get("source_ms", 0):
            raise ValueError(f"still image requires a video track and zero source offset: {row['shot']}")
        selection = ["-map", "0:v:0", "-frames:v", "1"]
    else:
        selection = ["-map", "0:v:0", "-vf", "fps=25"] if video else ["-map", "0:a:0", "-af", "aresample=48000"]
    command = [ffmpeg, "-hide_banner", "-loglevel", "error", "-nostdin", "-xerror",
               "-protocol_whitelist", "file,pipe", "-ss", seconds(row.get("source_ms", 0)),
               "-i", str(path), "-t", seconds(duration), *selection,
               "-progress", "pipe:1", "-f", "null", "-"]
    result = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace")
    location = f"{row['shot']} / {row['track']} / {path.name}"
    if result.returncode:
        raise ValueError(f"cannot decode media: {location}")
    progress = dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)
    time_us = progress.get("out_time_us", "N/A")
    if time_us == "N/A" or int(time_us) <= 0 or (
        not image and duration * 1000 - int(time_us) > (40000 if video else 5000)
    ):
        raise ValueError(f"decoded source range too short: {location}")


def check_source_ranges(data, base, ffmpeg):
    for row in data.get("timeline", []):
        if row.get("path"):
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

    def media(row, formats):
        nonlocal input_count
        file = (base / row["path"]).resolve()
        if file.suffix.lower() not in formats or not file.is_file():
            raise ValueError(f"missing media or unsupported format: {file}")
        if "sha256" in row and digest(file) != row["sha256"]:
            raise ValueError(f"media changed: {row['shot']} / {row['track']}")
        options = ["-loop", "1"] if file.suffix.lower() in IMAGES else []
        start = row.get("source_ms", 0)
        if options and start:
            raise ValueError("still image requires zero source offset")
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
            index = media(row, IMAGES | VIDEOS)
            filters.append(f"[{index}:v]setpts=PTS-STARTPTS,fps=25,"
                           f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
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
        index = media(row, AUDIO)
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
            subprocess.run(command, check=True)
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
