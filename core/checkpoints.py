import json
import os
import shutil
import threading
import time

from .config import ROOT

LOCK = threading.RLock()
MAX_ITEMS = 30
MAX_FILES = 40
MAX_FILE = 16 * 1024 * 1024
MAX_TOTAL = 64 * 1024 * 1024


def _root(cfg=None):
    try:
        conf = cfg.get("checkpoints") if cfg is not None else None
    except Exception:
        conf = None
    if isinstance(conf, dict):
        raw = (conf.get("dir") or "").strip()
        if raw:
            return os.path.abspath(os.path.expandvars(os.path.expanduser(raw)))
    return os.path.join(ROOT, "checkpoints")


def _index(root):
    return os.path.join(root, "index.json")


def _ensure(root):
    try:
        os.makedirs(root, exist_ok=True)
    except Exception:
        pass


def _load(root):
    try:
        with open(_index(root), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save(root, items):
    _ensure(root)
    tmp = _index(root) + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=1)
        os.replace(tmp, _index(root))
    except Exception:
        pass


def _enabled(cfg):
    try:
        conf = cfg.get("checkpoints") if cfg is not None else None
    except Exception:
        conf = None
    if isinstance(conf, dict):
        return bool(conf.get("enabled", True))
    return True


def _limit(cfg):
    try:
        conf = cfg.get("checkpoints") if cfg is not None else None
        n = int((conf or {}).get("max") or MAX_ITEMS)
    except Exception:
        n = MAX_ITEMS
    return max(1, min(100, n))


def begin(cfg, session="", title=""):
    return {"id": "c%d%s" % (int(time.time() * 1000), os.urandom(2).hex()), "session": session or "", "title": (title or "")[:80], "ts": int(time.time()), "files": [], "root": _root(cfg), "max": _limit(cfg), "enabled": _enabled(cfg), "summary": "", "ended": 0}


def _cp_dir(cp):
    return os.path.join(cp["root"], cp["id"])


def _drop_dir(root, cid):
    try:
        shutil.rmtree(os.path.join(root, cid))
    except Exception:
        pass


def _prune(root, items, keep):
    while len(items) > keep:
        old = items.pop(0)
        _drop_dir(root, old.get("id") or "")


def _clean_path(path, root):
    p = os.path.abspath(str(path or ""))
    if not p:
        return ""
    if p == root or p.startswith(root + os.sep):
        return ""
    return p


def snap(cp, path, note=""):
    if not cp or not cp.get("enabled", True):
        return None
    p = _clean_path(path, cp["root"])
    if not p:
        return None
    with LOCK:
        if any(f.get("path") == p for f in cp.get("files") or []):
            return None
        if len(cp.get("files") or []) >= MAX_FILES:
            return None
        rec = {"path": p, "note": (note or "")[:60], "existed": os.path.isfile(p), "size": 0, "backup": "", "too_big": False}
        total = sum(int(f.get("size") or 0) for f in cp.get("files") or [])
        if rec["existed"]:
            try:
                rec["size"] = os.path.getsize(p)
            except Exception:
                rec["size"] = 0
            if rec["size"] > MAX_FILE or total + rec["size"] > MAX_TOTAL:
                rec["too_big"] = True
            else:
                _ensure(_cp_dir(cp))
                target = os.path.join(_cp_dir(cp), "f%03d.bak" % (len(cp["files"]) + 1))
                try:
                    shutil.copyfile(p, target)
                    rec["backup"] = target
                except Exception:
                    rec["too_big"] = True
        cp.setdefault("files", []).append(rec)
        _persist(cp)
        return rec


def _persist(cp):
    root = cp["root"]
    _ensure(root)
    with LOCK:
        items = _load(root)
        entry = {"id": cp["id"], "session": cp.get("session") or "", "title": cp.get("title") or "", "ts": cp.get("ts") or int(time.time()), "summary": (cp.get("summary") or "")[:200], "ended": cp.get("ended") or 0, "files": cp.get("files") or []}
        for i, old in enumerate(items):
            if old.get("id") == cp["id"]:
                items[i] = entry
                break
        else:
            items.append(entry)
        items.sort(key=lambda x: x.get("ts") or 0)
        _prune(root, items, _limit_from_root(cp))
        _save(root, items)


def _limit_from_root(cp):
    try:
        return max(1, min(100, int(cp.get("max") or MAX_ITEMS)))
    except Exception:
        return MAX_ITEMS


def finish(cp, summary=""):
    if not cp or not cp.get("files"):
        return
    cp["summary"] = (summary or "")[:200]
    cp["ended"] = int(time.time())
    _persist(cp)


def _norm(cp, item):
    root = cp["root"]
    out = []
    for f in item.get("files") or []:
        path = f.get("path") or ""
        if not path:
            continue
        rec = dict(f)
        rec["path"] = path
        rec["backup"] = (f.get("backup") or "").strip()
        if rec["backup"]:
            rec["backup"] = os.path.join(root, item.get("id") or "", os.path.basename(rec["backup"]))
        out.append(rec)
    item["files"] = out
    return item


def list_checkpoints(cfg, session=None, limit=30):
    root = _root(cfg)
    items = [_norm({"root": root, **it}, it) for it in _load(root)]
    if session:
        items = [it for it in items if it.get("session") == session]
    items.sort(key=lambda x: x.get("ts") or 0, reverse=True)
    return items[:max(1, int(limit or 30))]


def get(cfg, cid):
    cid = (cid or "").strip().lstrip("#")
    for it in list_checkpoints(cfg, None, 200):
        if it.get("id") == cid:
            return it
    return None


def _can_restore(f):
    if f.get("too_big"):
        return False, "改动前文件太大，没留备份"
    if f.get("existed") and not os.path.isfile(f.get("backup") or ""):
        return False, "备份文件丢了"
    return True, ""


def restore(cfg, cid):
    item = get(cfg, cid)
    if item is None:
        return {"ok": False, "text": "没有这个检查点：%s（用 checkpoint_list 看）" % cid}
    done = []
    bad = []
    for f in reversed(item.get("files") or []):
        ok, why = _can_restore(f)
        if not ok:
            bad.append("%s（%s）" % (f.get("path"), why))
            continue
        try:
            if f.get("existed"):
                shutil.copyfile(f["backup"], f["path"])
                done.append("恢复 %s" % f["path"])
            else:
                if os.path.isfile(f["path"]):
                    os.remove(f["path"])
                done.append("删除新文件 %s" % f["path"])
        except Exception as e:
            bad.append("%s（%s）" % (f.get("path"), str(e)[:120]))
    root = item.get("root") or _root(cfg)
    with LOCK:
        items = _load(root)
        for it in items:
            if it.get("id") == item.get("id"):
                it["restored"] = int(time.time())
                it["restore_ok"] = not bad
                break
        _save(root, items)
    return {"ok": not bad, "text": "回滚检查点「%s」：%d 个文件成功%s" % (item.get("title") or item["id"], len(done), ("，%d 个失败：\n%s" % (len(bad), "\n".join(bad))) if bad else "")}


def describe(item):
    files = item.get("files") or []
    return "%s｜%s｜%d 个文件%s" % (time.strftime("%m-%d %H:%M", time.localtime(item.get("ts") or time.time())), item.get("title") or "（无标题）", len(files), "（已回滚）" if item.get("restored") else "")


def clear(cfg):
    root = _root(cfg)
    with LOCK:
        for it in _load(root):
            _drop_dir(root, it.get("id") or "")
        _save(root, [])
    return {"ok": True, "text": "检查点记录已清空"}


def root(cfg=None):
    return _root(cfg)
