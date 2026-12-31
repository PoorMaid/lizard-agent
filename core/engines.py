import time

from . import providers
from .logs import LOG

PRESETS = {
    "agent123": {
        "label": "Agent123 · 免登录聚合",
        "short": "agent123",
        "kind": "codenews",
        "model": "auto",
        "note": "2026-12-31 下午改版：/chat/pre 对 auto 返回流式噪声、不再下发 conversation_id，暂不可直连；默认已切 nokeep",
        "spec": {},
    },
    "nokeep": {
        "label": "nokeep · 免登录",
        "short": "nokeep",
        "kind": "nokeep",
        "model": "auto",
        "note": "实测 2026-12-31：服务端下发 PBKDF2 题，解出 x-freeguard 后 /api/chat 直接出 SSE，不再 403",
        "spec": {},
    },
    "chagpt": {
        "label": "chagpt.ai · Gemini 2.5 Flash-Lite",
        "short": "chagpt",
        "kind": "inject",
        "model": "",
        "note": "实测 2026-12-31：POST /api/chat 直接出 SSE 回答，无需登录，system 角色有效",
        "spec": {
            "name": "chagpt.ai",
            "base_url": "https://chagpt.ai",
            "chat_path": "/api/chat",
            "method": "POST",
            "headers": {
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "Origin": "https://chagpt.ai",
                "Referer": "https://chagpt.ai/zh",
            },
            "body_template": "",
            "stream_mode": "sse",
            "text_path": "choices.0.delta.content",
            "final_text_path": "choices.0.message.content",
            "cookie": "",
        },
    },
    "gptme": {
        "label": "gpt.me · DeepSeek V4.1 Flash",
        "short": "gptme",
        "kind": "inject",
        "model": "gpt-6-1-terra",
        "note": "实测 2026-12-31：POST /api/chat 需带 model=gpt-6-1-terra 或 gpt-6-luna，每轮 credits 递减",
        "spec": {
            "name": "gpt.me",
            "base_url": "https://gpt.me",
            "chat_path": "/api/chat",
            "method": "POST",
            "headers": {
                "Content-Type": "application/json",
                "Accept": "text/event-stream",
                "Origin": "https://gpt.me",
                "Referer": "https://gpt.me/",
            },
            "body_template": "",
            "stream_mode": "sse",
            "text_path": "choices.0.delta.content",
            "final_text_path": "choices.0.message.content",
            "cookie": "",
        },
    },
    "pollinations": {
        "label": "Pollinations · openai-fast",
        "short": "pollinations",
        "kind": "pollinations",
        "model": "openai-fast",
        "note": "免登录不限次，长提示词首调偶发数十秒排队",
        "spec": {},
    },
}

ORDER = ["nokeep", "chagpt", "gptme", "pollinations", "agent123"]


class Cfg:
    def __init__(self, base, overrides):
        self._base = base
        self._o = dict(overrides or {})

    def get(self, key, default=None):
        if key in self._o:
            return self._o[key]
        try:
            return self._base.get(key, default)
        except TypeError:
            return self._base.get(key)

    def get_int(self, key, default=0, lo=None, hi=None):
        try:
            v = int(self.get(key, default))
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
        if isinstance(v, str):
            return v.strip().lower() in ("1", "true", "yes", "on")
        return bool(v)

    def get_dict(self, key):
        v = self.get(key)
        return v if isinstance(v, dict) else {}

    def set(self, key, value):
        self._o[key] = value

    def save(self):
        try:
            self._base.save()
        except Exception:
            pass

    @property
    def data(self):
        try:
            d = dict(self._base.data)
        except Exception:
            d = dict(self._base)
        d.update(self._o)
        return d


def spec_of(eid):
    p = PRESETS.get(eid) or {}
    return dict(p.get("spec") or {})


def label_of(eid):
    p = PRESETS.get(eid) or {}
    return p.get("label") or eid


def default_model(eid):
    return (PRESETS.get(eid) or {}).get("model") or ""


def make(eid, cfg, model=None):
    p = PRESETS.get(eid)
    if not p:
        raise providers.ProviderError("未知引擎：%s" % eid, 0, False)
    m = (model if model is not None else default_model(eid)) or ""
    view = Cfg(cfg, {"model": m})
    if p["kind"] == "pollinations":
        return providers.Pollinations(), view
    if p["kind"] == "codenews":
        return providers.Codenews(m, eid, p["label"]), view
    if p["kind"] == "nokeep":
        return providers.Nokeep(m, eid, p["label"]), view
    return providers.WebInject(p["spec"]), view


def ping(eid, cfg, model=None, timeout=45, cancel=None):
    t0 = time.time()
    try:
        prov, view = make(eid, cfg, model)
        view._o["stream"] = False
        view._o["max_tokens"] = 40
        view._o["timeout_read"] = timeout
        res = prov.chat([{"role": "user", "content": "只回复两个字：在线"}], view, cancel=cancel)
        txt = (res.text or "").strip()
        return {"id": eid, "ok": bool(txt), "sec": round(time.time() - t0, 2), "text": txt[:60], "model": res.model or model or "", "err": "" if txt else "空回复"}
    except providers.ProviderError as e:
        return {"id": eid, "ok": False, "sec": round(time.time() - t0, 2), "text": "", "model": model or "", "err": str(e)[:160]}
    except Exception as e:
        return {"id": eid, "ok": False, "sec": round(time.time() - t0, 2), "text": "", "model": model or "", "err": ("%s: %s" % (type(e).__name__, e))[:160]}


def ping_all(cfg, on_one=None, cancel=None):
    out = []
    for eid in ORDER:
        r = ping(eid, cfg, cancel=cancel)
        out.append(r)
        LOG.info("engine", "体检 %s ok=%s %ss %s" % (eid, r["ok"], r["sec"], r["err"]))
        if on_one:
            on_one(r)
    return out


def chain(cfg, first=None):
    items = []
    fe = cfg.get("fleet") or {}
    engines = fe.get("engines") or {}
    for eid in ORDER:
        conf = engines.get(eid) or {}
        if conf.get("on", True):
            items.append({"id": eid, "model": conf.get("model") or default_model(eid)})
    if first:
        items.sort(key=lambda x: 0 if x["id"] == first else 1)
    return items
