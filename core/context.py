import os

from .config import ROOT, ensure_dirs

DIGEST_DIR = os.path.join(ROOT, "sessions")
DIGEST_PROMPT = "把下面这段较早的对话压缩成一段中文摘要，供后续接着干活用。保留：用户的目标与要求、已确认的决定、已完成的动作与结果、还没解决的问题、关键路径与数据。丢掉寒暄与重复，用自己的话概括，不要照抄原句。300 字内，直接给摘要，不要开场白。"
DEFAULT_BUDGET = 26000
KEEP_TAIL = 6


def chars(messages):
    return sum(len(str(m.get("content") or "")) for m in (messages or []))


def tokens(n_chars):
    return int(round((n_chars or 0) / 1.7))


def budget(cfg):
    try:
        return cfg.get_int("context_budget", DEFAULT_BUDGET, 4000, 400000)
    except Exception:
        return DEFAULT_BUDGET


def fold(history, keep=KEEP_TAIL):
    hist = list(history or [])
    if len(hist) <= keep:
        return [], hist
    cut = len(hist) - keep
    while cut < len(hist) and hist[cut].get("role") != "user":
        cut += 1
    if cut >= len(hist):
        cut = max(1, len(hist) - keep)
    return hist[:cut], hist[cut:]


def dedupe(messages):
    out = []
    for m in messages or []:
        if out:
            prev = out[-1]
            if prev.get("role") == m.get("role") and str(prev.get("content") or "")[:80] == str(m.get("content") or "")[:80]:
                continue
        out.append(m)
    return out


def fit(messages, limit):
    msgs = list(messages or [])
    total = chars(msgs)
    dropped = 0
    while msgs and total > limit and msgs[0].get("role") != "system":
        total -= len(str(msgs[0].get("content") or ""))
        msgs.pop(0)
        dropped += 1
    return msgs, dropped


def needs(history, cfg, session_chars=0):
    return (chars(history) + int(session_chars or 0)) > budget(cfg)


def digest_path(sid):
    if not sid:
        return ""
    ensure_dirs()
    try:
        os.makedirs(DIGEST_DIR, exist_ok=True)
    except Exception:
        pass
    return os.path.join(DIGEST_DIR, "%s.digest.txt" % sid)


def load_digest(sid):
    p = digest_path(sid)
    if not p or not os.path.isfile(p):
        return ""
    try:
        with open(p, "r", encoding="utf-8") as f:
            return f.read().strip()
    except Exception:
        return ""


def save_digest(sid, text):
    p = digest_path(sid)
    if not p:
        return False
    try:
        with open(p, "w", encoding="utf-8") as f:
            f.write((text or "").strip())
        return True
    except Exception:
        return False


def clear_digest(sid):
    p = digest_path(sid)
    if p and os.path.isfile(p):
        try:
            os.remove(p)
        except Exception:
            pass


def summary_messages(older, prev=""):
    body = []
    for m in older:
        role = "用户" if m.get("role") == "user" else "AI"
        body.append("%s：%s" % (role, str(m.get("content") or "")[:1500]))
    text = "\n".join(body)[-12000:]
    head = ("已有的旧摘要（合并进来）：\n%s\n\n" % prev[:2000]) if prev else ""
    return [
        {"role": "system", "content": "你会压缩对话，输出简短中文摘要，不用工具。"},
        {"role": "user", "content": DIGEST_PROMPT + "\n\n" + head + text},
    ]


def block(digest, folded_count=0):
    if not digest:
        return ""
    head = "【更早对话摘要"
    if folded_count:
        head += "，已折叠 %d 条消息" % folded_count
    head += "】"
    return head + "\n" + digest.strip()
