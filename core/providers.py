import hashlib
import hmac
import json
import random
import secrets
import threading
import time

import requests

from . import proofwork
from .logs import LOG

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0 Safari/537.36"
POLL_BASE = "https://text.pollinations.ai/openai"
POLL_MODELS = "https://text.pollinations.ai/models"


class ProviderError(Exception):
    def __init__(self, msg, status=0, retryable=True, hint=""):
        Exception.__init__(self, msg)
        self.msg = msg
        self.status = status
        self.retryable = retryable
        self.hint = hint

    def __str__(self):
        base = self.msg if not self.status else "%s (HTTP %s)" % (self.msg, self.status)
        if self.hint:
            base += " | " + self.hint
        return base


def short_err(e):
    if isinstance(e, ProviderError):
        return str(e)
    if isinstance(e, requests.exceptions.ConnectTimeout):
        return "连接超时"
    if isinstance(e, requests.exceptions.ReadTimeout):
        return "读取超时"
    if isinstance(e, requests.exceptions.SSLError):
        return "TLS 握手失败"
    if isinstance(e, requests.exceptions.ConnectionError):
        return "连接被重置或不可达"
    return ("%s: %s" % (type(e).__name__, e))[:200]


def make_session(cfg, stream=False):
    s = requests.Session()
    s.headers.update({"User-Agent": UA, "Accept": "application/json"})
    if stream:
        s.headers["Accept"] = "text/event-stream"
    proxy = (cfg.get("proxy") or "").strip()
    if proxy:
        if "://" not in proxy:
            proxy = "http://" + proxy
        s.proxies = {"http": proxy, "https": proxy}
    return s


def timeouts(cfg):
    try:
        c = float(cfg.get("timeout_connect") or 15)
    except Exception:
        c = 15.0
    try:
        r = float(cfg.get("timeout_read") or 180)
    except Exception:
        r = 180.0
    return (max(5.0, c), max(20.0, r))


def get_path(obj, path, default=None):
    if not path:
        return default
    cur = obj
    for part in str(path).split("."):
        if part == "":
            continue
        if isinstance(cur, list):
            try:
                cur = cur[int(part)]
            except Exception:
                return default
        elif isinstance(cur, dict):
            if part not in cur:
                return default
            cur = cur[part]
        else:
            return default
    return cur


def classify(status, text):
    text = (text or "")[:400]
    if status == 429:
        return ProviderError("请求过于频繁", status, True, "稍等几秒自动重试")
    if status in (401, 403):
        return ProviderError("无权限或密钥无效", status, False, "检查 key / Cookie / 站点是否要求登录")
    if status == 402:
        return ProviderError("该线路需要付费", status, False, "换线路或换模型")
    if status >= 500:
        return ProviderError("服务端错误", status, True, "可重试")
    return ProviderError("请求失败：%s" % text, status, False)


def sse_chunks(resp, cancel=None, text_path="choices.0.delta.content", on_raw=None):
    buf = ""
    for raw in resp.iter_content(chunk_size=1024):
        if cancel is not None and cancel.is_set():
            break
        if not raw:
            continue
        buf += raw.decode("utf-8", errors="ignore")
        while "\n" in buf:
            line, buf = buf.split("\n", 1)
            line = line.strip()
            if not line or line.startswith(":"):
                continue
            if not line.startswith("data:"):
                if on_raw is not None:
                    on_raw(line)
                continue
            data = line[5:].strip()
            if data in ("[DONE]", "DONE"):
                return
            try:
                obj = json.loads(data)
            except Exception:
                if on_raw is not None:
                    on_raw(data)
                continue
            piece = get_path(obj, text_path)
            if piece:
                yield piece


class ChatResult(object):
    def __init__(self, text="", usage=None, latency=0.0, raw=None, provider="", model=""):
        self.text = text
        self.usage = usage or {}
        self.latency = latency
        self.raw = raw
        self.provider = provider
        self.model = model


class BaseProvider(object):
    key = ""
    name = ""
    kind = ""
    notes = ""

    def chat(self, messages, cfg, on_delta=None, cancel=None):
        raise NotImplementedError

    def info(self):
        return {"key": self.key, "name": self.name, "kind": self.kind, "notes": self.notes}


class OpenAICompatible(BaseProvider):
    kind = "openai"

    def __init__(self, key, name, base_url, api_key="", default_model="", extra_headers=None, notes=""):
        self.key = key
        self.name = name
        self.base_url = (base_url or "").rstrip("/")
        self.api_key = api_key or ""
        self.default_model = default_model
        self.extra_headers = extra_headers or {}
        self.notes = notes

    def _url(self):
        base = self.base_url
        if base.endswith("/chat/completions"):
            return base
        return base + "/chat/completions"

    def chat(self, messages, cfg, on_delta=None, cancel=None):
        model = (cfg.get("model") or self.default_model or "").strip() or self.default_model
        payload = {"model": model, "messages": messages, "temperature": float(cfg.get("temperature") or 0.6), "stream": bool(cfg.get("stream", True))}
        if cfg.get("max_tokens"):
            payload["max_tokens"] = int(cfg.get("max_tokens"))
        headers = dict(self.extra_headers)
        headers["Content-Type"] = "application/json"
        if self.api_key:
            headers["Authorization"] = "Bearer " + self.api_key
        s = make_session(cfg, stream=payload["stream"])
        t0 = time.time()
        try:
            resp = s.post(self._url(), data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), headers=headers, timeout=timeouts(cfg), stream=payload["stream"])
        except Exception as e:
            raise ProviderError(short_err(e), 0, True)
        if resp.status_code != 200:
            body = ""
            try:
                body = resp.text
            except Exception:
                pass
            raise classify(resp.status_code, body)
        if not payload["stream"]:
            try:
                obj = resp.json()
            except Exception:
                raise ProviderError("返回不是 JSON", 200, True)
            text = get_path(obj, "choices.0.message.content", "") or ""
            return ChatResult(text=text, usage=obj.get("usage") or {}, latency=time.time() - t0, raw=obj, provider=self.key, model=model)
        parts = []
        for piece in sse_chunks(resp, cancel=cancel):
            parts.append(piece)
            if on_delta is not None:
                on_delta(piece)
        return ChatResult(text="".join(parts).strip(), latency=time.time() - t0, provider=self.key, model=model)


class Pollinations(OpenAICompatible):
    def __init__(self):
        OpenAICompatible.__init__(self, "pollinations", "Pollinations 免登录", POLL_BASE, "", "openai-fast", notes="免费免登录，匿名档模型有限，偶发 502 会自动重试")

    def models(self, cfg):
        try:
            s = make_session(cfg)
            r = s.get(POLL_MODELS, timeout=timeouts(cfg))
            if r.status_code == 200:
                out = []
                for m in r.json():
                    if isinstance(m, dict):
                        out.append({"name": m.get("name"), "tier": m.get("tier"), "vision": "image" in (m.get("input_modalities") or [])})
                return out
        except Exception as e:
            LOG.warn("provider", "取模型列表失败 %s" % short_err(e))
        return []


class WebInject(BaseProvider):
    kind = "inject"

    def __init__(self, spec):
        self.spec = dict(spec or {})
        self.key = "inject"
        self.name = self.spec.get("name") or "网页注入"
        self.notes = "把输入按页面同款请求注入站点，页面本身不用打开"

    def _headers(self):
        h = dict(self.spec.get("headers") or {})
        h.setdefault("Content-Type", "application/json")
        cookie = (self.spec.get("cookie") or "").strip()
        if cookie:
            h["Cookie"] = cookie
        return h

    def _body(self, messages, cfg):
        model = (cfg.get("model") or "").strip()
        tpl = (self.spec.get("body_template") or "").strip()
        prompt = "\n".join(("%s: %s" % (m.get("role"), m.get("content"))) for m in messages)
        if tpl:
            body = tpl.replace("{{model}}", model).replace("{{prompt}}", json.dumps(prompt, ensure_ascii=False)[1:-1])
            body = body.replace("{{messages}}", json.dumps(messages, ensure_ascii=False))
            return body.encode("utf-8")
        payload = {"messages": messages, "stream": bool(cfg.get("stream", True))}
        if model:
            payload["model"] = model
        return json.dumps(payload, ensure_ascii=False).encode("utf-8")

    def chat(self, messages, cfg, on_delta=None, cancel=None):
        base = (self.spec.get("base_url") or "").strip().rstrip("/")
        path = (self.spec.get("chat_path") or "").strip()
        if not base or not path:
            raise ProviderError("网页注入还没配置", 0, False, "设置 → 网页注入：填 base_url 与 chat_path")
        url = base + (path if path.startswith("/") else "/" + path)
        method = (self.spec.get("method") or "POST").upper()
        mode = (self.spec.get("stream_mode") or "sse").lower()
        tpath = self.spec.get("text_path") or "choices.0.delta.content"
        fpath = self.spec.get("final_text_path") or "choices.0.message.content"
        s = make_session(cfg, stream=(mode == "sse"))
        t0 = time.time()
        try:
            resp = s.request(method, url, data=self._body(messages, cfg), headers=self._headers(), timeout=timeouts(cfg), stream=(mode == "sse"))
        except Exception as e:
            raise ProviderError(short_err(e), 0, True)
        if resp.status_code != 200:
            body = ""
            try:
                body = resp.text
            except Exception:
                pass
            raise classify(resp.status_code, body)
        if mode == "sse":
            parts = []
            for piece in sse_chunks(resp, cancel=cancel, text_path=tpath):
                parts.append(piece)
                if on_delta is not None:
                    on_delta(piece)
            return ChatResult(text="".join(parts).strip(), latency=time.time() - t0, provider=self.key, model=(cfg.get("model") or ""))
        try:
            obj = resp.json()
        except Exception:
            return ChatResult(text=(resp.text or "").strip(), latency=time.time() - t0, provider=self.key)
        text = get_path(obj, fpath) or get_path(obj, tpath) or ""
        if not text:
            for cand in ("text", "answer", "content", "data.text", "data.answer", "message.content"):
                text = get_path(obj, cand) or ""
                if text:
                    break
        return ChatResult(text=str(text).strip(), latency=time.time() - t0, raw=obj, provider=self.key)


AGENT123_BASE = "https://ai.codenews.cc"
AGENT123_HOME = "https://agent123.codenews.cc"
AGENT123_APP_KEY = "77ba2998ab14a175"
AGENT123_APP_SECRET = "77BA2998AB14A175"
AGENT123_TOKEN = {"value": "", "at": 0.0}
AGENT123_LOCK = threading.Lock()
AGENT123_RAND = random.SystemRandom()


class Codenews(BaseProvider):
    kind = "codenews"

    def __init__(self, model="auto", key="agent123", name="Agent123 免登录"):
        self.key = key
        self.name = name
        self.model = model or "auto"
        self.notes = "游客 token 直连 Agent123 聚合接口，auto 模型自动分配；回复走 OpenAI 风格 SSE"

    def _token(self, cfg, force=False):
        with AGENT123_LOCK:
            if not force and AGENT123_TOKEN["value"] and time.time() - AGENT123_TOKEN["at"] < 1200:
                return AGENT123_TOKEN["value"]
            s = make_session(cfg)
            body = {"timestamp": time.strftime("%Y-%m-%dT%H:%M:%S.000Z", time.gmtime())}
            try:
                r = s.post(AGENT123_BASE + "/api/datasets/auth/guest", data=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers={"Content-Type": "application/json"}, timeout=timeouts(cfg))
            except Exception as e:
                raise ProviderError(short_err(e), 0, True, "Agent123 游客 token 获取失败")
            if r.status_code != 200:
                body_text = ""
                try:
                    body_text = r.text
                except Exception:
                    pass
                raise classify(r.status_code, body_text)
            try:
                token = (r.json() or {}).get("token") or ""
            except Exception:
                token = ""
            if not token:
                raise ProviderError("Agent123 没返回游客 token", 200, True, "站点接口可能改版")
            AGENT123_TOKEN["value"] = token
            AGENT123_TOKEN["at"] = time.time()
            return token

    def _signed(self, body, ts=None, nonce=None):
        stamp = str(ts or int(time.time() * 1000))
        rnd = nonce or ("".join(AGENT123_RAND.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(12)) + "".join(AGENT123_RAND.choice("abcdefghijklmnopqrstuvwxyz0123456789") for _ in range(12)))
        params = dict(body)
        params["appKey"] = AGENT123_APP_KEY
        params["timestamp"] = stamp
        params["nonce"] = rnd
        raw = "&".join("%s=%s" % (k, params[k]) for k in sorted(params) if k != "sign" and params[k] is not None) + AGENT123_APP_SECRET
        sig = hmac.new(AGENT123_APP_SECRET.encode("utf-8"), raw.encode("utf-8"), hashlib.sha256).hexdigest().upper()
        return {"X-App-Key": AGENT123_APP_KEY, "X-Timestamp": stamp, "X-Nonce": rnd, "X-Signature": sig}

    def _prompt(self, messages):
        rows = []
        labels = {"system": "系统", "user": "用户", "assistant": "助手", "tool": "工具"}
        for m in messages or []:
            role = str(m.get("role") or "user")
            text = str(m.get("content") or "")
            if text:
                rows.append("%s：%s" % (labels.get(role, role), text))
        return "\n\n".join(rows)

    def _pre(self, s, token, question, model, cfg):
        headers = {"Authorization": "Bearer " + token, "Content-Type": "application/json", "Origin": AGENT123_HOME, "Referer": AGENT123_HOME + "/"}
        body = {"conversation_id": "", "dataset_id": "", "question": question, "model": model, "selected_mode": "chat"}
        try:
            r = s.post(AGENT123_BASE + "/api/datasets/v1/datasets/chat/pre", data=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers=headers, timeout=timeouts(cfg))
        except Exception as e:
            raise ProviderError(short_err(e), 0, True, "Agent123 会话初始化失败")
        if "text/event-stream" in (getattr(r, "headers", {}) or {}).get("content-type", ""):
            try:
                r.close()
            except Exception:
                pass
            raise ProviderError("Agent123 已改版：/chat/pre 直接回流式噪声，不下发会话 id", 200, True, "改用 nokeep / chagpt.ai / gpt.me")
        if r.status_code == 401:
            raise ProviderError("Agent123 游客 token 失效", 401, True, "自动刷新 token")
        if r.status_code != 200:
            body_text = ""
            try:
                body_text = r.text
            except Exception:
                pass
            raise classify(r.status_code, body_text)
        try:
            data = (r.json() or {}).get("data") or {}
        except Exception:
            data = {}
        if not data.get("conversation_id"):
            raise ProviderError("Agent123 没返回会话 id", 200, True, "站点接口可能改版")
        return data

    def chat(self, messages, cfg, on_delta=None, cancel=None):
        question = self._prompt(messages)
        model = (cfg.get("model") or self.model or "auto").strip() or "auto"
        last = None
        for attempt in range(2):
            try:
                token = self._token(cfg, force=attempt > 0)
                s = make_session(cfg, stream=True)
                data = self._pre(s, token, question, model, cfg)
                body = {
                    "conversation_id": data.get("conversation_id") or "",
                    "dataset_id": "",
                    "question": question,
                    "model": model,
                    "selected_mode": "chat",
                    "doc_id": data.get("doc_id") or "",
                }
                headers = self._signed(body)
                headers["Authorization"] = "Bearer " + token
                headers["Origin"] = AGENT123_HOME
                headers["Referer"] = AGENT123_HOME + "/"
                t0 = time.time()
                try:
                    resp = s.post(AGENT123_BASE + "/api/datasets/v1/datasets/chat/completions", data=json.dumps(body, ensure_ascii=False).encode("utf-8"), headers=headers, timeout=timeouts(cfg), stream=True)
                except Exception as e:
                    raise ProviderError(short_err(e), 0, True, "Agent123 对话请求失败")
                if resp.status_code == 401 and attempt == 0:
                    with AGENT123_LOCK:
                        AGENT123_TOKEN["value"] = ""
                        AGENT123_TOKEN["at"] = 0.0
                    continue
                if resp.status_code != 200:
                    body_text = ""
                    try:
                        body_text = resp.text
                    except Exception:
                        pass
                    raise classify(resp.status_code, body_text)
                parts = []
                for piece in sse_chunks(resp, cancel=cancel, text_path="choices.0.delta.content"):
                    parts.append(piece)
                    if on_delta is not None:
                        on_delta(piece)
                text = "".join(parts).strip()
                if not text:
                    raise ProviderError("Agent123 空回复", 200, True, "可能额度用完或接口改版")
                return ChatResult(text=text, latency=time.time() - t0, provider=self.key, model=model)
            except ProviderError as e:
                last = e
                if e.status == 401 and attempt == 0:
                    with AGENT123_LOCK:
                        AGENT123_TOKEN["value"] = ""
                        AGENT123_TOKEN["at"] = 0.0
                    continue
                raise
        raise last or ProviderError("Agent123 请求失败", 0, True)


NOKEEP_BASE = "https://nokeep.ai"
NOKEEP_CHAT = NOKEEP_BASE + "/api/chat"


class Nokeep(BaseProvider):
    kind = "nokeep"

    def __init__(self, model="auto", key="nokeep", name="nokeep 免登录"):
        self.key = key
        self.name = name
        self.model = model or "auto"
        self.visitor = secrets.token_hex(16)
        self.guard = None
        self.lock = threading.Lock()
        self.notes = "免登录；服务端用 PBKDF2 工作量证明校验浏览器，解出 x-freeguard 后直连 /api/chat，SSE 真回答"

    def _headers(self):
        h = {
            "Content-Type": "application/json",
            "Accept": "text/event-stream",
            "Origin": NOKEEP_BASE,
            "Referer": NOKEEP_BASE + "/chat",
            "User-Agent": UA,
            "x-nokeep-visitor": self.visitor,
        }
        with self.lock:
            guard = self.guard
            if guard and guard.get("until") and time.time() > float(guard["until"]):
                self.guard = None
                guard = None
        if guard:
            h["x-freeguard"] = guard["header"]
        return h

    def _fresh_header(self, challenge, cfg):
        proof = proofwork.solution(challenge, timeout=min(40.0, timeouts(cfg)[1]))
        if not proof:
            return None
        return {"header": proofwork.header(proof), "until": float((challenge.get("parameters") or {}).get("expiresAt") or 0)}

    def _payload(self, messages, cfg):
        payload = {"messages": messages}
        model = (cfg.get("model") or self.model or "").strip()
        if model and model.lower() != "auto":
            payload["model"] = model
        if cfg.get("max_tokens"):
            try:
                payload["max_tokens"] = int(cfg.get("max_tokens"))
            except Exception:
                pass
        return payload

    def _post(self, data, cfg):
        s = make_session(cfg, stream=True)
        try:
            resp = s.post(NOKEEP_CHAT, data=data, headers=self._headers(), timeout=timeouts(cfg), stream=True)
        except Exception as e:
            raise ProviderError(short_err(e), 0, True, "nokeep 对话请求失败")
        return resp

    def _challenge(self, resp):
        try:
            body = resp.json()
        except Exception:
            return None
        if str(body.get("error") or "") != "verify":
            return None
        return body.get("challenge") or None

    def _retry_with_proof(self, data, cfg, challenge):
        guard = self._fresh_header(challenge, cfg)
        if not guard:
            raise ProviderError("nokeep 工作量证明超时", 402, True, "重新请求会自动换新题")
        with self.lock:
            self.guard = guard
        return self._post(data, cfg)

    def _read(self, resp, on_delta=None, cancel=None):
        ctype = str(resp.headers.get("content-type") or "").lower()
        if "application/json" in ctype:
            try:
                obj = resp.json()
            except Exception:
                obj = {}
            text = get_path(obj, "choices.0.message.content") or get_path(obj, "choices.0.delta.content") or ""
            if text and on_delta is not None:
                on_delta(text)
            return str(text or "").strip(), obj
        parts = []
        for piece in sse_chunks(resp, cancel=cancel):
            parts.append(piece)
            if on_delta is not None:
                on_delta(piece)
        return "".join(parts).strip(), {}

    def chat(self, messages, cfg, on_delta=None, cancel=None):
        model = (cfg.get("model") or self.model or "auto").strip() or "auto"
        body = json.dumps(self._payload(messages, cfg), ensure_ascii=False).encode("utf-8")
        t0 = time.time()
        resp = self._post(body, cfg)
        if resp.status_code == 402:
            challenge = self._challenge(resp)
            resp.close()
            if not challenge:
                raise ProviderError("nokeep 要求浏览器校验，但没给题目", 402, True, "稍后重试")
            with self.lock:
                self.guard = None
            resp = self._retry_with_proof(body, cfg, challenge)
        if resp.status_code == 403:
            text = ""
            try:
                text = resp.text[:200]
            except Exception:
                pass
            resp.close()
            raise ProviderError("nokeep 拒绝这次请求", 403, False, text or "服务端只认它自己的客户端")
        if resp.status_code == 402:
            try:
                text = resp.text[:300]
            except Exception:
                text = ""
            resp.close()
            raise ProviderError("nokeep 免费额度或浏览器校验未通过", 402, False, text)
        if resp.status_code != 200:
            text = ""
            try:
                text = resp.text
            except Exception:
                pass
            code = resp.status_code
            resp.close()
            raise classify(code, text)
        text, raw = self._read(resp, on_delta=on_delta, cancel=cancel)
        if not text:
            raise ProviderError("nokeep 空回复", 200, True, "可重试，或换线路")
        return ChatResult(text=text, latency=time.time() - t0, raw=raw, provider=self.key, model=model)


def plain(cfg):
    data = getattr(cfg, "data", None)
    if isinstance(data, dict):
        return data
    return dict(cfg or {})


def build(cfg):
    c = plain(cfg)
    key = (c.get("provider") or "pollinations").lower()
    if key == "custom":
        cc = c.get("custom") or {}
        return OpenAICompatible("custom", "OpenAI 兼容自填", cc.get("base_url") or "", cc.get("key") or "", cc.get("model") or "")
    if key == "inject":
        return WebInject(c.get("inject") or {})
    if key in ("agent123", "codenews"):
        return Codenews((c.get("model") or "auto"), key, "Agent123 免登录")
    if key == "nokeep":
        return Nokeep((c.get("model") or "auto"), key, "nokeep 免登录")
    if key in ("gptme", "chagpt"):
        from . import engines
        p = engines.PRESETS[key]
        prov = WebInject(p["spec"])
        prov.key = key
        prov.name = p["label"]
        return prov
    return Pollinations()


def probe_openai(base_url, cfg, api_key="", models_path="/models"):
    base = (base_url or "").rstrip("/")
    out = {"ok": False, "models": [], "note": ""}
    if not base:
        out["note"] = "base_url 为空"
        return out
    s = make_session(cfg)
    headers = {}
    if api_key:
        headers["Authorization"] = "Bearer " + api_key
    try:
        r = s.get(base + models_path, headers=headers, timeout=timeouts(cfg))
    except Exception as e:
        out["note"] = short_err(e)
        return out
    out["status"] = r.status_code
    if r.status_code == 200:
        try:
            data = r.json()
            items = data.get("data") if isinstance(data, dict) else data
            for m in items or []:
                if isinstance(m, dict):
                    out["models"].append(m.get("id") or m.get("name"))
                elif isinstance(m, str):
                    out["models"].append(m)
            out["ok"] = bool(out["models"])
            out["note"] = "可用，模型 %d 个" % len(out["models"])
        except Exception:
            out["note"] = "返回不是 JSON"
    else:
        out["note"] = "HTTP %s" % r.status_code
    return out
