import json
import os
import threading
import time


APP_NAME = "LizardAgent"
CONFIG_VERSION = 13
ROOT = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
SESSION_DIR = os.path.join(ROOT, "sessions")
LOG_DIR = os.path.join(ROOT, "logs")
CFG_PATH = os.path.join(ROOT, "config.json")
TITLES_PATH = os.path.join(ROOT, "titles.json")
MEM_PATH = os.path.join(ROOT, "memory.json")

DEFAULTS = {
    "config_version": CONFIG_VERSION,
    "provider": "nokeep",
    "model": "auto",
    "temperature": 0.6,
    "max_tokens": 2000,
    "stream": True,
    "timeout_connect": 15,
    "timeout_read": 180,
    "retries": 2,
    "min_interval": 0.0,
    "max_steps": 8,
    "task_auto_resume": False,
    "max_input_chars": 24000,
    "max_history": 30,
    "context_budget": 26000,
    "auto_failover": True,
    "auto_approve": False,
    "approve_mode": "",
    "plan_mode": False,
    "mcp_servers": [],
    "recipes": [],
    "verify": {"commands": [], "auto": False, "detect": True, "max_rounds": 3},
    "schedule": {"enabled": True},
    "plugins": {"dir": ""},
    "skills": {"dir": "", "seeded": False, "off": []},
    "rules": [],
    "hooks": {"enabled": True, "items": []},
    "checkpoints": {"enabled": True, "dir": "", "max": 30, "max_total_mb": 512},
    "update": {"auto_check": True, "last_check": 0},
    "hotkey": {"enabled": True, "key": "ctrl+alt+l"},
    "workdir": "",
    "allow_shell": True,
    "allow_write": True,
    "proxy": "",
    "window": "1280x800",
    "mode": "solo",
    "fleet": {
        "enabled": True,
        "max_workers": 4,
        "lead": "nokeep",
        "roles": True,
        "engines": {
            "agent123": {"on": False, "model": "auto"},
            "nokeep": {"on": True, "model": "auto"},
            "chagpt": {"on": True, "model": ""},
            "gptme": {"on": True, "model": "gpt-6-1-terra"},
            "pollinations": {"on": True, "model": "openai-fast"},
        },
    },
    "voice": {"tts": "edge", "name": "zh-CN-XiaoxiaoNeural", "rate": 0, "auto_read": False},
    "asr": {"rms": 300, "window": 2.5},
    "asr_rms": 300,
    "ui": {"max_lines": 3000, "log_keep": 1200},
    "custom": {"base_url": "", "key": "", "model": ""},
    "inject": {
        "name": "自定义网页注入",
        "base_url": "",
        "chat_path": "",
        "method": "POST",
        "headers": {"Content-Type": "application/json", "Accept": "text/event-stream"},
        "body_template": "",
        "stream_mode": "sse",
        "text_path": "choices.0.delta.content",
        "final_text_path": "choices.0.message.content",
        "cookie": "",
    },
}


def ensure_dirs():
    for d in (ROOT, SESSION_DIR, LOG_DIR):
        os.makedirs(d, exist_ok=True)


class Store(object):
    def __init__(self, path=CFG_PATH):
        self.path = path
        self.lock = threading.RLock()
        ensure_dirs()
        self.data = json.loads(json.dumps(DEFAULTS))
        self._load()
        self.migrate()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            for k, v in raw.items():
                if isinstance(v, dict) and isinstance(self.data.get(k), dict):
                    merged = dict(self.data[k])
                    merged.update(v)
                    self.data[k] = merged
                else:
                    self.data[k] = v
        except Exception:
            pass

    def save(self):
        with self.lock:
            tmp = self.path + ".tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(self.data, f, ensure_ascii=False, indent=2)
                os.replace(tmp, self.path)
            except Exception:
                pass

    def get(self, key, default=None):
        with self.lock:
            return self.data.get(key, default)

    def get_int(self, key, default=0, lo=None, hi=None):
        try:
            v = int(float(self.get(key, default)))
        except Exception:
            v = int(default)
        if lo is not None and v < lo:
            v = lo
        if hi is not None and v > hi:
            v = hi
        return v

    def get_float(self, key, default=0.0, lo=None, hi=None):
        try:
            v = float(self.get(key, default))
        except Exception:
            v = float(default)
        if lo is not None and v < lo:
            v = lo
        if hi is not None and v > hi:
            v = hi
        return v

    def get_bool(self, key, default=False):
        v = self.get(key, default)
        if isinstance(v, bool):
            return v
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "on")
        try:
            return bool(int(v))
        except Exception:
            return bool(v)

    def get_str(self, key, default=""):
        v = self.get(key, default)
        if v is None:
            return default
        return str(v)

    def get_dict(self, key):
        v = self.get(key)
        if isinstance(v, dict):
            return v
        v = {}
        self.set(key, v)
        return v

    def validate(self):
        issues = []
        limits = {
            "max_steps": (1, 30, 8),
            "max_input_chars": (2000, 200000, 24000),
            "max_history": (2, 200, 30),
            "context_budget": (4000, 400000, 26000),
            "max_tokens": (200, 8000, 1400),
            "retries": (0, 6, 2),
            "timeout_connect": (5, 120, 15),
            "timeout_read": (20, 600, 180),
        }
        for key, (lo, hi, dv) in limits.items():
            raw = self.get(key, dv)
            try:
                v = int(float(raw))
            except Exception:
                self.set(key, dv)
                issues.append("%s 不是数字，已恢复默认 %s" % (key, dv))
                continue
            if v < lo or v > hi:
                v2 = max(lo, min(hi, v))
                self.set(key, v2)
                issues.append("%s=%s 超出范围，已收敛到 %s" % (key, v, v2))
        raw_t = self.get("temperature", 0.6)
        try:
            float(raw_t)
        except Exception:
            self.set("temperature", 0.6)
            issues.append("temperature 不是数字，已恢复 0.6")
        temp = self.get_float("temperature", 0.6, 0.0, 2.0)
        self.set("temperature", round(temp, 2))
        if (self.get("provider") or "") not in ("agent123", "nokeep", "pollinations", "gptme", "chagpt", "custom", "inject"):
            self.set("provider", "nokeep")
            self.set("model", "auto")
            issues.append("未知线路，已回到 nokeep")
        am = (self.get("approve_mode") or "").lower()
        if am and am not in ("strict", "auto", "yolo"):
            self.set("approve_mode", "strict")
            issues.append("权限模式不认，已回到严格")
        if (self.get("mode") or "solo") not in ("solo", "fleet"):
            self.set("mode", "solo")
            issues.append("未知模式，已回到单脑")
        fe = self.get_dict("fleet")
        try:
            n = int(fe.get("max_workers") or 3)
        except Exception:
            n = 3
        fe["max_workers"] = max(1, min(6, n))
        try:
            from . import hotkey as _hotkey
            _hotkey.parse((self.get_dict("hotkey") or {}).get("key") or "ctrl+alt+l")
        except Exception:
            self.get_dict("hotkey")["key"] = "ctrl+alt+l"
            issues.append("全局热键写得不对，已回到 ctrl+alt+l")
        if issues:
            self.save()
        return issues

    def set(self, key, value):
        with self.lock:
            self.data[key] = value

    def migrate(self):
        ver = 0
        try:
            ver = int(self.get("config_version") or 0)
        except Exception:
            ver = 0
        if ver >= CONFIG_VERSION:
            return []
        changed = []
        if ver < 12:
            fe = self.get_dict("fleet")
            en = fe.get("engines")
            if not isinstance(en, dict):
                en = {}
                fe["engines"] = en
            if "nokeep" not in en:
                en["nokeep"] = {"on": True, "model": "auto"}
                changed.append("fleet.engines.nokeep")
            if not fe.get("lead"):
                fe["lead"] = "agent123"
                changed.append("fleet.lead")
            try:
                if int(fe.get("max_workers") or 0) < 5:
                    fe["max_workers"] = 5
                    changed.append("fleet.max_workers")
            except Exception:
                fe["max_workers"] = 5
                changed.append("fleet.max_workers")
        if ver < 11:
            if (self.get("provider") or "") == "pollinations" and (self.get("model") or "") == "openai-fast":
                self.data["provider"] = "agent123"
                self.data["model"] = "auto"
                changed.append("provider.agent123")
            fe = self.get_dict("fleet")
            en = fe.get("engines")
            if not isinstance(en, dict):
                en = {}
                fe["engines"] = en
            if "agent123" not in en:
                en["agent123"] = {"on": True, "model": "auto"}
                changed.append("fleet.engines.agent123")
        if ver < 13:
            if (self.get("provider") or "") == "agent123":
                self.data["provider"] = "nokeep"
                self.data["model"] = "auto"
                changed.append("provider.nokeep")
            fe = self.get_dict("fleet")
            if (fe.get("lead") or "") == "agent123" or not fe.get("lead"):
                fe["lead"] = "nokeep"
                changed.append("fleet.lead.nokeep")
            try:
                if int(fe.get("max_workers") or 0) > 4:
                    fe["max_workers"] = 4
                    changed.append("fleet.max_workers.4")
            except Exception:
                fe["max_workers"] = 4
                changed.append("fleet.max_workers.4")
            en = fe.get("engines")
            if not isinstance(en, dict):
                en = {}
                fe["engines"] = en
            a1 = en.get("agent123")
            if not isinstance(a1, dict):
                a1 = {"on": False, "model": "auto"}
                en["agent123"] = a1
                changed.append("fleet.engines.agent123")
            elif a1.get("on"):
                a1["on"] = False
                changed.append("fleet.engines.agent123.off")
        if ver < 8:
            hk = self.data.get("hooks")
            if isinstance(hk, list):
                self.data["hooks"] = {"enabled": True, "items": hk}
                changed.append("hooks")
        for key, val in DEFAULTS.items():
            if key not in self.data:
                self.data[key] = json.loads(json.dumps(val))
                changed.append(key)
            elif isinstance(val, dict) and isinstance(self.data.get(key), dict):
                for k2, v2 in val.items():
                    if k2 not in self.data[key]:
                        self.data[key][k2] = json.loads(json.dumps(v2))
                        changed.append("%s.%s" % (key, k2))
        self.data["config_version"] = CONFIG_VERSION
        self.save()
        return changed

    def sub(self, key):
        with self.lock:
            v = self.data.get(key)
            if not isinstance(v, dict):
                v = {}
                self.data[key] = v
            return v


class Sessions(object):
    def __init__(self, root=SESSION_DIR, titles=TITLES_PATH):
        self.root = root
        self.titles_path = titles
        ensure_dirs()
        try:
            os.makedirs(self.root, exist_ok=True)
        except Exception:
            pass
        self.lock = threading.RLock()
        self._titles = None

    def titles(self):
        with self.lock:
            if self._titles is None:
                try:
                    with open(self.titles_path, "r", encoding="utf-8") as f:
                        self._titles = json.load(f)
                except Exception:
                    self._titles = {}
            return self._titles

    def rename(self, sid, title):
        with self.lock:
            t = self.titles()
            t[sid] = (title or "").strip()[:40]
            tmp = self.titles_path + ".tmp"
            try:
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(t, f, ensure_ascii=False, indent=1)
                os.replace(tmp, self.titles_path)
            except Exception:
                pass
            self._titles = t

    def title_of(self, sid, fallback=""):
        return (self.titles().get(sid) or fallback or sid)

    def search(self, q, limit=80, role=""):
        q = (q or "").strip().lower()
        want = (role or "").strip().lower()
        items = self.list()
        if not q:
            return items[:limit]
        out = []
        for it in items:
            title = it.get("title") or ""
            title_hit = q in title.lower() and want in ("", "all", "title")
            snippet = title if title_hit else ""
            snippet_role = "title" if title_hit else ""
            hits = 1 if title_hit else 0
            body_hits = 0
            last_ts = it.get("mtime") or 0
            if want in ("", "all", "user", "assistant"):
                try:
                    with open(self.path(it["id"]), "r", encoding="utf-8") as f:
                        for line in f:
                            low = line.lower()
                            if q not in low:
                                continue
                            try:
                                rec = json.loads(line)
                            except Exception:
                                rec = {}
                            r = (rec.get("role") or "").strip().lower()
                            if want in ("user", "assistant") and r != want:
                                continue
                            text = (rec.get("text") or "").strip()
                            if not text:
                                text = line.strip()
                            pos = text.lower().find(q)
                            if pos < 0:
                                continue
                            body_hits += 1
                            try:
                                last_ts = max(last_ts, float(rec.get("ts") or 0))
                            except Exception:
                                pass
                            if body_hits == 1:
                                start = max(0, pos - 24)
                                snippet = text[start:start + 96].replace("\n", " ").strip()
                                snippet_role = r or "line"
                                if start:
                                    snippet = "…" + snippet
                except Exception:
                    pass
            hits += body_hits
            if hits:
                extra = dict(it)
                extra["snippet"] = snippet
                extra["snippet_role"] = snippet_role
                extra["hits"] = hits
                extra["last_ts"] = last_ts
                out.append(extra)
            if len(out) >= limit:
                break
        return out

    def export_md(self, sid, path):
        recs = self.load(sid)
        title = self.title_of(sid)
        lines = ["# %s" % title, "", "导出时间：%s" % time.strftime("%Y-%m-%d %H:%M"), ""]
        for r in recs:
            role = r.get("role")
            text = (r.get("text") or "").strip()
            if not text:
                continue
            if role == "user":
                lines.append("## 我")
            elif role == "assistant":
                lines.append("## 蜥蜴AI")
            else:
                lines.append("## %s" % role)
            lines.append("")
            lines.append(text)
            lines.append("")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))
        return path

    def path(self, sid):
        return os.path.join(self.root, sid + ".jsonl")

    def list(self):
        out = []
        try:
            for name in os.listdir(self.root):
                if not name.endswith(".jsonl"):
                    continue
                p = os.path.join(self.root, name)
                title = ""
                count = 0
                mtime = os.path.getmtime(p)
                with open(p, "r", encoding="utf-8") as f:
                    for line in f:
                        count += 1
                        if not title:
                            try:
                                rec = json.loads(line)
                            except Exception:
                                continue
                            if rec.get("role") == "user":
                                title = (rec.get("text") or "").strip().splitlines()[0][:40]
                sid = name[:-6]
                out.append({"id": sid, "title": self.title_of(sid, title or sid), "msgs": count, "mtime": mtime})
        except Exception:
            pass
        out.sort(key=lambda x: -x["mtime"])
        return out

    def load(self, sid):
        recs = []
        try:
            with open(self.path(sid), "r", encoding="utf-8") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        recs.append(json.loads(line))
                    except Exception:
                        continue
        except Exception:
            pass
        return recs

    def append(self, sid, rec):
        with self.lock:
            try:
                with open(self.path(sid), "a", encoding="utf-8") as f:
                    f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            except Exception:
                pass

    def rewrite(self, sid, recs):
        with self.lock:
            try:
                with open(self.path(sid), "w", encoding="utf-8") as f:
                    for rec in recs:
                        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            except Exception:
                pass

    def delete(self, sid):
        try:
            os.remove(self.path(sid))
        except Exception:
            pass

    def delete_record(self, sid, role, text):
        recs = self.load(sid)
        want = (text or "").strip()
        for i, r in enumerate(recs):
            if r.get("role") != role:
                continue
            if (r.get("text") or "").strip() == want:
                recs.pop(i)
                self.rewrite(sid, recs)
                return True
        return False
