import os
import time

from .config import ROOT

NAMES = ("AGENTS.md", "LIZARD.md", "CLAUDE.md")
MAX_CHARS = 4000
_cache = {"path": None, "mtime": 0, "text": ""}


def global_path():
    return os.path.join(ROOT, "AGENTS.md")


def workdir(cfg):
    p = (cfg.get("workdir") or "").strip()
    if not p:
        return ""
    p = os.path.expandvars(os.path.expanduser(p))
    return p if os.path.isdir(p) else ""


def candidates(cfg):
    out = []
    wd = workdir(cfg)
    if wd:
        out.extend(os.path.join(wd, n) for n in NAMES)
    out.append(global_path())
    return out


def _read(path):
    try:
        st = os.stat(path)
    except Exception:
        return ""
    if _cache["path"] == path and _cache["mtime"] == st.st_mtime:
        return _cache["text"]
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read(MAX_CHARS)
    except Exception:
        text = ""
    _cache.update({"path": path, "mtime": st.st_mtime, "text": text})
    return text


def rules_block(cfg):
    parts = []
    for p in candidates(cfg):
        text = _read(p).strip()
        if text:
            parts.append("【%s】\n%s" % (os.path.basename(p), text))
    if not parts:
        return ""
    return "【项目规则（来自 AGENTS.md，优先遵守）】\n" + "\n\n".join(parts)


def ensure_global(cfg):
    p = global_path()
    if os.path.exists(p):
        return p
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "w", encoding="utf-8") as f:
            f.write("# 全局规则（每次提问都会带给模型）\n\n- 回答用中文，结论先行。\n- 动文件前先说清要改哪个路径。\n")
    except Exception:
        pass
    return p


def stamp():
    return time.strftime("%Y-%m-%d %H:%M")
