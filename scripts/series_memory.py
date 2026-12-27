"""Replay structured writing decisions without model calls or external storage."""
from collections import Counter, defaultdict
import re
import json
import story_choices
from difflib import SequenceMatcher
from statistics import median


def require(ok, why):
    if not ok:
        raise ValueError(why)


def words(value):
    return isinstance(value, str) and bool(value.strip())


def lines(text):
    out = defaultdict(list)
    for row in text.splitlines():
        match = re.fullmatch(r"([^：:\s]{1,16}(?:[（(][^）)]*[）)])?)[：:]\s*(.+)", row.strip())
        if match:
            out[re.sub(r"[（(][^）)]*[）)]$", "", match[1])].append(match[2].strip(' “ ”「」'))
    return out


def stats(rows):
    sizes = [len(re.sub(r"\W", "", row)) for row in rows]
    return dict(count=len(rows), median=median(sizes),
                questions=sum(bool(re.search("[?？]", row)) for row in rows) / len(rows))


def profile(samples):
    """Fit only on explicitly accepted excerpts; hold back unapproved observations."""
    voices = defaultdict(list)
    result = {}
    actions = []
    seen = set()
    for sample in samples:
        require(words(sample["source"]) and words(sample["text"]), "样本缺来源或正文")
        require(sample["source"] not in seen, "样本来源重复，请注明具体段落")
        seen.add(sample["source"])
        require(sample["status"] in ("accepted", "pending", "rejected"), "未知样本状态")
        if sample["status"] != "accepted":
            continue
        for name, rows in lines(sample["text"]).items():
            voices[name].extend(rows)
        actions.extend(s for s in sample["text"].splitlines() if s.strip() and not lines(s))
    for name, rows in voices.items():
        starts = Counter(m.group(1) for s in rows
                         for m in [re.match(r"^(.{1,5})[，,]", s)] if m)
        result[name] = dict(**stats(rows), openings=[s for s, n in starts.most_common(3) if n >= 2],
                            example=rows[0])
    edits = []
    for sample in samples:
        if sample["status"] != "accepted" or "original" not in sample:
            continue
        require(words(sample["original"]) and words(sample.get("why")), "改稿样本需要原句和采用理由")
        old, new = sample["original"], sample["text"]
        who = list(lines(old)) or list(lines(new))
        edits.append(dict(source=sample["source"], who=who, original=old, adopted=new,
                          why=sample["why"], dialogue_to_action=bool(lines(old) and not lines(new))))
    return {"edits": edits, "voices": result, "action": stats(actions) if actions else None,
            "action_example": actions[0] if actions else None}


def guidance(series, n):
    active = {}
    for note in series.get("choices", []):
        require(note["decision"] in ("keep", "avoid", "pending") and
                all(words(note[k]) for k in ("who", "rule", "source")), "偏好缺决定、范围或来源")
        if "phrase" in note:
            require(words(note["phrase"]), "缺少可匹配的措辞")
        if "relax_voice" in note:
            require("episode" in note and type(note["relax_voice"]) is bool, "语气例外必须限定单集")
        if "episode" in note:
            require(type(note["episode"]) is int and note["episode"] > 0, "例外集号错误")
        if note["decision"] != "pending" and note.get("episode", n) == n:
            key = (note["who"], note["rule"])
            if key not in active or "episode" in note or "episode" not in active[key]:
                active[key] = note
    return list(active.values())


def drift(text, model, exceptions=()):
    flags = []
    for who, rows in lines(text).items():
        ref = model["voices"].get(who)
        if who in exceptions or not ref or ref["count"] < 3:
            continue
        now = stats(rows)
        if abs(now["median"] - ref["median"]) > max(4, ref["median"] * .65):
            flags.append(f'{who}发言长度中位数 {now["median"]}，样本 {ref["median"]}')
        if now["count"] >= 2 and abs(now["questions"] - ref["questions"]) >= .6:
            flags.append(f"{who}问句比例变化较大")
    for edit in model.get("edits", []):
        if edit["adopted"].strip() in text:
            continue
        if edit["original"].strip() in text:
            flags.append(f'重现改前写法「{edit["source"]}」：{edit["why"]}')
    return flags


def action_cues(text):
    """Surface possible changes of custody or physical state for human review."""
    return [s for s in text.splitlines() if not lines(s) and
            re.search("撕|毁|烧|碎|落地|交给|递给|藏进|收回|折|断|封|解开|锁|换掉|还给", s)][-5:]


def replay(series, until=None, *, audit=False, cast=()):
    require(words(series["author"]), "缺少作者标识")
    model = profile(series["samples"])
    episodes = series["episodes"]
    require(isinstance(episodes, list), "集记录应为列表")
    n = len(episodes) + 1 if until is None else until
    require(type(n) is int and 1 <= n <= len(episodes)+1, "请按集续写")
    state, clues, known, paid, warnings, errors = {}, {}, {}, {}, [], []
    for i, ep in enumerate(episodes[:n-1], 1):
        require(type(ep["episode"]) is int and ep["episode"] == i and words(ep["summary"])
                and words(ep["text"]), f"E{i} 缺集、缺摘要或正文")
        require(set(ep) <= {"episode","summary","text","before","set","uses","learn","plant","pay","causes","beats"},
                f"E{i} 未识别字段")
        for key in ("before", "set", "learn", "plant", "pay"):
            obj = ep.get(key, {})
            require(isinstance(obj, dict) and all(words(k) for k in obj), f"E{i} {key}格式错误")
        for key in ("uses", "causes"):
            require(isinstance(ep.get(key, []), list), f"E{i} {key}需要列表")
        for cause in ep.get("causes", []):
            require(type(cause) is int and 0 < cause < i, f"E{i} 引用了未来或不存在的集")
        if i > 1 and not ep.get("causes"):
            warnings.append(f"E{i} 未标前因")
        for key, value in ep.get("before", {}).items():
            require(words(value), f"E{i} 开场状态不能为空")
            if state.get(key, {}).get("value") != value:
                errors.append(f"E{i} {key}需要{value}，实际{state.get(key)}")
        for token in ep.get("uses", []):
            require(words(token), "知情记录格式错误")
            if token not in known:
                errors.append(f"E{i} 未知先用 {token}")
        for key, value in ep.get("learn", {}).items():
            require(words(value) and key.count("@") == 1 and all(map(words, key.split("@"))),
                    f"E{i} 知情需角色@事实和证据")
            known.setdefault(key, [i, value])
        for key, value in ep.get("set", {}).items():
            require(words(value), f"E{i} 状态不能为空")
            state[key] = dict(value=value, episode=i)
        for key, clue in ep.get("plant", {}).items():
            require(words(clue["detail"]) and type(clue["due"]) is int and clue["due"] > i,
                    f"E{i} 伏笔需内容及未来期限")
            if key in clues or key in paid:
                errors.append(f"E{i} 重复埋设 {key}")
            clues[key] = dict(**clue, episode=i)
        for key, outcome in ep.get("pay", {}).items():
            require(words(outcome), "需说明兑现后果")
            if key not in clues or clues[key]["episode"] >= i:
                errors.append(f"E{i} 无待兑现伏笔 {key}")
            else:
                paid[key] = [i, outcome]
                del clues[key]
        preferences = guidance(series, i)
        exceptions = [r["who"] for r in preferences if r.get("relax_voice") is True and "episode" in r]
        for note in preferences:
            if note["decision"] != "avoid" or not note.get("phrase"):
                continue
            role = note["who"]
            body = ep["text"] if role == "全剧" else "\n".join(lines(ep["text"]).get(role, []))
            if note["phrase"] in body:
                warnings.append(f'E{i} {role}出现已否决措辞「{note["phrase"]}」')
        warnings.extend(f"E{i} {s}" for s in drift(ep["text"], model, exceptions))
    due = [k for k, v in clues.items() if v["due"] <= n]
    for k in due:
        if clues[k]["due"] < n:
            warnings.append(f"{k} 已过预计兑现集")
    if not audit:
        require(not errors, "；".join(errors))
    return dict(story=story_choices.brief(series, episodes[:n-1], cast), next_episode=n, author=series["author"], style=model, choices=guidance(series, n),
                last_beats=episodes[n-2]["text"].strip().splitlines()[-5:] if n > 1 else [],
                check_props=action_cues(episodes[n-2]["text"]) if n > 1 else [],
                state=state, known=known, open=clues, due=due, paid=paid,
                previous=episodes[n-2]["summary"] if n > 1 else None, warnings=warnings,
                conflicts=errors)


def prose_delta(old, new, episodes):
    """Evidence for review only. No inferred event becomes canon automatically."""
    a, b = old["text"].splitlines(), new["text"].splitlines()
    changes = []
    for op, i, j, k, m in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
        if op != "equal":
            changes.extend(("删", line) for line in a[i:j])
            changes.extend(("增", line) for line in b[k:m])
    facts = {}
    for ep in episodes:
        for field in ("before", "uses", "pay", "set", "learn", "plant"):
            for key in ep.get(field, []):
                term = re.sub(r"(状态|位置|去向|归属)$", "", key.split("@")[-1])
                if term and (ep["episode"] <= new["episode"] or field in ("before","uses","pay")):
                    facts.setdefault(term, set())
                    if ep["episode"] > new["episode"]:
                        facts[term].add(ep["episode"])
    findings = []
    for op, line in changes:
        if not re.search("丢弃|毁|烧|撕|碎|死|杀|丢|递给|交给|藏|换|偷|还给|告知|听见|看见|得知|知道|认出|交出|送走|解开", line):
            continue
        keys = [t for t in facts if t in line]
        targets = sorted({i for t in keys for i in facts[t]})
        verify = sorted({ep["episode"] for ep in episodes[new["episode"]:]
                         for key in ep.get("before", {})
                         if key.endswith("状态") and key[:-2] in keys})
        findings.append(dict(change=op, evidence=line, facts=keys, episodes=targets,
                             check_state=verify))
    return findings


def missing_events(ep, episodes):
    # Only intervene for an established object and an unrecorded destructive action.
    if not re.search("烧毁|撕碎|砸碎|销毁|烧掉|丢弃|焚毁", ep["text"]):
        return []
    previous = {key for prior in episodes[:ep["episode"]-1] for key in prior.get("set", {})}
    missing = {re.sub(r"(状态|位置|去向|归属)$", "", key) for key in previous - ep.get("set", {}).keys()}
    return [row for row in prose_delta({"text":""}, ep, episodes)
            if re.search("烧毁|撕碎|砸碎|销毁|烧掉|丢弃|焚毁", row["evidence"])
            and missing.intersection(row["facts"]) and not lines(row["evidence"])]


def changed_scenes(before, after):
    for ep in after["episodes"][len(before.get("episodes", [])):]:
        evidence = missing_events(ep, after["episodes"])
        if evidence:
            yield dict(id="Prose."+str(ep["episode"]), evidence=evidence,
                       action="核对新一集是否漏记道具变化")
    for old, new in zip(before.get("episodes", []), after["episodes"]):
        if old["text"] == new["text"]:
            continue
        evidence = prose_delta(old, new, after["episodes"])
        if evidence:
            yield dict(id="Prose."+str(new["episode"]), evidence=evidence,
                       action="核对正文与状态、知情及后续用法，注明实改或保留理由")


def revise(series, replacement):
    """Preview an earlier rewrite, including downstream conflicts, without writing."""
    index = replacement["episode"]
    episodes = list(series["episodes"])
    require(type(index) is int and 1 <= index <= len(episodes), "改写集号越界")
    old = episodes[index-1]
    changed = sorted(k for k in old.keys() | replacement.keys() if old.get(k) != replacement.get(k))
    episodes[index-1] = replacement
    result = replay(dict(series, episodes=episodes), audit=True)
    # Copy changes still deserve a read, but never imply broken causality on their own.
    affected = {index} if set(changed) - {"text"} else set()
    for ep in episodes[index:]:
        if affected.intersection(ep.get("causes", [])):
            affected.add(ep["episode"])
    evidence = prose_delta(old, replacement, episodes) if "text" in changed else []
    affected.update(i for row in evidence for i in row["episodes"])
    edits = []
    if "text" in changed:
        a, b = old["text"].splitlines(), replacement["text"].splitlines()
        for op, i, j, k, m in SequenceMatcher(None, a, b, autojunk=False).get_opcodes():
            if op == "replace":
                edits.append(dict(episode=index, original="\n".join(a[i:j]), text="\n".join(b[k:m])))
    return dict(cut_review=story_choices.review_cut(episodes, index),
                story=result["story"], decision_candidates=story_choices.candidates(old, replacement),
                edit_candidates=edits, evidence=evidence, changed=changed, check_prose="text" in changed,
                check_causes=sorted(affected - {index}),
                conflicts=result["conflicts"], warnings=result["warnings"])


def feedback(data, update):
    series = data["serial"]
    require(update["author"] == series["author"] and data["title"] == update["title"],
            "作者或作品不符")
    require(update.get("samples") or update.get("choices") or update.get("edits") or update.get("decisions"), "没有反馈")
    require(set(update) <= {"title", "author", "samples", "choices", "edits", "decisions"}, "反馈字段错误")
    edited = dict(series)
    for key in ("samples", "choices"):
        edited[key] = list(series.get(key, []))
        for addition in update.get(key, []):
            if key == "samples":
                edited[key] = [s for s in edited[key] if s["source"] != addition["source"]]
            edited[key].append(addition)
    for edit in update.get("edits", []):
        n = edit["episode"]
        require(type(n) is int and 1 <= n <= len(series["episodes"]), "改稿样本缺对应集")
        require(words(edit["text"]) and edit["text"] in series["episodes"][n-1]["text"], "采用稿须来自确认版")
        require(words(edit["original"]) and edit["original"] != edit["text"] and words(edit["why"]), "缺少修改对照")
        edited["samples"].append(dict(edit, status="accepted"))
    if "decisions" in update:
        edited["decisions"] = story_choices.record(series.get("decisions", []), update["decisions"])
    result = replay(edited)
    data["serial"] = edited
    return result


def episode_item(ep):
    return dict(id=f'Serial{ep["episode"]}', kind="episode", text=ep["text"], summary=ep["summary"],
                depends=[{"id": f"Serial{c}"} for c in ep.get("causes", [])])


def focus(info, terms, budget=4800):
    """Narrow retrieval, never narrow the history used for validation."""
    if budget is None and not terms:
        return info
    out = dict(info)
    out["omitted"] = {}
    for field in ("known", "paid", "state", "open"):
        out[field] = {key: value for key, value in info[field].items()
                      if (field == "open" and value["due"] <= info["next_episode"]+2)
                      or not terms or any(s in key or s in str(value) for s in terms)}
        out["omitted"][field] = len(info[field]) - len(out[field])
    if budget is None:
        return out
    def size():
        return len(json.dumps(out, ensure_ascii=False, indent=2))
    if info["style"].get("edits") and terms:
        def relevance(e):
            return (any(t in e["who"] for t in terms),
                    any(t in e["why"] or t in e["adopted"] for t in terms))
        out["style"] = dict(info["style"], edits=sorted(info["style"]["edits"], key=relevance, reverse=True))
    if size() <= budget:
        return out
    # Keep current obligations and conflicts even when the soft limit is exceeded.
    pools = {}
    for field in ("known", "paid", "state", "open"):
        pools[field] = list(out[field].items())
        out[field] = {k:v for k,v in pools[field] if field=="open" and v["due"] <= info["next_episode"]+2}
    model = dict(out["style"])
    edits = model.get("edits", [])
    model["edits"] = edits[:3] if terms else edits[-3:]
    out["style"] = model
    out["older_warnings"] = max(0, len(info["warnings"])-5)
    out["warnings"] = info["warnings"][-5:]
    left = budget-size()-64
    for field, rows in pools.items():
        def rank(pair):
            key, val = pair
            age = val[0] if isinstance(val, list) else val["episode"]
            return (key in terms or key.split("@")[-1] in terms, age)
        pools[field] = sorted(rows, key=rank)
    while any(pools.values()) and left > 0:
        for field, rows in pools.items():
            if not rows:
                continue
            key, val = rows.pop()
            cost = len(json.dumps({key:val}, ensure_ascii=False, indent=2))+20
            if key not in out[field] and cost <= left:
                out[field][key] = val
                left -= cost
    out["omitted"] = {k:len(info[k])-len(out[k]) for k in pools}
    return out


def validate_serial(data, items):
    try:
        series = data["serial"]
        replay(series)
        for ep in series["episodes"]:
            expected = episode_item(ep)
            actual = items.get(expected["id"], {})
            require(all(actual.get(k) == v for k, v in expected.items()),
                    f'{expected["id"]} 正文或前因与集记录不同步')
        require(len(series["episodes"]) == sum(r["kind"] == "episode" for r in items.values()),
                "存在未登记的集")
    except (KeyError, TypeError, AttributeError) as exc:
        raise ValueError(f"系列资料格式有误 {exc}") from exc
