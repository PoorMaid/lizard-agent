import json
import os
import threading


APP_NAME = "LizardAgent"
ROOT = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), APP_NAME)
SESSION_DIR = os.path.join(ROOT, "sessions")
LOG_DIR = os.path.join(ROOT, "logs")
CFG_PATH = os.path.join(ROOT, "config.json")
MEM_PATH = os.path.join(ROOT, "memory.json")

DEFAULTS = {
    "provider": "pollinations",
    "model": "openai-fast",
    "temperature": 0.6,
    "max_tokens": 1400,
    "stream": True,
    "timeout_connect": 15,
    "timeout_read": 180,
    "retries": 2,
    "min_interval": 0.0,
    "max_steps": 8,
    "max_input_chars": 24000,
    "max_history": 30,
    "auto_approve": False,
    "allow_shell": True,
    "allow_write": True,
    "proxy": "",
    "window": "1280x800",
    "mode": "solo",
    "fleet": {
        "enabled": True,
        "max_workers": 3,
        "engines": {
            "chagpt": {"on": True, "model": ""},
            "gptme": {"on": True, "model": "gpt-6-1-terra"},
            "pollinations": {"on": True, "model": "openai-fast"},
        },
    },
    "voice": {"tts": "edge", "name": "zh-CN-XiaoxiaoNeural", "rate": 0, "auto_read": False},
    "asr": {"rms": 300, "window": 2.5},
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

    def set(self, key, value):
        with self.lock:
            self.data[key] = value

    def sub(self, key):
        with self.lock:
            v = self.data.get(key)
            if not isinstance(v, dict):
                v = {}
                self.data[key] = v
            return v


class Sessions(object):
    def __init__(self, root=SESSION_DIR):
        self.root = root
        ensure_dirs()
        self.lock = threading.RLock()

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
                out.append({"id": name[:-6], "title": title or name[:-6], "msgs": count, "mtime": mtime})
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
