import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import engines, providers, squad
from .logs import LOG
from .runner import Cancel, limit_text


class FleetIO(object):
    def __init__(self):
        self.on_event = None
        self.on_stream = None
        self.on_stream_reset = None
        self.on_error = None
        self.on_final = None
        self.on_step = None


class Fleet(object):
    def __init__(self, cfg, io=None):
        self.cfg = cfg
        self.io = io or FleetIO()
        self.cancel = Cancel()
        self.usage = {"calls": 0, "retries": 0, "seconds": 0.0, "fails": 0}
        self.results = []
        self.lock = threading.Lock()
        self.cool = {}
        self.hits = {}

    def stop(self):
        self.cancel.set()

    def workers(self):
        fe = self.cfg.get("fleet") or {}
        try:
            n = int(fe.get("max_workers") or 5)
        except Exception:
            n = 5
        items = engines.chain(self.cfg)
        return items[:max(1, min(5, n, len(items) or 1))]

    def _event(self, **kw):
        if self.io.on_event:
            self.io.on_event(kw)
        if self.io.on_step:
            kind = kw.get("kind")
            if kind == "plan":
                self.io.on_step({"kind": "note", "title": "主脑规划 %d 路" % len(kw.get("steps") or []), "detail": "；".join("%s → %s" % (s.get("role"), s.get("goal")) for s in (kw.get("steps") or []))[:900], "ok": True})
            elif kind == "worker_start":
                self.io.on_step({"kind": "llm", "title": "第 %s 路 · %s" % (kw.get("tag"), kw.get("role")), "detail": "engine=%s model=%s" % (kw.get("engine"), kw.get("model") or "-"), "ok": True})
            elif kind == "worker_probe":
                self.io.on_step({"kind": "tool", "title": "%s 第 %s 路 %s" % ("▸" if kw.get("tool") else "·", kw.get("tag"), kw.get("role")), "detail": ("%s %s" % (kw.get("tool") or "", kw.get("text") or ""))[:600], "ok": True})
            elif kind == "worker_failover":
                self.io.on_step({"kind": "note", "title": "第 %s 路 %s 换线" % (kw.get("tag"), kw.get("engine")), "detail": (kw.get("err") or "")[:300], "ok": False})
            elif kind == "worker_done":
                ok = kw.get("ok")
                self.io.on_step({"kind": "tool", "title": "%s 第 %s 路 %s · %.1fs" % ("✓" if ok else "✗", kw.get("tag"), kw.get("role"), kw.get("sec") or 0), "detail": (kw.get("err") or (kw.get("text") or ""))[:600], "ok": bool(ok)})
            elif kind == "merge_start":
                self.io.on_step({"kind": "llm", "title": "主脑合并 %d 路结果" % len(kw.get("count") or []), "detail": "engine=%s" % kw.get("engine"), "ok": True})
            elif kind == "merge_done":
                self.io.on_step({"kind": "llm_done", "title": "合并完成 · %.1fs" % (kw.get("sec") or 0), "detail": "", "ok": True, "cost": kw.get("sec") or 0})

    def _count(self, sec, ok=True):
        with self.lock:
            self.usage["calls"] += 1
            self.usage["seconds"] += sec
            if not ok:
                self.usage["fails"] += 1

    def _cooling(self, eid):
        with self.lock:
            return self.cool.get(eid, 0) > time.time()

    def _mark_cool(self, eid, sec=None, err=None):
        with self.lock:
            n = self.hits.get(eid, 0) + 1
            self.hits[eid] = n
        wait = sec if sec else min(90, 15 * n)
        with self.lock:
            self.cool[eid] = time.time() + wait
        LOG.warn("fleet", "%s 进入冷却 %.0fs（%s）" % (eid, wait, (str(err) if err else "")[:80]))
        return wait

    def _wait_cool(self, need):
        t0 = time.time()
        while not self.cancel.is_set() and time.time() - t0 < need:
            time.sleep(0.3)

    def _ask(self, eid, model, messages, on_delta=None, tag=""):
        prov, view = engines.make(eid, self.cfg, model)
        t0 = time.time()
        try:
            res = prov.chat(messages, view, on_delta=on_delta, cancel=self.cancel)
            with self.lock:
                self.hits[eid] = 0
            self._count(time.time() - t0, True)
            return res
        except providers.ProviderError as e:
            self._count(time.time() - t0, False)
            if getattr(e, "status", 0) == 429 or "频繁" in str(e):
                self._mark_cool(eid, None, e)
            elif getattr(e, "status", 0) >= 500:
                self._mark_cool(eid, 8, e)
            raise
        except Exception:
            self._count(time.time() - t0, False)
            raise

    def _call_with_failover(self, prefer, messages, on_delta=None, tag=""):
        order = [prefer] + [w for w in engines.chain(self.cfg) if w["id"] != prefer["id"]]
        fresh = [w for w in order if not self._cooling(w["id"])]
        if not fresh:
            waits = []
            for w in order:
                with self.lock:
                    waits.append(max(0.0, self.cool.get(w["id"], 0) - time.time()))
            need = min(waits) if waits else 0
            if need > 0 and not self.cancel.is_set():
                LOG.info("fleet", "全部引擎冷却中，等 %.1fs" % need)
                self._wait_cool(min(need, 20))
            fresh = order
        last = None
        for w in fresh:
            if self.cancel.is_set():
                raise providers.ProviderError("已停止", 0, False)
            try:
                return self._ask(w["id"], w["model"], messages, on_delta=on_delta, tag=tag), w
            except providers.ProviderError as e:
                last = e
                LOG.warn("fleet", "第 %s 路 %s 失败：%s" % (tag, w["id"], e))
                continue
            except Exception as e:
                last = e
                LOG.warn("fleet", "第 %s 路 %s 异常：%s" % (tag, w["id"], e))
                continue
        raise last or providers.ProviderError("没有可用引擎", 0, False)

    def _best(self):
        ch = engines.chain(self.cfg)
        lead = str((self.cfg.get("fleet") or {}).get("lead") or "agent123")
        for w in ch:
            if w["id"] == lead and not self._cooling(w["id"]):
                return w
        for w in ch:
            if not self._cooling(w["id"]):
                return w
        return ch[0] if ch else {"id": "agent123", "model": "auto"}

    def _plan(self, task, ws):
        n = len(ws)
        head = self._best()
        msgs = [{"role": "system", "content": squad.plan_prompt(n, ws, engines.label_of(head["id"]))}, {"role": "user", "content": task[:5000]}]
        steps = []
        try:
            res = self._ask(head["id"], head["model"], msgs, tag="plan")
            steps = squad.parse_plan(res.text, n)
        except Exception as e:
            LOG.warn("fleet", "规划失败，用默认切分：%s" % e)
            steps = squad.parse_plan("", n)
        return squad.assign(steps, ws)[:n]

    def run(self, task, attachments=None):
        text = task or ""
        try:
            max_chars = int(self.cfg.get("max_input_chars") or 24000)
        except Exception:
            max_chars = 24000
        text, _cut = limit_text(text, max_chars)
        if attachments:
            extra = []
            for item in attachments:
                extra.append("【附件 %s】\n%s" % (item.get("name") or "文件", (item.get("text") or "")[:6000]))
            text = text + "\n\n" + "\n\n".join(extra)
        ws = self.workers()
        if not ws:
            if self.io.on_error:
                self.io.on_error("编队里没有启用的引擎，去「编队」页勾选至少一个")
            return
        steps = self._plan(text, ws)
        self._event(kind="plan", steps=steps, lead=engines.label_of(self._best()["id"]))
        results = [None] * len(steps)

        def one(i, step):
            tag = str(i + 1)
            prof = squad.profile_of(step.get("role_id") or step.get("role"))
            want = str(step.get("engine") or ws[i % len(ws)]["id"])
            order = [w for w in ws if w["id"] == want] + [w for w in ws if w["id"] != want]
            if self.cancel.is_set():
                return
            self._event(kind="worker_start", tag=tag, role=step["role"], goal=step["goal"], engine=want, model=(order[0] if order else {}).get("model"), profile=prof["id"], tools=list(prof["tools"]))
            t0 = time.time()
            last = None
            for used in order:
                if self.cancel.is_set():
                    return
                try:
                    res = squad.run(step["goal"], self.cfg, prof, used["id"], used["model"], task=text, on_progress=lambda kind, name, detail, tag=tag, prof=prof: self._event(kind="worker_probe", tag=tag, role=prof["name"], tool=name, text=str(detail)[:500]))
                    body = (res.get("text") or "").strip()
                    if res.get("ok") and body:
                        results[i] = {"role": step["role"], "role_id": prof["id"], "goal": step["goal"], "engine": used["id"], "text": body, "tools": res.get("tools") or [], "steps": res.get("steps") or 0}
                        self._event(kind="worker_done", tag=tag, role=step["role"], ok=True, sec=round(time.time() - t0, 1), text=body[:800], engine=used["id"], err="", tools=res.get("tools") or [])
                        return
                    last = (res.get("text") or "空回复")[:200]
                except Exception as e:
                    last = str(e)[:200]
                LOG.warn("fleet", "第 %s 路 %s 失败：%s" % (tag, used["id"], last))
                self._event(kind="worker_failover", tag=tag, role=step["role"], engine=used["id"], err=last)
            results[i] = {"role": step["role"], "role_id": prof["id"], "goal": step["goal"], "engine": want, "text": ""}
            self._event(kind="worker_done", tag=tag, role=step["role"], ok=False, sec=round(time.time() - t0, 1), text="", engine=want, err=str(last or "全部站点失败")[:200])

        with ThreadPoolExecutor(max_workers=max(1, len(steps))) as pool:
            list(pool.map(lambda pair: one(*pair), list(enumerate(steps))))

        good = [r for r in results if r and r.get("text")]
        if not good:
            if self.io.on_error:
                self.io.on_error("编队全部失败：%s" % "；".join((str(x) for x in results if x)))
                LOG.err("fleet", "全部路径失败")
            return

        blocks = []
        for i, r in enumerate(results):
            if not r or not r.get("text"):
                continue
            blocks.append("【%s｜%s｜%s】\n%s" % (r.get("role_id") or r["role"], r["role"], r["engine"], r["text"][:4500]))
        merge_msgs = [
            {"role": "system", "content": squad.merge_prompt()},
            {"role": "user", "content": "用户需求：\n%s\n\n多路产出：\n%s" % (text[:6000], "\n\n".join(blocks))},
        ]
        main = self._best()
        self._event(kind="merge_start", count=[r["role"] for r in good], engine=main["id"])
        t0 = time.time()
        parts = []

        def mdelta(p):
            parts.append(p)
            if self.io.on_stream:
                self.io.on_stream(p)

        if self.io.on_stream_reset:
            self.io.on_stream_reset()
        try:
            res, used = self._call_with_failover(main, merge_msgs, on_delta=mdelta, tag="merge")
        except Exception as e:
            self._event(kind="merge_done", sec=round(time.time() - t0, 1))
            if self.io.on_error:
                self.io.on_error("合并失败：%s\n各路产出已经在上面的编队页里，可以直接看" % e)
            return
        final = (res.text or "".join(parts)).strip()
        self.results = results
        self._event(kind="merge_done", sec=round(time.time() - t0, 1))
        if final and self.io.on_final:
            self.io.on_final(final)
        LOG.info("fleet", "编队完成 路数=%d 引擎=%s" % (len(good), ",".join(r["engine"] for r in good)))
