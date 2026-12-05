"""Create a zero-model-budget local animatic from the original starter story."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

from preview import build_command, run_render
from project import encode, load, publish_file, subtitles


CARDS = (
    ("0x172c36", "drawbox=x=26:y=62:w=128:h=173:c=0x647c82:t=4,"
     "drawbox=x=59:y=164:w=62:h=32:c=0xe4ac71:t=fill"),
    ("0x493d31", "drawbox=x=27:y=105:w=126:h=103:c=0x6b4931:t=fill,"
     "drawbox=x=50:y=166:w=14:h=14:c=0xdcc39b:t=fill,"
     "drawbox=x=70:y=160:w=14:h=14:c=0xdcc39b:t=fill,"
     "drawbox=x=120:y=126:w=10:h=57:c=0xf2ddab:t=fill"),
    ("0x39223c", "drawbox=x=55:y=173:w=70:h=39:c=0xe4ac71:t=fill,"
     "drawbox=x=85:y=119:w=10:h=56:c=0xf2ddab:t=fill,"
     "drawbox=x=87:y=105:w=6:h=11:c=0xf39c47:t=fill"),
)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    args = parser.parse_args()
    ffmpeg = shutil.which(args.ffmpeg)
    if not ffmpeg:
        parser.exit(2, "FFmpeg not found. Use examples/one-candle.json as the edit plan.\n")
    data = load(Path(__file__).resolve().parents[1] / "examples/one-candle.json")
    base = args.folder.resolve()
    common = [ffmpeg, "-hide_banner", "-loglevel", "error", "-n", "-nostdin"]
    created = False
    try:
        try:
            base.mkdir()
        except FileExistsError:
            raise ValueError("choose a new folder for the sample") from None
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
        with tempfile.TemporaryDirectory(dir=base) as temporary:
            partial = Path(temporary) / "preview.mp4"
            command, _ = build_command(data, base, ffmpeg, partial, 360, 640)
            run_render(command, base)
            publish_file(partial, rough)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        suffix = " Partial sample files were kept; retry with a new folder." if created else ""
        parser.exit(2, f"{exc}{suffix}\n")
    print(encode({"preview": str(rough), "subtitles": str(base / "preview.srt"),
                  "missing_audio": ["record the character's dialogue"]}))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    main()
