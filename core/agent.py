import json
import re
import threading
import time

from . import capabilities, checkpoints, context, engines, errors, flowgraph, hooks, jobs, plan, policy, project, prompts, providers, questions, toolparse, tools, workspace
from .logs import LOG
from .memory import MEM
from .runner import Cancel, limit_text, Runner, trim_messages

OPT_RE = re.compile(r"^\s*(?:[-*]\s*)?(?:[A-Da-d]|\d)[\.\、\)]\s*\S", re.M)
ASK_RE = re.compile(r"(请选择|选一个|选哪个|选项|要不要|哪种方案|下面哪个)")


class IO(object):
    def __init__(self):
        self.on_stream = None
        self.on_stream_reset = None
        self.on_stream_done = None
        self.on_step = None
        self.on_tool = None
        self.on_tool_result = None
        self.on_final = None
        self.on_error = None
        self.on_retry = None
        self.on_usage = None
        self.on_digest = None
        self.on_failover = None
        self.on_flow = None
        self.approve = None
        self.ask = None
        self.plan = None
        self.act = None


class Agent(object):
    def __init__(self, cfg, history=None, io=None, runner=None, session_id=""):
        self.cfg = cfg
        self.io = io or IO()
        self.history = list(history or [])
        self.runner = runner or Runner(cfg)
        self.cancel = Cancel()
        self.lock = threading.Lock()
        self.session_id = session_id or ""
        self.digest = context.load_digest(self.session_id) if self.session_id else ""
        self.provider = None
        self.opts = cfg
        self._switched = False
        self._asked = 0
        self._verified = False
        self.cp = None

    def stop(self):
        self.cancel.set()

    def system_prompt(self, user_text):
        mem = MEM.render(user_text, 8)
        summ = MEM.render_summaries(2)
        core = MEM.render_core()
        mem_block = "\n".join(x for x in (core, mem, summ) if x)
        try:
            rules = project.rules_block(self.cfg)
        except Exception:
            rules = ""
        return prompts.agent_system(tools.tool_doc(self.cfg), mem_block, rules)

    def _note(self, title, detail="", ok=True):
        if self.io.on_step:
            self.io.on_step({"kind": "note", "title": title, "detail": detail, "ok": ok})

    def _compact(self, older, prev):
        if self.cancel.is_set() or not older:
            return ""
        try:
            res = self.runner.call(self.provider, context.summary_messages(older, prev), opts=self.opts, cancel=self.cancel)
            text = (res.text or "").strip()
            if text and not toolparse.parse(text):
                return text[:1600]
        except Exception as e:
            LOG.warn("agent", "压缩失败：%s" % e)
        return ""

    def _try_failover(self, err):
        if self._switched:
            return False
        if not bool(self.cfg.get("auto_failover", True)):
            return False
        if (self.cfg.get("provider") or "").lower() in ("custom", "inject"):
            return False
        cur = (self.cfg.get("provider") or "").lower()
        try:
            for it in engines.chain(self.cfg):
                if it.get("id") == cur:
                    continue
                prov, view = engines.make(it["id"], self.cfg, it["model"])
                self.provider = prov
                self.opts = view
                self._switched = True
                LOG.warn("agent", "主线失败，换到 %s：%s" % (it["id"], str(err)[:120]))
                self._note("主线不稳，已自动换线到 %s" % engines.label_of(it["id"]), str(err)[:200])
                if self.io.on_failover:
                    try:
                        self.io.on_failover(it["id"])
                    except Exception:
                        pass
                return True
        except Exception as e:
            LOG.warn("agent", "换线失败：%s" % e)
        return False

    def run_turn(self, user_text, attachments=None):
        c = self.io
        try:
            self.provider = providers.build(self.cfg)
        except Exception as e:
            if c.on_error:
                c.on_error("引擎初始化失败：%s" % e)
            return
        self.opts = self.cfg
        max_chars = self.cfg.get_int("max_input_chars", 24000, 2000, 200000)
        text, cut = limit_text(user_text, max_chars)
        if cut:
            self._note("输入超长已截断", "超过 %d 字符" % max_chars)
        if attachments:
            extra = []
            for item in attachments:
                extra.append("【附件 %s】\n%s" % (item.get("name") or "文件", (item.get("text") or "")[:8000]))
            text = text + "\n\n" + "\n\n".join(extra)
        if self.cp:
            checkpoints.finish(self.cp, "")
        self.cp = checkpoints.begin(self.cfg, self.session_id, text[:80])

        budget = context.budget(self.cfg)
        if not self.digest and self.session_id:
            self.digest = context.load_digest(self.session_id)
        older, tail = context.fold(self.history[-self.cfg.get_int("max_history", 30, 2, 200):], context.KEEP_TAIL)
        total_chars = context.chars(older) + context.chars(tail)
        if older and (total_chars + len(self.digest)) > budget:
            merged = self._compact(older, self.digest)
            if merged:
                self.digest = merged
                if self.session_id:
                    context.save_digest(self.session_id, merged)
                if c.on_digest:
                    c.on_digest({"session": self.session_id, "text": merged, "folded": len(older)})
                self._note("更早的对话已压成摘要（%d 条 → %d 字）" % (len(older), len(merged)), merged[:300])
            else:
                self._note("摘要没做成，改为丢弃更早消息", "上下文超出预算 %d 字" % budget, False)

        messages = [{"role": "system", "content": self.system_prompt(user_text)}]
        if self.digest:
            messages.append({"role": "system", "content": context.block(self.digest, len(older))})
        tail = context.dedupe(tail)
        tail, dropped_tail = context.fit(tail, max(1500, budget - len(self.digest) - 2600))
        if dropped_tail:
            self._note("最近几条太长，只带了最后 %d 条" % len(tail), "更早的已进摘要或丢弃", True)
        for m in tail:
            messages.append({"role": m.get("role", "user"), "content": m.get("content", "")})
        messages.append({"role": "user", "content": text})
        messages, trimmed = trim_messages(messages, budget)
        if trimmed:
            self._note("上下文裁剪", "超出 %d 字，已丢弃较早消息；可用 /compact 先压成摘要" % budget)

        max_steps = self.cfg.get_int("max_steps", 8, 1, 30)
        final_text = ""
        seen = {}
        repeats = 0
        fixes = 0
        for step in range(max_steps):
            if self.cancel.is_set():
                if c.on_error:
                    c.on_error("已停止")
                return
            self._drain_jobs(messages)
            buf = {"text": ""}
            state = {"mode": "unknown"}

            def on_delta(piece):
                buf["text"] += piece
                if state["mode"] == "unknown":
                    head = buf["text"].lstrip()
                    if not head:
                        return
                    if head[0] in "`{":
                        state["mode"] = "tool"
                        return
                    state["mode"] = "text"
                    if c.on_stream:
                        c.on_stream(buf["text"])
                    return
                if state["mode"] == "text" and c.on_stream:
                    c.on_stream(piece)

            def on_retry(n, err, wait):
                buf["text"] = ""
                state["mode"] = "unknown"
                if c.on_stream_reset:
                    c.on_stream_reset()
                self._retry_cb()(n, err, wait)

            t0 = time.time()
            if c.on_step:
                label = (self.provider.name or self.provider.key) if getattr(self.provider, "name", "") else self.provider.key
                c.on_step({"kind": "llm", "title": "第 %d 步 · 模型思考" % (step + 1), "detail": "%s · model=%s" % (label, self.opts.get("model")), "ok": True})
            try:
                res = self.runner.call(self.provider, messages, on_delta=on_delta, cancel=self.cancel, on_retry=on_retry, opts=self.opts)
            except providers.ProviderError as e:
                if c.on_stream_reset:
                    c.on_stream_reset()
                if self._try_failover(e):
                    continue
                info = errors.humanize(e)
                if c.on_error:
                    c.on_error("%s：%s\n%s" % (info["title"], info["detail"], info["hint"]))
                return
            cost = time.time() - t0
            raw = buf["text"] or (res.text or "")
            call = self._parse_tool(raw)
            if c.on_step:
                c.on_step({"kind": "llm_done", "title": "第 %d 步 · 用时 %.1fs" % (step + 1, cost), "detail": (raw.strip()[:400] or "(空)"), "ok": True, "cost": cost})
            head = raw.lstrip()
            if call is None and fixes < 3 and head[:1] in ("`", "{") and len(head) > 12:
                fixes += 1
                if c.on_stream_reset:
                    c.on_stream_reset()
                messages.append({"role": "assistant", "content": raw.strip()[:2000]})
                messages.append({"role": "user", "content": "【格式纠正】上面这个围栏块不是合法 JSON（可能被截断或缺引号）。要么重新输出一个完整合法的工具块，要么直接用中文给答案，二选一。"})
                self._note("工具块 JSON 不合法，已要求重发", raw.strip()[:200], False)
                continue
            if call is None and fixes < 2 and self._looks_like_mcq(raw):
                fixes += 1
                if c.on_stream_reset:
                    c.on_stream_reset()
                messages.append({"role": "assistant", "content": raw.strip()})
                messages.append({"role": "user", "content": "【格式纠正】不要把选项写成正文。这是一次选择题，要用 ask_user 工具块：{\"tool\":\"ask_user\",\"args\":{\"title\":\"…\",\"questions\":[{\"question\":\"…\",\"options\":[{\"label\":\"…\",\"desc\":\"…\"}]}]}}。现在只输出这个围栏块。"})
                self._note("模型把选项写成了正文，已要求改用弹窗提问", raw.strip()[:200])
                continue
            if call is None:
                if state["mode"] != "text":
                    if c.on_stream_reset:
                        c.on_stream_reset()
                    if c.on_stream:
                        c.on_stream(raw)
                if c.on_stream_done:
                    c.on_stream_done(raw)
                final_text = raw.strip()
                break
            if c.on_stream_reset:
                c.on_stream_reset()
            batch = toolparse.calls(raw)
            if len(batch) >= 2 and all((b.get("tool") in tools.TOOLS and not tools.TOOLS[b["tool"]].get("special")) for b in batch[:4]):
                fixed = batch[:4]
                self._note("一条消息里下发了 %d 个动作，逐个执行" % len(fixed), "、".join(b.get("tool") or "?" for b in fixed))
                messages.append({"role": "assistant", "content": raw.strip()[:2000]})
                lines = []
                for item in fixed:
                    n2 = item.get("tool") or ""
                    a2 = item.get("args") or {}
                    sig2 = toolparse.signature(n2, a2)
                    if seen.get(sig2):
                        lines.append("【%s】\n同样的参数刚调过，结果看上一次，别重复。" % n2)
                        continue
                    seen[sig2] = 1
                    if c.on_tool:
                        c.on_tool({"tool": n2, "args": a2})
                    ok2, obs2 = self._exec(n2, a2)
                    if c.on_tool_result:
                        c.on_tool_result({"tool": n2, "ok": ok2, "text": obs2})
                    self._note("%s %s" % ("✓" if ok2 else "✗", n2), obs2[:1000], ok2)
                    lines.append("【%s】\n%s" % (n2, obs2[:4000]))
                messages.append({"role": "user", "content": "【工具观察·一批 %d 个】\n%s" % (len(lines), "\n\n".join(lines))})
                continue
            name = call.get("tool") or ""
            args = call.get("args") or {}
            if c.on_tool:
                c.on_tool({"tool": name, "args": args})
            messages.append({"role": "assistant", "content": raw.strip()})
            sig = toolparse.signature(name, args)
            seen[sig] = seen.get(sig, 0) + 1
            if seen[sig] >= 2:
                repeats += 1
                obs = "这一步你刚做过，结果已经在上面。不要重复同样的调用：换参数、换工具，或直接给结论。"
                ok = False
                self._note("拦住重复调用 %s" % name, obs, False)
                messages.append({"role": "user", "content": "【工具观察 %s】\n%s" % (name, obs)})
                if repeats >= 3:
                    if c.on_error:
                        c.on_error("连续重复同样的调用，先停。把需求说细一点或换个说法再试。")
                    self._remember(user_text, "")
                    return
                continue
            meta = tools.meta_of(name, self.cfg)
            if meta is None:
                ok = False
                obs = "没有这个工具：%s，可用工具见系统说明" % name
            else:
                allowed = True
                if meta.get("special"):
                    obs = self._special(name, args)
                    ok = not obs.startswith("（失败")
                    if c.on_tool_result:
                        c.on_tool_result({"tool": name, "ok": ok, "text": obs})
                    self._note("%s %s" % ("✓" if ok else "✗", name), obs[:1200], ok)
                    messages.append({"role": "user", "content": "【工具观察 %s】\n%s" % (name, obs[:8000])})
                    continue
                ok, obs = self._exec(name, args)
            if c.on_tool_result:
                c.on_tool_result({"tool": name, "ok": ok, "text": obs})
            self._note("%s %s" % ("✓" if ok else "✗", name or "未命名"), obs[:1200], ok)
            messages.append({"role": "user", "content": "【工具观察 %s】\n%s" % (name, obs[:8000])})
            if ok and name in ("fs_write", "fs_edit") and not self._verified:
                conf = self.cfg.get("verify") or {}
                if conf.get("auto") and (conf.get("commands") or []):
                    self._verified = True
                    try:
                        with workspace.scope(project.workdir(self.cfg)):
                            chk = tools.run("project_check", {}, cfg=self.cfg)
                    except Exception as e:
                        chk = {"ok": False, "text": "自动校验没跑起来：%s" % e}
                    self._note("%s 自动校验" % ("✓" if chk.get("ok") else "✗"), (chk.get("text") or "")[:1200], bool(chk.get("ok")))
                    messages.append({"role": "user", "content": "【自动校验（改完文件后自动跑的）】\n%s" % (chk.get("text") or "")[:6000]})
            if step == max_steps - 1:
                tail_text = self._wrap_up(messages, max_steps)
                if tail_text:
                    if c.on_stream_reset:
                        c.on_stream_reset()
                    if c.on_final:
                        c.on_final(tail_text)
                    self._persist(user_text, tail_text)
                    self._remember(user_text, tail_text)
                elif c.on_error:
                    c.on_error("已达到最大步数 %d，先停在这里。可在设置里调大「最大步数」。" % max_steps)
                self._remember(user_text, tail_text or "")
                return

        if final_text:
            checkpoints.finish(self.cp, final_text[:160])
            if c.on_final:
                c.on_final(final_text)
            self._persist(user_text, final_text)
            self._remember(user_text, final_text)
            ends = hooks.fire(self.cfg, "turn_end", session=self.session_id, ok=True, text=final_text, cancel=self.cancel)
            if ends:
                self._note("钩子·每轮结束", hooks.brief(ends), all(r["ok"] for r in ends))
        if c.on_usage:
            usage = dict(self.runner.usage)
            usage["context_chars"] = context.chars(messages)
            usage["digest"] = bool(self.digest)
            c.on_usage(usage)

    def _looks_like_mcq(self, text):
        t = text or ""
        if len(t) < 40:
            return False
        marks = len(OPT_RE.findall(t))
        return marks >= 2 and bool(ASK_RE.search(t))

    def _wrap_up(self, messages, max_steps):
        if self.cancel.is_set():
            return ""
        msgs = list(messages)
        msgs.append({"role": "user", "content": "步数到顶了（%d 步）。不要再调工具，直接用中文把目前掌握的结论、已完成的部分、还差什么讲清楚。" % max_steps})
        try:
            res = self.runner.call(self.provider, msgs, on_delta=None, cancel=self.cancel, on_retry=None, opts=self.opts)
            text = (getattr(res, "text", "") or "").strip()
            if text and not self._parse_tool(text):
                self._note("步数到顶，已让模型收尾汇总", text[:300])
                return text
        except Exception as e:
            LOG.warn("agent", "收尾失败：%s" % e)
        return ""

    def _retry_cb(self):
        def cb(n, err, wait):
            LOG.warn("agent", "重试 %d：%s（等 %.1fs）" % (n, err, wait))
            if self.io.on_retry:
                self.io.on_retry(n, err, wait)
        return cb

    def _job_owner(self):
        return self.session_id or "adhoc"

    def _drain_jobs(self, messages):
        try:
            done = jobs.take(self._job_owner())
        except Exception:
            done = []
        if not done:
            return
        lines = ["【后台作业回报】下面这些是早先丢到后台的活，结果现在回来了，直接接着用："]
        for j in done:
            lines.append("\n【%s %s · %s %.1fs】\n%s" % (j.id, j.label, "完成" if j.ok else "失败", j.elapsed(), (j.text or "（没有输出）")[:6000]))
        messages.append({"role": "user", "content": "\n".join(lines)})
        self._note("后台作业回来了 %d 个" % len(done), "、".join(j.label for j in done))

    def _special(self, name, args):
        c = self.io
        if capabilities.has(name):
            cap = capabilities.get(name)
            if cap.get("ui"):
                if not c.act:
                    return "（失败）当前界面不支持 %s，这个动作要有人在窗口旁边" % name
                try:
                    res = c.act(name, dict(args or {}))
                except Exception as e:
                    return "（失败）%s 没做成：%s" % (name, str(e)[:300])
                if isinstance(res, dict):
                    return ("✓ " if res.get("ok") else "（失败）") + str(res.get("text") or "")
                return "✓ " + str(res)
            out = capabilities.run(name, args, {"cfg": self.cfg, "cancel": self.cancel, "owner": self._job_owner()})
            return ("✓ " if out.get("ok") else "（失败）") + str(out.get("text") or "")
        if name == "ask_user":
            if self._asked >= 1:
                return "（不要再问）这一轮已经问过用户一次了。按已有选择继续；真要再问，就把问题写进最终回答里让用户回。"
            spec = questions.normalize(args)
            if not spec["questions"]:
                return "（失败）没有给出有效问题。要写成 title + questions[{question, options[{label, desc}]}]，选项 2~4 个。"
            if not c.ask:
                return "（失败）当前界面不支持弹窗提问，自己按最合理的方式继续。"
            try:
                res = c.ask(spec) or {}
            except Exception as e:
                return "（失败）提问没弹出来：%s" % e
            self._asked += 1
            return questions.payload_for_model(spec, res.get("answers") or {}, bool(res.get("skipped")))
        if name == "ask_batch":
            if self._asked >= 1:
                return "（不要再问）这一轮已经问过用户了。按已有选择继续；真要再问，就把问题写进最终回答里让用户回。"
            sets = questions.normalize_batch(args)
            if not sets:
                return "（失败）没有有效问题。要写成 {\"asks\":[{\"title\":\"…\",\"questions\":[{\"question\":\"…\",\"options\":[{\"label\":\"…\",\"desc\":\"…\"}]}]}]}，最多 4 组、每组最多 4 问、每问 2~4 个选项。"
            if not c.ask:
                return "（失败）当前界面不支持弹窗提问，自己按最合理的方式继续。"
            self._asked += 1
            out = []
            for i, spec in enumerate(sets):
                payload = dict(spec)
                payload["index"] = i + 1
                payload["total"] = len(sets)
                try:
                    res = c.ask(payload) or {}
                except Exception as e:
                    out.append("第 %d 组「%s」没弹出来：%s" % (i + 1, spec["title"], e))
                    continue
                out.append("第 %d 组「%s」\n%s" % (i + 1, spec["title"], questions.render_answers(spec, res.get("answers") or {})))
            return "用户连续答完了 %d 组问题：\n\n%s\n（已经问过，不要再用 ask_user / ask_batch 重复问，按这些选择继续做。）" % (len(sets), "\n\n".join(out))
        if name == "flow_run":
            spec, err = flowgraph.parse(args)
            if err:
                return "（失败）%s\n正确写法示例：%s" % (err, flowgraph.example())
            icons = {"ok": "✓", "fail": "✗", "skip": "-"}
            self._note("流程「%s」开跑" % (spec.get("title") or "流程"), "、".join("%s:%s" % (n["id"], n["tool"]) for n in spec["nodes"].values()))

            def approve_flow(n, a):
                if self.cancel.is_set():
                    return False
                if policy.denied(self.cfg, n, a):
                    return False
                if not policy.needs_approval(self.cfg, n, tools.meta_of(n, self.cfg), a):
                    return True
                return bool(self._ask(n, a))

            def emit(ev):
                if c.on_flow:
                    try:
                        c.on_flow(ev)
                    except Exception:
                        pass
                self._note("流程 %s %s %s" % (ev.get("id"), icons.get(ev.get("status"), "?"), ev.get("tool")), ev.get("text") or "", ev.get("status") == "ok")

            res = flowgraph.run(spec, self.cfg, {
                "emit": emit,
                "approve": (approve_flow if c.approve else None),
                "plan_mode": policy.plan_mode(self.cfg),
                "blocked": lambda n, a=None: policy.blocked_by_plan(self.cfg, n, tools.meta_of(n, self.cfg)) or bool(policy.denied(self.cfg, n, a)),
                "workdir": project.workdir(self.cfg),
                "checkpoint": self.cp,
            }, cancel=self.cancel)
            if res.get("counts", {}).get("ok", 0) <= 0 and res.get("counts", {}).get("skip", 0) > 0:
                return "（失败）" + res["text"]
            return res["text"]
        if name == "plan_set":
            items = plan.normalize(args)
            if not items:
                return "（失败）清单为空。要传 items[{text, status}]，整份覆盖。"
            if c.plan:
                try:
                    c.plan(items)
                except Exception:
                    pass
            return plan.payload_for_model(items)
        return "（失败）未知的特殊工具：%s" % name

    def _exec(self, name, args):
        meta = tools.meta_of(name, self.cfg)
        if meta is None:
            return False, "没有这个工具：%s，可用工具见系统说明" % name
        hit = policy.denied(self.cfg, name, args)
        if hit:
            return False, "权限规则禁止：%s %s（规则 #%s%s）。换不需要它的做法，或让用户改规则。" % (hit["tool"], hit["pattern"], hit["id"], ("，" + hit["note"]) if hit["note"] else "")
        if policy.blocked_by_plan(self.cfg, name, meta):
            return False, "现在是计划模式，只允许读和查。先跟用户确认方案，等切回执行模式再动手。"
        if policy.needs_approval(self.cfg, name, meta, args) and not self._ask(name, args):
            return False, "用户拒绝执行 %s，请换不需要这个动作的方案，或先问用户" % name
        pre = hooks.fire(self.cfg, "before_tool", name, args, session=self.session_id, cancel=self.cancel)
        if pre:
            self._note("钩子·执行前 %s" % name, hooks.brief(pre), all(r["ok"] for r in pre))
            stop = hooks.blocked(pre)
            if stop:
                return False, stop
        with workspace.scope(project.workdir(self.cfg)):
            if name in ("fs_write", "fs_edit") and (args or {}).get("path"):
                try:
                    checkpoints.snap(self.cp, workspace.resolve((args or {}).get("path")), name)
                except Exception:
                    pass
            out = tools.run(name, args, allow_shell=bool(self.cfg.get("allow_shell", True)), allow_write=bool(self.cfg.get("allow_write", True)), cfg=self.cfg)
        ok, text = bool(out.get("ok")), out.get("text") or ""
        post = hooks.fire(self.cfg, "after_tool", name, args, ok=ok, text=text, session=self.session_id, cancel=self.cancel)
        if post:
            self._note("钩子·执行后 %s" % name, hooks.brief(post), all(r["ok"] for r in post))
        return ok, text

    def _ask(self, name, args):
        if not self.io.approve:
            return False
        try:
            return bool(self.io.approve(name, args))
        except Exception:
            return False

    def _parse_tool(self, text):
        return toolparse.parse(text)

    def _close_json(self, txt):
        return toolparse.close_json(txt)

    def _salvage_json(self, txt):
        return toolparse.salvage(txt)

    def _persist(self, user_text, answer):
        self.history.append({"role": "user", "content": user_text})
        self.history.append({"role": "assistant", "content": answer})
        if len(self.history) > 200:
            self.history = self.history[-200:]

    def _remember(self, user_text, answer):
        try:
            if "记住" in (user_text or "") and answer:
                MEM.add(user_text.strip()[:500], ["用户要求"], "user")
            if len((answer or "").strip()) >= 40:
                MEM.add_summary((user_text or "").strip()[:120] + " → " + (answer or "").strip()[:200], self.session_id)
        except Exception:
            pass
