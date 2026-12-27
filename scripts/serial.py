"""Local serial writing CLI. No network access or automatic approval."""
import argparse
from pathlib import Path
import sys

import project
import story_choices
from series_memory import missing_events, episode_item, feedback, focus, replay, require, revise


def append(data, ep):
    series = data["serial"]
    series["episodes"].append(ep)
    try:
        info = replay(series)
        if "beats" in ep:
            info["cut_review"] = story_choices.review_cut(series["episodes"], ep["episode"])
        info["check_events"] = missing_events(ep, series["episodes"])
        item = episode_item(ep)
        data["items"].append(item)
        try:
            project.validate(data)
        except Exception:
            data["items"].pop()
            raise
        return info
    except Exception:
        series["episodes"].pop()
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("action", choices=["init", "next", "compare", "draft", "check", "revise", "feedback", "replace"])
    p.add_argument("db", type=Path)
    p.add_argument("input", type=Path, nargs="?")
    p.add_argument("--expected", type=int)
    p.add_argument("--episode", type=int)
    p.add_argument("--cast", action="append", default=[])
    p.add_argument("--full", action="store_true")
    p.add_argument("--focus", action="append", default=[])
    p.add_argument("--supersede", type=int, help="明确从确认版另起稿，保留旧草稿的历史版本")
    args = p.parse_args()
    if args.action != "next" and not args.input:
        p.error("缺少输入文件")
    if args.action != "next" and args.episode is not None:
        p.error("--episode 只用于读取历史开场")
    try:
        if args.action == "init":
            book = project.load(args.input)
            require(not args.db.exists(), "请使用新的系列库")
            data = dict(title=book["title"], items=[], serial=dict(author=book["author"],
                        decisions=book.get("decisions", []), samples=book["samples"], choices=book.get("choices", []), episodes=[]))
            out = replay(data["serial"])
            out["draft"] = project.save(args.db, data, 0)
        else:
            base = project.read(args.db, confirmed=True)
            data = base["project"]
            if args.action == "next":
                out = focus(replay(data["serial"], args.episode, cast=args.cast), args.focus, None if args.full else 4800)
            elif args.action == "compare":
                context = replay(data["serial"], cast=args.cast)["story"]
                out = dict(context=context, options=story_choices.compare(context, project.load(args.input)))
            elif args.action == "revise":
                out = revise(data["serial"], project.load(args.input))
            else:
                incoming = project.load(args.input)
                if args.action == "feedback":
                    out = feedback(data, incoming)
                elif args.action == "replace":
                    out = revise(data["serial"], incoming)
                    item = episode_item(incoming)
                    data["serial"]["episodes"][incoming["episode"]-1] = incoming
                    next(r for r in data["items"] if r["id"] == item["id"]).update(item)
                else:
                    out = append(data, incoming)
                if args.action in ("draft", "feedback", "replace"):
                    require(args.expected == base["version"], "请指定确认版号，不覆盖未决草稿")
                    head = args.expected
                    if args.supersede is not None:
                        require(args.supersede > head, "请指定要替代的未确认草稿版本")
                        head = args.supersede
                    out["draft"] = project.save(args.db, data, head, confirmed_base=args.expected)
            out["based_on"] = base["version"]
        if "next_episode" in out and args.action != "next" and not args.full:
            out = focus(out, args.focus)
        print(project.encode(out))
    except (ValueError, OSError, KeyError, TypeError, AttributeError) as exc:
        p.error(str(exc))


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    main()
