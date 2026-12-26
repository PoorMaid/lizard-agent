import json
import os

from .config import ROOT

STATUS = ("pending", "doing", "done", "blocked")
ICON = {"pending": "○", "doing": "▶", "done": "✓", "blocked": "!"}
MAX_ITEMS = 20


def normalize(raw):
    items = raw.get("items") if isinstance(raw, dict) else raw
    if not isinstance(items, list):
        items = []
    out = []
    for it in items[:MAX_ITEMS]:
        if isinstance(it, str):
            text, st = it.strip(), "pending"
        elif isinstance(it, dict):
            text = str(it.get("text") or it.get("title") or "").strip()
            st = str(it.get("status") or "pending").lower()
        else:
            continue
        if st not in STATUS:
            st = "pending"
        if text:
            out.append({"text": text[:160], "status": st})
    return out


def stats(items):
    total = len(items)
    done = len([x for x in items if x["status"] == "done"])
    doing = len([x for x in items if x["status"] == "doing"])
    return {"total": total, "done": done, "doing": doing, "left": total - done}


def render(items):
    s = stats(items)
    lines = ["计划：%d/%d 完成%s" % (s["done"], s["total"], ("　· 进行中 %d" % s["doing"]) if s["doing"] else "")]
    for i, it in enumerate(items, 1):
        lines.append("%s %d. %s" % (ICON.get(it["status"], "○"), i, it["text"]))
    return "\n".join(lines)


def payload_for_model(items):
    s = stats(items)
    tail = "全部完成，可以直接收尾。" if s["total"] and s["done"] == s["total"] else "继续推进未完成的项，完成一项就更新一次状态。"
    return "计划板已更新（%d/%d）。%s\n%s" % (s["done"], s["total"], tail, render(items))


def path():
    return os.path.join(ROOT, "plan.json")


def load(session_id=""):
    try:
        with open(path(), "r", encoding="utf-8") as f:
            raw = json.load(f)
    except Exception:
        return []
    if session_id and raw.get("session") and raw.get("session") != session_id:
        return []
    return normalize({"items": raw.get("items") or []})


def save(items, session_id=""):
    try:
        tmp = path() + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"session": session_id or "", "items": normalize({"items": items})}, f, ensure_ascii=False, indent=1)
        os.replace(tmp, path())
        return True
    except Exception:
        return False


def forget():
    try:
        os.remove(path())
    except Exception:
        pass
