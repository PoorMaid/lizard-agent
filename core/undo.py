import json
import os
import shutil
import threading
import time

from .config import ROOT

DIR = os.path.join(ROOT, "undo")
INDEX = os.path.join(DIR, "index.json")
MAX_ITEMS = 40
MAX_BACKUP = 8 * 1024 * 1024
LOCK = threading.RLock()


def _ensure():
    try:
        os.makedirs(DIR, exist_ok=True)
    except Exception:
        pass


def _load():
    try:
        with open(INDEX, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save(items):
    _ensure()
    tmp = INDEX + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=1)
        os.replace(tmp, INDEX)
    except Exception:
        pass


def snap(path, note=""):
    p = os.path.abspath(str(path or ""))
    if not p:
        return None
    if p.startswith(DIR + os.sep):
        return None
    with LOCK:
        items = _load()
        rec = {"id": "%d-%04d" % (int(time.time() * 1000), len(items) % 10000), "path": p, "note": (note or "")[:120], "ts": int(time.time()), "existed": os.path.isfile(p), "backup": "", "size": 0, "too_big": False}
        if rec["existed"]:
            try:
                rec["size"] = os.path.getsize(p)
            except Exception:
                rec["size"] = 0
            if rec["size"] <= MAX_BACKUP:
                _ensure()
                target = os.path.join(DIR, "u-%s.bak" % rec["id"])
                try:
                    shutil.copyfile(p, target)
                    rec["backup"] = target
                except Exception:
                    rec["too_big"] = True
            else:
                rec["too_big"] = True
        items.append(rec)
        for old in items[:-MAX_ITEMS]:
            _drop(old)
        items = items[-MAX_ITEMS:]
        _save(items)
        return rec


def _drop(rec):
    b = rec.get("backup") or ""
    if b:
        try:
            os.remove(b)
        except Exception:
            pass


def last(n=1):
    with LOCK:
        items = _load()
    return items[-n:][::-1]


def can_undo(rec):
    if not rec:
        return False
    if rec.get("existed"):
        return bool(rec.get("backup"))
    return True


def undo(rec=None):
    with LOCK:
        items = _load()
        if not items:
            return {"ok": False, "text": "没有可撤销的改动"}
        target = rec or items[-1]
        if not can_undo(target):
            return {"ok": False, "text": "改动前文件太大（%s 字节），没留备份，无法自动恢复：%s" % (target.get("size"), target.get("path"))}
        p = target.get("path")
        try:
            if target.get("existed"):
                shutil.copyfile(target["backup"], p)
                act = "已恢复原内容"
            else:
                if os.path.isfile(p):
                    os.remove(p)
                act = "已删除这个新文件"
        except Exception as e:
            return {"ok": False, "text": "撤销失败：%s" % e}
        items = [x for x in items if x.get("id") != target.get("id")]
        _drop(target)
        _save(items)
    return {"ok": True, "text": "%s：%s（改于 %s）" % (act, p, time.strftime("%H:%M:%S", time.localtime(target.get("ts") or time.time())))}


def clear():
    with LOCK:
        for rec in _load():
            _drop(rec)
        _save([])


def describe(rec):
    if not rec:
        return "没有可撤销的改动"
    p = rec.get("path") or ""
    st = "恢复原内容" if rec.get("existed") else "删除新文件"
    return "%s　%s%s" % (os.path.basename(p), st, ("（%s）" % rec.get("note")) if rec.get("note") else "")
