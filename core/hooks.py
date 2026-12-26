import fnmatch
import json
import os
import subprocess
import threading
import time

from .logs import LOG

EVENTS = ("before_tool", "after_tool", "turn_end")
LABEL = {"before_tool": "工具执行前", "after_tool": "工具执行后", "turn_end": "每轮结束"}
MAX_HOOKS = 40
MAX_OUT = 4000


_RECENT = []
_RECENT_MAX = 20
_LOCK = threading.Lock()


def _raw(cfg):
    try:
        raw = cfg.get("hooks")
    except Exception:
        raw = None
    return raw


def _global_on(cfg):
    raw = _raw(cfg)
    if isinstance(raw, dict):
        return bool(raw.get("enabled", True))
    return True


def _items_raw(cfg):
    raw = _raw(cfg)
    if isinstance(raw, dict):
        raw = raw.get("items")
    return raw if isinstance(raw, list) else []


def _cfg_list(cfg):
    raw = _items_raw(cfg)
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        event = str(item.get("event") or "").strip()
        cmd = str(item.get("cmd") or "").strip()
        if event not in EVENTS or not cmd:
            continue
        out.append({"id": str(item.get("id") or "h%04x" % (len(out) + 1)), "event": event, "match": str(item.get("match") or "*").strip() or "*", "cmd": cmd, "timeout": item.get("timeout") or 20, "enabled": bool(item.get("enabled", True)), "async": bool(item.get("async", False)), "note": str(item.get("note") or "").strip()})
    return out


def _save(cfg, items):
    cfg.set("hooks", {"enabled": _global_on(cfg), "items": items[:MAX_HOOKS]})
    cfg.save()


def items(cfg):
    return _cfg_list(cfg)


def set_global(cfg, on):
    cfg.set("hooks", {"enabled": bool(on), "items": _cfg_list(cfg)[:MAX_HOOKS]})
    cfg.save()
    return {"ok": True, "text": "所有钩子已%s" % ("启用" if on else "暂停")}


def counts(cfg):
    items = _cfg_list(cfg)
    return {"all": len(items), "on": len([i for i in items if i["enabled"]]), "off": len([i for i in items if not i["enabled"]]), "paused": not _global_on(cfg)}


def listing(cfg):
    items = _cfg_list(cfg)
    if not items:
        return "还没有钩子。用 hooks_add 或 /hook add after_tool \"*\"" + " \"命令\" 来加；before_tool 里退出码 2 可以拦下这次工具调用。"
    lines = ["事件钩子 %d 条%s：" % (len(items), "（全局已暂停）" if not _global_on(cfg) else "")]
    for it in items:
        tag = "（停用）" if not it["enabled"] else ("（异步）" if it["async"] else "")
        lines.append("- [%s] %s  %s  #%s%s" % (LABEL[it["event"]], it["match"], it["cmd"], it["id"], tag))
    return "\n".join(lines)


def add(cfg, event, match="*", cmd="", timeout=20, note="", async_=False):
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
    if async_ and event == "before_tool":
        async_ = False
    items.append({"id": rid, "event": event, "match": (match or "*").strip() or "*", "cmd": cmd, "timeout": timeout, "enabled": True, "async": bool(async_), "note": note})
    _save(cfg, items)
    return {"ok": True, "text": "已加钩子 [%s] %s → %s  #%s%s" % (LABEL[event], match or "*", cmd, rid, "（异步）" if async_ else "")}


def remove(cfg, rid):
    rid = (rid or "").strip().lstrip("#")
    items = _cfg_list(cfg)
    for i, it in enumerate(items):
        if it["id"] == rid:
            items.pop(i)
            _save(cfg, items)
            return {"ok": True, "text": "已删钩子 #%s" % rid}
    return {"ok": False, "text": "没有这个钩子：%s" % rid}


def toggle_async(cfg, rid, on):
    rid = (rid or "").strip().lstrip("#")
    items = _cfg_list(cfg)
    for it in items:
        if it["id"] == rid:
            if it["event"] == "before_tool" and on:
                return {"ok": False, "text": "before_tool 要等结果决定拦不拦，不能异步"}
            it["async"] = bool(on)
            _save(cfg, items)
            return {"ok": True, "text": "钩子 #%s 已改%s" % (rid, "异步" if on else "同步")}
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


def _remember(rec):
    with _LOCK:
        _RECENT.append(rec)
        while len(_RECENT) > _RECENT_MAX:
            _RECENT.pop(0)


def recent(n=10):
    with _LOCK:
        return list(_RECENT[-max(1, int(n or 10)):])


def _decode(raw):
    if not raw:
        return ""
    for enc in ("utf-8", "gbk"):
        try:
            return raw.decode(enc)
        except Exception:
            continue
    return raw.decode("utf-8", "replace")


def _async_run(cmd, cwd, env):
    kwargs = {"shell": True, "cwd": cwd or None, "env": env, "stdin": subprocess.DEVNULL, "stdout": subprocess.PIPE, "stderr": subprocess.PIPE}
    if os.name == "nt":
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    else:
        kwargs["start_new_session"] = True
    try:
        return subprocess.Popen(cmd, **kwargs), ""
    except Exception as e:
        return None, str(e)[:300]


def _async_wait(rec, proc, timeout):
    try:
        out, err = proc.communicate(timeout=max(1, int(timeout)))
        code = proc.returncode
        body = _decode(out).strip()
        tail = _decode(err).strip()
        if tail:
            body = (body + "\n[stderr]\n" + tail).strip()
    except subprocess.TimeoutExpired:
        try:
            proc.kill()
        except Exception:
            pass
        code = 124
        body = "钩子超时（%ss）" % timeout
    except Exception as e:
        code = 1
        body = str(e)[:300]
    if len(body) > MAX_OUT:
        body = body[:MAX_OUT] + "…"
    with _LOCK:
        rec["code"] = code
        rec["ok"] = code == 0
        rec["out"] = body
        rec["pending"] = False
        rec["ts"] = time.time()
    if code not in (0, 2):
        LOG.warn("hooks", "异步钩子 #%s 退出码 %s：%s" % (rec.get("id"), code, body[:200]))


def fire(cfg, event, tool="", args=None, ok=None, text="", session="", cancel=None):
    if not _global_on(cfg):
        return []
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
        env = _env(cfg, event, tool, args, ok, text, session)
        if it.get("async") and event != "before_tool":
            proc, why = _async_run(it["cmd"], cwd, env)
            rec = {"id": it["id"], "event": event, "tool": tool, "cmd": it["cmd"], "code": None, "ok": proc is not None, "out": "已转后台运行" if proc is not None else why, "ms": 0, "async": True, "pending": proc is not None, "ts": time.time()}
            _remember(rec)
            if proc is not None:
                threading.Thread(target=_async_wait, args=(rec, proc, it["timeout"]), daemon=True).start()
            out.append(rec)
            continue
        try:
            p = subprocess.run(it["cmd"], shell=True, cwd=cwd or None, capture_output=True, timeout=max(1, int(it["timeout"])), env=env)
            code = p.returncode
            body = _decode(p.stdout).strip()
            err = _decode(p.stderr).strip()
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
        rec = {"id": it["id"], "event": event, "tool": tool, "cmd": it["cmd"], "code": code, "ok": code == 0, "out": body, "ms": round((time.time() - t0) * 1000, 1), "async": False, "pending": False, "ts": time.time()}
        _remember(rec)
        if code not in (0, 2):
            LOG.warn("hooks", "钩子 #%s 退出码 %s：%s" % (it["id"], code, body[:200]))
        out.append(rec)
    return out


def blocked(results):
    for r in results or []:
        if r.get("code") == 2:
            return "钩子 #%s 拦下了这次调用：%s" % (r.get("id"), (r.get("out") or "（没写原因）")[:300])
    return ""


def brief(results):
    return "；".join("#%s %s%s" % (r["id"], "后台" if r.get("async") else ("✓" if r["ok"] else ("✗%s" % r["code"])), ("：" + r["out"][:80].replace("\n", " ")) if r["out"] else "") for r in results or [])
