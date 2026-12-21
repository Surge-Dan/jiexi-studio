"""Describe two sets of eight scenes; no semantic score is inferred."""
import sys
from pathlib import Path
import json

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "scripts"))
from series_memory import lines, profile, stats


def describe(directory):
    samples = [lines((directory / f"{i}.md").read_text(encoding="utf-8-sig")) for i in range(1, 9)]
    result = {}
    for role in ("苏云绮", "陆淮"):
        def by_episode(ids):
            rows = [s for n in ids for s in samples[n-1].get(role, [])]
            return stats(rows) if rows else None
        result[role] = dict(regular=by_episode([1, 2, 3, 4, 5, 7, 8]),
                            exception=by_episode([6]), return_to_style=by_episode([7, 8]))
    return result


if __name__ == "__main__":
    seed = json.loads((HERE / "seed.json").read_text(encoding="utf8"))
    print("训练", profile(seed["samples"])["voices"])
    print("留出", {k: stats(v) for k, v in lines((HERE / "holdout.md").read_text(encoding="utf8")).items()})
    for directory in sys.argv[1:] or ("before", "after"):
        print(directory, describe(HERE / directory))
