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
from core.memory import MEM
from core.runner import Runner
from . import theme
from .approve import ApproveDialog
from .chat import ChatView, Composer
from .fleet import FleetPanel
from .panels import StepsPanel, WorkPanel, LogPanel, MemoryPanel, style_ttk
from .settings import Settings
from .tutorial import Tutorial

PROVIDER_LABEL = {"pollinations": "Pollinations 免登录", "custom": "OpenAI 兼容", "inject": "网页注入"}


class App(tk.Tk):
    def __init__(self):
        tk.Tk.__init__(self)
        self.cfg = Store()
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
        self.agent = None
        self.session_id = None
        self.worker = None
        self.busy = False
        self.history = []
        self.toast_job = None
        self.build()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(60, self.pump)
        LOG.info("app", "启动完成 线路=%s 模型=%s 缩放=%.2f" % (self.cfg.get("provider"), self.cfg.get("model"), theme.SCALE))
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
        self.sess_list = tk.Listbox(side, bg=theme.PANEL2, fg=theme.TEXT, selectbackground="#26455c", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none")
        self.sess_list.pack(fill="both", expand=True, padx=theme.px(6))
        self.sess_list.bind("<<ListboxSelect>>", self.on_session_pick)
        srow = theme.frame(side, bg=theme.PANEL2)
        srow.pack(fill="x", padx=theme.px(6), pady=theme.px(8))
        theme.button(srow, "新建", self.new_session, small=True).pack(side="left")
        theme.button(srow, "删除", self.del_session, small=True, kind="danger").pack(side="left", padx=theme.px(6))
        theme.button(srow, "刷新", self.refresh_sessions, small=True).pack(side="right")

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
        self.work = WorkPanel(self.nb, self)
        self.logs = LogPanel(self.nb, self)
        self.mem = MemoryPanel(self.nb, self)
        self.fleet_panel = FleetPanel(self.nb, self)
        self.nb.add(self.steps, text="步骤")
        self.nb.add(self.work, text="工作流")
        self.nb.add(self.fleet_panel, text="编队")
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
        self.status_lbl.configure(text="%s · 调用 %d 次 · 重试 %d · 平均 %.1fs · 步骤 %d · 记忆 %d 条" % (mode, u.get("calls", 0), u.get("retries", 0), avg, len(self.steps.data), len(MEM.all())))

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

    def open_tutorial(self):
        Tutorial(self)

    def refresh_sessions(self):
        self.sess_items = self.sessions.list()
        self.sess_list.delete(0, "end")
        for s in self.sess_items:
            self.sess_list.insert("end", "%s  (%d)" % (s["title"][:22], s["msgs"]))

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
        self.toast("已载入会话")

    def new_session(self):
        if self.busy:
            self.toast("先停止当前任务")
            return
        self.session_id = None
        self.history = []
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
        io.approve = self.approve_blocking
        mode = (self.cfg.get("mode") or "solo").lower()
        if mode == "fleet":
            fio = FleetIO()
            fio.on_event = lambda ev: self.q.put(("fleet", ev))
            fio.on_stream = lambda p: self.q.put(("stream", p))
            fio.on_stream_reset = lambda: self.q.put(("reset", None))
            fio.on_error = lambda t: self.q.put(("error", t))
            fio.on_final = lambda t: self.q.put(("final", t))
            fio.on_step = lambda item: self.q.put(("step", item))
            self.agent = None
            self.fleet = Fleet(self.cfg, fio)
            self.fleet_panel.clear()
            fleet = self.fleet

            def work():
                try:
                    fleet.run(text, attachments)
                except Exception as e:
                    self.q.put(("error", "编队未捕获异常：%s: %s" % (type(e).__name__, e)))
                finally:
                    self.q.put(("end", None))

            self.worker = threading.Thread(target=work, daemon=True)
            self.worker.start()
            return
        self.agent = Agent(self.cfg, history=self.history, io=io, runner=Runner(self.cfg))
        agent = self.agent

        def work():
            try:
                agent.run_turn(text, attachments)
            except Exception as e:
                self.q.put(("error", "未捕获异常：%s: %s" % (type(e).__name__, e)))
            finally:
                self.q.put(("end", None))

        self.worker = threading.Thread(target=work, daemon=True)
        self.worker.start()

    def approve_blocking(self, name, args):
        evt = threading.Event()
        box = {"v": False}
        self.q.put(("approve", (name, args, evt, box)))
        evt.wait(timeout=240)
        return box["v"]

    def stop(self):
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
        elif kind == "end":
            self.chat.thinking_stop()
            self.busy = False
            self.composer.set_busy(False)
            self.update_status()

    def on_close(self):
        try:
            self.cfg.set("window", "%dx%d" % (int(self.winfo_width() / theme.PXF), int(self.winfo_height() / theme.PXF)))
            self.cfg.save()
        except Exception:
            pass
        if self.agent:
            self.agent.stop()
        self.destroy()


def main():
    app = App()
    app.mainloop()
