import fnmatch
import re
import time

ACTIONS = ("deny", "ask", "allow")
LABEL = {"deny": "禁止", "ask": "每次问", "allow": "直接放行"}
MAX_RULES = 200


def _cfg_list(cfg):
    try:
        raw = cfg.get("rules")
    except Exception:
        raw = None
    if not isinstance(raw, list):
        raw = []
    out = []
    for item in raw:
        if not isinstance(item, dict):
            continue
        action = str(item.get("action") or "").strip().lower()
        tool = str(item.get("tool") or "*").strip() or "*"
        if action not in ACTIONS:
            continue
        out.append({"id": str(item.get("id") or "") or "r%04x" % (len(out) + 1), "action": action, "tool": tool, "pattern": str(item.get("pattern") or "").strip(), "note": str(item.get("note") or "").strip(), "enabled": bool(item.get("enabled", True)), "ts": item.get("ts") or 0})
    return out


def save_all(cfg, rules):
    cfg.set("rules", rules[:MAX_RULES])
    cfg.save()


def listing(cfg):
    rules = _cfg_list(cfg)
    if not rules:
        return "还没有权限规则。用 rules_add 或 /rule add allow sh_run \"git *\" 来加。"
    lines = ["权限规则 %d 条（判定顺序：禁止 > 每次问 > 放行）：" % len(rules)]
    for r in rules:
        lines.append("- [%s] %s %s#%s%s  %s" % (LABEL[r["action"]], r["tool"], (" %s" % r["pattern"]) if r["pattern"] else "", r["id"], "" if r["enabled"] else "（停用）", r["note"]))
    return "\n".join(lines)


def targets(args):
    args = args or {}
    out = []
    for key in ("command", "cmd", "path", "file", "dir", "src", "dst", "url", "query"):
        v = args.get(key)
        if isinstance(v, str) and v.strip():
            out.append(v.strip())
    try:
        import json
        out.append(json.dumps(args, ensure_ascii=False, sort_keys=True))
    except Exception:
        pass
    return out


def _hit(rule, name, args):
    if rule["tool"] != "*" and not fnmatch.fnmatch(name, rule["tool"]):
        return False
    pat = rule["pattern"]
    if not pat:
        return True
    if pat.startswith("re:"):
        try:
            rx = re.compile(pat[3:], re.I)
        except Exception:
            return False
        return any(rx.search(t) for t in targets(args))
    for t in targets(args):
        if fnmatch.fnmatch(t, pat) or fnmatch.fnmatch(t.lower(), pat.lower()):
            return True
        if "*" not in pat and "?" not in pat and pat.lower() in t.lower():
            return True
    return False


def match(cfg, name, args=None):
    rules = _cfg_list(cfg)
    if not rules:
        return None
    for action in ACTIONS:
        for rule in rules:
            if rule["action"] != action or not rule["enabled"]:
                continue
            if _hit(rule, name, args):
                return rule
    return None


def verdict(cfg, name, args=None):
    rule = match(cfg, name, args)
    return rule["action"] if rule else ""


def denied(cfg, name, args=None):
    rule = match(cfg, name, args)
    if rule and rule["action"] == "deny":
        return rule
    return None


def _new_id(rules):
    base = "r%04x" % (int(time.time() * 1000) & 0xFFFF)
    ids = {r["id"] for r in rules}
    if base not in ids:
        return base
    for i in range(1, 999):
        cand = "r%04x" % ((int(time.time() * 1000) + i) & 0xFFFF)
        if cand not in ids:
            return cand
    return "r%08x" % int(time.time() * 1000)


def add(cfg, action, tool="*", pattern="", note=""):
    action = (action or "").strip().lower()
    if action not in ACTIONS:
        return {"ok": False, "text": "action 只能是 allow / ask / deny"}
    tool = (tool or "*").strip() or "*"
    pattern = (pattern or "").strip()
    rules = _cfg_list(cfg)
    if len(rules) >= MAX_RULES:
        return {"ok": False, "text": "规则最多 %d 条，先删几条" % MAX_RULES}
    if pattern.startswith("re:"):
        try:
            re.compile(pattern[3:])
        except Exception as e:
            return {"ok": False, "text": "正则写错了：%s" % str(e)[:120]}
    for r in rules:
        if r["action"] == action and r["tool"] == tool and r["pattern"] == pattern:
            return {"ok": False, "text": "这条规则已经有了：%s" % r["id"]}
    rid = _new_id(rules)
    rules.append({"id": rid, "action": action, "tool": tool, "pattern": pattern, "note": (note or "").strip(), "enabled": True, "ts": int(time.time())})
    save_all(cfg, rules)
    return {"ok": True, "text": "已加规则 [%s] %s %s#%s" % (LABEL[action], tool, pattern, rid)}


def remove(cfg, rid):
    rid = (rid or "").strip().lstrip("#")
    rules = _cfg_list(cfg)
    for i, r in enumerate(rules):
        if r["id"] == rid:
            rules.pop(i)
            save_all(cfg, rules)
            return {"ok": True, "text": "已删规则 #%s" % rid}
    return {"ok": False, "text": "没有这条规则：%s" % rid}


def toggle(cfg, rid, on):
    rid = (rid or "").strip().lstrip("#")
    rules = _cfg_list(cfg)
    for r in rules:
        if r["id"] == rid:
            r["enabled"] = bool(on)
            save_all(cfg, rules)
            return {"ok": True, "text": "规则 #%s 已%s" % (rid, "启用" if on else "停用")}
    return {"ok": False, "text": "没有这条规则：%s" % rid}


def test(cfg, name, args=None):
    name = (name or "").strip()
    if not name:
        return {"ok": False, "text": "要工具名，例如 /rule test sh_run command=\"git status\""}
    rule = match(cfg, name, args or {})
    if rule:
        return {"ok": True, "text": "命中 #%s [%s] %s %s%s" % (rule["id"], LABEL[rule["action"]], rule["tool"], rule["pattern"], ("（%s）" % rule["note"]) if rule["note"] else "")}
    return {"ok": True, "text": "没有规则命中 %s，按当前权限模式判断。" % name}


def items(cfg):
    return _cfg_list(cfg)


def counts(cfg):
    items = _cfg_list(cfg)
    return {"all": len(items), "allow": len([r for r in items if r["action"] == "allow"]), "ask": len([r for r in items if r["action"] == "ask"]), "deny": len([r for r in items if r["action"] == "deny"])}


def digest(cfg):
    rules = _cfg_list(cfg)
    if not rules:
        return ""
    allows = [r for r in rules if r["action"] == "allow"]
    denies = [r for r in rules if r["action"] == "deny"]
    asks = [r for r in rules if r["action"] == "ask"]
    parts = []
    if denies:
        parts.append("禁止 %d 条" % len(denies))
    if asks:
        parts.append("强制确认 %d 条" % len(asks))
    if allows:
        parts.append("免确认 %d 条" % len(allows))
    return "；".join(parts)
