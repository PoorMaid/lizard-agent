import re

MAX_QUESTIONS = 4
MAX_SETS = 4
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
                opts.append({"label": _clean(o.get("label"), 40), "desc": _clean(o.get("desc") or o.get("description"), 160)})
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
    for s in sets[:MAX_SETS]:
        spec = normalize(s)
        if spec["questions"]:
            out.append(spec)
    return out


def is_valid(spec):
    return bool(normalize(spec)["questions"])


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
