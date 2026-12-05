"""Create a zero-model-budget local animatic from the original starter story."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys

from preview import build_command
from project import encode, load, subtitles


CARDS = (
    ("0x172c36", "drawbox=x=26:y=62:w=128:h=173:c=0x647c82:t=4"),
    ("0x493d31", "drawbox=x=32:y=86:w=116:h=139:c=0xdcc39b:t=fill,"
     "drawbox=x=50:y=123:w=80:h=4:c=0x6b4931:t=fill"),
    ("0x39223c", "drawbox=x=68:y=83:w=46:h=130:c=0xe4ac71:t=4"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    ffmpeg = shutil.which(args.ffmpeg)
    if not ffmpeg:
        parser.exit(2, "FFmpeg not found. Use examples/night-shift.json as the edit plan.\n")
    data = load(Path(__file__).resolve().parents[1] / "examples/night-shift.json")
    base = args.folder.resolve()
    common = [ffmpeg, "-hide_banner", "-loglevel", "error", "-n", "-nostdin"]
    created = False
    try:
        base.mkdir()
        created = True
        for number, (row, (color, layout)) in enumerate(zip(data["timeline"][:3], CARDS), 1):
            row["path"] = f"card-{number}.bmp"
            subprocess.run(
                [*common, "-f", "lavfi", "-i", f"color=c={color}:s=180x320",
                 "-vf", layout, "-frames:v", "1", str(base / row["path"])],
                check=True,
            )
        with (base / "project.json").open("x", encoding="utf-8") as stream:
            stream.write(encode(data) + "\n")
        with (base / "preview.srt").open("x", encoding="utf-8") as stream:
            stream.write(subtitles(data))
        rough = base / "preview.mp4"
        command, _ = build_command(data, base, ffmpeg, rough, 360, 640)
        subprocess.run([*command[:1], "-n", *command[1:]], check=True)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        suffix = " Partial sample files were kept; retry with a new folder." if created else ""
        parser.exit(2, f"{exc}{suffix}\n")
    print(encode({"preview": str(rough), "subtitles": str(base / "preview.srt"),
                  "missing_audio": ["record the character's dialogue"]}))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
