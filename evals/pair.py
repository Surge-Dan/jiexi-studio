"""Package two independent runs for blind reading. Keep the key outside blind/."""
import argparse
import json
from pathlib import Path
import random
import re


def pair(tasks, baseline, candidate, dest, seed=None):
    prompts = re.split(r"^## +", tasks.read_text(encoding="utf-8-sig"), flags=re.M)[1:]
    if not prompts or baseline.resolve() == candidate.resolve():
        raise ValueError("需要题目和两个不同的输出目录")
    sides = ["A", "B"] * (len(prompts) // 2)
    rng = random.Random(seed)
    if len(prompts) % 2:
        sides.append(rng.choice(["A", "B"]))
    rng.shuffle(sides)
    batch = []
    for number, (prompt, side) in enumerate(zip(prompts, sides), 1):
        left, right = (candidate, baseline) if side == "A" else (baseline, candidate)
        texts = [(d / f"{number}.md").read_text(encoding="utf-8-sig") for d in (left, right)]
        if not all(t.strip() for t in texts):
            raise ValueError(f"第{number}题存在空稿")
        batch.append((number, prompt.strip(), side, texts))
    dest.mkdir(parents=True, exist_ok=False)
    answers = {}
    for number, prompt, side, texts in batch:
        group = dest / "blind" / str(number)
        (group / "outputs").mkdir(parents=True)
        for label, text in zip("AB", texts):
            (group / "outputs" / f"{label}.md").write_text(text, encoding="utf8")
        meta = json.dumps(dict(eval_id=number, prompt=prompt), ensure_ascii=False, indent=2)
        (group / "eval_metadata.json").write_text(meta, encoding="utf8")
        answers[number] = side
    (dest / "candidate.json").write_text(json.dumps(answers, indent=2), encoding="utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("candidate", type=Path)
    parser.add_argument("dest", type=Path)
    parser.add_argument("--seed", type=int)
    parser.add_argument("--tasks", type=Path, default=Path(__file__).with_name("tasks.md"))
    args = parser.parse_args()
    pair(args.tasks, args.baseline, args.candidate, args.dest, args.seed)
