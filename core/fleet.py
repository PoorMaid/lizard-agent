import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor

from . import engines, providers
from .logs import LOG
from .runner import Cancel, limit_text

PLAN_SYS = """你是编队主脑，负责把用户任务拆成可以并行推进的子任务。
只输出一个 JSON，不要任何解释：
{"steps":[{"role":"角色名","goal":"这一路要产出的具体内容"}]}
规则：拆 {n} 路；每路互相独立、可同时做、合起来能覆盖整个任务；角色要具体（如调研/反例/方案/代码/校验/文案）；goal 一句话说清产出物。"""

WORK_SYS = """你是编队里的一名执行者。
角色：{role}
你的目标：{goal}
用户原始需求：{task}

要求：中文，结论先行，直接给可用的内容；不要复述需求，不要客套，不要问问题；控制在 600 字内；需要分点时用短句列表。"""

MERGE_SYS = """你是编队主脑，负责把多路执行结果合并成一份最终交付。
规则：
1. 只保留有用内容，去掉重复。
2. 多路冲突时选更可靠的一路，并在末尾用一行「分歧」说明谁和谁不一致、你采信哪边。
3. 结构清晰：一句话结论 → 要点 → 可直接执行的步骤或代码。
4. 不要出现「A路/B路/工人」这类内部称呼，读起来像一个人写的。
5. 用户要中文就给中文。"""

BAD_ROLES = ("", "worker", "assistant", "助手")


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
            n = int(fe.get("max_workers") or 3)
        except Exception:
            n = 3
        items = engines.chain(self.cfg)
        return items[:max(1, min(n, len(items) or 1))]

    def _event(self, **kw):
        if self.io.on_event:
            self.io.on_event(kw)
        if self.io.on_step:
            kind = kw.get("kind")
            if kind == "plan":
                self.io.on_step({"kind": "note", "title": "主脑规划 %d 路" % len(kw.get("steps") or []), "detail": "；".join("%s → %s" % (s.get("role"), s.get("goal")) for s in (kw.get("steps") or []))[:900], "ok": True})
            elif kind == "worker_start":
                self.io.on_step({"kind": "llm", "title": "第 %s 路 · %s" % (kw.get("tag"), kw.get("role")), "detail": "engine=%s model=%s" % (kw.get("engine"), kw.get("model") or "-"), "ok": True})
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
        for w in engines.chain(self.cfg):
            if not self._cooling(w["id"]):
                return w
        ch = engines.chain(self.cfg)
        return ch[0] if ch else {"id": "pollinations", "model": "openai-fast"}

    def _plan(self, task, ws):
        n = len(ws)
        msgs = [{"role": "system", "content": PLAN_SYS.replace("{n}", str(n))}, {"role": "user", "content": task[:4000]}]
        steps = []
        try:
            head = self._best()
            res = self._ask(head["id"], head["model"], msgs, tag="plan")
            steps = self._parse_plan(res.text)
        except Exception as e:
            LOG.warn("fleet", "规划失败，用默认切分：%s" % e)
        if not steps:
            steps = self._fallback_plan(n)
        while len(steps) < n:
            steps.append({"role": "补充", "goal": "补齐前面的遗漏点，给出还没覆盖到的关键信息"})
        return steps[:n]

    def _parse_plan(self, text):
        if not text:
            return []
        m = re.search(r"\{[\s\S]*\}", text)
        if not m:
            return []
        try:
            obj = json.loads(m.group(0))
        except Exception:
            return []
        raw = obj.get("steps") if isinstance(obj, dict) else obj
        out = []
        for s in raw or []:
            if not isinstance(s, dict):
                continue
            role = str(s.get("role") or "").strip()[:12]
            goal = str(s.get("goal") or s.get("task") or "").strip()[:200]
            if not goal:
                continue
            out.append({"role": role or "执行", "goal": goal})
        return out

    def _fallback_plan(self, n):
        base = [
            {"role": "调研", "goal": "把这件事的关键事实、现状和必要背景讲清楚"},
            {"role": "方案", "goal": "给出最可行的一到两条落地方案，含具体步骤"},
            {"role": "校验", "goal": "列出风险、易错点、反例和验收标准"},
            {"role": "补充", "goal": "补充被忽略的角度和更省事的替代做法"},
        ]
        return base[:max(1, n)]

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
        self._event(kind="plan", steps=steps)
        results = [None] * len(steps)

        def one(i, step):
            w = ws[i % len(ws)]
            tag = str(i + 1)
            buf = {"t": ""}
            if self.cancel.is_set():
                return
            self._event(kind="worker_start", tag=tag, role=step["role"], goal=step["goal"], engine=w["id"], model=w["model"])

            def delta(p):
                buf["t"] += p
                if len(buf["t"]) > 6000:
                    return
                self._event(kind="worker_delta", tag=tag, text=p)

            msgs = [{"role": "system", "content": WORK_SYS.format(role=step["role"], goal=step["goal"], task=text[:6000])}]
            t0 = time.time()
            try:
                res, used = self._call_with_failover(w, msgs, on_delta=delta, tag=tag)
                body = (res.text or buf["t"]).strip()
                results[i] = {"role": step["role"], "goal": step["goal"], "engine": used["id"], "text": body}
                self._event(kind="worker_done", tag=tag, role=step["role"], ok=bool(body), sec=round(time.time() - t0, 1), text=body[:800], engine=used["id"], err="" if body else "空回复")
            except Exception as e:
                results[i] = {"role": step["role"], "goal": step["goal"], "engine": w["id"], "text": ""}
                self._event(kind="worker_done", tag=tag, role=step["role"], ok=False, sec=round(time.time() - t0, 1), text="", engine=w["id"], err=str(e)[:200])

        with ThreadPoolExecutor(max_workers=max(1, len(steps))) as pool:
            list(pool.map(lambda pair: one(*pair), list(enumerate(steps))))

        good = [r for r in results if r and r.get("text")]
        if not good:
            if self.io.on_error:
                self.io.on_error("编队全部失败：%s" % "；".join((str(x) for x in results if x)))
            return

        blocks = []
        for i, r in enumerate(results):
            if not r or not r.get("text"):
                continue
            blocks.append("【%s｜%s】\n%s" % (r["role"], r["engine"], r["text"][:4000]))
        merge_msgs = [
            {"role": "system", "content": MERGE_SYS},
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
