import json
import os
import threading
import time
import uuid

from .config import ROOT
from .logs import LOG

VERSION = 1
STEP_STATUS = ("pending", "doing", "done", "blocked", "failed", "skipped")
MAX_STEPS = 80
MAX_ACCEPT = 24
MAX_EVIDENCE = 300
MAX_ARTIFACTS = 120
MAX_JOURNAL = 500
MAX_RECOVERY = 80
TEXT_MAX = 4000
DETAIL_MAX = 6000


def _now():
    return time.time()


def _clean_id(value):
    return "".join(ch for ch in str(value or "") if ch.isalnum() or ch in "-_")[:80]


def _clip(value, n):
    text = str(value or "")
    return text if len(text) <= n else text[:n]


def _default_root():
    return os.environ.get("LIZARD_TASK_DIR") or os.path.join(ROOT, "tasks")


class Store(object):
    def __init__(self, root=""):
        self.root = os.path.abspath(root or _default_root())
        self.lock = threading.RLock()

    def _ensure(self):
        os.makedirs(self.root, exist_ok=True)

    def path(self, task_id):
        return os.path.join(self.root, "%s.json" % _clean_id(task_id))

    def current_path(self):
        return os.path.join(self.root, "current.json")

    def _atomic(self, path, data):
        self._ensure()
        tmp = "%s.%s.tmp" % (path, uuid.uuid4().hex[:8])
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=1)
            os.replace(tmp, path)
            return True
        except Exception as e:
            try:
                if os.path.isfile(tmp):
                    os.remove(tmp)
            except Exception:
                pass
            LOG.warn("taskrun", "写入失败 %s：%s" % (path, e))
            return False

    def save(self, task):
        if not isinstance(task, dict):
            return False
        tid = _clean_id(task.get("id"))
        if not tid:
            return False
        with self.lock:
            task["version"] = VERSION
            task["updated"] = _now()
            data = dict(task)
            data.pop("_store", None)
            return self._atomic(self.path(tid), data)

    def load(self, task_id):
        tid = _clean_id(task_id)
        if not tid:
            return None
        with self.lock:
            try:
                with open(self.path(tid), "r", encoding="utf-8") as f:
                    task = json.load(f)
            except Exception:
                return None
        if isinstance(task, dict) and task.get("id"):
            task["_store"] = self
            return task
        return None

    def delete(self, task_id):
        tid = _clean_id(task_id)
        if not tid:
            return False
        with self.lock:
            try:
                os.remove(self.path(tid))
                return True
            except Exception:
                return False

    def list(self, session_id="", limit=30):
        self._ensure()
        out = []
        try:
            names = [n for n in os.listdir(self.root) if n.endswith(".json") and n != "current.json"]
        except Exception:
            names = []
        for name in names:
            task = self.load(name[:-5])
            if not task:
                continue
            if session_id and task.get("session") != session_id:
                continue
            out.append(task)
        out.sort(key=lambda t: float(t.get("updated") or 0), reverse=True)
        return out[:max(1, int(limit or 30))]

    def _current_map(self):
        with self.lock:
            try:
                with open(self.current_path(), "r", encoding="utf-8") as f:
                    data = json.load(f)
                return data if isinstance(data, dict) else {}
            except Exception:
                return {}

    def current(self, session_id=""):
        sid = str(session_id or "")
        task = self.load(self._current_map().get(sid) or "")
        if task and (not sid or task.get("session") == sid):
            return task
        return None

    def set_current(self, session_id, task_id):
        sid = str(session_id or "")
        tid = _clean_id(task_id)
        with self.lock:
            data = self._current_map()
            if tid:
                data[sid] = tid
            else:
                data.pop(sid, None)
            return self._atomic(self.current_path(), data)


def _new_id(task):
    seq = 0
    for item in task.get("steps") or []:
        value = str(item.get("id") or "")
        if value.startswith("s") and value[1:].isdigit():
            seq = max(seq, int(value[1:]))
    return "s%d" % (seq + 1)


def _new_evidence_id(task):
    seq = 0
    for item in task.get("evidence") or []:
        value = str(item.get("id") or "")
        if value.startswith("e") and value[1:].isdigit():
            seq = max(seq, int(value[1:]))
    return "e%d" % (seq + 1)


def _new_artifact_id(task):
    seq = 0
    for item in task.get("artifacts") or []:
        value = str(item.get("id") or "")
        if value.startswith("a") and value[1:].isdigit():
            seq = max(seq, int(value[1:]))
    return "a%d" % (seq + 1)


def _new_recovery_id(task):
    seq = 0
    for item in task.get("recovery") or []:
        value = str(item.get("id") or "")
        if value.startswith("r") and value[1:].isdigit():
            seq = max(seq, int(value[1:]))
    return "r%d" % (seq + 1)


def _new_accept_id(task):
    seq = 0
    for item in task.get("acceptance") or []:
        value = str(item.get("id") or "")
        if value.startswith("c") and value[1:].isdigit():
            seq = max(seq, int(value[1:]))
    return "c%d" % (seq + 1)


def _title(text, fallback="未命名任务"):
    line = str(text or "").strip().splitlines()
    value = line[0].strip() if line else ""
    return _clip(value or fallback, 60)


def normalize_acceptance(raw, keep_status=False):
    if raw is None:
        return []
    items = raw if isinstance(raw, list) else [raw]
    out = []
    for item in items[:MAX_ACCEPT]:
        status = "pending"
        detail = ""
        if isinstance(item, str):
            text = item.strip()
            required = True
        elif isinstance(item, dict):
            text = str(item.get("text") or item.get("title") or "").strip()
            required = bool(item.get("required", True))
            given = str(item.get("status") or "").lower()
            if keep_status and given in ("pending", "passed", "failed"):
                status = given
            detail = _clip(item.get("detail") or "", 1000)
        else:
            continue
        if text:
            out.append({"id": "c%d" % (len(out) + 1), "text": _clip(text, 240), "status": status, "required": required, "detail": detail})
    return out


def _step(text, status="pending"):
    now = _now()
    return {"id": "", "text": _clip(text, 240), "status": status if status in STEP_STATUS else "pending", "note": "", "evidence": [], "started": now if status == "doing" else 0, "ended": now if status in ("done", "failed", "skipped") else 0}


def sync_plan(task, items, save=True):
    if not isinstance(task, dict):
        return task
    incoming = []
    values = items if isinstance(items, list) else []
    for item in values[:MAX_STEPS]:
        if isinstance(item, str):
            text = item.strip()
            status = "pending"
        elif isinstance(item, dict):
            text = str(item.get("text") or item.get("title") or "").strip()
            status = str(item.get("status") or "pending").lower()
        else:
            continue
        if status not in STEP_STATUS:
            status = "pending"
        if text:
            incoming.append({"text": _clip(text, 240), "status": status})
    old = [dict(x) for x in (task.get("steps") or []) if isinstance(x, dict)]
    used = set()
    steps = []
    for item in incoming:
        found = None
        for idx, prev in enumerate(old):
            if idx in used:
                continue
            if str(prev.get("text") or "") == item["text"]:
                found = prev
                used.add(idx)
                break
        step = found or _step(item["text"])
        step["text"] = item["text"]
        step["status"] = item["status"]
        if step["status"] == "doing" and not step.get("started"):
            step["started"] = _now()
        if step["status"] in ("done", "failed", "skipped"):
            if not step.get("ended"):
                step["ended"] = _now()
        elif step["status"] == "pending":
            step["started"] = 0
            step["ended"] = 0
        if not step.get("id"):
            step["id"] = _new_id({"steps": steps + old})
        steps.append(step)
    task["steps"] = steps
    if task.get("status") not in ("done", "failed"):
        if any(x["status"] == "blocked" for x in steps):
            task["status"] = "blocked"
        elif steps and all(x["status"] in ("done", "skipped") for x in steps):
            block = _verification_block(task)
            if block:
                task["status"] = "review" if _verification(task).get("stale") else "blocked"
            else:
                task["status"] = "done" if _acceptance_ready(task) else "review"
        elif task.get("status") == "blocked":
            task["status"] = "active"
        else:
            task["status"] = "active"
    _journal(task, "plan", done=sum(1 for x in steps if x["status"] == "done"), total=len(steps))
    if save:
        _save_task(task)
    return task


def sync_acceptance(task, raw, save=True):
    if not isinstance(task, dict):
        return task
    incoming = normalize_acceptance(raw, keep_status=True)
    old = {}
    for item in task.get("acceptance") or []:
        old[str(item.get("text") or "")] = item
    out = []
    for item in incoming:
        prev = old.get(item.get("text") or "")
        if prev:
            item["id"] = prev.get("id") or item.get("id")
            if item.get("status") not in ("passed", "failed"):
                item["status"] = prev.get("status") or "pending"
            if not item.get("detail"):
                item["detail"] = prev.get("detail") or ""
        else:
            item["id"] = _new_accept_id({"acceptance": out})
        out.append(item)
    task["acceptance"] = out
    _journal(task, "acceptance_spec", total=len(out))
    if task.get("status") not in ("done", "failed"):
        task["status"] = "review" if _acceptance_ready(task) and _steps_ready(task) else ("blocked" if any(x.get("status") == "failed" for x in out if x.get("required", True)) else "active")
    if save:
        _save_task(task)
    return task


def _save_task(task):
    store = task.get("_store")
    if store is None:
        return False
    return store.save(task)


def new(store=None, session_id="", title="", goal="", acceptance=None, steps=None):
    st = store or Store()
    now = _now()
    task = {
        "version": VERSION,
        "id": "t-%s-%s" % (time.strftime("%Y%m%d-%H%M%S"), uuid.uuid4().hex[:6]),
        "session": str(session_id or ""),
        "title": _title(title or goal),
        "goal": _clip(goal or title, TEXT_MAX),
        "status": "active",
        "steps": [],
        "acceptance": normalize_acceptance(acceptance, keep_status=True),
        "evidence": [],
        "artifacts": [],
        "risks": [],
        "recovery": [],
        "verification": None,
        "journal": [],
        "created": now,
        "updated": now,
        "version_note": "",
    }
    task["_store"] = st
    _journal(task, "created", goal=task["goal"][:200])
    if steps:
        sync_plan(task, steps, save=False)
    st.save(task)
    if session_id:
        st.set_current(session_id, task["id"])
    return task


def current(store=None, session_id=""):
    st = store or Store()
    task = st.current(session_id)
    if task:
        task["_store"] = st
    return task


def get(store=None, task_id=""):
    task = (store or Store()).load(task_id)
    if task:
        task["_store"] = store or Store()
    return task


def select(task):
    if not isinstance(task, dict):
        return task
    store = task.get("_store")
    sid = str(task.get("session") or "")
    if store is not None and sid:
        store.set_current(sid, task.get("id") or "")
    return task


def resume(task, save=True):
    if not task:
        return task
    if task.get("status") in ("done", "failed"):
        return task
    task["status"] = "active"
    task["last_resumed"] = _now()
    _journal(task, "resumed")
    if save:
        _save_task(task)
    return task


def pause(task, note="", save=True):
    if not task:
        return task
    if task.get("status") == "done":
        return task
    task["status"] = "paused"
    task["version_note"] = _clip(note, 400)
    _journal(task, "paused", note=task["version_note"])
    if save:
        _save_task(task)
    return task


def mark_blocked(task, note="", save=True):
    if not task:
        return task
    if task.get("status") in ("done", "failed"):
        return task
    task["status"] = "blocked"
    task["version_note"] = _clip(note, 400)
    _journal(task, "blocked", note=task["version_note"])
    if save:
        _save_task(task)
    return task


def _journal(task, event, **fields):
    if not isinstance(task, dict):
        return
    rows = task.get("journal")
    if not isinstance(rows, list):
        rows = []
    item = {"ts": _now(), "event": str(event)}
    for key, value in fields.items():
        item[key] = value
    rows.append(item)
    task["journal"] = rows[-MAX_JOURNAL:]


def _verification(task):
    data = task.get("verification") if task else None
    return data if isinstance(data, dict) else {}


def _verification_block(task):
    ver = _verification(task)
    if not ver:
        return ""
    if ver.get("stale"):
        return "最近一次校验后文件又改过，先重跑 project_check"
    if not ver.get("ok"):
        return "最近一次项目校验未通过"
    return ""


def _acceptance_ready(task):
    items = [x for x in (task.get("acceptance") or []) if x.get("required", True)]
    return bool(items) and all(x.get("status") == "passed" for x in items)


def _steps_ready(task):
    steps = task.get("steps") or []
    return bool(steps) and all(x.get("status") in ("done", "skipped") for x in steps)


def can_finish(task):
    if not task:
        return False
    if not _steps_ready(task):
        return False
    required = [x for x in (task.get("acceptance") or []) if x.get("required", True)]
    if required and not all(x.get("status") == "passed" for x in required):
        return False
    if _verification_block(task):
        return False
    return True


def finish(task, ok=True, note="", force=False, save=True):
    if not task:
        return {"ok": False, "text": "没有任务"}
    if not ok:
        task["status"] = "failed"
        task["version_note"] = _clip(note, 400)
        _journal(task, "failed", note=task["version_note"])
        if save:
            _save_task(task)
        return {"ok": True, "text": "任务已标记失败"}
    if not force and not can_finish(task):
        left = [x.get("text") for x in (task.get("steps") or []) if x.get("status") not in ("done", "skipped")]
        acc = [x.get("text") for x in (task.get("acceptance") or []) if x.get("required", True) and x.get("status") != "passed"]
        parts = []
        if left:
            parts.append("未完成步骤 %d 个" % len(left))
        if acc:
            parts.append("未通过验收 %d 个" % len(acc))
        block = _verification_block(task)
        if block:
            parts.append(block)
        text = "还不能完成：" + ("；".join(parts) if parts else "缺步骤或验收标准")
        _journal(task, "finish_refused", text=text)
        if save:
            _save_task(task)
        return {"ok": False, "text": text}
    task["status"] = "done"
    text = note or ("验收通过" if not force else "强制完成")
    task["version_note"] = _clip(("强制完成：" + text) if force and note else text, 400)
    _journal(task, "done", note=task["version_note"], force=bool(force))
    if save:
        _save_task(task)
    return {"ok": True, "text": "任务已完成" + ("（强制）" if force else "")}


def record_verification(task, ok=True, detail="", ref="", save=True):
    if not task:
        return None
    task["verification"] = {"ts": _now(), "ok": bool(ok), "stale": False, "detail": _clip(detail, 2000), "ref": _clip(ref, 800)}
    _journal(task, "verification", ok=bool(ok), ref=str(ref or "")[:200])
    if task.get("status") not in ("done", "failed"):
        if not ok:
            task["status"] = "blocked"
        elif _steps_ready(task):
            bad = any(x.get("status") == "failed" for x in (task.get("acceptance") or []) if x.get("required", True))
            task["status"] = "blocked" if bad else "review"
        elif task.get("status") == "blocked":
            task["status"] = "active"
    if save:
        _save_task(task)
    return task["verification"]


def mark_verification_stale(task, save=True):
    ver = _verification(task)
    if not ver:
        return False
    ver["stale"] = True
    ver["ts"] = _now()
    _journal(task, "verification_stale")
    if task.get("status") == "review":
        task["status"] = "active"
    if save:
        _save_task(task)
    return True


def add_recovery(task, checkpoint="", title="", note="", step_id="", files=None, save=True):
    if not task:
        return None
    cp = str(checkpoint or "").strip().lstrip("#")
    title = _clip(title or "恢复点", 160)
    step_id = _clean_id(step_id)
    files = [_clip(x, 1200) for x in (files or []) if str(x or "").strip()][:20]
    rows = task.setdefault("recovery", [])
    for item in rows:
        if item.get("checkpoint") == cp and item.get("title") == title and item.get("step") == step_id:
            item["ts"] = _now()
            item["note"] = _clip(note, 1000)
            item["files"] = files
            _journal(task, "recovery_update", cp=cp, title=title, step=step_id)
            if save:
                _save_task(task)
            return item
    item = {"id": _new_recovery_id(task), "ts": _now(), "checkpoint": cp, "title": title, "note": _clip(note, 1000), "step": step_id, "files": files}
    rows.append(item)
    task["recovery"] = rows[-MAX_RECOVERY:]
    _journal(task, "recovery", cp=cp, title=title, step=step_id)
    if save:
        _save_task(task)
    return item


def recovery_list(task, limit=20):
    rows = list(reversed((task or {}).get("recovery") or []))
    return rows[:max(1, int(limit or 20))]


def resume_point(task):
    rows = [x for x in (task or {}).get("recovery") or [] if x.get("checkpoint")]
    if rows:
        return rows[-1]
    rows = (task or {}).get("recovery") or []
    return rows[-1] if rows else None


def rollback_recovery(task, recovery_id="", note="", save=True):
    if not task:
        return {"ok": False, "text": "没有任务"}
    target = None
    for item in task.get("recovery") or []:
        if item.get("id") == str(recovery_id or "").strip().lstrip("#"):
            target = item
            break
    if target is None:
        return {"ok": False, "text": "没有这个恢复点：%s" % (recovery_id or "空")}
    now = _now()
    target["restored"] = now
    target["restored_ts"] = now
    title = target.get("title") or "恢复点"
    cp = target.get("checkpoint") or ""
    task["last_rollback"] = {"recovery": target.get("id") or "", "checkpoint": cp, "ts": now, "title": title}
    task["version_note"] = _clip(note or ("已回滚：" + title), 400)
    add_evidence(task, "recovery", "回滚恢复点：" + title, note or ("已回滚到检查点 #" + cp if cp else "已回滚恢复点"), cp, True, target.get("step") or "", save=False)
    if task.get("verification"):
        task["verification"]["stale"] = True
    task["status"] = "active"
    _journal(task, "rollback", recovery=target.get("id"), checkpoint=cp, title=title)
    if save:
        _save_task(task)
    return {"ok": True, "text": "已回滚恢复点 %s「%s」" % (target.get("id"), title)}


def note_retry(task, step_id="", step_text="", error="", save=True):
    if not task:
        return None
    target = None
    for step in task.get("steps") or []:
        if step_id and step.get("id") == _clean_id(step_id):
            target = step
            break
        if step_text and step.get("text") == step_text:
            target = step
            break
    if target is None:
        for step in task.get("steps") or []:
            if step.get("status") == "doing":
                target = step
                break
    if target is None:
        return None
    target["attempts"] = int(target.get("attempts") or 0) + 1
    target["last_error"] = _clip(error, 1600)
    target["last_retry"] = _now()
    if target.get("status") == "pending":
        target["status"] = "doing"
    _journal(task, "retry", step=target.get("id"), attempts=target["attempts"], error=target["last_error"][:300])
    if save:
        _save_task(task)
    return target


def add_evidence(task, kind="note", title="", detail="", ref="", ok=True, step_id="", save=True):
    if not task:
        return None
    rows = task.setdefault("evidence", [])
    item = {"id": _new_evidence_id(task), "ts": _now(), "kind": _clip(kind, 32), "title": _clip(title, 180), "detail": _clip(detail, DETAIL_MAX), "ref": _clip(ref, 800), "ok": bool(ok), "step": _clean_id(step_id)}
    rows.append(item)
    if len(rows) > MAX_EVIDENCE:
        dropped = rows[:-MAX_EVIDENCE]
        task["evidence"] = rows[-MAX_EVIDENCE:]
        drop_ids = set(x.get("id") for x in dropped)
        for step in task.get("steps") or []:
            step["evidence"] = [x for x in (step.get("evidence") or []) if x not in drop_ids]
    target = None
    if item["step"]:
        for step in task.get("steps") or []:
            if step.get("id") == item["step"]:
                target = step
                break
    if target is None:
        for step in task.get("steps") or []:
            if step.get("status") == "doing":
                target = step
                break
    if target is not None:
        target.setdefault("evidence", []).append(item["id"])
        item["step"] = target.get("id") or ""
    _journal(task, "evidence", kind=item["kind"], title=item["title"], ok=item["ok"], ref=item["ref"][:200])
    if item["kind"] == "test":
        record_verification(task, item["ok"], item["detail"], item["ref"], save=False)
    if save:
        _save_task(task)
    return item


def add_artifact(task, kind="file", title="", path="", detail="", save=True):
    if not task:
        return None
    rows = task.setdefault("artifacts", [])
    item = {"id": _new_artifact_id(task), "ts": _now(), "kind": _clip(kind, 32), "title": _clip(title or os.path.basename(path), 180), "path": _clip(path, 1200), "detail": _clip(detail, 2000)}
    rows.append(item)
    if len(rows) > MAX_ARTIFACTS:
        task["artifacts"] = rows[-MAX_ARTIFACTS:]
    _journal(task, "artifact", kind=item["kind"], title=item["title"], path=item["path"][:200])
    if save:
        _save_task(task)
    return item


def add_risk(task, text, save=True):
    if not task:
        return None
    item = {"ts": _now(), "text": _clip(text, 1000)}
    task.setdefault("risks", []).append(item)
    task["risks"] = task["risks"][-80:]
    _journal(task, "risk", text=item["text"][:300])
    if save:
        _save_task(task)
    return item


def check_acceptance(task, accept_id="", ok=True, detail="", save=True):
    if not task:
        return {"ok": False, "text": "没有任务"}
    rows = task.get("acceptance") or []
    if not rows:
        return {"ok": False, "text": "这个任务没有验收标准，先补验收标准再判定"}
    target = []
    if accept_id:
        for item in rows:
            if item.get("id") == accept_id or item.get("text") == accept_id:
                target = [item]
                break
        if not target:
            return {"ok": False, "text": "没有这条验收标准：%s" % accept_id}
    else:
        target = [x for x in rows if x.get("required", True)]
    for item in target:
        item["status"] = "passed" if ok else "failed"
        item["detail"] = _clip(detail, 1000)
    _journal(task, "acceptance", ids=[x.get("id") for x in target], ok=bool(ok), detail=_clip(detail, 300))
    if task.get("status") not in ("done", "failed"):
        if any(x.get("status") == "failed" for x in rows if x.get("required", True)):
            task["status"] = "blocked"
        elif _acceptance_ready(task) and _steps_ready(task):
            task["status"] = "review"
    if save:
        _save_task(task)
    return {"ok": True, "text": "验收已更新：%s" % ("通过" if ok else "未通过")}


def stats(task):
    steps = task.get("steps") or [] if task else []
    acc = task.get("acceptance") or [] if task else []
    ev = task.get("evidence") or [] if task else []
    return {
        "steps": len(steps),
        "steps_done": sum(1 for x in steps if x.get("status") in ("done", "skipped")),
        "steps_doing": sum(1 for x in steps if x.get("status") == "doing"),
        "steps_blocked": sum(1 for x in steps if x.get("status") in ("blocked", "failed")),
        "acceptance": len(acc),
        "acceptance_passed": sum(1 for x in acc if x.get("status") == "passed"),
        "evidence": len(ev),
        "artifacts": len(task.get("artifacts") or []) if task else 0,
        "risks": len(task.get("risks") or []) if task else 0,
        "recovery": len(task.get("recovery") or []) if task else 0,
        "retries": sum(int(x.get("attempts") or 0) for x in steps),
        "verification": _verification(task),
        "verified": bool(_verification(task).get("ok")) and not bool(_verification(task).get("stale")),
    }


def public(task):
    if not isinstance(task, dict):
        return {}
    data = dict(task)
    data.pop("_store", None)
    return data


def summary(task):
    if not task:
        return "当前没有任务"
    s = stats(task)
    tail = ""
    ver = _verification(task)
    if ver:
        tail = " · 校验 " + ("需重跑" if ver.get("stale") else ("✓" if ver.get("ok") else "✗"))
    return "任务：%s · %s · %d/%d 步 · 验收 %d/%d · 证据 %d%s" % (task.get("title") or "未命名", task.get("status") or "active", s["steps_done"], s["steps"], s["acceptance_passed"], s["acceptance"], s["evidence"], tail)


def render(task):
    if not task:
        return "当前没有任务。"
    s = stats(task)
    lines = [summary(task)]
    if task.get("goal"):
        lines.append("目标：" + task["goal"])
    if task.get("version_note"):
        lines.append("状态说明：" + task["version_note"])
    ver = _verification(task)
    if ver:
        mark = "!" if ver.get("stale") else ("✓" if ver.get("ok") else "✗")
        word = "文件改过，需重跑" if ver.get("stale") else ("通过" if ver.get("ok") else "未通过")
        lines.append("校验：%s %s" % (mark, word))
        if ver.get("detail"):
            lines.append("  " + str(ver.get("detail"))[:400])
    if task.get("steps"):
        lines.append("步骤：")
        for i, step in enumerate(task["steps"], 1):
            mark = {"done": "✓", "doing": "▶", "blocked": "!", "failed": "✗", "skipped": "−"}.get(step.get("status"), "○")
            tail = "（证据 %d）" % len(step.get("evidence") or []) if step.get("evidence") else ""
            lines.append("%s %d. %s%s" % (mark, i, step.get("text") or "", tail))
    if task.get("acceptance"):
        lines.append("验收：")
        for i, item in enumerate(task["acceptance"], 1):
            mark = {"passed": "✓", "failed": "✗"}.get(item.get("status"), "○")
            req = "必过" if item.get("required", True) else "参考"
            lines.append("%s %d. [%s] %s" % (mark, i, req, item.get("text") or ""))
    if task.get("evidence"):
        lines.append("最近证据：")
        for item in task["evidence"][-8:]:
            lines.append("- [%s] %s%s" % (item.get("kind") or "note", item.get("title") or "", (" · " + item.get("ref")) if item.get("ref") else ""))
    if task.get("last_rollback"):
        rb = task.get("last_rollback") or {}
        lines.append("最近回滚：%s %s%s" % (rb.get("recovery") or "", rb.get("title") or "", (" · #" + rb.get("checkpoint")) if rb.get("checkpoint") else ""))
    if task.get("recovery"):
        lines.append("恢复点：")
        for item in recovery_list(task, 5):
            ref = (" · #" + item.get("checkpoint")) if item.get("checkpoint") else ""
            lines.append("- %s %s%s" % (item.get("id"), item.get("title") or "", ref))
    retry_rows = [x for x in (task.get("steps") or []) if int(x.get("attempts") or 0)]
    if retry_rows:
        lines.append("重试：")
        for step in retry_rows[-5:]:
            lines.append("- %s：%d 次%s" % (step.get("text") or "", int(step.get("attempts") or 0), (" · " + str(step.get("last_error") or "")[:160]) if step.get("last_error") else ""))
    if task.get("risks"):
        lines.append("风险：")
        for item in task["risks"][-5:]:
            lines.append("- " + (item.get("text") or ""))
    lines.append("进度：步骤 %d/%d，验收 %d/%d，证据 %d" % (s["steps_done"], s["steps"], s["acceptance_passed"], s["acceptance"], s["evidence"]))
    return "\n".join(lines)


def prompt_block(task):
    if not task:
        return ""
    s = stats(task)
    lines = ["【当前任务】%s（%s）" % (task.get("title") or "未命名", task.get("status") or "active")]
    if task.get("goal"):
        lines.append("目标：" + _clip(task["goal"], 600))
    if s["steps"]:
        lines.append("步骤：%d/%d 完成，%d 进行中，%d 阻塞" % (s["steps_done"], s["steps"], s["steps_doing"], s["steps_blocked"]))
    if s["acceptance"]:
        lines.append("验收：%d/%d 通过" % (s["acceptance_passed"], s["acceptance"]))
    ver = _verification(task)
    if ver:
        mark = "需重跑" if ver.get("stale") else ("通过" if ver.get("ok") else "未通过")
        lines.append("最近校验：%s" % mark)
    if task.get("last_rollback"):
        rb = task.get("last_rollback") or {}
        lines.append("最近回滚：%s %s" % (rb.get("recovery") or "", rb.get("title") or ""))
    point = resume_point(task)
    if point:
        lines.append("最近恢复点：%s %s%s" % (point.get("id") or "", point.get("title") or "", (" · checkpoint #" + point.get("checkpoint")) if point.get("checkpoint") else ""))
    retry_rows = [x for x in (task.get("steps") or []) if int(x.get("attempts") or 0)]
    if retry_rows:
        lines.append("已重试：" + "；".join("%s ×%d" % (x.get("text") or "", int(x.get("attempts") or 0)) for x in retry_rows[-3:]))
    if task.get("status") in ("paused", "blocked"):
        lines.append("任务当前不可继续自动完成，先看恢复点/失败原因，或等用户确认后再继续。")
    left = [x.get("text") for x in (task.get("steps") or []) if x.get("status") not in ("done", "skipped")][:3]
    if left:
        lines.append("下一步：" + "；".join(left))
    lines.append("没有证据和验收通过时，不要把任务说成完成。")
    if _verification_block(task):
        lines.append("完成门禁：" + _verification_block(task))
    return "\n".join(lines)


def delete(store=None, task_id=""):
    return (store or Store()).delete(task_id)
