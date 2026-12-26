import json
import os
import re
import threading
import time

from .config import ROOT
from .logs import LOG

PATH = os.path.join(ROOT, "schedule.json")

ONCE_RE = re.compile(r"(?:(\d{4})\s*[-/.]\s*)?(\d{1,2})\s*[-/.]\s*(\d{1,2})\s+(\d{1,2})\s*[:：]\s*(\d{2})")
TIME_RE = re.compile(r"(\d{1,2})\s*[:：]\s*(\d{2})")
EVERY_RE = re.compile(r"(\d+)\s*(分钟|分|小时|时|天|日|min|m|hour|h|day|d)(?![a-z])")
WEEK_RE = re.compile(r"(?:每\s*周|weekly|every\s*week)\s*([一二三四五六日天1-7]|mon|tue|wed|thu|fri|sat|sun)")

UNIT = {"分钟": 60, "分": 60, "min": 60, "m": 60, "小时": 3600, "时": 3600, "hour": 3600, "h": 3600, "天": 86400, "日": 86400, "day": 86400, "d": 86400}
WEEK = {"一": 0, "二": 1, "三": 2, "四": 3, "五": 4, "六": 5, "日": 6, "天": 6, "1": 0, "2": 1, "3": 2, "4": 3, "5": 4, "6": 5, "7": 6, "mon": 0, "tue": 1, "wed": 2, "thu": 3, "fri": 4, "sat": 5, "sun": 6}
WEEK_CN = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")


class SpecError(Exception):
    pass


def _ts(y, mo, d, h, m):
    try:
        ts = int(time.mktime((int(y), int(mo), int(d), int(h), int(m), 0, 0, 0, -1)))
    except Exception:
        raise SpecError("日期时间不合法")
    lt = time.localtime(ts)
    if (lt.tm_year, lt.tm_mon, lt.tm_mday, lt.tm_hour, lt.tm_min) != (int(y), int(mo), int(d), int(h), int(m)):
        raise SpecError("日期时间不存在")
    return ts


def _clock(h, m):
    h = int(h)
    m = int(m)
    if h < 0 or h > 23 or m < 0 or m > 59:
        raise SpecError("时间要写成 0-23 点、00-59 分")
    return h, m


def _add_days(y, mo, d, n):
    base = time.mktime((y, mo, d, 12, 0, 0, 0, 0, -1)) + n * 86400
    lt = time.localtime(base)
    return lt.tm_year, lt.tm_mon, lt.tm_mday


def parse_when(text, now=None):
    raw = (text or "").strip()
    if not raw:
        raise SpecError("时间没写")
    t = raw.lower().replace("：", ":")
    now = time.time() if now is None else now
    if re.search(r"once|一次|单次", t) or ONCE_RE.search(t):
        m = ONCE_RE.search(t)
        if not m:
            raise SpecError("一次性任务要写日期和时间，比如 2026-12-27 10:00")
        y, mo, d, hh, mm = m.groups()
        hh, mm = _clock(hh, mm)
        lt = time.localtime(now)
        year = int(y) if y else lt.tm_year
        ts = _ts(year, mo, d, hh, mm)
        if not y and ts <= now:
            ts = _ts(year + 1, mo, d, hh, mm)
        if ts <= now:
            raise SpecError("这个时间已经过去了")
        return {"kind": "once", "at": int(ts), "text": raw}
    hm = TIME_RE.search(t)
    if re.search(r"工作日|weekday|周一到周五|周一至周五", t):
        if not hm:
            raise SpecError("要写具体时间，比如 工作日 09:30")
        h, m = _clock(hm.group(1), hm.group(2))
        return {"kind": "weekdays", "h": h, "m": m, "text": raw}
    wm = WEEK_RE.search(t)
    if wm:
        if not hm:
            raise SpecError("要写具体时间，比如 每周一 09:30")
        h, m = _clock(hm.group(1), hm.group(2))
        return {"kind": "weekly", "weekday": WEEK[wm.group(1)], "h": h, "m": m, "text": raw}
    if re.search(r"每天|每日|天天|daily|every\s*day|everyday", t):
        if not hm:
            raise SpecError("要写具体时间，比如 每天 09:30")
        h, m = _clock(hm.group(1), hm.group(2))
        return {"kind": "daily", "h": h, "m": m, "text": raw}
    em = EVERY_RE.search(t)
    if em and re.search(r"每|every|each", t):
        n = int(em.group(1))
        sec = n * UNIT.get(em.group(2) or "m", 60)
        if sec < 60:
            raise SpecError("间隔至少 1 分钟")
        if sec > 86400 * 30:
            raise SpecError("间隔太大，最多 30 天")
        return {"kind": "every", "every": sec, "text": raw}
    if hm:
        h, m = _clock(hm.group(1), hm.group(2))
        return {"kind": "daily", "h": h, "m": m, "text": raw}
    raise SpecError("认不出这个时间。写法：每30分钟 / 每天 09:30 / 工作日 09:30 / 每周一 09:30 / 2026-12-27 10:00")


def next_at(spec, now=None):
    now = int(time.time() if now is None else now)
    kind = spec.get("kind")
    if kind == "every":
        return now + int(spec.get("every") or 0)
    if kind == "once":
        at = int(spec.get("at") or 0)
        return at if at > now else None
    if kind in ("daily", "weekdays", "weekly"):
        h = int(spec.get("h") or 0)
        m = int(spec.get("m") or 0)
        lt = time.localtime(now)
        for i in range(0, 10):
            y, mo, d = _add_days(lt.tm_year, lt.tm_mon, lt.tm_mday, i)
            ts = _ts(y, mo, d, h, m)
            if ts <= now:
                continue
            wd = time.localtime(ts).tm_wday
            if kind == "weekdays" and wd >= 5:
                continue
            if kind == "weekly" and wd != int(spec.get("weekday") if spec.get("weekday") is not None else 0):
                continue
            return ts
    return None


def describe(spec):
    kind = spec.get("kind")
    if kind == "every":
        sec = int(spec.get("every") or 0)
        if sec % 86400 == 0:
            return "每 %d 天" % (sec // 86400)
        if sec % 3600 == 0:
            return "每 %d 小时" % (sec // 3600)
        if sec % 60 == 0:
            return "每 %d 分钟" % (sec // 60)
        return "每 %d 秒" % sec
    if kind == "daily":
        return "每天 %02d:%02d" % (int(spec.get("h") or 0), int(spec.get("m") or 0))
    if kind == "weekdays":
        return "工作日 %02d:%02d" % (int(spec.get("h") or 0), int(spec.get("m") or 0))
    if kind == "weekly":
        wd = int(spec.get("weekday") if spec.get("weekday") is not None else 0)
        return "每%s %02d:%02d" % (WEEK_CN[wd % 7], int(spec.get("h") or 0), int(spec.get("m") or 0))
    if kind == "once":
        try:
            return "一次 " + time.strftime("%Y-%m-%d %H:%M", time.localtime(int(spec.get("at") or 0)))
        except Exception:
            return "一次"
    return "未定"


def fmt_ts(ts):
    if not ts:
        return "-"
    try:
        return time.strftime("%m-%d %H:%M", time.localtime(int(ts)))
    except Exception:
        return "-"


class Schedule(object):
    def __init__(self, path=PATH):
        self.path = path
        self.lock = threading.RLock()
        try:
            os.makedirs(os.path.dirname(self.path) or ".", exist_ok=True)
        except Exception:
            pass

    def _read(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
        except Exception:
            return []
        if not isinstance(raw, list):
            return []
        out = []
        for it in raw:
            if isinstance(it, dict) and it.get("id"):
                if not isinstance(it.get("spec"), dict):
                    continue
                out.append(it)
        return out

    def _write(self, items):
        tmp = self.path + ".tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(items, f, ensure_ascii=False, indent=1)
            os.replace(tmp, self.path)
            return True
        except Exception as e:
            LOG.warn("schedule", "写计划表失败：%s" % e)
            return False

    def all(self):
        with self.lock:
            items = self._read()

        def key(x):
            if x.get("enabled", True):
                return (0, x.get("next_run") or 0)
            return (1, x.get("next_run") or 0)

        items.sort(key=key)
        return items

    def get(self, ident):
        for it in self.all():
            if it.get("id") == ident:
                return it
        return None

    def add(self, title, when, prompt, mode="solo", session="", now=None):
        prompt = (prompt or "").strip()
        if not prompt:
            return None, "提示词不能为空"
        now = int(time.time() if now is None else now)
        try:
            spec = parse_when(when, now)
        except SpecError as e:
            return None, str(e)
        nxt = next_at(spec, now)
        if not nxt:
            return None, "算不出下次时间"
        mode = "fleet" if str(mode).lower() == "fleet" else "solo"
        title = (title or "").strip()[:40] or prompt.splitlines()[0][:30]
        with self.lock:
            items = self._read()
            if len(items) >= 50:
                return None, "最多 50 个定时任务，先删掉一些"
            item = {"id": os.urandom(4).hex(), "title": title, "when": (when or "").strip(), "spec": spec, "prompt": prompt, "mode": mode, "session": session or "", "enabled": True, "created": now, "runs": 0, "last_run": 0, "last_note": "", "next_run": nxt}
            items.append(item)
            self._write(items)
        return item, ""

    def update(self, ident, **fields):
        with self.lock:
            items = self._read()
            hit = None
            for it in items:
                if it.get("id") == ident:
                    hit = it
                    break
            if hit is None:
                return None
            if "when" in fields and fields["when"]:
                try:
                    spec = parse_when(fields["when"])
                except SpecError:
                    spec = None
                if spec:
                    hit["spec"] = spec
                    hit["when"] = fields["when"]
            for k in ("title", "prompt", "mode", "session", "enabled"):
                if k in fields and fields[k] is not None:
                    hit[k] = fields[k]
            if hit.get("enabled", True):
                hit["next_run"] = next_at(hit.get("spec") or {}, int(time.time()))
                if hit["next_run"] is None:
                    hit["enabled"] = False
            else:
                hit["next_run"] = None
            self._write(items)
            return hit

    def set_enabled(self, ident, on):
        with self.lock:
            items = self._read()
            for it in items:
                if it.get("id") != ident:
                    continue
                it["enabled"] = bool(on)
                if on:
                    nxt = next_at(it.get("spec") or {}, int(time.time()))
                    if nxt is None:
                        return None, "这个一次性任务的时间已经过了，改个时间再开"
                    it["next_run"] = nxt
                else:
                    it["next_run"] = None
                self._write(items)
                return it, ""
        return None, "没有这个任务"

    def remove(self, ident):
        with self.lock:
            items = self._read()
            keep = [x for x in items if x.get("id") != ident]
            if len(keep) == len(items):
                return False
            self._write(keep)
            return True

    def mark(self, ident, ok, note="", now=None):
        now = int(time.time() if now is None else now)
        with self.lock:
            items = self._read()
            hit = None
            for it in items:
                if it.get("id") == ident:
                    hit = it
                    break
            if hit is None:
                return None
            hit["last_run"] = now
            hit["last_note"] = ("✓ " if ok else "✗ ") + (note or "")[:400]
            hit["runs"] = int(hit.get("runs") or 0) + 1
            if (hit.get("spec") or {}).get("kind") == "once":
                hit["enabled"] = False
                hit["next_run"] = None
            elif hit.get("enabled", True):
                hit["next_run"] = next_at(hit.get("spec") or {}, now)
                if hit["next_run"] is None:
                    hit["enabled"] = False
            self._write(items)
            return hit

    def due(self, now=None):
        now = int(time.time() if now is None else now)
        out = []
        for it in self.all():
            if not it.get("enabled", True):
                continue
            nxt = it.get("next_run")
            if nxt and int(nxt) <= now:
                out.append(it)
        return out


class Scheduler(object):
    def __init__(self, store, run_fn, on_event=None, tick=10.0, enabled=None):
        self.store = store
        self.run_fn = run_fn
        self.on_event = on_event
        self.tick = max(2.0, float(tick))
        self.enabled = enabled
        self._stop = threading.Event()
        self.thread = None
        self.current = None

    def _emit(self, ev):
        if not self.on_event:
            return
        try:
            self.on_event(ev)
        except Exception:
            pass

    def start(self):
        if self.thread is not None and self.thread.is_alive():
            return False
        self._stop.clear()
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.name = "scheduler"
        self.thread.start()
        return True

    def stop(self, timeout=2.0):
        self._stop.set()
        if self.thread is not None:
            self.thread.join(timeout)
        self.thread = None

    def _loop(self):
        while not self._stop.wait(self.tick):
            try:
                if self.enabled is not None and not self.enabled():
                    continue
                items = self.store.due()
            except Exception as e:
                LOG.warn("schedule", "调度检查失败：%s" % e)
                continue
            for it in items:
                if self._stop.is_set():
                    break
                self.current = it.get("id")
                self._emit({"type": "due", "id": it.get("id"), "title": it.get("title")})
                try:
                    res = self.run_fn(it)
                except Exception as e:
                    LOG.err("schedule", "定时任务「%s」异常：%s" % (it.get("title"), e))
                    self.store.mark(it["id"], False, "执行异常：%s" % e)
                    self._emit({"type": "done", "id": it.get("id"), "ok": False, "note": str(e)[:200]})
                    self.current = None
                    continue
                if res is False:
                    self.store.update(it["id"], next_run=int(time.time()) + 120)
                    self._emit({"type": "defer", "id": it.get("id")})
                    self.current = None
                    continue
                if isinstance(res, dict):
                    ok = bool(res.get("ok"))
                    note = str(res.get("note") or "")
                else:
                    ok = True
                    note = ""
                updated = self.store.mark(it["id"], ok, note)
                self._emit({"type": "done", "id": it.get("id"), "ok": ok, "note": note, "next": (updated or {}).get("next_run")})
                self.current = None

    def status(self):
        return {"alive": bool(self.thread and self.thread.is_alive()), "current": self.current}
