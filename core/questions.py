import re

MAX_QUESTIONS = 4
MAX_SETS = 8
MAX_OPTIONS = 4
PLACEHOLDER = re.compile(r"^(?:[A-Za-z]|[0-9]|选项\s*\d|方案\s*\d|option\s*\d)$", re.I)


def _clean(s, limit=200):
    return (str(s or "").strip())[:limit]


def normalize(spec):
    if not isinstance(spec, dict):
        return {"title": "需要你确认", "questions": []}
    title = _clean(spec.get("title"), 60) or "需要你确认"
    raw = spec.get("questions")
    if not isinstance(raw, list):
        raw = [spec] if spec.get("question") or spec.get("options") else []
    if isinstance(raw, list) and len(raw) >= 2:
        flat = [x for x in raw if isinstance(x, dict)]
        if len(flat) == len(raw) and all(not x.get("options") and not x.get("question") and (x.get("title") or x.get("label") or x.get("text")) for x in flat):
            raw = [{"question": spec.get("question") or title, "options": [{"label": x.get("label") or x.get("title") or x.get("text"), "desc": x.get("desc") or x.get("description") or ""} for x in flat]}]
    qs = []
    used_ids = set()
    for item in raw[:MAX_QUESTIONS]:
        if not isinstance(item, dict):
            continue
        text = _clean(item.get("question") or item.get("title"), 200)
        opts = []
        for o in (item.get("options") or [])[:MAX_OPTIONS]:
            if isinstance(o, str):
                opts.append({"label": _clean(o, 40), "desc": ""})
            elif isinstance(o, dict):
                nxt = _clean(o.get("next") or o.get("goto") or o.get("branch"), 20)
                opts.append({"label": _clean(o.get("label"), 40), "desc": _clean(o.get("desc") or o.get("description"), 160), "next": nxt})
        for o in opts:
            lab = o["label"]
            if o["desc"] and PLACEHOLDER.match(lab):
                o["label"] = o["desc"][:24]
                o["desc"] = ""
        opts = [o for o in opts if o["label"]]
        uniq = []
        for o in opts:
            if o["label"] not in [x["label"] for x in uniq]:
                uniq.append(o)
        opts = uniq
        if not text or not opts:
            continue
        qid = _clean(item.get("id"), 20) or ("q%d" % (len(qs) + 1))
        base = qid
        n = 2
        while qid in used_ids:
            suffix = "_%d" % n
            qid = (base[:20 - len(suffix)] + suffix)[:20]
            n += 1
        used_ids.add(qid)
        qs.append({
            "id": qid,
            "question": text,
            "options": opts,
            "multi": bool(item.get("multi") or item.get("multi_select")),
            "note": bool(item.get("note")),
        })
    return {"title": title, "questions": qs}


def normalize_batch(raw):
    sets = raw.get("asks") if isinstance(raw, dict) else raw
    if isinstance(sets, dict):
        sets = [sets]
    if not isinstance(sets, list):
        return []
    out = []
    for i, s in enumerate(sets[:MAX_SETS]):
        spec = normalize(s)
        if not spec["questions"]:
            continue
        sid = _clean((s or {}).get("id") or (s or {}).get("step") or "", 20) or ("s%d" % (i + 1))
        spec["_id"] = sid
        spec["_flow"] = bool((s or {}).get("mode") == "flow" or any(o.get("next") for q in spec["questions"] for o in q["options"]))
        out.append(spec)
    known = set()
    for spec in out:
        base = spec.get("_id") or "step"
        sid = base
        n = 2
        while sid in known:
            sid = "%s-%d" % (base, n)
            n += 1
        spec["_id"] = sid
        known.add(sid)
    for spec in out:
        for q in spec.get("questions") or []:
            multi = bool(q.get("multi"))
            for o in q.get("options") or []:
                if multi:
                    o["next"] = ""
                elif o.get("next") and o["next"] not in known:
                    o["next"] = ""
    return out


def is_valid(spec):
    return bool(normalize(spec)["questions"])


def next_spec(sets, current, answers, force_flow=None):
    if not sets:
        return None
    idx = -1
    for i, s in enumerate(sets):
        if s.get("_id") == current.get("_id"):
            idx = i
            break
    flow = bool(current.get("_flow")) if force_flow is None else bool(force_flow)
    picks = []
    for q in current.get("questions") or []:
        val = answers.get(q.get("id"))
        if isinstance(val, list):
            picks.extend(val)
        elif val:
            picks.append(val)
    for q in current.get("questions") or []:
        for o in q.get("options") or []:
            if o.get("label") in picks and o.get("next"):
                for s in sets:
                    if s.get("_id") == o["next"]:
                        return s
    if flow:
        return None
    return sets[idx + 1] if 0 <= idx < len(sets) - 1 else None


def guide():
    return (
        "提问与分支写法：\n"
        "ask_user 只发一张，适合一个决策点；ask_batch 发多张，按顺序弹。\n"
        "多选：questions[{question, multi:true, options:[...]}]，用户会勾多项再点「选好了，继续」。\n"
        "分支：asks 里每个 step 给 id，选项里写 next 指向下一步 id，就是剧情式连续选择：\n"
        "{\"tool\":\"ask_batch\",\"args\":{\"asks\":[\n"
        "{\"id\":\"start\",\"title\":\"先定方向\",\"questions\":[{\"question\":\"先处理哪类？\",\"options\":[\n"
        "{\"label\":\"清理磁盘\",\"desc\":\"先扫描再确认\",\"next\":\"disk\"},\n"
        "{\"label\":\"整理项目\",\"desc\":\"按目录归类\",\"next\":\"project\"}]}]},\n"
        "{\"id\":\"disk\",\"title\":\"清理范围\",\"questions\":[{\"question\":\"清哪类？\",\"multi\":true,\"options\":[{\"label\":\"缓存\"},{\"label\":\"日志\"},{\"label\":\"安装包\"}]}]},\n"
        "{\"id\":\"project\",\"title\":\"整理方式\",\"questions\":[{\"question\":\"怎么归类？\",\"options\":[{\"label\":\"按类型\"},{\"label\":\"按日期\"}]}]}]}}\n"
        "规则：最多 8 个 step、每步最多 4 问、每问最多 4 个选项；单选点完自动关，多选点「选好了，继续」；next 只能指向已有 id；multi 的问题不要写 next。\n"
        "用户选完就按结果继续，不要重复问同一件事。"
    )


def render_answers(spec, answers):
    spec = normalize(spec)
    lines = []
    for q in spec["questions"]:
        val = answers.get(q["id"])
        if val in (None, "", []):
            lines.append("· %s → （未回答）" % q["question"])
        elif isinstance(val, list):
            lines.append("· %s → %s" % (q["question"], "、".join(str(x) for x in val)))
        else:
            lines.append("· %s → %s" % (q["question"], val))
    return "\n".join(lines)


def payload_for_model(spec, answers, skipped=False):
    if skipped:
        return "用户跳过了这次提问，没有给出选择。不要反复追问同一件事，按最合理的默认继续做，并在开头说明你假设了什么。"
    return "用户的选择：\n" + render_answers(spec, answers) + "\n（已经问过用户了，不要再用 ask_user 问同一件事，按这个选择继续做。）"
