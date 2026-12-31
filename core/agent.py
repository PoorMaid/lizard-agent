import json
import re
import threading
import time

from . import capabilities, checkpoints, context, engines, errors, flowgraph, hooks, jobs, plan, policy, project, prompts, providers, questions, recovery, taskrun, toolparse, tools, workspace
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
        self.task = None
        self.act = None


class Agent(object):
    def __init__(self, cfg, history=None, io=None, runner=None, session_id="", task_store=None):
        self.cfg = cfg
        self.io = io or IO()
        self.history = list(history or [])
        self.runner = runner or Runner(cfg)
        self.cancel = Cancel()
        self.lock = threading.Lock()
        self.session_id = session_id or ""
        self.task_store = task_store or taskrun.Store()
        self.task = self.task_store.current(self.session_id) if self.session_id else None
        self._turn_text = ""
        self.digest = context.load_digest(self.session_id) if self.session_id else ""
        self.provider = None
        self.opts = cfg
        self._switched = False
        self._asked = 0
        self._scope_pending = False
        self._verified = False
        self._verify_rounds = 0
        self._verify_limited = False
        self._auto_retries = {}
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
        task_block = taskrun.prompt_block(self.task)
        return prompts.agent_system(tools.tool_doc(self.cfg), mem_block, rules, task_block)

    def _note(self, title, detail="", ok=True):
        if self.io.on_step:
            self.io.on_step({"kind": "note", "title": title, "detail": detail, "ok": ok})

    def _task_event(self):
        if not self.task or not self.io.task:
            return
        try:
            self.io.task(taskrun.public(self.task))
        except Exception as e:
            LOG.warn("taskrun", "推送任务失败：%s" % e)

    def _task_recovery(self, title, note="", step_id="", files=None):
        if not self.task:
            return
        cp = str((self.cp or {}).get("id") or "")
        if not cp:
            return
        try:
            taskrun.add_recovery(self.task, cp, title, note, step_id, files)
        except Exception as e:
            LOG.warn("taskrun", "记录恢复点失败：%s" % e)

    def _task_retry(self, error=""):
        if not self.task or "【跳过】" in str(error or ""):
            return
        try:
            step = taskrun.note_retry(self.task, error=error)
            if step and int(step.get("attempts") or 0) == 2:
                taskrun.add_risk(self.task, "同一阶段已重试 2 次：%s" % str(error or "")[:300])
            self._task_event()
        except Exception as e:
            LOG.warn("taskrun", "记录重试失败：%s" % e)

    def _task_pause(self, note=""):
        if not self.task:
            return
        try:
            if self.task.get("status") not in ("done", "failed"):
                taskrun.pause(self.task, note)
                self._task_event()
        except Exception as e:
            LOG.warn("taskrun", "暂停任务失败：%s" % e)

    def _task_evidence(self, name, args, ok, text):
        if not self.task:
            return
        if name not in ("fs_write", "fs_edit", "fs_copy", "fs_move", "project_check", "sh_run", "term_send") and not str(name or "").startswith("git_"):
            return
        try:
            path = str((args or {}).get("path") or "")
            if name in ("fs_write", "fs_edit"):
                taskrun.add_evidence(self.task, "file", ("写入 " if name == "fs_write" else "修改 ") + (path or "文件"), text, path, ok)
                taskrun.mark_verification_stale(self.task)
                self._task_recovery(("写入 " if name == "fs_write" else "修改 ") + (path or "文件"), text[:300], files=[path] if path else [])
            elif name in ("fs_copy", "fs_move"):
                taskrun.add_evidence(self.task, "file", ("复制 " if name == "fs_copy" else "移动 ") + (path or "文件"), text, path, ok)
                taskrun.mark_verification_stale(self.task)
                self._task_recovery(("复制 " if name == "fs_copy" else "移动 ") + (path or "文件"), text[:300], files=[path] if path else [])
            elif name == "project_check":
                if str(text or "").startswith("【跳过】"):
                    taskrun.add_evidence(self.task, "note", "项目校验跳过", text, "", True)
                else:
                    taskrun.add_evidence(self.task, "test", "项目校验", text, "", ok)
            elif name.startswith("git_"):
                taskrun.add_evidence(self.task, "git", "Git：" + name, text, str((args or {}).get("path") or (args or {}).get("add_path") or ""), ok)
            else:
                label = "终端命令：" if name == "term_send" else "命令："
                taskrun.add_evidence(self.task, "command", label + str((args or {}).get("command") or "")[:120], text, str((args or {}).get("cwd") or ""), ok)
            self._task_event()
        except Exception as e:
            LOG.warn("taskrun", "记录证据失败：%s" % e)

    def _sleep(self, seconds):
        end = time.time() + max(0.0, float(seconds or 0))
        while time.time() < end:
            if self.cancel.is_set():
                return False
            time.sleep(min(0.1, max(0.01, end - time.time())))
        return not self.cancel.is_set()

    def _auto_recover(self, name, args, error):
        if not name or not recovery.safe_tool(name):
            return None
        meta = tools.meta_of(name, self.cfg)
        if meta is None or meta.get("special"):
            return None
        if policy.denied(self.cfg, name, args):
            return None
        if policy.needs_approval(self.cfg, name, meta, args):
            return None
        try:
            key = name + "|" + json.dumps(args or {}, ensure_ascii=False, sort_keys=True)
        except Exception:
            key = name + "|" + str(args or "")
        attempt = int(self._auto_retries.get(key) or 0)
        if not recovery.can_retry(name, error, attempt, 1):
            return None
        self._auto_retries[key] = attempt + 1
        self._note("自动补偿", "%s 遇到临时故障，准备第 %d 次重试：%s" % (name, attempt + 1, str(error or "")[:240]), False)
        if not self._sleep(recovery.delay(attempt)):
            return None
        try:
            ok, text = self._exec(name, args)
        except Exception as e:
            ok, text = False, "自动补偿执行失败：%s" % str(e)[:300]
        self._note("%s 自动补偿" % ("✓" if ok else "✗"), (text or "")[:900], ok)
        return ok, text

    def _task_continue_intent(self, text):
        if not self.task or self.task.get("status") not in ("paused", "blocked"):
            return
        if not re.search(r"(继续|接着|恢复|往下|续跑|continue|resume)", str(text or ""), re.I):
            return
        try:
            taskrun.resume(self.task)
            self._task_recovery("用户要求继续", str(text or "")[:200])
            self._task_event()
            self._note("任务继续", "已把任务恢复为进行中，从恢复点接着推进", True)
        except Exception as e:
            LOG.warn("taskrun", "恢复任务失败：%s" % e)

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
        self._turn_text = text
        self._asked = 0
        self._scope_pending = False
        self._verified = False
        self._verify_rounds = 0
        self._verify_limited = False
        if attachments:
            extra = []
            for item in attachments:
                extra.append("【附件 %s】\n%s" % (item.get("name") or "文件", (item.get("text") or "")[:8000]))
            text = text + "\n\n" + "\n\n".join(extra)
        if self.cp:
            checkpoints.finish(self.cp, "")
        self.cp = checkpoints.begin(self.cfg, self.session_id, text[:80])
        self._auto_retries = {}
        self._task_continue_intent(text)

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
        hint = self._scope_hint(text)
        self._scope_pending = bool(hint)
        if hint:
            messages.append({"role": "system", "content": hint})
            self._note("先问清范围再动手", "这句话是范围型清理/删除请求，已要求模型先弹选择", True)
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
            done_noted = False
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
            if c.on_step and not done_noted:
                done_noted = True
                c.on_step({"kind": "llm_done", "title": "第 %d 步 · 用时 %.1fs" % (step + 1, cost), "detail": (raw.strip()[:400] or "(空)"), "ok": True, "cost": cost})
            head = raw.lstrip()
            toolish = toolparse.has_tool_block(raw)
            if call is None and fixes < 3 and (head[:1] in ("`", "{") or toolish) and len(head) > 12:
                fixes += 1
                if c.on_stream_reset:
                    c.on_stream_reset()
                messages.append({"role": "assistant", "content": raw.strip()[:2000]})
                messages.append({"role": "user", "content": "【格式纠正】你写了工具块，但它不是完整合法的 JSON，或者参数结构不对。不要解释，重新只输出一个完整工具块：\nask_user 写法：{\"tool\":\"ask_user\",\"args\":{\"title\":\"…\",\"questions\":[{\"question\":\"…\",\"options\":[{\"label\":\"…\",\"desc\":\"…\"}]}]}}\nask_batch 写法：{\"tool\":\"ask_batch\",\"args\":{\"asks\":[{\"title\":\"…\",\"questions\":[{\"question\":\"…\",\"options\":[{\"label\":\"…\",\"desc\":\"…\"}]}]}]}}\n注意：asks 里每一项是一组问题；每个问题必须有 question 和 2~4 个 options。不要把选项直接塞成 questions 列表。"})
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
                if toolish:
                    clean = toolparse.strip_tool_blocks(raw)
                    if c.on_stream_reset:
                        c.on_stream_reset()
                    if clean:
                        if c.on_stream:
                            c.on_stream(clean)
                        raw = clean
                    else:
                        clean = "工具调用格式没有通过校验，我没有执行它。请重新说明你要查或要改的内容，或让我先按只读方式检查。"
                        if c.on_stream:
                            c.on_stream(clean)
                        raw = clean
                    self._note("工具块未执行，已隐藏原始 JSON", "已阻止把内部工具格式直接显示给用户", False)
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
                    if not ok2:
                        fixed2 = self._auto_recover(n2, a2, obs2)
                        if fixed2 is not None:
                            ok2, obs2 = fixed2
                    if c.on_tool_result:
                        c.on_tool_result({"tool": n2, "ok": ok2, "text": obs2})
                    self._task_evidence(n2, a2, ok2, obs2)
                    if not ok2:
                        self._task_retry("%s：%s" % (n2, obs2))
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
                self._task_retry("%s：重复调用" % name)
                messages.append({"role": "user", "content": "【工具观察 %s】\n%s" % (name, obs)})
                if repeats >= 3:
                    self._task_pause("连续重复调用，等待人工接管")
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
                if self._scope_pending and self._asked < 1 and name not in ("ask_user", "ask_batch"):
                    ok = False
                    obs = "【先别动手】这一轮是范围不明的清理/删除/整理请求，必须先让用户选具体目标。现在先调用 ask_user 或 ask_batch，给出 2~4 个具体选项；用户答完再执行任何命令或写文件。"
                    if c.on_tool_result:
                        c.on_tool_result({"tool": name, "ok": False, "text": obs})
                    self._note("已拦下先斩后奏的 %s" % (name or "工具"), obs, False)
                    messages.append({"role": "user", "content": "【工具观察 %s】\n%s" % (name, obs)})
                    continue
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
            self._task_evidence(name, args, ok, obs)
            if not ok:
                fixed = self._auto_recover(name, args, obs)
                if fixed is not None:
                    ok, obs = fixed
                    self._task_evidence(name, args, ok, obs)
            if not ok:
                if "用户拒绝" in obs:
                    self._task_pause("等待用户确认：" + (name or "工具"))
                else:
                    self._task_retry("%s：%s" % (name or "工具", obs))
            self._note("%s %s" % ("✓" if ok else "✗", name or "未命名"), obs[:1200], ok)
            messages.append({"role": "user", "content": "【工具观察 %s】\n%s" % (name, obs[:8000])})
            if ok and name in ("fs_write", "fs_edit"):
                conf = self.cfg.get("verify") or {}
                if conf.get("auto"):
                    try:
                        max_rounds = max(1, min(10, int(conf.get("max_rounds") or 3)))
                    except Exception:
                        max_rounds = 3
                    if self._verify_rounds >= max_rounds:
                        if not self._verify_limited:
                            self._verify_limited = True
                            note = "自动校验已连续 %d 轮失败，先停。把失败位置修掉后，再手动跑 project_check。" % max_rounds
                            self._note("自动校验到上限", note, False)
                            messages.append({"role": "user", "content": "【自动校验】\n" + note})
                    else:
                        self._verify_rounds += 1
                        try:
                            with workspace.scope(project.workdir(self.cfg)):
                                chk = tools.run("project_check", {}, cfg=self.cfg)
                        except Exception as e:
                            chk = {"ok": False, "text": "自动校验没跑起来：%s" % e}
                        ok_chk = bool(chk.get("ok"))
                        body = chk.get("text") or ""
                        if chk.get("skipped"):
                            self._verify_rounds = max(0, self._verify_rounds - 1)
                            self._note("自动校验跳过", body[:1200], True)
                            messages.append({"role": "user", "content": "【自动校验】\n%s\n这轮没有可运行的校验命令，不计入失败；配置校验命令后才会门禁。" % body[:6000]})
                        else:
                            self._task_evidence("project_check", {}, ok_chk, body)
                            self._note("%s 自动校验第 %d/%d 轮" % ("✓" if ok_chk else "✗", self._verify_rounds, max_rounds), body[:1200], ok_chk)
                            messages.append({"role": "user", "content": "【自动校验（第 %d/%d 轮，改完文件后自动跑的）】\n%s" % (self._verify_rounds, max_rounds, body[:6000])})
                            if ok_chk:
                                self._verified = True
                                self._verify_rounds = 0
                                self._verify_limited = False
                            else:
                                self._verified = False
            if step == max_steps - 1:
                self._task_recovery("自动暂停：达到最大步数", "下一步可以从这里继续")
                self._task_pause("达到最大步数 %d，等待继续" % max_steps)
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

    def _scope_hint(self, text):
        t = str(text or "").strip()
        if not t or not self.io.ask:
            return ""
        if re.search(r"(看着办|你决定|按默认|随便|先问我|让我选)", t):
            return ""
        if not re.search(r"(清理|清一下|删除|删掉|卸载|覆盖|重置|整理)", t):
            return ""
        if re.search(r"([A-Za-z]:\\|/|\.[A-Za-z0-9]{1,8}\b|盘|目录|文件夹|路径|缓存|日志|下载|临时|temp|软件|程序|浏览器|注册表|附件)", t, re.I):
            return ""
        return "【本轮前置约束】用户这句话是范围型清理/删除/整理请求，但没有指定具体文件、目录、软件或保留项。你必须在任何工具调用前先用 ask_user（或 ask_batch）让用户选具体目标；不要先长篇解释，不要先猜，不要先扫描整台电脑。选项至少 2 个，必须具体到目录/文件/软件，不能写“是/否”。用户选完再动手。"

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
                return "（失败）没有有效问题。要写成 {\"asks\":[{\"title\":\"…\",\"questions\":[{\"question\":\"…\",\"options\":[{\"label\":\"…\",\"desc\":\"…\"}]}]}]}，最多 8 步、每步最多 4 问、每问 2~4 个选项。"
            if not c.ask:
                return "（失败）当前界面不支持弹窗提问，自己按最合理的方式继续。"
            self._asked += 1
            flow = any(s.get("_flow") for s in sets)
            out = []
            trail = []
            cur = sets[0]
            seen = set()
            tip = 0
            while cur is not None and len(out) < 8:
                sid = cur.get("_id") or ("s%d" % (tip + 1))
                if sid in seen:
                    out.append("第 %d 步「%s」\n（分支回到已问过的步骤，已停止，避免死循环）" % (len(out) + 1, cur["title"]))
                    break
                seen.add(sid)
                payload = dict(cur)
                payload["index"] = len(out) + 1
                payload["total"] = len(sets)
                payload["trail"] = " → ".join(trail)
                try:
                    res = c.ask(payload) or {}
                except Exception as e:
                    out.append("第 %d 步「%s」没弹出来：%s" % (len(out) + 1, cur["title"], e))
                    break
                answers = res.get("answers") or {}
                out.append("第 %d 步「%s」\n%s" % (len(out) + 1, cur["title"], questions.render_answers(cur, answers)))
                for q in cur.get("questions") or []:
                    val = answers.get(q.get("id"))
                    if isinstance(val, list):
                        trail.extend(str(x) for x in val)
                    elif val:
                        trail.append(str(val))
                if res.get("skipped"):
                    break
                cur = questions.next_spec(sets, cur, res.get("answers") or {}, flow) if flow else (sets[tip + 1] if tip + 1 < len(sets) else None)
                tip += 1
            return "用户连续答完了 %d 步问题：\n\n%s\n（已经问过，不要再用 ask_user / ask_batch 重复问，按这些选择继续做。）" % (len(out), "\n\n".join(out))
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
            if self.session_id:
                old_steps = {x.get("id"): x.get("status") for x in ((self.task or {}).get("steps") or [])}
                try:
                    if self.task is None or self.task.get("status") in ("done", "failed"):
                        self.task = taskrun.new(store=self.task_store, session_id=self.session_id, goal=self._turn_text, acceptance=(args or {}).get("acceptance"), steps=items)
                        self._task_recovery("任务开始：" + (self.task.get("title") or "未命名"), self.task.get("goal") or "")
                    else:
                        if (args or {}).get("acceptance"):
                            taskrun.sync_acceptance(self.task, (args or {}).get("acceptance"))
                        taskrun.sync_plan(self.task, items)
                    for step in self.task.get("steps") or []:
                        if step.get("status") == "done" and old_steps.get(step.get("id")) != "done":
                            self._task_recovery("完成：" + (step.get("text") or ""), "", step.get("id") or "")
                    self._task_event()
                except Exception as e:
                    LOG.warn("taskrun", "计划同步失败：%s" % e)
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
