import json
import os
import re
import threading
import time
import uuid

from .config import MEM_PATH, ensure_dirs

MAX_FACTS = 400
CORE_MAX = 1500
STOP = set(["的", "了", "和", "是", "在", "我", "你", "他", "她", "它", "们", "这", "那", "有", "就", "也", "都", "与", "及", "对", "把", "被", "从", "到", "过", "还", "又", "吗", "呢", "吧", "啊", "什么", "怎么", "一个", "不要", "可以", "能", "说", "想", "请", "帮", "让"])


def tokens(text):
    text = (text or "").lower()
    parts = re.findall(r"[a-z0-9_]{2,}|[\u4e00-\u9fff]{1,4}", text)
    return set(p for p in parts if p not in STOP)


def _keep_score(rec, now=None):
    now = now or time.time()
    age_days = max(0.0, (now - rec.get("ts", now)) / 86400.0)
    hits = int(rec.get("hits", 1) or 1)
    tagged = 1.6 if rec.get("tags") else 1.0
    asked = 1.8 if rec.get("source") in ("user", "agent") else 1.0
    fresh = 1.0 / (1.0 + age_days / 30.0)
    return (hits * 2.0 + 1.0) * tagged * asked * (0.5 + fresh)


class Memory(object):
    def __init__(self, path=MEM_PATH):
        ensure_dirs()
        self.path = path
        self.lock = threading.RLock()
        self.data = {"facts": [], "summaries": [], "core": {"text": "", "ts": 0}}
        self._load()

    def _load(self):
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                raw = json.load(f)
            if isinstance(raw.get("facts"), list):
                self.data["facts"] = raw["facts"]
            if isinstance(raw.get("summaries"), list):
                self.data["summaries"] = raw["summaries"]
            core = raw.get("core")
            if isinstance(core, dict):
                self.data["core"] = {"text": str(core.get("text") or ""), "ts": int(core.get("ts") or 0)}
            elif isinstance(core, str):
                self.data["core"] = {"text": core, "ts": int(time.time())}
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

    def add(self, text, tags=None, source="agent", kind="fact"):
        text = (text or "").strip()
        if not text:
            return None
        with self.lock:
            for f in self.data["facts"]:
                if f.get("text") == text:
                    f["hits"] = int(f.get("hits", 1)) + 1
                    f["ts"] = int(time.time())
                    self.save()
                    return f
            rec = {"id": uuid.uuid4().hex[:10], "text": text[:2000], "tags": list(tags or []), "source": source, "kind": kind, "ts": int(time.time()), "hits": 1}
            self.data["facts"].append(rec)
            if len(self.data["facts"]) > MAX_FACTS:
                self.data["facts"] = sorted(self.data["facts"], key=lambda x: -_keep_score(x))[:MAX_FACTS]
            self.save()
            return rec

    def core(self):
        with self.lock:
            return str(self.data.get("core", {}).get("text") or "")

    def core_set(self, text):
        with self.lock:
            text = (text or "").strip()
            if len(text) > CORE_MAX:
                text = text[-CORE_MAX:]
            self.data["core"] = {"text": text, "ts": int(time.time())}
            self.save()
            return len(text)

    def core_append(self, text):
        text = (text or "").strip()
        if not text:
            return self.core()
        old = self.core()
        merged = (old + ("\n" if old else "") + text).strip()
        self.core_set(merged)
        return self.core()

    def render_core(self):
        text = self.core()
        if not text:
            return ""
        return "【固定记忆·每轮都在】\n" + text

    def add_summary(self, text, session_id=""):
        text = (text or "").strip()
        if not text:
            return
        with self.lock:
            if self.data["summaries"] and self.data["summaries"][-1].get("text") == text[:1500]:
                return
            self.data["summaries"].append({"ts": int(time.time()), "session": session_id, "text": text[:1500]})
            self.data["summaries"] = self.data["summaries"][-80:]
            self.save()

    def all(self):
        with self.lock:
            return list(self.data["facts"])

    def remove(self, fid):
        with self.lock:
            self.data["facts"] = [f for f in self.data["facts"] if f.get("id") != fid]
            self.save()

    def update(self, fid, text, tags=None):
        text = (text or "").strip()[:2000]
        if not text:
            return None
        tags = [str(x)[:40] for x in (tags or []) if str(x).strip()][:12]
        with self.lock:
            for f in self.data["facts"]:
                if f.get("id") == fid:
                    f["text"] = text
                    f["tags"] = tags
                    f["ts"] = int(time.time())
                    self.save()
                    return f
        return None

    def clear(self):
        with self.lock:
            self.data = {"facts": [], "summaries": []}
            self.save()

    def search(self, query, k=6):
        qt = tokens(query)
        now = time.time()
        scored = []
        with self.lock:
            for f in self.data["facts"]:
                ft = tokens(f.get("text", "")) | tokens(" ".join(f.get("tags") or []))
                if not ft:
                    continue
                overlap = len(qt & ft)
                if not overlap and qt:
                    continue
                age_days = max(0.0, (now - f.get("ts", now)) / 86400.0)
                score = overlap * 3.0 + min(3.0, int(f.get("hits", 1)) * 0.5) + 1.0 / (1.0 + age_days)
                scored.append((score, f))
        scored.sort(key=lambda x: -x[0])
        return [f for _, f in scored[:k]]

    def render(self, query="", limit=8):
        hits = self.search(query, limit) if query else sorted(self.all(), key=lambda x: -x.get("ts", 0))[:limit]
        if not hits:
            return ""
        lines = ["【本地记忆】"]
        for f in hits:
            tag = ("#" + ",".join(f.get("tags") or [])) if f.get("tags") else ""
            lines.append("- %s %s" % (f.get("text", ""), tag))
        return "\n".join(lines)

    def render_summaries(self, limit=3):
        with self.lock:
            items = self.data["summaries"][-limit:]
        if not items:
            return ""
        lines = ["【近期会话摘要】"]
        for it in items:
            lines.append("- " + it.get("text", ""))
        return "\n".join(lines)

    def export(self, path):
        with self.lock:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(self.data, f, ensure_ascii=False, indent=2)
            return {"facts": len(self.data["facts"]), "summaries": len(self.data["summaries"]), "core": len(self.core())}

    def stats(self):
        with self.lock:
            return {"facts": len(self.data["facts"]), "summaries": len(self.data["summaries"]), "core": len(self.core())}

    def _clean_fact(self, item):
        if isinstance(item, str):
            text = item
            tags = []
            source = "import"
            ts = int(time.time())
            hits = 1
        elif isinstance(item, dict):
            text = str(item.get("text") or "").strip()
            raw_tags = item.get("tags") or []
            if isinstance(raw_tags, str):
                raw_tags = [raw_tags]
            tags = [str(x)[:40] for x in raw_tags if str(x).strip()][:12]
            source = str(item.get("source") or "import")[:40]
            try:
                ts = int(item.get("ts") or time.time())
            except Exception:
                ts = int(time.time())
            try:
                hits = max(1, int(item.get("hits") or 1))
            except Exception:
                hits = 1
        else:
            return None
        text = text.strip()[:2000]
        if not text:
            return None
        return {"id": uuid.uuid4().hex[:10], "text": text, "tags": tags, "source": source, "kind": str(item.get("kind") or "fact") if isinstance(item, dict) else "fact", "ts": ts, "hits": hits}

    def import_file(self, path, merge=True):
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, list):
            facts_raw, summaries_raw, core_raw = raw, [], ""
        elif isinstance(raw, dict):
            facts_raw = raw.get("facts") or []
            summaries_raw = raw.get("summaries") or []
            core_raw = raw.get("core")
        else:
            raise ValueError("不是有效的记忆文件")
        if not isinstance(facts_raw, list):
            facts_raw = []
        if not isinstance(summaries_raw, list):
            summaries_raw = []
        if isinstance(core_raw, dict):
            core_text = str(core_raw.get("text") or "").strip()
        elif isinstance(core_raw, str):
            core_text = core_raw.strip()
        else:
            core_text = ""
        incoming = []
        bad = 0
        for item in facts_raw:
            rec = self._clean_fact(item)
            if rec is None:
                bad += 1
            else:
                incoming.append(rec)
        summaries = []
        for item in summaries_raw:
            if isinstance(item, dict):
                text = str(item.get("text") or "").strip()
                session_id = str(item.get("session") or "")[:80]
                try:
                    ts = int(item.get("ts") or time.time())
                except Exception:
                    ts = int(time.time())
            elif isinstance(item, str):
                text, session_id, ts = item.strip(), "", int(time.time())
            else:
                bad += 1
                continue
            if text:
                summaries.append({"ts": ts, "session": session_id, "text": text[:1500]})
        with self.lock:
            if not merge:
                self.data = {"facts": [], "summaries": [], "core": {"text": "", "ts": 0}}
            existing = set((f.get("text") or "").strip() for f in self.data["facts"])
            added = 0
            skipped = 0
            for rec in incoming:
                if rec["text"] in existing:
                    skipped += 1
                    continue
                existing.add(rec["text"])
                self.data["facts"].append(rec)
                added += 1
            if len(self.data["facts"]) > MAX_FACTS:
                self.data["facts"] = sorted(self.data["facts"], key=lambda x: -_keep_score(x))[:MAX_FACTS]
            old_sum = set((x.get("text") or "").strip() for x in self.data["summaries"])
            for rec in summaries:
                if rec["text"] in old_sum:
                    skipped += 1
                    continue
                old_sum.add(rec["text"])
                self.data["summaries"].append(rec)
            self.data["summaries"] = self.data["summaries"][-80:]
            if core_text:
                old_core = str(self.data.get("core", {}).get("text") or "").strip()
                if not merge or not old_core:
                    merged_core = core_text
                elif core_text in old_core:
                    merged_core = old_core
                else:
                    merged_core = (old_core + "\n" + core_text).strip()
                self.data["core"] = {"text": merged_core[:CORE_MAX], "ts": int(time.time())}
            self.save()
            return {"ok": True, "added": added, "skipped": skipped, "bad": bad, "core": len(self.core()), "total": len(self.data["facts"])}


MEM = Memory()
