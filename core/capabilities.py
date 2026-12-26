import threading

LOCK = threading.RLock()
CAPS = {}
ORDER = []


def add(name, desc, args="", handler=None, risky=False, ui=False, group="通用", alias=None):
    name = str(name or "").strip()
    if not name or not callable(handler):
        return None
    with LOCK:
        if name not in CAPS:
            ORDER.append(name)
        CAPS[name] = {"name": name, "desc": str(desc or "").strip(), "args": str(args or "").strip(), "run": handler, "risky": bool(risky), "ui": bool(ui), "group": str(group or "通用")}
        if alias:
            for a in (alias if isinstance(alias, (list, tuple)) else [alias]):
                CAPS[str(a)] = CAPS[name]
                if str(a) not in ORDER:
                    ORDER.append(str(a))
        item = CAPS[name]
    return item


def get(name):
    with LOCK:
        return CAPS.get(str(name or ""))


def has(name):
    return get(name) is not None


def all():
    with LOCK:
        seen = set()
        out = []
        for n in ORDER:
            c = CAPS.get(n)
            if c is None or id(c) in seen:
                continue
            seen.add(id(c))
            out.append(c)
        return out


def names():
    return [c["name"] for c in all()]


def groups():
    out = {}
    for c in all():
        out.setdefault(c["group"], []).append(c)
    return out


def doc():
    lines = []
    for c in all():
        tag = "，界面动作" if c["ui"] else ""
        lines.append("- %s(%s)：%s%s" % (c["name"], c["args"], c["desc"], tag))
    return "\n".join(lines)


def listing():
    rows = []
    for group, items in groups().items():
        rows.append("【%s】" % group)
        for c in items:
            rows.append("  %s(%s)　%s%s" % (c["name"], c["args"], c["desc"], "　[界面]" if c["ui"] else ""))
    return "\n".join(rows) if rows else "（还没有注册能力）"


def normalize(out):
    if isinstance(out, dict):
        text = out.get("text")
        return {"ok": bool(out.get("ok", True)), "text": str(text if text is not None else out)[:20000]}
    if isinstance(out, tuple) and len(out) == 2:
        return {"ok": bool(out[0]), "text": str(out[1])[:20000]}
    if out is None:
        return {"ok": True, "text": "（已执行）"}
    return {"ok": True, "text": str(out)[:20000]}


def _cap_list(args, ctx):
    return {"ok": True, "text": listing()}


add("cap_list", "列出全部全局能力：工具层与界面动作（名字、参数、分组）", "", _cap_list, group="框架")


def run(name, args=None, ctx=None):
    cap = get(name)
    if cap is None:
        return {"ok": False, "text": "没有这个能力：%s" % name}
    if cap.get("ui"):
        return {"ok": False, "text": "%s 是界面动作，需要在有界面的会话里执行" % name}
    try:
        return normalize(cap["run"](dict(args or {}), ctx or {}))
    except Exception as e:
        return {"ok": False, "text": "%s 出错：%s" % (name, str(e)[:400])}
