import time

from .logs import LOG
from .providers import ProviderError, short_err


class Cancel(object):
    def __init__(self):
        self.flag = False

    def set(self):
        self.flag = True

    def is_set(self):
        return self.flag


class Limiter(object):
    def __init__(self, interval=0.0):
        self.interval = max(0.0, float(interval or 0.0))
        self.last = 0.0

    def wait(self, cancel=None):
        if self.interval <= 0:
            return 0.0
        need = self.interval - (time.time() - self.last)
        slept = 0.0
        while need > 0:
            if cancel is not None and cancel.is_set():
                break
            step = min(0.2, need)
            time.sleep(step)
            slept += step
            need -= step
        return slept

    def mark(self):
        self.last = time.time()


SHARED_LIMITER = Limiter(0.0)


class Runner(object):
    def __init__(self, cfg):
        self.cfg = cfg
        try:
            SHARED_LIMITER.interval = max(0.0, float(cfg.get("min_interval") or 0.0))
        except Exception:
            SHARED_LIMITER.interval = 0.0
        self.limiter = SHARED_LIMITER
        self.usage = {"calls": 0, "fails": 0, "retries": 0, "prompt_chars": 0, "reply_chars": 0, "seconds": 0.0}

    def call(self, provider, messages, on_delta=None, cancel=None, on_retry=None, opts=None):
        conf = opts or self.cfg
        retries = conf.get_int("retries", 2, 0, 6)
        attempt = 0
        last = None
        while attempt <= retries:
            if cancel is not None and cancel.is_set():
                raise ProviderError("已取消", 0, False)
            self.limiter.wait(cancel)
            self.limiter.mark()
            t0 = time.time()
            try:
                res = provider.chat(messages, opts or self.cfg, on_delta=on_delta, cancel=cancel)
                self.usage["calls"] += 1
                self.usage["seconds"] += time.time() - t0
                self.usage["prompt_chars"] += sum(len(m.get("content") or "") for m in messages)
                self.usage["reply_chars"] += len(res.text or "")
                if not (res.text or "").strip():
                    raise ProviderError("空回复", 0, True, "模型没产出内容")
                return res
            except ProviderError as e:
                last = e
                self.usage["fails"] += 1
                LOG.warn("runner", "第 %d 次失败 %s" % (attempt + 1, str(e)))
                if not e.retryable or attempt >= retries:
                    break
                wait = min(20.0, 1.6 * (2 ** attempt))
                if e.status == 429:
                    wait = min(45.0, 6.0 * (2 ** attempt))
                if on_retry is not None:
                    on_retry(attempt + 1, str(e), wait)
                attempt += 1
                self.usage["retries"] += 1
                t1 = time.time()
                while time.time() - t1 < wait:
                    if cancel is not None and cancel.is_set():
                        raise ProviderError("已取消", 0, False)
                    time.sleep(0.1)
            except Exception as e:
                last = ProviderError(short_err(e), 0, True)
                self.usage["fails"] += 1
                if attempt >= retries:
                    break
                attempt += 1
                self.usage["retries"] += 1
                time.sleep(min(10.0, 1.2 * (2 ** attempt)))
        raise last or ProviderError("未知错误", 0, False)


def trim_messages(messages, max_chars):
    messages = list(messages or [])
    total = sum(len(str(m.get("content") or "")) for m in messages)
    if total <= max_chars:
        return messages, False
    keep = []
    idx = 0
    while idx < len(messages) and messages[idx].get("role") == "system" and idx < 4:
        keep.append(messages[idx])
        idx += 1
    body = messages[idx:]
    total = sum(len(str(m.get("content") or "")) for m in keep) + sum(len(str(m.get("content") or "")) for m in body)
    dropped = 0
    while body and total > max_chars:
        gone = body.pop(0)
        total -= len(str(gone.get("content") or ""))
        dropped += 1
    if not dropped:
        return messages, False
    note = {"role": "system", "content": "【上下文已裁剪：更早的 %d 条对话被移除，可用 /compact 先压成摘要】" % dropped}
    return keep + [note] + body, True


def limit_text(text, max_chars):
    text = text or ""
    if len(text) <= max_chars:
        return text, False
    return text[:max_chars] + "\n\n【内容过长已截断，原始长度 %d 字符】" % len(text), True
