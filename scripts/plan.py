"""Compare shoot alternatives using only the project's own logged attempts."""
import sys
from decimal import Decimal
import project


def compare(data):
    rate = Decimal(str(data["rate"]))
    if not rate.is_finite() or rate < 0:
        raise ValueError("需要非负单价")
    history = {}
    for row in data.get("attempts", []):
        if type(row["used"]) is not bool or not row["note"].strip():
            raise ValueError("缺少试拍决定或原因")
        history.setdefault(row["setup"], []).append(row)
    results = []
    for plan in data["plans"]:
        seconds = 0
        cost = Decimal(0)
        evidence = []
        for shot in plan["shots"]:
            if shot.get("reuse"):
                if shot["reuse"] not in data.get("available", []):
                    raise ValueError("复用素材尚未确认")
                continue
            span = shot["seconds"]
            if type(span) is not int or span <= 0:
                raise ValueError("生成时长须为正整数秒")
            seconds += span
            rows = history.get(shot["setup"], [])
            good = [r for r in rows if r["used"]]
            bad = [r for r in rows if not r["used"]]
            evidence.append(dict(setup=shot["setup"], attempts=len(rows), used=len(good),
                                 keep=good[-1:] or [], avoid=bad[-1:] or []))
            if cost is not None:
                cost = cost + rate*span*len(rows)/len(good) if good else None
        results.append(dict(name=plan["name"], beat=plan["beat"], consequence=plan["consequence"],
                            generate_seconds=seconds, one_pass=str(rate*seconds),
                            history_estimate=None if cost is None else str(round(cost, 2)), evidence=evidence))
    return results


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    print(project.encode(compare(project.load(sys.argv[1]))))
