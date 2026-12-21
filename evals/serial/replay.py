"""Rebuild the eight-scene trial, including the negative controls, in a new database."""
from pathlib import Path
import sys
from copy import deepcopy

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
import project
from serial import append
from series_memory import revise, replay


def build(db):
    seed = project.load(HERE / "seed.json")
    data = dict(title=seed.pop("title"), items=[], serial=dict(seed, episodes=[]))
    version = project.save(db, data, 0)
    project.confirm(db, version)
    for i in range(1, 9):
        data = project.read(db, confirmed=True)["project"]
        event = project.load(HERE / "events" / f"{i}.json")
        assert event["text"].strip() == (HERE / "after" / f"{i}.md").read_text(encoding="utf8").strip()
        out = append(data, event)
        version = project.save(db, data, version)
        project.confirm(db, version)
    series = data["serial"]
    assert out["paid"]["青丝验换纸"][0] == 7 and not out["open"]
    print("提醒", out["warnings"])
    early = deepcopy(series["episodes"][3])
    early["uses"].append("陆淮@青丝验换纸")
    assert revise(series, early)["conflicts"]
    third = deepcopy(series["episodes"][2])
    minor = revise(series, dict(third, text=third["text"].replace("车在门外", "车在外头")))
    assert not minor["conflicts"] and not minor["check_causes"]
    third["set"]["原件状态"] = "已销毁"
    broken = revise(series, third)
    assert broken["conflicts"]
    print("销毁原件", broken)
    return series


def corrected(series):
    result = deepcopy(series)
    for choice in result["choices"]:
        if choice.get("episode") == 6:
            choice["relax_voice"] = True
    eps = result["episodes"]
    def change(i, old, new):
        row = eps[i-1]
        assert row["text"].count(old) == 1
        row["text"] = row["text"].replace(old, new)
    change(1, "她剪断丝，纸背留一粒结。", "她剪断青丝。两头各冒出一缕白芯。\n她捻住纸背那一头，打了个结。")
    eps[0]["plant"]["青丝验换纸"]["detail"] += "青丝里藏白芯。"
    change(4, "两份供状，缝在一处。有人抽走一份，没拆净。", "两张缝过。有人撕走一张。")
    change(4, "若有，就得再找一盒印泥。那小吏来得晚。", "有，就得有第二盒印泥。")
    eps[3]["set"] = {"演示底纸": "撕碎"}
    eps[3]["summary"] += "底纸已碎，碎片在陆手里。"
    eps[4]["before"]["演示底纸"] = "完整"
    assert any("演示底纸" in s for s in replay(result, audit=True)["conflicts"])
    eps[4]["before"]["演示底纸"] = "撕碎"
    eps[4]["set"]["演示底纸"] = "碎片交苏"
    change(5, "牢门外，白纸还钉在黑线上。", "陆淮把碎纸摊在她伸出的手上。黑线还挂在他手里那张整纸上。")
    change(5, "陆淮抽掉黑线，把底下那张白纸揭了。", "陆淮抽掉黑线。她把手心的碎纸拢紧。")
    change(7, "她将那半行字往砚底一抹。", "她将那半行字往砚底一抹。\n陆淮看了看砚底洇开的墨，又看了看她腕上的锁痕。")
    change(8, "陆淮在下头添了一行。", "陆淮把她抹黑的那张纸移开。在她名字下头，也落了一笔。")
    replay(result)
    return result


def final_cut(series):
    """Apply the second editorial pass without altering either blind submission."""
    result = corrected(series)
    eps = result["episodes"]
    for i, ep in enumerate(eps, 1):
        ep["text"] = (HERE / "final" / f"{i}.md").read_text(encoding="utf8").strip()
    eps[1]["set"]["收状簿"] = "经手人签收"
    eps[2]["before"]["收状簿"] = "经手人签收"
    eps[2]["set"]["认状簿"] = "尚未认供"
    eps[5]["before"]["认状簿"] = "尚未认供"
    eps[3]["set"]["演示上纸"] = "苏云绮持有"
    eps[4]["before"]["演示上纸"] = "苏云绮持有"
    eps[4]["set"]["演示上纸"] = "苏云绮收起"
    eps[6]["pay"]["青丝验换纸"] = "核对折边、背结、白芯，苏撕掉指认陆淮的纸"
    eps[6]["summary"] = "验明是原纸，苏撕掉对陆的指认，没有承认按印。"
    eps[6]["set"]["指认纸"] = "已撕"
    eps[7]["before"]["指认纸"] = "已撕"
    assert not replay(result)["conflicts"]
    return result


if __name__ == "__main__":
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        series = build(Path(tmp) / "trial.sqlite")
        changed = final_cut(series)
        print("修订提醒", replay(changed)["warnings"])
        if len(sys.argv) == 2:
            with Path(sys.argv[1]).open("x", encoding="utf8") as out:
                out.write("\n\n".join(f'## 第{ep["episode"]}集\n\n{ep["text"]}'
                                       for ep in changed["episodes"]))
