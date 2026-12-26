import json
import re
import threading
import time

from . import errors, plan, policy, project, prompts, providers, questions, tools
from .logs import LOG
from .memory import MEM
from .runner import Cancel, Runner, limit_text, trim_messages

FENCE_RE = re.compile(r"```(?:lizard|json|tool)?\s*(\{(?:.|\n)*?\})\s*```", re.I)
RAW_RE = re.compile(r"\{\s*\"tool\"\s*:(?:.|\n)*?\}\s*$", re.I)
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
        self.approve = None
        self.ask = None
        self.plan = None


class Agent(object):
    def __init__(self, cfg, history=None, io=None, runner=None):
        self.cfg = cfg
        self.io = io or IO()
        self.history = list(history or [])
        self.runner = runner or Runner(cfg)
        self.cancel = Cancel()
        self.lock = threading.Lock()

    def stop(self):
        self.cancel.set()

    def system_prompt(self, user_text):
        mem = MEM.render(user_text, 8)
        summ = MEM.render_summaries(2)
        mem_block = "\n".join(x for x in (mem, summ) if x)
        try:
            rules = project.rules_block(self.cfg)
        except Exception:
            rules = ""
        return prompts.agent_system(tools.tool_doc(), mem_block, rules)

    def run_turn(self, user_text, attachments=None):
        c = self.io
        try:
            provider = providers.build(self.cfg)
        except Exception as e:
            if c.on_error:
                c.on_error("引擎初始化失败：%s" % e)
            return
        max_chars = self.cfg.get_int("max_input_chars", 24000, 2000, 200000)
        text, cut = limit_text(user_text, max_chars)
        if cut and c.on_step:
            c.on_step({"kind": "note", "title": "输入超长已截断", "detail": "超过 %d 字符" % max_chars, "ok": True})
        if attachments:
            extra = []
            for item in attachments:
                extra.append("【附件 %s】\n%s" % (item.get("name") or "文件", (item.get("text") or "")[:8000]))
            text = text + "\n\n" + "\n\n".join(extra)
        messages = [{"role": "system", "content": self.system_prompt(user_text)}]
        for m in self.history[-self.cfg.get_int("max_history", 30, 2, 200):]:
            messages.append({"role": m.get("role", "user"), "content": m.get("content", "")})
        messages.append({"role": "user", "content": text})
        messages, trimmed = trim_messages(messages, max_chars)
        if trimmed and c.on_step:
            c.on_step({"kind": "note", "title": "上下文裁剪", "detail": "超出长度限制，已丢弃较早消息", "ok": True})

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
                c.on_step({"kind": "llm", "title": "第 %d 步 · 模型思考" % (step + 1), "detail": "provider=%s model=%s" % (provider.key, self.cfg.get("model")), "ok": True})
            try:
                res = self.runner.call(provider, messages, on_delta=on_delta, cancel=self.cancel, on_retry=on_retry)
            except providers.ProviderError as e:
                if c.on_stream_reset:
                    c.on_stream_reset()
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
                if c.on_step:
                    c.on_step({"kind": "note", "title": "工具块 JSON 不合法，已要求重发", "detail": raw.strip()[:200], "ok": False})
                continue
            if call is None and fixes < 2 and self._looks_like_mcq(raw):
                fixes += 1
                if c.on_stream_reset:
                    c.on_stream_reset()
                messages.append({"role": "assistant", "content": raw.strip()})
                messages.append({"role": "user", "content": "【格式纠正】不要把选项写成正文。这是一次选择题，要用 ask_user 工具块：{\"tool\":\"ask_user\",\"args\":{\"title\":\"…\",\"questions\":[{\"question\":\"…\",\"options\":[{\"label\":\"…\",\"desc\":\"…\"}]}]}}。现在只输出这个围栏块。"})
                if c.on_step:
                    c.on_step({"kind": "note", "title": "模型把选项写成了正文，已要求改用弹窗提问", "detail": raw.strip()[:200], "ok": True})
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
            name = call.get("tool") or ""
            args = call.get("args") or {}
            if c.on_tool:
                c.on_tool({"tool": name, "args": args})
            messages.append({"role": "assistant", "content": raw.strip()})
            sig = name + "|" + json.dumps(args, ensure_ascii=False, sort_keys=True)[:400]
            seen[sig] = seen.get(sig, 0) + 1
            if seen[sig] >= 2:
                repeats += 1
                obs = "这一步你刚做过，结果已经在上面。不要重复同样的调用：换参数、换工具，或直接给结论。"
                ok = False
                if c.on_step:
                    c.on_step({"kind": "note", "title": "拦住重复调用 %s" % name, "detail": obs, "ok": False})
                messages.append({"role": "user", "content": "【工具观察 %s】\n%s" % (name, obs)})
                if repeats >= 3:
                    if c.on_error:
                        c.on_error("连续重复同样的调用，先停。把需求说细一点或换个说法再试。")
                    self._remember(user_text, "")
                    return
                continue
            meta = tools.TOOLS.get(name)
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
                    if c.on_step:
                        c.on_step({"kind": "tool", "title": "%s %s" % ("✓" if ok else "✗", name), "detail": obs[:1200], "ok": ok})
                    messages.append({"role": "user", "content": "【工具观察 %s】\n%s" % (name, obs[:8000])})
                    continue
                if policy.blocked_by_plan(self.cfg, name, meta):
                    allowed = False
                    obs = "现在是计划模式，只允许读和查。先跟用户确认方案，等切回执行模式再动手。"
                elif policy.needs_approval(self.cfg, name, meta):
                    allowed = self._ask(name, args)
                if not allowed:
                    ok = False
                    obs = "用户拒绝执行 %s，请换不需要这个动作的方案，或先问用户" % name
                else:
                    out = tools.run(name, args, allow_shell=bool(self.cfg.get("allow_shell", True)), allow_write=bool(self.cfg.get("allow_write", True)), cfg=self.cfg)
                    ok = bool(out.get("ok"))
                    obs = out.get("text") or ""
            if c.on_tool_result:
                c.on_tool_result({"tool": name, "ok": ok, "text": obs})
            if c.on_step:
                c.on_step({"kind": "tool", "title": "%s %s" % ("✓" if ok else "✗", name or "未命名"), "detail": obs[:1200], "ok": ok})
            messages.append({"role": "user", "content": "【工具观察 %s】\n%s" % (name, obs[:8000])})
            if step == max_steps - 1:
                tail = self._wrap_up(provider, messages, max_steps)
                if tail:
                    if c.on_stream_reset:
                        c.on_stream_reset()
                    if c.on_final:
                        c.on_final(tail)
                    self._persist(user_text, tail)
                    self._remember(user_text, tail)
                elif c.on_error:
                    c.on_error("已达到最大步数 %d，先停在这里。可在设置里调大「最大步数」。" % max_steps)
                self._remember(user_text, tail or "")
                return

        if final_text:
            if c.on_final:
                c.on_final(final_text)
            self._persist(user_text, final_text)
            self._remember(user_text, final_text)
        if c.on_usage:
            c.on_usage(dict(self.runner.usage))

    def _salvage_json(self, txt):
        cands = [txt]
        cur = txt
        for _ in range(60):
            cut = max(cur.rfind(","), cur.rfind("{"), cur.rfind("["))
            if cut <= 0:
                break
            cur = cur[:cut]
            cands.append(cur)
        for c in cands:
            try:
                return json.loads(self._close_json(c))
            except Exception:
                continue
        return None

    def _close_json(self, txt):
        stack = []
        instr = False
        esc = False
        for ch in txt:
            if instr:
                if esc:
                    esc = False
                elif ch == "\\":
                    esc = True
                elif ch == '"':
                    instr = False
                continue
            if ch == '"':
                instr = True
            elif ch in "{[":
                stack.append("}" if ch == "{" else "]")
            elif ch in "}]" and stack:
                stack.pop()
        out = txt
        if instr:
            out += '"'
        out = out.rstrip().rstrip(",")
        while out.endswith(":") or out.endswith(",{"):
            out = out[:-1].rstrip().rstrip(",")
        out += "".join(reversed(stack))
        return out

    def _looks_like_mcq(self, text):
        t = text or ""
        if len(t) < 40:
            return False
        marks = len(OPT_RE.findall(t))
        return marks >= 2 and bool(ASK_RE.search(t))

    def _wrap_up(self, provider, messages, max_steps):
        if self.cancel.is_set():
            return ""
        msgs = list(messages)
        msgs.append({"role": "user", "content": "步数到顶了（%d 步）。不要再调工具，直接用中文把目前掌握的结论、已完成的部分、还差什么讲清楚。" % max_steps})
        try:
            res = self.runner.call(provider, msgs, on_delta=None, cancel=self.cancel, on_retry=None)
            text = (getattr(res, "text", "") or "").strip()
            if text and not self._parse_tool(text):
                if self.io.on_step:
                    self.io.on_step({"kind": "note", "title": "步数到顶，已让模型收尾汇总", "detail": text[:300], "ok": True})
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

    def _special(self, name, args):
        c = self.io
        if name == "ask_user":
            if getattr(self, "_asked", 0) >= 1:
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
            self._asked = getattr(self, "_asked", 0) + 1
            return questions.payload_for_model(spec, res.get("answers") or {}, bool(res.get("skipped")))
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

    def _ask(self, name, args):
        if not self.io.approve:
            return False
        try:
            return bool(self.io.approve(name, args))
        except Exception:
            return False

    def _parse_tool(self, text):
        if not text:
            return None
        m = FENCE_RE.search(text)
        cand = m.group(1) if m else None
        if not cand:
            m2 = RAW_RE.search(text.strip())
            if m2:
                cand = m2.group(0)
        if not cand:
            stripped = text.strip()
            if stripped.startswith("```"):
                body = stripped.split("\n", 1)[1] if "\n" in stripped else stripped[3:]
                if body.rstrip().endswith("```"):
                    body = body.rstrip()[:-3]
                cand = body.strip()
            elif stripped.startswith("{"):
                cand = stripped
        if not cand:
            return None
        obj = None
        for text_try in (cand, cand.replace("\n", " "), self._close_json(cand), self._close_json(cand.replace("\n", " "))):
            try:
                obj = json.loads(text_try)
                break
            except Exception:
                continue
        if obj is None:
            obj = self._salvage_json(cand)
        return obj if isinstance(obj, dict) and obj.get("tool") else None

    def _persist(self, user_text, answer):
        self.history.append({"role": "user", "content": user_text})
        self.history.append({"role": "assistant", "content": answer})
        if len(self.history) > 200:
            self.history = self.history[-200:]

    def _remember(self, user_text, answer):
        try:
            if "记住" in (user_text or "") and answer:
                MEM.add(user_text.strip()[:500], ["用户要求"], "user")
            MEM.add_summary((user_text or "").strip()[:120] + " → " + (answer or "").strip()[:200])
        except Exception:
            pass
