import os
import queue
import threading
import time
import tkinter as tk
from tkinter import ttk, messagebox

from core.agent import Agent, IO
from core.config import Store, Sessions
from core.fleet import Fleet, FleetIO
from core.logs import LOG
from core import asr, commands, context
from core import tools as toolmod
from core import undo as undolib
from core import voice as voicelib
from core.memory import MEM
from core import policy as policy
from core.runner import Runner
from core.tasks import TaskManager
from . import theme
from .approve import ApproveDialog
from .ask import AskDialog
from .chat import ChatView, Composer
from .fleet import FleetPanel
from .panels import StepsPanel, WorkPanel, LogPanel, MemoryPanel, style_ttk
from .plan import PlanPanel
from .settings import Settings
from .voice import VoicePanel
from .tutorial import Tutorial

def _k(n):
    n = int(n or 0)
    if n >= 10000:
        return "%.1fk" % (n / 1000.0)
    return str(n)


PROVIDER_LABEL = {"pollinations": "Pollinations 免登录", "custom": "OpenAI 兼容", "inject": "网页注入"}


class App(tk.Tk):
    def __init__(self):
        tk.Tk.__init__(self)
        self.cfg = Store()
        self.cfg_issues = self.cfg.validate()
        self.voice = voicelib.bind(self.cfg)
        self.sessions = Sessions()
        theme.init_scale(self)
        style_ttk(self)
        self.title("蜥蜴AI Agent")
        self.configure(bg=theme.BG)
        geo = self.cfg.get("window") or "1280x800"
        try:
            gw, gh = [int(x) for x in str(geo).lower().split("x")]
        except Exception:
            gw, gh = 1280, 800
        self.geometry("%dx%d" % (theme.px(gw), theme.px(gh)))
        self.minsize(theme.px(1000), theme.px(620))
        self.q = queue.Queue()
        self.tasks = TaskManager(on_event=lambda ev: self.q.put(("task_ev", ev)))
        self.agent = None
        self.session_id = None
        self.worker = None
        self.busy = False
        self.sess_query = ""
        self.history = []
        self.toast_job = None
        self.build()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(60, self.pump)
        LOG.info("app", "启动完成 线路=%s 模型=%s 缩放=%.2f" % (self.cfg.get("provider"), self.cfg.get("model"), theme.SCALE))
        if self.cfg_issues:
            LOG.warn("config", "；".join(self.cfg_issues))
            self.chat.append_system("配置已自动修正：" + "；".join(self.cfg_issues[:3]))
        self.check_engine()

    def build(self):
        head = theme.frame(self, bg=theme.PANEL)
        head.pack(fill="x")
        brand = theme.frame(head, bg=theme.PANEL)
        brand.pack(side="left", padx=theme.px(14), pady=theme.px(10))
        dot = tk.Canvas(brand, width=theme.px(10), height=theme.px(10), bg=theme.PANEL, highlightthickness=0)
        dot.create_oval(0, 0, theme.px(10), theme.px(10), fill=theme.ACCENT, outline="")
        dot.pack(side="left", padx=(0, theme.px(8)))
        theme.label(brand, "蜥蜴AI Agent", "h2", bg=theme.PANEL).pack(side="left")
        theme.label(brand, "  本地桌面智能体 · 免登录", "tiny", fg=theme.DIM, bg=theme.PANEL).pack(side="left")
        right = theme.frame(head, bg=theme.PANEL)
        right.pack(side="right", padx=theme.px(14))
        theme.button(right, "设置", self.open_settings, small=True).pack(side="right", padx=(theme.px(6), 0))
        theme.button(right, "教程", self.open_tutorial, small=True).pack(side="right", padx=(theme.px(6), 0))
        theme.button(right, "新会话", self.new_session, small=True).pack(side="right", padx=(theme.px(6), 0))
        self.prov_lbl = theme.label(right, "", "tiny", fg=theme.SUB, bg=theme.PANEL)
        self.prov_lbl.pack(side="right", padx=theme.px(10))
        theme.separator(self).pack(fill="x")

        body = theme.frame(self, bg=theme.BG)
        body.pack(fill="both", expand=True)

        side = theme.frame(body, bg=theme.PANEL2, width=theme.px(200))
        side.pack(side="left", fill="y")
        side.pack_propagate(False)
        theme.label(side, "会话", "small", fg=theme.SUB, bg=theme.PANEL2).pack(anchor="w", padx=theme.px(12), pady=(theme.px(10), theme.px(4)))
        qrow = theme.frame(side, bg=theme.PANEL2)
        qrow.pack(fill="x", padx=theme.px(6), pady=(0, theme.px(4)))
        self.sess_q = theme.entry(qrow, width=10)
        self.sess_q.pack(fill="x", ipady=theme.px(2))
        self.sess_q.bind("<Return>", lambda e: self.refresh_sessions())
        self.sess_list = tk.Listbox(side, bg=theme.PANEL2, fg=theme.TEXT, selectbackground="#26455c", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none")
        self.sess_list.pack(fill="both", expand=True, padx=theme.px(6))
        self.sess_list.bind("<<ListboxSelect>>", self.on_session_pick)
        srow = theme.frame(side, bg=theme.PANEL2)
        srow.pack(fill="x", padx=theme.px(6), pady=theme.px(8))
        theme.button(srow, "新建", self.new_session, small=True).pack(side="left")
        theme.button(srow, "删除", self.del_session, small=True, kind="danger").pack(side="left", padx=theme.px(4))
        theme.button(srow, "刷新", self.refresh_sessions, small=True).pack(side="right")
        srow2 = theme.frame(side, bg=theme.PANEL2)
        srow2.pack(fill="x", padx=theme.px(6), pady=(0, theme.px(8)))
        theme.button(srow2, "改名", self.rename_session, small=True).pack(side="left")
        theme.button(srow2, "导出", self.export_session, small=True).pack(side="left", padx=theme.px(4))
        theme.button(srow2, "搜索", self.refresh_sessions, small=True).pack(side="right")

        center = theme.frame(body, bg=theme.BG)
        center.pack(side="left", fill="both", expand=True)
        self.chat = ChatView(center, self)
        self.chat.pack(fill="both", expand=True, padx=theme.px(2), pady=(theme.px(2), 0))
        self.composer = Composer(center, self)
        self.composer.pack(fill="x")

        rightbox = theme.frame(body, bg=theme.PANEL, width=theme.px(380))
        rightbox.pack(side="right", fill="y")
        rightbox.pack_propagate(False)
        self.nb = ttk.Notebook(rightbox)
        self.nb.pack(fill="both", expand=True, padx=theme.px(4), pady=theme.px(6))
        self.steps = StepsPanel(self.nb, self)
        self.plan_panel = PlanPanel(self.nb, self)
        self.work = WorkPanel(self.nb, self)
        self.logs = LogPanel(self.nb, self)
        self.mem = MemoryPanel(self.nb, self)
        self.fleet_panel = FleetPanel(self.nb, self)
        self.voice_panel = VoicePanel(self.nb, self)
        self.nb.add(self.steps, text="步骤")
        self.nb.add(self.plan_panel, text="计划")
        self.nb.add(self.work, text="工作流")
        self.nb.add(self.fleet_panel, text="编队")
        self.nb.add(self.voice_panel, text="语音")
        self.nb.add(self.logs, text="日志")
        self.nb.add(self.mem, text="记忆")

        self.status = theme.frame(self, bg=theme.PANEL2)
        self.status.pack(fill="x")
        self.status_lbl = theme.label(self.status, "", "tiny", fg=theme.SUB, bg=theme.PANEL2)
        self.status_lbl.pack(side="left", padx=theme.px(12), pady=theme.px(4))
        self.toast_lbl = theme.label(self.status, "", "tiny", fg=theme.ACCENT, bg=theme.PANEL2)
        self.toast_lbl.pack(side="right", padx=theme.px(12))
        self.refresh_sessions()
        self.update_status()

    def check_engine(self):
        prov = self.cfg.get("provider")
        model = self.cfg.get("model") or "-"
        self.prov_lbl.configure(text="%s · %s" % (PROVIDER_LABEL.get(prov, prov), model))
        from core import screen
        st = screen.ocr_status()
        if not st["ok"]:
            self.chat.append_system("系统 OCR 不可用（%s），读屏幕会退化为截图" % st["note"])
        self.chat.append_system("线路就绪：%s / %s" % (PROVIDER_LABEL.get(prov, prov), model))

    def on_config_saved(self):
        self.check_engine()
        self.update_status()
        self.toast("设置已保存")

    def update_status(self):
        if self.agent is not None:
            u = self.agent.runner.usage
        elif getattr(self, "fleet", None) is not None:
            u = self.fleet.usage
        else:
            u = {"calls": 0, "retries": 0, "seconds": 0.0}
        avg = (u["seconds"] / u["calls"]) if u.get("calls") else 0.0
        mode = "编队" if (self.cfg.get("mode") or "solo").lower() == "fleet" else "单脑"
        act = len(self.tasks.active())
        perm = policy.describe(self.cfg)
        ctx_chars = context.chars(self.history)
        bud = context.budget(self.cfg)
        self.status_lbl.configure(text="%s · %s · 调用 %d · 重试 %d · %.1fs · 步骤 %d · 记忆 %d · 上下文 %s/%s 字 · 后台 %d" % (mode, perm, u.get("calls", 0), u.get("retries", 0), avg, len(self.steps.data), len(MEM.all()), _k(ctx_chars), _k(bud), act))

    def toast(self, text, ms=2600):
        self.toast_lbl.configure(text=text)
        if self.toast_job:
            try:
                self.after_cancel(self.toast_job)
            except Exception:
                pass
        self.toast_job = self.after(ms, lambda: self.toast_lbl.configure(text=""))

    def open_settings(self):
        Settings(self, self)

    def cycle_policy(self):
        m = policy.cycle(self.cfg)
        self.composer.sync_policy()
        self.update_status()
        self.toast("权限：%s" % policy.LABEL.get(m, m))
        LOG.info("ui", "权限模式切换为 %s" % m)

    def toggle_plan_mode(self):
        on = not policy.plan_mode(self.cfg)
        self.cfg.set("plan_mode", on)
        self.cfg.save()
        self.composer.sync_policy()
        self.update_status()
        self.toast("计划模式：%s" % ("只读、先出方案" if on else "关闭，可以动手"))

    def open_tutorial(self):
        Tutorial(self)

    def refresh_sessions(self, _e=None):
        try:
            self.sess_query = self.sess_q.get().strip()
        except Exception:
            self.sess_query = ""
        self.sess_items = self.sessions.search(self.sess_query) if self.sess_query else self.sessions.list()
        self.sess_list.delete(0, "end")
        for s in self.sess_items:
            self.sess_list.insert("end", "%s  (%d)" % (s["title"][:22], s["msgs"]))
        if self.sess_query:
            self.toast("找到 %d 个会话" % len(self.sess_items))

    def current_sid(self):
        sel = self.sess_list.curselection()
        if sel and sel[0] < len(self.sess_items):
            return self.sess_items[sel[0]]["id"]
        return self.session_id

    def rename_session(self):
        sid = self.current_sid()
        if not sid:
            self.toast("先选一个会话")
            return
        from tkinter import simpledialog
        cur = self.sessions.title_of(sid)
        name = simpledialog.askstring("会话改名", "新名字（12 字内最好看）", initialvalue=cur, parent=self)
        if name is None:
            return
        name = name.strip()
        if not name:
            self.toast("名字不能为空")
            return
        self.sessions.rename(sid, name)
        self.refresh_sessions()
        self.toast("已改名")

    def export_session(self):
        sid = self.current_sid()
        if not sid:
            self.toast("先选一个会话")
            return
        from tkinter import filedialog
        default = "%s.md" % self.sessions.title_of(sid).replace("/", "_").replace("\\", "_")[:30]
        p = filedialog.asksaveasfilename(defaultextension=".md", initialfile=default, filetypes=[("Markdown", "*.md"), ("文本", "*.txt")])
        if not p:
            return
        try:
            self.sessions.export_md(sid, p)
            self.toast("已导出：%s" % os.path.basename(p))
        except Exception as e:
            self.chat.append_error("导出失败：%s" % e)

    def refresh_memory(self):
        self.mem.reload()
        self.update_status()

    def on_session_pick(self, _e=None):
        sel = self.sess_list.curselection()
        if not sel or self.busy:
            return
        self.load_session(self.sess_items[sel[0]]["id"])

    def load_session(self, sid):
        recs = self.sessions.load(sid)
        if not recs:
            return
        self.session_id = sid
        self.chat.clear()
        history = []
        for r in recs:
            role = r.get("role")
            text = r.get("text") or ""
            if role == "user":
                self.chat.append_user(text)
                history.append({"role": "user", "content": text})
            elif role == "assistant":
                self.chat.start_assistant()
                self.chat.stream_append(text)
                self.chat.end_assistant()
                history.append({"role": "assistant", "content": text})
        self.history = history[-40:]
        self.plan_panel.load_for(sid)
        self.toast("已载入会话")

    def new_session(self):
        if self.busy:
            self.toast("先停止当前任务")
            return
        self.session_id = None
        self.history = []
        self.plan_panel.clear(keep_file=False)
        self.chat.clear()
        self.chat._welcome()
        self.steps.clear()
        self.work.clear()
        self.toast("新会话")

    def del_session(self):
        sel = self.sess_list.curselection()
        if not sel:
            return
        s = self.sess_items[sel[0]]
        if messagebox.askyesno("删除会话", "删除「%s」？" % s["title"][:30]):
            self.sessions.delete(s["id"])
            self.refresh_sessions()

    def clear_chat(self):
        if self.busy:
            self.toast("先停止当前任务")
            return
        self.chat.clear()
        self.history = []
        if self.session_id:
            context.clear_digest(self.session_id)
        if self.agent is not None:
            self.agent.digest = ""

    def attach_text(self, item):
        p = item.get("path")
        try:
            size = os.path.getsize(p)
        except Exception:
            size = 0
        try:
            with open(p, "r", encoding="utf-8", errors="ignore") as f:
                head = f.read(12000)
            tail = ""
            if size > 12000:
                f.seek(max(0, size - 4000))
                tail = f.read(4000)
            text = head + ("\n…（中段省略）…\n" + tail if tail else "")
        except Exception as e:
            text = "（读取失败：%s）" % e
        return {"name": item.get("name"), "text": text}

    def send(self, text, files=None):
        spec = commands.parse(text)
        if spec:
            if not commands.known(spec):
                from core import recipes
                rec = recipes.find(self.cfg, spec.get("cmd"))
                if rec is not None:
                    body = recipes.render(rec["body"], spec.get("arg") or "")
                    self.chat.append_system("（自定义命令 /%s）" % rec["name"])
                    self.send(body, files)
                    return
            self.command(spec)
            return
        if self.busy:
            self.toast("上一个任务还在跑，点停止或等它完成")
            return
        if not self.session_id:
            self.session_id = time.strftime("%Y%m%d-%H%M%S")
        self.chat.append_user(text, files)
        self.sessions.append(self.session_id, {"role": "user", "text": text, "ts": int(time.time())})
        self.refresh_sessions()
        self.steps.clear()
        self.work.new_turn(text or "（附件）")
        attachments = [self.attach_text(f) for f in (files or [])]
        self.chat.start_assistant()
        self.busy = True
        self.composer.set_busy(True)
        self.last_req = {"text": text, "files": list(files or [])}

        io = IO()
        io.on_stream = lambda p: self.q.put(("stream", p))
        io.on_stream_reset = lambda: self.q.put(("reset", None))
        io.on_stream_done = lambda t: self.q.put(("done", t))
        io.on_step = lambda item: self.q.put(("step", item))
        io.on_tool = lambda item: self.q.put(("tool", item))
        io.on_tool_result = lambda item: self.q.put(("tool_result", item))
        io.on_final = lambda t: self.q.put(("final", t))
        io.on_error = lambda t: self.q.put(("error", t))
        io.on_retry = lambda n, e, w: self.q.put(("retry", (n, e, w)))
        io.on_usage = lambda u: self.q.put(("usage", u))
        io.on_digest = lambda d: self.q.put(("digest", d))
        io.approve = self.approve_blocking
        io.ask = self.ask_blocking
        io.plan = lambda items: self.q.put(("plan_update", items))
        mode = (self.cfg.get("mode") or "solo").lower()
        if mode == "fleet":
            fio = FleetIO()
            fio.on_event = lambda ev: self.q.put(("fleet", ev))
            fio.on_stream = lambda p: self.q.put(("stream", p))
            fio.on_stream_reset = lambda: self.q.put(("reset", None))
            fio.on_error = lambda t: self.q.put(("error", t))
            fio.on_final = lambda t: self.q.put(("final", t))
            fio.on_step = lambda item: self.q.put(("step", item))
            fio.ask = self.ask_blocking
            fio.plan = lambda items: self.q.put(("plan_update", items))
            self.agent = None
            self.fleet = Fleet(self.cfg, fio)
            self.fleet_panel.clear()
            fleet = self.fleet

            def work(cancel):
                fleet.run(text, attachments)

            self.worker = self.tasks.spawn("send", work, exclusive=True)
            return
        self.agent = Agent(self.cfg, history=self.history, io=io, runner=Runner(self.cfg), session_id=self.session_id or "")
        agent = self.agent

        def work(cancel):
            agent.run_turn(text, attachments)

        self.worker = self.tasks.spawn("send", work, exclusive=True)

    def command(self, spec):
        name = spec.get("cmd")
        arg = spec.get("arg") or ""
        if name == "help":
            self.chat.append_system(commands.help_text(self.cfg))
        elif name == "tools":
            self.chat.append_system(commands.tools_text(toolmod))
        elif name == "mode":
            v = commands.mode_value(arg)
            if not v:
                self.chat.append_system("用法：/mode 严格 | 自动 | 放开（现在：%s）" % policy.SHORT.get(policy.mode_of(self.cfg), "严格"))
                return
            self.cfg.set("approve_mode", v)
            self.cfg.set("auto_approve", v == "yolo")
            self.cfg.save()
            self.composer.sync_policy()
            self.update_status()
            self.toast("权限：%s" % policy.LABEL.get(v, v))
        elif name == "plan":
            v = commands.plan_value(arg)
            if v is None:
                self.chat.append_system("用法：/plan 开 | 关（现在：%s）" % ("开" if policy.plan_mode(self.cfg) else "关"))
                return
            self.cfg.set("plan_mode", v)
            self.cfg.save()
            self.composer.sync_policy()
            self.update_status()
            self.toast("计划模式已%s" % ("开" if v else "关"))
        elif name == "compact":
            self.compact_now()
        elif name == "undo":
            self.undo_file(arg)
        elif name == "new":
            self.new_session()
        elif name == "clear":
            self.clear_chat()
        elif name == "retry":
            self.retry_last()
        elif name == "stop":
            self.stop()
        elif name == "log":
            self.nb.select(self.logs)
            self.logs.refresh()
        elif name == "mem":
            self.mem.reload()
            self.nb.select(self.mem)
        elif name == "steps":
            self.nb.select(self.steps)
        elif name == "work":
            self.nb.select(self.work)
        elif name == "planboard":
            self.nb.select(self.plan_panel)
        elif name == "mcp":
            self.mcp_command(arg)
        elif name == "cmd":
            self.recipe_command(arg)
        elif name == "about":
            try:
                from lizard_agent import VERSION
            except Exception:
                VERSION = "?"
            wd = (self.cfg.get("workdir") or "").strip() or "未设置（用当前目录）"
            self.chat.append_system("蜥蜴AI Agent v%s\n线路：%s · 模型：%s\n工具：%d 个\n工作目录：%s\n上下文预算：%d 字（现在 %d 字）\n权限：%s" % (VERSION, self.cfg.get("provider"), self.cfg.get("model"), len(toolmod.TOOLS), wd, context.budget(self.cfg), context.chars(self.history), policy.describe(self.cfg)))
        else:
            self.chat.append_system("没有 /%s 这个命令，输入 /help 看清单" % name)

    def compact_now(self):
        if self.busy:
            self.toast("先等当前任务跑完")
            return
        older, tail = context.fold(self.history, context.KEEP_TAIL)
        if not older:
            self.toast("现在对话很短，不用压缩")
            return
        if len(context.chars(older)) < 1200:
            self.toast("更早的内容不多，压缩没意义")
            return
        sid = self.session_id or ""
        prev = context.load_digest(sid) if sid else ""

        def work(cancel):
            from core import providers
            try:
                prov = providers.build(self.cfg)
            except Exception as e:
                self.q.put(("compact_done", {"ok": False, "text": "引擎初始化失败：%s" % e}))
                return
            runner = Runner(self.cfg)
            try:
                res = runner.call(prov, context.summary_messages(older, prev), cancel=cancel)
                txt = (res.text or "").strip()
            except Exception as e:
                txt = ""
                err = str(e)[:160]
            else:
                err = ""
            if not txt:
                self.q.put(("compact_done", {"ok": False, "text": "摘要没生成（%s）" % (err or "空回复")}))
                return
            if sid:
                context.save_digest(sid, txt)
            self.q.put(("compact_done", {"ok": True, "text": txt, "folded": len(older), "tail": tail}))

        self.busy = True
        self.composer.set_busy(True)
        self.toast("正在把更早的对话压成摘要…")
        self.tasks.spawn("compact", work)

    def undo_file(self, arg=""):
        n = 1
        try:
            n = max(1, min(20, int((arg or "1").strip())))
        except Exception:
            n = 1
        if self.busy:
            self.toast("先等当前任务跑完")
            return
        done = 0
        for _ in range(n):
            rec = undolib.last(1)
            if not rec:
                break
            res = undolib.undo(rec[0])
            self.chat.append_system(("已撤销：" if res.get("ok") else "撤销失败：") + (res.get("text") or ""))
            if not res.get("ok"):
                break
            done += 1
        if not done:
            self.chat.append_system("没有可撤销的文件改动。AI 每次写文件前会自动留一份快照。")
        else:
            self.toast("已撤销 %d 处改动" % done)

    def ask_blocking(self, spec):
        evt = threading.Event()
        box = {"v": {"answers": {}, "skipped": True}}
        self.q.put(("ask", (spec, evt, box)))
        evt.wait(timeout=600)
        return box["v"]

    def approve_blocking(self, name, args):
        evt = threading.Event()
        box = {"v": False}
        self.q.put(("approve", (name, args, evt, box)))
        evt.wait(timeout=240)
        return box["v"]

    def stop(self):
        self.tasks.cancel("send")
        if self.agent:
            self.agent.stop()
        if getattr(self, "fleet", None):
            self.fleet.stop()
        self.toast("已请求停止")

    def retry_last(self):
        if self.busy:
            self.toast("任务还在跑")
            return
        req = getattr(self, "last_req", None)
        if not req:
            self.toast("没有可重试的内容")
            return
        self.chat.append_system("重试上一条请求")
        self.send(req.get("text") or "", req.get("files") or [])


    def mic_toggle(self):
        if getattr(self, "mic_on", False):
            self.mic_stop_now()
        else:
            self.mic_start()

    def mic_start(self):
        if self.busy:
            self.toast("等当前任务跑完再开麦")
            return
        from core import asr as asrmod
        rec = asrmod.Recorder()
        if not rec.start():
            self.toast("开麦失败：%s" % (rec.err or "没有输入设备"))
            self.voice_panel.say("开麦失败：%s" % (rec.err or "没有输入设备"))
            return
        self.rec = rec
        self.mic_on = True
        self.mic_done = 0
        self.mic_recognizer = asrmod.shared()
        try:
            self.mic_win = float((self.cfg.get("asr") or {}).get("window") or 2.5)
        except Exception:
            self.mic_win = 2.5
        self.composer.set_mic(True)
        self.toast("录音中，再点一次结束")
        self.after(700, self.mic_tick)

    def mic_tick(self):
        if not getattr(self, "mic_on", False):
            return
        from core import asr as asrmod
        if self.tasks.alive("mic"):
            self.after(600, self.mic_tick)
            return
        pcm = self.rec.snapshot()
        need = int(16000 * 2 * self.mic_win)
        if len(pcm) - self.mic_done >= need:
            seg = pcm[self.mic_done:]
            th = self.cfg.get_int("asr_rms", 300, 50, 5000)
            try:
                th = int(float((self.cfg.get("asr") or {}).get("rms") or th))
            except Exception:
                pass
            if asrmod.rms(seg) >= th:
                self.mic_done = len(pcm)
                rec = self.mic_recognizer

                def work(cancel, seg=seg):
                    txt = rec.transcribe(seg)
                    if txt:
                        self.q.put(("mic_text", txt))

                self.tasks.spawn("mic", work, exclusive=True)
        self.after(600, self.mic_tick)

    def mic_stop_now(self):
        if not getattr(self, "mic_on", False):
            return
        self.mic_on = False
        try:
            pcm = self.rec.snapshot()
            rest = pcm[self.mic_done:]
            self.rec.stop()
        except Exception:
            rest = b""
            try:
                self.rec.stop()
            except Exception:
                pass
        self.composer.set_mic(False)
        if rest and len(rest) > 16000:
            rec = self.mic_recognizer

            def work(cancel):
                txt = rec.transcribe(rest)
                if txt:
                    self.q.put(("mic_text", txt))
                self.q.put(("mic_state", "已停止"))

            if self.tasks.spawn("mic", work) is None:
                self.q.put(("mic_state", "上一段还在转写"))
        else:
            self.q.put(("mic_state", "已停止"))

    def read_last(self):
        text = getattr(self, "last_answer", "")
        if not text:
            self.toast("还没有可朗读的回答")
            return
        self.voice.speak(text, on_done=lambda r: self.q.put(("voice_msg", r)))
        self.toast("开始朗读")

    def toggle_auto_read(self):
        vc = dict(self.cfg.get("voice") or {})
        vc["auto_read"] = not bool(vc.get("auto_read"))
        self.cfg.set("voice", vc)
        self.cfg.save()
        self.composer.set_auto_read(vc["auto_read"])
        self.toast("自动朗读已%s" % ("开" if vc["auto_read"] else "关"))
        try:
            self.voice_panel.auto_v.set(vc["auto_read"])
        except Exception:
            pass

    def pump(self):
        try:
            for _ in range(80):
                kind, payload = self.q.get_nowait()
                self.handle(kind, payload)
        except queue.Empty:
            pass
        except Exception as e:
            LOG.err("ui", "pump 异常 %s" % e)
        finally:
            self.after(60, self.pump)

    def handle(self, kind, payload):
        if kind == "stream":
            self.chat.stream_append(payload)
        elif kind == "reset":
            self.chat.stream_reset()
        elif kind == "done":
            self.chat.flush_now()
        elif kind == "step":
            self.steps.add(payload)
            self.work.add(payload)
            if payload.get("kind") == "llm":
                self.chat.thinking_start()
            else:
                self.chat.thinking_stop()
            self.update_status()
        elif kind == "tool":
            pass
        elif kind == "tool_result":
            pass
        elif kind == "final":
            self.last_answer = payload
            self.chat.render_formatted(payload)
            self.chat.end_assistant()
            self.sessions.append(self.session_id, {"role": "assistant", "text": payload, "ts": int(time.time())})
            self.refresh_sessions()
            if self.agent is not None:
                self.history = list(getattr(self.agent, "history", []) or [])
                u = self.agent.runner.usage or {}
                avg = (u.get("seconds", 0) / u["calls"]) if u.get("calls") else 0
                self.work.end_turn(True)
                self.chat.append_meta("完成 · %d 次调用 · 重试 %d · 平均 %.1fs" % (u.get("calls", 0), u.get("retries", 0), avg))
            else:
                self.history.append({"role": "user", "content": (self.last_req or {}).get("text") or ""})
                self.history.append({"role": "assistant", "content": payload})
                self.history = self.history[-40:]
                u = getattr(self, "fleet", None).usage if getattr(self, "fleet", None) else {}
                avg = (u.get("seconds", 0) / u["calls"]) if u.get("calls") else 0
                self.work.end_turn(True)
                self.chat.append_meta("编队完成 · %d 次调用 · 失败 %d · 平均 %.1fs" % (u.get("calls", 0), u.get("fails", 0), avg))
            self.refresh_memory()
        elif kind == "voice_msg":
            self.voice_panel.on_speak(payload)
        elif kind == "voice_gen":
            self.voice_panel.on_gen(payload)
        elif kind == "asr_prog":
            self.voice_panel.on_prog(payload)
        elif kind == "asr_done":
            self.voice_panel.on_done(payload)
        elif kind == "mic_test":
            self.voice_panel.on_mic_test(payload)
        elif kind == "mic_text":
            self.composer.append_voice(payload)
        elif kind == "mic_state":
            self.toast(payload)
        elif kind == "fleet":
            self.fleet_panel.on_event(payload)
        elif kind == "fleet_ping":
            self.fleet_panel.apply_ping(payload)
        elif kind == "error":
            self.chat.stream_reset()
            self.chat.append_error(payload)
            self.work.end_turn(False)
            try:
                self.composer.retry_btn.configure(state="normal")
            except Exception:
                pass
        elif kind == "retry":
            n, e, w = payload
            self.chat.append_warn("第 %d 次重试：%s（等 %.0fs）" % (n, e, w))
        elif kind == "usage":
            self.update_status()
        elif kind == "digest":
            self.update_status()
            self.chat.append_system("更早的对话已折叠成摘要（%d 条消息），接着聊不会丢关键信息" % (payload.get("folded") or 0))
        elif kind == "compact_done":
            self.busy = False
            self.composer.set_busy(False)
            if payload.get("ok"):
                self.history = list(payload.get("tail") or [])
                self.chat.append_system("已压缩 %d 条旧消息：\n%s" % (payload.get("folded") or 0, payload.get("text") or ""))
                self.toast("压缩完成")
            else:
                self.chat.append_warn(payload.get("text") or "压缩失败")
                self.toast("压缩失败")
            self.update_status()
        elif kind == "ask":
            spec, evt, box = payload

            def got(res):
                box["v"] = res
                evt.set()
                from core import questions
                self.chat.append_system("已回答 AI 的提问：\n" + questions.render_answers(spec, res.get("answers") or {}))

            AskDialog(self, spec, got)
        elif kind == "plan_update":
            self.plan_panel.update_items(payload)
            self.nb.select(self.plan_panel)
        elif kind == "approve":
            name, args, evt, box = payload

            def done(ok):
                box["v"] = ok
                evt.set()
                if ok:
                    self.chat.append_system("已允许 %s" % name)
                else:
                    self.chat.append_warn("已拒绝 %s" % name)

            ApproveDialog(self, name, args, done)
        elif kind == "task_ev":
            self.on_task_ev(payload)
        elif kind == "end":
            self.chat.thinking_stop()
            self.busy = False
            self.composer.set_busy(False)
            self.update_status()

    def on_task_ev(self, ev):
        typ = ev.get("type")
        name = ev.get("name")
        if typ == "task_end" and not ev.get("ok"):
            if name == "send":
                self.chat.stream_reset()
                self.chat.append_error(ev.get("text") or "任务失败")
                self.work.end_turn(False)
            elif name == "compact":
                self.busy = False
                self.composer.set_busy(False)
                self.chat.append_error("压缩失败：%s" % (ev.get("text") or "未知原因"))
                self.update_status()
        elif typ == "task_done":
            self.tasks.cleanup()
            if name == "send":
                self.handle("end", None)
            self.update_status()

    def recipe_command(self, arg):
        from core import recipes
        parts = (arg or "").split(None, 2)
        sub = parts[0].lower() if parts else ""
        if sub in ("add", "new", "加") and len(parts) >= 3:
            name = parts[1]
            body = parts[2]
            title = body.splitlines()[0][:30]
            rec, err = recipes.upsert(self.cfg, name, body, title)
            if err:
                self.chat.append_system("没存上：" + err)
                return
            self.cfg.save()
            self.chat.append_system("已保存自定义命令 /%s，直接输入 /%s 你的补充要求 就能用。" % (name, name))
            return
        if sub in ("del", "rm", "删") and len(parts) >= 2:
            ok = recipes.remove(self.cfg, parts[1])
            self.cfg.save()
            self.chat.append_system(("已删除 /%s" % parts[1]) if ok else "没有 /%s 这个自定义命令" % parts[1])
            return
        if sub in ("show", "看") and len(parts) >= 2:
            rec = recipes.find(self.cfg, parts[1])
            if not rec:
                self.chat.append_system("没有 /%s" % parts[1])
                return
            self.chat.append_system("/%s　%s\n\n%s" % (rec["name"], rec["title"], rec["body"]))
            return
        self.chat.append_system(recipes.list_text(self.cfg))

    def mcp_command(self, arg):
        from core import mcp as _mcp
        from core import tools as toolmod2
        parts = (arg or "").split()
        sub = parts[0].lower() if parts else ""
        if sub in ("add", "加") and len(parts) >= 3:
            name2 = parts[1]
            spec = {"name": name2, "command": parts[2], "args": parts[3:], "env": {}, "enabled": True}
            cur = [x for x in (self.cfg.get("mcp_servers") or []) if str(x.get("name")) != name2]
            cur.append(spec)
            self.cfg.set("mcp_servers", cur)
            self.cfg.save()
            self.chat.append_system("已登记 MCP 服务 %s，试着连一下…" % name2)
            out = toolmod2.run("mcp_tools", {"server": name2}, cfg=self.cfg)
            self.chat.append_system(out.get("text") or "")
            return
        if sub in ("del", "rm", "删") and len(parts) >= 2:
            name2 = parts[1]
            cur = [x for x in (self.cfg.get("mcp_servers") or []) if str(x.get("name")) != name2]
            self.cfg.set("mcp_servers", cur)
            self.cfg.save()
            try:
                srv = _mcp.SERVERS.pop(name2, None)
                if srv:
                    srv.close()
            except Exception:
                pass
            self.chat.append_system("已移除 %s" % name2)
            return
        if sub in ("test", "测") and len(parts) >= 2:
            out = toolmod2.run("mcp_tools", {"server": parts[1], "restart": True}, cfg=self.cfg)
            self.chat.append_system(out.get("text") or "")
            return
        rows = _mcp.status(self.cfg)
        if not rows:
            self.chat.append_system("还没配置 MCP 服务。用法：\n/mcp add 名称 启动命令 参数…（例：/mcp add fs npx -y @modelcontextprotocol/server-filesystem D:\\work）\n/mcp test 名称　/mcp del 名称")
            return
        lines = ["MCP 服务："]
        for r in rows:
            lines.append("- %s：%s，工具 %d 个%s" % (r["name"], r["state"], r["tools"], ("；" + r["err"][-120:]) if r["err"] else ""))
        lines.append("")
        lines.append("用法：/mcp add 名称 命令 参数…　/mcp test 名称　/mcp del 名称")
        self.chat.append_system("\n".join(lines))

    def on_close(self):
        try:
            self.cfg.set("window", "%dx%d" % (int(self.winfo_width() / theme.PXF), int(self.winfo_height() / theme.PXF)))
            self.cfg.save()
        except Exception:
            pass
        if self.agent:
            self.agent.stop()
        if getattr(self, "fleet", None):
            self.fleet.stop()
        self.tasks.cancel_all()
        self.tasks.join_all(1.5)
        try:
            from core import mcp as _mcp
            _mcp.close_all()
        except Exception:
            pass
        self.destroy()


def main():
    app = App()
    app.mainloop()
