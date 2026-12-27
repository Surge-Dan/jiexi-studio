"""Author-approved story choices and a rolling window of dramatic actions."""
from collections import Counter
from itertools import groupby

# Labels describe observable differences between alternatives, never genre rules.
AXES = {
    "reveal": ("观众先知", "同时揭晓", "角色先知"),
    "agency": ("独立选择", "协助", "旁观"),
    "pace": ("加压", "停顿", "转向"),
}


def ensure(ok, why):
    if not ok:
        raise ValueError(why)


def label(x):
    return isinstance(x, str) and bool(x.strip())


def record(history, updates):
    ensure(isinstance(history, list) and isinstance(updates, list), "叙事反馈须为列表")
    records = {}
    for row in history + updates:
        ensure(isinstance(row, dict) and label(row.get("source")), "缺少选择来源")
        source = row["source"]
        if row.get("status") == "withdraw":
            records.pop(source, None)
            continue
        axis = row.get("axis")
        ensure(axis in AXES and row.get("status") in ("accepted", "pending"), "未知偏好类型或决定")
        ensure(all(label(row.get(k)) for k in ("why", "before", "after"))
               and row["before"] != row["after"], "需要两种不同方案及采用原因")
        ensure(label(row.get("who", "*")) and label(row.get("after_move", "*")), "偏好范围错误")
        for k in ("from", "to"):
            ensure(isinstance(row.get(k), list) and row[k]
                   and all(x in AXES[axis] for x in row[k]), "选择序列不合法")
        ensure(row["from"] != row["to"], "两种方案在此维度没有差异")
        records.pop(source, None)
        records[source] = row
    return list(records.values())


def validate(beat, text=None):
    ensure(isinstance(beat, dict), "场次信息错误")
    for key in ("move", "driver", "goal", "turn"):
        ensure(label(beat.get(key)), "场次缺少"+key)
    for key, values in AXES.items():
        ensure(beat.get(key) in values, "场次缺少"+key)
    if text is not None:
        ensure(label(beat.get("quote")) and beat["quote"] in text, "场次证据与正文不符")


def window(episodes):
    recent = []
    for ep in episodes:
        if "beats" not in ep:
            recent = []
            continue
        rows = ep["beats"]
        ensure(isinstance(rows, list) and rows, "场次不能为空")
        for beat in rows:
            validate(beat, ep["text"])
            recent.append(dict(beat, episode=ep["episode"]))
        recent = recent[-6:]
    return recent


def run_length(rows, key):
    return max((sum(1 for _ in group) for _, group in groupby(rows, key=lambda r:r[key])), default=0)


def brief(series, episodes, cast=()):
    recent = window(episodes)
    rules = record(series.get("decisions", []), [])
    actors = set(cast) or {b["driver"] for b in recent}
    move = recent[-1]["move"] if recent else None
    choices = {}
    for row in rules:
        who = row.get("who", "*")
        context = row.get("after_move", "*")
        if (row["status"] != "accepted" or (who != "*" and who not in actors)
                or context not in ("*", move)):
            continue
        key = (row["axis"], who)
        if key not in choices or context != "*" or choices[key].get("after_move", "*") == "*":
            choices[key] = row
    last = recent[-2:]
    notes = []
    if len(last) == 2 and last[0]["move"] == last[1]["move"]:
        notes.append("连续两场"+last[0]["move"]+"，下一场试写后果，或让另一个人作决定")
    goals = {b["driver"]: b["goal"] for b in recent}
    silent = sorted(actors - {b["driver"] for b in recent if b["agency"] == "独立选择"})
    return dict(choices=list(choices.values()), recent=recent[-3:], goals=goals,
                no_recent_choice=silent, notes=notes)


def compare(context, options):
    """Expose tradeoffs, not an overall writing score."""
    ensure(isinstance(options, dict) and len(options) >= 2, "请比较至少两个方案")
    result = {}
    for name, rows in options.items():
        ensure(isinstance(rows, list) and rows, "方案没有场次")
        for beat in rows:
            validate(beat)
        matches = {}
        for rule in context["choices"]:
            axis = rule["axis"]
            # Count only matches ending in the proposal, including cross-episode transitions.
            prefix = context["recent"]
            seq = [b[axis] if rule.get("who", "*") in ("*", b["driver"]) else None
                   for b in prefix + rows]
            def hits(pattern):
                return sum(seq[end-len(pattern):end] == pattern
                           for end in range(max(len(pattern), len(prefix)+1), len(seq)+1))
            matches[rule["source"]] = dict(adopted=hits(rule["to"]), discarded=hits(rule["from"]))
        all_rows = context["recent"] + rows
        result[name] = dict(precedents=matches, longest_repeat=run_length(all_rows, "move"),
                            pace=[b["pace"] for b in rows],
                            choices=dict(Counter(b["driver"] for b in rows if b["agency"]=="独立选择")),
                            consequences=[b["turn"] for b in rows])
    return result


def candidates(old, new):
    """Map actual revision differences to unapproved examples, with scene evidence."""
    a, b = old.get("beats", []), new.get("beats", [])
    if not a or not b or old["text"] == new["text"]:
        return []
    result = []
    for axis in AXES:
        left, right = [r[axis] for r in a], [r[axis] for r in b]
        if left == right:
            continue
        # Keep the surrounding sequence for rhythm, localise other choices.
        start, end = 0, max(len(left), len(right))
        if axis != "pace" and len(left) == len(right):
            changed = [i for i, v in enumerate(left) if v != right[i]]
            start, end = changed[0], changed[-1]+1
        def evidence(rows):
            return " → ".join(r["driver"]+"："+r["quote"] for r in rows[start:end])
        before, after = evidence(a), evidence(b)
        if before != after:
            result.append({"axis":axis, "from":left[start:end], "to":right[start:end],
                           "before":before, "after":after, "status":"pending"})
    return result


def review_cut(episodes, index):
    """Recheck what reached the page, not just the intended outline."""
    import re
    ep = episodes[index-1]
    if "beats" not in ep:
        return []
    rows = ep["beats"]
    notes = []
    # Repeated actions may be hidden by different outline labels. Look only in
    # stage business, leaving intentional dialogue echoes alone.
    text = re.sub("“[^”]*”", "", ep["text"])
    clauses = [s for s in re.split("[。！？；，、\n]", text) if s and "：" not in s]
    count = Counter()
    for line in clauses:
        count.update({line[i:i+n] for n in (2,3,4) for i in range(len(line)-n+1)})
    names = {b["driver"] for b in rows}
    repeats = [s for s in count if count[s]>=3 and not any(s in name for name in names)]
    repeated = [s for s in repeats if not any(s in other and s!=other for other in repeats)]
    if repeated:
        notes.append(dict(check="反复出现的动作或物件是否改变局面", phrases=repeated[:5]))
    recent = window(episodes[max(0,index-3):index-1])
    if recent and len(recent)>=2 and recent[-1]["move"] == recent[-2]["move"]:
        if any(r["move"] == recent[-1]["move"] for r in rows):
            notes.append(dict(check="是否继续重复前两场行动", move=recent[-1]["move"]))
    for row in rows:
        if row.get("agency")=="独立选择" and row["turn"] == row["goal"]:
            notes.append(dict(check="目标和结果相同，核对实现目标的代价", quote=row["quote"]))
    return notes
