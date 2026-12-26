import fnmatch
import json
import os
import subprocess
import time

EVENTS = ("before_tool", "after_tool", "turn_end")
LABEL = {"before_tool": "工具执行前", "after_tool": "工具执行后", "turn_end": "每轮结束"}
MAX_HOOKS = 40
MAX_OUT = 4000


def _cfg_list(cfg):
    try:
        raw = cfg.get("hooks")
    except Exception:
        raw = None
    if not isinstance(raw, list):
        raw = []
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        event = str(item.get("event") or "").strip()
        cmd = str(item.get("cmd") or "").strip()
        if event not in EVENTS or not cmd:
            continue
        out.append({"id": str(item.get("id") or "h%04x" % (len(out) + 1)), "event": event, "match": str(item.get("match") or "*").strip() or "*", "cmd": cmd, "timeout": item.get("timeout") or 20, "enabled": bool(item.get("enabled", True)), "note": str(item.get("note") or "").strip()})
    return out


def _save(cfg, items):
    cfg.set("hooks", items[:MAX_HOOKS])
    cfg.save()


def counts(cfg):
    items = _cfg_list(cfg)
    return {"all": len(items), "on": len([i for i in items if i["enabled"]]), "off": len([i for i in items if not i["enabled"]])}


def listing(cfg):
    items = _cfg_list(cfg)
    if not items:
        return "还没有钩子。用 hooks_add 或 /hook add after_tool \"*\"" + " \"命令\" 来加；before_tool 里退出码 2 可以拦下这次工具调用。"
    lines = ["事件钩子 %d 条：" % len(items)]
    for it in items:
        lines.append("- [%s] %s  %s  #%s%s" % (LABEL[it["event"]], it["match"], it["cmd"], it["id"], "（停用）" if not it["enabled"] else ""))
    return "\n".join(lines)


def add(cfg, event, match="*", cmd="", timeout=20, note=""):
    event = (event or "").strip()
    if event not in EVENTS:
        return {"ok": False, "text": "event 只能是 before_tool / after_tool / turn_end"}
    cmd = (cmd or "").strip()
    if not cmd:
        return {"ok": False, "text": "要 cmd 参数（要执行的命令）"}
    items = _cfg_list(cfg)
    if len(items) >= MAX_HOOKS:
        return {"ok": False, "text": "钩子最多 %d 条" % MAX_HOOKS}
    rid = "h%04x" % ((int(time.time() * 1000)) & 0xFFFF)
    ids = {i["id"] for i in items}
    while rid in ids:
        rid = "h%04x" % ((int(time.time() * 1000) + 1) & 0xFFFF)
    try:
        timeout = max(1, min(60, int(timeout or 20)))
    except Exception:
        timeout = 20
    items.append({"id": rid, "event": event, "match": (match or "*").strip() or "*", "cmd": cmd, "timeout": timeout, "enabled": True, "note": note})
    _save(cfg, items)
    return {"ok": True, "text": "已加钩子 [%s] %s → %s  #%s" % (LABEL[event], match or "*", cmd, rid)}


def remove(cfg, rid):
    rid = (rid or "").strip().lstrip("#")
    items = _cfg_list(cfg)
    for i, it in enumerate(items):
        if it["id"] == rid:
            items.pop(i)
            _save(cfg, items)
            return {"ok": True, "text": "已删钩子 #%s" % rid}
    return {"ok": False, "text": "没有这个钩子：%s" % rid}


def toggle(cfg, rid, on):
    rid = (rid or "").strip().lstrip("#")
    items = _cfg_list(cfg)
    for it in items:
        if it["id"] == rid:
            it["enabled"] = bool(on)
            _save(cfg, items)
            return {"ok": True, "text": "钩子 #%s 已%s" % (rid, "启用" if on else "停用")}
    return {"ok": False, "text": "没有这个钩子：%s" % rid}


def _env(cfg, event, tool, args, ok, text, session):
    env = dict(os.environ)
    env["LIZARD_EVENT"] = event
    env["LIZARD_TOOL"] = tool or ""
    try:
        env["LIZARD_ARGS"] = json.dumps(args or {}, ensure_ascii=False)[:4000]
    except Exception:
        env["LIZARD_ARGS"] = ""
    env["LIZARD_OK"] = "" if ok is None else ("1" if ok else "0")
    env["LIZARD_TEXT"] = (text or "")[:4000]
    env["LIZARD_SESSION"] = session or ""
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def fire(cfg, event, tool="", args=None, ok=None, text="", session="", cancel=None):
    items = [i for i in _cfg_list(cfg) if i["event"] == event and i["enabled"]]
    if not items:
        return []
    out = []
    from . import project
    cwd = project.workdir(cfg) or ""
    for it in items:
        if tool and not fnmatch.fnmatch(tool, it["match"]):
            continue
        if cancel is not None and getattr(cancel, "is_set", lambda: False)():
            break
        t0 = time.time()
        try:
            p = subprocess.run(it["cmd"], shell=True, cwd=cwd or None, capture_output=True, timeout=max(1, int(it["timeout"])), env=_env(cfg, event, tool, args, ok, text, session))
            code = p.returncode
            body = (p.stdout or b"").decode("utf-8", "replace").strip()
            err = (p.stderr or b"").decode("utf-8", "replace").strip()
            if err:
                body = (body + "\n[stderr]\n" + err).strip()
        except subprocess.TimeoutExpired:
            code = 124
            body = "钩子超时（%ss）" % it["timeout"]
        except Exception as e:
            code = 1
            body = str(e)[:300]
        if len(body) > MAX_OUT:
            body = body[:MAX_OUT] + "…"
        out.append({"id": it["id"], "event": event, "cmd": it["cmd"], "code": code, "ok": code == 0, "out": body, "ms": round((time.time() - t0) * 1000, 1)})
    return out


def blocked(results):
    for r in results or []:
        if r.get("code") == 2:
            return "钩子 #%s 拦下了这次调用：%s" % (r.get("id"), (r.get("out") or "（没写原因）")[:300])
    return ""


def brief(results):
    return "；".join("#%s %s%s" % (r["id"], "✓" if r["ok"] else ("✗%s" % r["code"]), ("：" + r["out"][:80].replace("\n", " ")) if r["out"] else "") for r in results or [])
