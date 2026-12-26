"""Replay the 24-scene writing trial into a fresh local database."""
from pathlib import Path
import tempfile
import sys
HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE.parents[2]/"scripts")]
import replay
import project
import serial
import series_memory as sm


def run(folder, limit=24):
    src = replay.final_cut(replay.build(folder/"seed.db"))
    eps = src.pop("episodes")
    data = dict(title="未落印", items=[], serial=dict(src, episodes=[]))
    db = folder/"long.db"
    v = project.save(db, data, 0)
    project.confirm(db, v)
    scenes = (HERE/"续集.md").read_text(encoding="utf8").strip().split("## 第")[1:]
    events = project.load(HERE/"events.json")
    for i in range(1, limit+1):
        data = project.read(db, confirmed=True)["project"]
        cue = sm.focus(sm.replay(data["serial"]), [])
        assert cue["next_episode"] == i
        if i <= 8:
            ep = eps[i-1]
        else:
            h, text = scenes[i-9].split("\n", 1)
            assert h.startswith(str(i)+"集")
            ep = dict(events[i-9], episode=i, text=text.strip())
        info = serial.append(data, ep)
        v = project.save(db, data, v, confirmed_base=v)
        project.confirm(db, v)
        print(i, cue["due"], ep["summary"])
    print("下一场", project.encode(sm.focus(info, ["苏云绮","陆淮"])) if limit < 24 else info["warnings"])
    if limit == 24:
        assert not info["open"] and not info["conflicts"]
        print("回收", info["paid"])
    return data


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        run(Path(tmp), int(sys.argv[1]) if len(sys.argv)>1 else 24)
