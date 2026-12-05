"""Local media path and FFmpeg decode checks shared by handoff and rendering."""

import subprocess

IMAGES = {".png", ".jpg", ".jpeg", ".bmp"}
VIDEOS = {".mp4", ".mov", ".mkv", ".webm"}
AUDIO = VIDEOS | {".wav", ".m4a", ".mp3", ".flac", ".aac", ".ogg"}


def seconds(ms):
    return f"{ms / 1000:.3f}"


def resolve_clip(row, base):
    path = (base / row["path"]).resolve()
    video = row["track"] == "video"
    formats = IMAGES | VIDEOS if video else AUDIO
    if path.suffix.lower() not in formats or not path.is_file():
        raise ValueError(f"missing media or unsupported format: {row['shot']} / {path.name}")
    if path.suffix.lower() in IMAGES and row.get("source_ms", 0):
        raise ValueError(f"still image requires zero source offset: {row['shot']}")
    return path


def check_clip(row, base, ffmpeg):
    path = resolve_clip(row, base)
    duration = row["end_ms"] - row["start_ms"]
    video = row["track"] == "video"
    image = path.suffix.lower() in IMAGES
    if image:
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
