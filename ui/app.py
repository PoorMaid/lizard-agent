import json
import os
import queue
import shlex
import threading
import time
import tkinter as tk
from tkinter import messagebox

from core.agent import Agent, IO
from core.config import Store, Sessions
from core.fleet import Fleet, FleetIO
from core.logs import LOG
from core import appcontrol, capabilities, commands, context
from core import checkpoints as cplib
from core import hooks as hookslib
from core import buildtools, gitenv, goenv, javaenv, nodeenv, pythonenv
from core import rules as ruleslib
from core import skills as skillslib
from core import schedule as schedlib
from core import update as updatelib
from core import tools as toolmod
from core import undo as undolib
from core import voice as voicelib
from core.memory import MEM
from core import policy as policy
from core.runner import Runner
from core.tasks import TaskManager
from . import theme, icons
from .approve import ApproveDialog
from .ask import AskDialog
from .chat import ChatView, Composer
from .files import FilesPanel
from .fleet import FleetPanel
from .panels import StepsPanel, WorkPanel, LogPanel, MemoryPanel, style_ttk
from .sched import SchedPanel
from .ext import ExtPanel
from .skills import SkillsPanel
from .policy import PolicyPanel
from .checkpoints import CheckpointsPanel
from .inspector import Inspector
from .diagnostics import DiagnosticsPanel
from .components import ComponentsPanel
from .search import SearchWindow
from .plan import PlanPanel
from .settings import Settings
from .voice import VoicePanel
from .tutorial import Tutorial

def _k(n):
    n = int(n or 0)
    if n >= 10000:
        return "%.1fk" % (n / 1000.0)
    return str(n)


PROVIDER_LABEL = {"agent123": "Agent123 免登录", "chagpt": "chagpt.ai 免登录", "gptme": "gpt.me 免登录", "pollinations": "Pollinations 免登录", "custom": "OpenAI 兼容", "inject": "网页注入"}


class App(tk.Tk):
    def __init__(self):
        tk.Tk.__init__(self)
        self.cfg = Store()
        self.cfg_issues = self.cfg.validate()
        try:
            nodeenv.activate()
        except Exception:
            pass
        try:
            pythonenv.activate()
        except Exception:
            pass
        try:
            gitenv.activate()
        except Exception:
            pass
        try:
            goenv.activate()
        except Exception:
            pass
        try:
            javaenv.activate()
        except Exception:
            pass
        try:
            buildtools.activate()
        except Exception:
            pass
        self.voice = voicelib.bind(self.cfg)
        self.sessions = Sessions()
        theme.init_scale(self)
        style_ttk(self)
        self.title("蜥蜴AI Agent")
        icons.apply(self)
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
        self.settings_win = None
        self.hotkey = None
        self.hotkey_ok = False
        self.hotkey_err = ""
        self.sched_store = schedlib.Schedule()
        self.sched_lock = threading.Lock()
        self.scheduler = schedlib.Scheduler(self.sched_store, self.run_scheduled, on_event=lambda ev: self.q.put(("sched_ev", ev)), enabled=lambda: bool((self.cfg.get("schedule") or {}).get("enabled", True)))
        self.build()
        appcontrol.bind_ui(self._ui_action)
        self.register_caps()
        self.scheduler.start()
        self.apply_hotkey()
        try:
            self.ext_panel.refresh_hotkey()
        except Exception:
            pass
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self.after(60, self.pump)
        LOG.info("app", "启动完成 线路=%s 模型=%s 缩放=%.2f" % (self.cfg.get("provider"), self.cfg.get("model"), theme.SCALE))
        if self.cfg_issues:
            LOG.warn("config", "；".join(self.cfg_issues))
            self.chat.append_system("配置已自动修正：" + "；".join(self.cfg_issues[:3]))
        self.check_engine()
        self.maybe_auto_update()

    def build(self):
        head = theme.frame(self, bg=theme.PANEL)
        head.pack(fill="x")
        brand = theme.frame(head, bg=theme.PANEL)
        brand.pack(side="left", padx=theme.px(14), pady=theme.px(10))
        logo = icons.photo("app", 30, brand)
        if logo is not None:
            mark = tk.Label(brand, image=logo, bg=theme.PANEL, bd=0)
            mark.image = logo
            mark.pack(side="left", padx=(0, theme.px(8)))
        else:
            dot = tk.Canvas(brand, width=theme.px(10), height=theme.px(10), bg=theme.PANEL, highlightthickness=0)
            dot.create_oval(0, 0, theme.px(10), theme.px(10), fill=theme.ACCENT, outline="")
            dot.pack(side="left", padx=(0, theme.px(8)))
        theme.label(brand, "蜥蜴AI Agent", "h2", bg=theme.PANEL).pack(side="left")
        theme.label(brand, "  本地桌面智能体 · 免登录", "tiny", fg=theme.DIM, bg=theme.PANEL).pack(side="left")
        right = theme.frame(head, bg=theme.PANEL)
        right.pack(side="right", padx=theme.px(14))
        theme.button(right, "站点", lambda: self.open_settings("站点库"), small=True, icon="sites").pack(side="right", padx=(theme.px(6), 0))
        theme.button(right, "网页", self.open_web_test, small=True).pack(side="right", padx=(theme.px(6), 0))
        theme.button(right, "组件", self.open_components, small=True).pack(side="right", padx=(theme.px(6), 0))
        theme.button(right, "侧栏", self.toggle_inspector, small=True).pack(side="right", padx=(theme.px(6), 0))
        theme.button(right, "设置", self.open_settings, small=True, icon="settings").pack(side="right", padx=(theme.px(6), 0))
        theme.button(right, "环境", self.open_env, small=True).pack(side="right", padx=(theme.px(6), 0))
        theme.button(right, "教程", self.open_tutorial, small=True, icon="tutorial").pack(side="right", padx=(theme.px(6), 0))
        theme.button(right, "新会话", self.new_session, small=True, icon="chat").pack(side="right", padx=(theme.px(6), 0))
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
        theme.button(srow2, "搜索", self.open_search, small=True).pack(side="right")

        center = theme.frame(body, bg=theme.BG)
        self.center = center
        self.chat = ChatView(center, self)
        self.chat.pack(fill="both", expand=True, padx=theme.px(2), pady=(theme.px(2), 0))
        self.composer = Composer(center, self)
        self.composer.pack(fill="x")

        rightbox = theme.frame(body, bg=theme.PANEL, width=theme.px(430))
        rightbox.pack(side="right", fill="y", padx=(theme.px(2), 0))
        rightbox.pack_propagate(False)
        self.rightbox = rightbox
        self.right_visible = True
        self.nb = Inspector(rightbox)
        self.nb.pack(fill="both", expand=True)
        self.steps = StepsPanel(self.nb.body, self)
        self.file_panel = FilesPanel(self.nb.body, self)
        self.plan_panel = PlanPanel(self.nb.body, self)
        self.sched_panel = SchedPanel(self.nb.body, self)
        self.ext_panel = ExtPanel(self.nb.body, self)
        self.skill_panel = SkillsPanel(self.nb.body, self)
        self.rules_panel = PolicyPanel(self.nb.body, self)
        self.cp_panel = CheckpointsPanel(self.nb.body, self)
        self.work = WorkPanel(self.nb.body, self)
        self.logs = LogPanel(self.nb.body, self)
        self.mem = MemoryPanel(self.nb.body, self)
        self.diag_panel = DiagnosticsPanel(self.nb.body, self)
        self.comp_panel = ComponentsPanel(self.nb.body, self)
        self.fleet_panel = FleetPanel(self.nb.body, self)
        self.voice_panel = VoicePanel(self.nb.body, self)
        self.nb.add(self.steps, "步骤", icon="chat")
        self.nb.add(self.file_panel, "文件", icon="files")
        self.nb.add(self.plan_panel, "计划", icon="rules")
        self.nb.add(self.sched_panel, "定时", icon="settings")
        self.nb.add(self.work, "工作流", icon="fleet")
        self.nb.add(self.fleet_panel, "编队", icon="fleet")
        self.nb.add(self.voice_panel, "语音", icon="mic")
        self.nb.add(self.ext_panel, "扩展", icon="sites")
        self.nb.add(self.skill_panel, "技能", icon="settings")
        self.nb.add(self.rules_panel, "规则", icon="rules")
        self.nb.add(self.cp_panel, "检查点", icon="files")
        self.nb.add(self.logs, "日志", icon="files")
        self.nb.add(self.mem, "记忆", icon="memory")
        self.nb.add(self.diag_panel, "诊断", icon="rules")
        self.nb.add(self.comp_panel, "组件", icon="settings")
        center.pack(side="left", fill="both", expand=True)

        self.status = theme.frame(self, bg=theme.PANEL2)
        self.status.pack(fill="x")
        self.status_lbl = theme.label(self.status, "", "tiny", fg=theme.SUB, bg=theme.PANEL2)
        self.status_lbl.pack(side="left", padx=theme.px(12), pady=theme.px(4))
        self.toast_lbl = theme.label(self.status, "", "tiny", fg=theme.ACCENT, bg=theme.PANEL2)
        self.toast_lbl.pack(side="right", padx=theme.px(12))
        self.refresh_sessions()
        self.update_status()
        self.bind("<Control-f>", lambda e: self.open_search())
        self.bind("<Control-b>", lambda e: self.toggle_inspector())

    def open_web_test(self):
        import webbrowser
        from urllib.parse import urlsplit
        prov = (self.cfg.get("provider") or "pollinations").lower()
        url = ""
        if prov == "custom":
            url = ((self.cfg.get("custom") or {}).get("base_url") or "").strip()
        elif prov == "inject":
            url = ((self.cfg.get("inject") or {}).get("base_url") or "").strip()
        elif prov in ("gptme", "chagpt", "agent123"):
            from core import engines
            url = ((engines.PRESETS.get(prov) or {}).get("spec") or {}).get("base_url") or ""
            if prov == "agent123":
                url = "https://agent123.codenews.cc/"
        else:
            url = "https://pollinations.ai"
        if not url:
            self.toast("当前线路没有站点地址，先在设置里填 base_url")
            self.open_settings()
            return
        try:
            raw = url
            if "://" not in raw:
                low = raw.lower()
                raw = ("http://" if low.startswith(("localhost", "127.", "0.0.0.0", "[::1]")) else "https://") + raw
            parts = urlsplit(raw)
            site = "%s://%s" % (parts.scheme or "https", parts.netloc) if parts.netloc else url
        except Exception:
            site = url
        try:
            webbrowser.open(site)
            self.toast("已在浏览器打开：" + site)
        except Exception as e:
            self.toast("打开失败：%s" % str(e)[:80])

    def toggle_inspector(self):
        if getattr(self, "right_visible", True):
            self.rightbox.pack_forget()
            self.right_visible = False
            self.toast("右栏已收起，Ctrl+B 再打开")
        else:
            self.rightbox.pack(side="right", fill="y", padx=(theme.px(2), 0), before=self.center)
            self.right_visible = True
            self.toast("右栏已展开")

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
        try:
            wd = (self.cfg.get("workdir") or "").strip()
            root = wd if wd and os.path.isdir(wd) else self.file_panel.work_root()
            if root != self.file_panel.root:
                self.file_panel.set_root(root)
        except Exception:
            pass
        self.update_status()
        self.toast("设置已保存")

    def attach_paths(self, paths):
        if isinstance(paths, str):
            paths = [paths]
        items = [str(p or "").strip() for p in (paths or [])]
        items = [p for p in items if p and os.path.isfile(p)]
        if not items:
            self.toast("没有可附加的文件")
            return
        self.composer.add_paths(items)
        self.composer.text.focus_set()

    def attach_path(self, path):
        self.attach_paths([path])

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

    def open_components(self):
        try:
            self.nb.select(self.comp_panel)
        except Exception:
            pass

    def open_settings(self, tab=""):
        win = getattr(self, "settings_win", None)
        try:
            if win is not None and win.winfo_exists():
                win.deiconify()
                win.lift()
                win.focus_force()
                if tab:
                    win.select_tab(tab)
                return
        except Exception:
            pass
        self.settings_win = Settings(self, self, tab)

    def open_env(self):
        self.open_settings("环境")

    def ui_post(self, fn):
        if threading.current_thread() is threading.main_thread():
            try:
                fn()
            except Exception:
                pass
            return
        try:
            self.q.put(("ui_post", fn))
        except Exception:
            pass

    def _ui_action(self, action, arg=""):
        try:
            self.q.put(("ui_action", {"action": action, "arg": arg}))
        except Exception:
            pass

    def _ui_sync(self, fn, args):
        if threading.current_thread() is threading.main_thread():
            return fn(args)
        item = {"fn": fn, "args": dict(args or {}), "done": threading.Event(), "result": {"ok": False, "text": "界面操作没有返回"}}
        self.q.put(("ui_call", item))
        if item["done"].wait(15):
            return item["result"]
        return {"ok": False, "text": "界面操作等待超时，稍后重试或手动点界面"}

    def _run_ui_call(self, item):
        try:
            item["result"] = item["fn"](item.get("args") or {})
        except Exception as e:
            item["result"] = {"ok": False, "text": "界面操作失败：%s" % e}
        finally:
            item["done"].set()

    def _apply_ui_action(self, action, arg=""):
        act = str(action or "")
        if act == "open_settings":
            self.open_settings(str(arg or ""))
        elif act == "config_saved":
            self.on_config_saved()
        elif act == "refresh":
            try:
                self.refresh_sessions()
                self.refresh_memory()
                self.update_status()
            except Exception:
                pass
        elif act == "toast":
            self.toast(str(arg or ""))
        elif act == "panel":
            res = self._panel_now({"page": str(arg or "")})
            if not res.get("ok"):
                self.toast(res.get("text") or "没有这个页签")
        elif act == "policy":
            res = self._policy_now({"mode": str(arg or "")})
            if not res.get("ok"):
                self.toast(res.get("text") or "权限档位不对")
        elif act == "plan_mode":
            res = self._plan_now({"on": str(arg or "").lower() in ("1", "on", "true", "yes", "开")})
            if not res.get("ok"):
                self.toast(res.get("text") or "计划模式切换失败")
        elif act == "mode":
            res = self._mode_now({"mode": str(arg or "")})
            if not res.get("ok"):
                self.toast(res.get("text") or "模式不对")
        elif act == "new_session":
            self.new_session()
        elif act == "open_search":
            self.open_search()
        elif act == "open_tutorial":
            self.open_tutorial()
        elif act == "open_components":
            self.open_components()
        elif act == "open_web_test":
            self.open_web_test()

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

    def open_search(self):
        win = getattr(self, "search_win", None)
        try:
            if win is not None and win.winfo_exists():
                win.lift()
                win.focus_force()
                return
        except Exception:
            pass
        self.search_win = SearchWindow(self)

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
        self._maybe_resume_task()
        self.toast("已载入会话")

    def _maybe_resume_task(self):
        if not self.cfg.get_bool("task_auto_resume"):
            return
        task = self.plan_panel.task
        if not isinstance(task, dict) or task.get("status") not in ("active", "paused", "blocked", "review"):
            return
        left = [x for x in (task.get("steps") or []) if x.get("status") not in ("done", "skipped")]
        if not left:
            return
        tid = task.get("id") or ""
        self.chat.append_system("检测到未完成任务「%s」，按设置准备自动续跑；不想跑就点计划板「暂停」。" % (task.get("title") or "未命名"))
        self.after(1200, lambda: self._resume_task_after(tid))

    def _resume_task_after(self, tid):
        if self.busy or not self.session_id:
            return
        task = self.plan_panel.task
        if not isinstance(task, dict) or task.get("id") != tid:
            return
        if task.get("status") not in ("active", "paused", "blocked", "review"):
            return
        if not any(x.get("status") not in ("done", "skipped") for x in (task.get("steps") or [])):
            return
        self.plan_panel.resume_task()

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

    def register_caps(self):
        caps = [
            ("panel", "切换右栏页签：步骤/文件/计划/定时/工作流/编队/语音/扩展/技能/规则/检查点/日志/记忆，参数 page", "page", self._cap_panel, "界面"),
            ("policy_set", "设置权限档位：strict 每次确认 / auto 常规放行 / yolo 全放开，参数 mode", "mode", self._cap_policy, "界面", True),
            ("plan_mode", "开关计划模式（只读，先把方案写进计划板），参数 on", "on", self._cap_plan, "界面"),
            ("mode_set", "切换单脑 solo / 编队 fleet，参数 mode", "mode", self._cap_mode, "界面"),
            ("session_new", "新建空会话（当前会话文件保留；会清空当前界面）", "", self._cap_session_new, "会话", True),
            ("session_list", "列出本地会话：标题、消息数、id", "", self._cap_session_list, "会话"),
            ("session_search", "按关键词搜本地会话正文和标题，参数 query, limit, scope(all|title|user|assistant)", "query, limit, scope", self._cap_session_search, "会话"),
            ("session_open", "打开某个会话，参数 query（id 或标题片段）", "query", self._cap_session_open, "会话"),
            ("session_rename", "改会话标题，参数 id, title", "id, title", self._cap_session_rename, "会话"),
            ("session_delete", "删除一个会话，参数 id", "id", self._cap_session_delete, "会话", True),
            ("session_export", "把会话导出成 md，参数 id, path", "id, path", self._cap_session_export, "会话"),
            ("chat_clear", "清空当前对话与上下文（本地会话文件不动）", "", self._cap_chat_clear, "界面", True),
            ("quote_message", "把一段文字放进输入框作为引用，参数 text", "text", self._cap_quote, "界面"),
            ("voice_read", "用系统语音朗读一段文字，参数 text", "text", self._cap_voice, "界面"),
            ("plugin_reload", "重载本地插件目录里的 .py", "", self._cap_plugin, "扩展"),
            ("schedule_run", "立刻跑一条定时任务，参数 id", "id", self._cap_sched_run, "扩展"),
            ("schedule_toggle", "开关定时调度器，参数 on", "on", self._cap_sched_toggle, "扩展"),
            ("update_now", "立刻检查 GitHub 新版本并回报结果", "", self._cap_update, "扩展"),
            ("hotkey_set", "设置全局唤醒热键，参数 key（如 ctrl+alt+l）", "key", self._cap_hotkey, "扩展"),
            ("skill_reload", "重新扫描本地技能目录并刷新「技能」页", "", self._cap_skill, "技能"),
        ]
        for item in caps:
            name, desc, args, fn, group = item[:5]
            risky = bool(item[5]) if len(item) > 5 else False
            capabilities.add(name, desc, args, (lambda a, c, f=fn: f(a)), risky=risky, ui=True, group=group)

    def _cap_panel(self, args):
        return self._ui_sync(self._panel_now, args)

    def _panel_now(self, args):
        pages = {"步骤": self.steps, "文件": self.file_panel, "计划": self.plan_panel, "定时": self.sched_panel, "工作流": self.work, "编队": self.fleet_panel, "语音": self.voice_panel, "扩展": self.ext_panel, "技能": self.skill_panel, "规则": self.rules_panel, "检查点": self.cp_panel, "日志": self.logs, "记忆": self.mem, "诊断": self.diag_panel, "组件": self.comp_panel}
        key = (args.get("page") or "").strip()
        w = pages.get(key)
        if w is None:
            return {"ok": False, "text": "没有这个页签：%s。可选：%s" % (key, "、".join(pages.keys()))}
        self.nb.select(w)
        if w is self.logs:
            self.logs.refresh()
        elif w is self.mem:
            self.mem.reload()
        return {"ok": True, "text": "已切到「%s」页" % key}

    def _cap_policy(self, args):
        return self._ui_sync(self._policy_now, args)

    def _policy_now(self, args):
        mode = (args.get("mode") or "").strip().lower()
        if mode not in policy.MODES:
            return {"ok": False, "text": "权限档位只能是 strict / auto / yolo"}
        self.cfg.set("approve_mode", mode)
        self.cfg.set("auto_approve", mode == "yolo")
        self.cfg.save()
        self.composer.sync_policy()
        self.update_status()
        return {"ok": True, "text": "权限已设为：%s" % policy.LABEL.get(mode, mode)}

    def _cap_plan(self, args):
        return self._ui_sync(self._plan_now, args)

    def _plan_now(self, args):
        on = bool(args.get("on")) if "on" in args else (not policy.plan_mode(self.cfg))
        self.cfg.set("plan_mode", on)
        self.cfg.save()
        self.composer.sync_policy()
        self.update_status()
        return {"ok": True, "text": "计划模式：%s" % ("开（只读，先出方案）" if on else "关（可以动手）")}

    def _cap_mode(self, args):
        return self._ui_sync(self._mode_now, args)

    def _mode_now(self, args):
        mode = (args.get("mode") or "").strip().lower()
        if mode not in ("solo", "fleet"):
            return {"ok": False, "text": "模式只能是 solo / fleet"}
        self.cfg.set("mode", mode)
        self.cfg.save()
        self.composer.mode_btn.configure(text=self.composer._mode_text())
        self.update_status()
        return {"ok": True, "text": "已切到%s" % ("编队（主脑拆解 + 多引擎并行）" if mode == "fleet" else "单脑带工具")}

    def _cap_session_new(self, args):
        self.new_session()
        return {"ok": True, "text": "已新建空会话：%s" % (self.session_id or "")}

    def _cap_session_list(self, args):
        items = self.sessions.list()
        if not items:
            return {"ok": True, "text": "本地还没有会话。"}
        lines = ["本地会话 %d 个：" % len(items)]
        for s in items[:40]:
            lines.append("- %s（%d 条）id=%s" % (s["title"], s["msgs"], s["id"]))
        return {"ok": True, "text": "\n".join(lines)}

    def _cap_session_search(self, args):
        q = (args.get("query") or "").strip()
        if not q:
            return {"ok": False, "text": "要 query 参数（搜会话标题或正文）"}
        try:
            limit = max(1, min(50, int(args.get("limit") or 10)))
        except Exception:
            limit = 10
        scope = (args.get("scope") or "all").strip().lower()
        if scope not in ("all", "title", "user", "assistant"):
            scope = "all"
        items = self.sessions.search(q, limit, scope)
        if not items:
            return {"ok": True, "text": "没搜到包含「%s」的会话。" % q}
        lines = ["包含「%s」的会话 %d 个：" % (q, len(items))]
        for s in items:
            lines.append("- %s（%d 条，命中 %d）id=%s" % (s["title"], s["msgs"], s.get("hits") or 0, s["id"]))
            if s.get("snippet") and s["snippet"] != s["title"]:
                lines.append("    %s" % s["snippet"])
        lines.append("要看内容用 session_open(query=id) 打开。")
        return {"ok": True, "text": "\n".join(lines)}

    def _find_sessions(self, query):
        query = (query or "").strip()
        items = self.sessions.list()
        if not query:
            return []
        return [s for s in items if s["id"] == query] or [s for s in items if query in (s["title"] or "")]

    def _cap_session_open(self, args):
        hit = self._find_sessions(args.get("query"))
        if not hit:
            return {"ok": False, "text": "没找到这个会话：%s" % (args.get("query") or "（空）")}
        if self.busy:
            return {"ok": False, "text": "当前任务还在跑，先停一下再切会话"}
        self.load_session(hit[0]["id"])
        return {"ok": True, "text": "已打开会话：%s（%d 条）" % (hit[0]["title"], hit[0]["msgs"])}

    def _cap_session_rename(self, args):
        sid = (args.get("id") or "").strip()
        title = (args.get("title") or "").strip()
        if not sid or not title:
            return {"ok": False, "text": "要 id 和 title 两个参数"}
        if not os.path.exists(self.sessions.path(sid)):
            return {"ok": False, "text": "没有这个会话：%s" % sid}
        self.sessions.rename(sid, title[:60])
        self.refresh_sessions()
        return {"ok": True, "text": "已改名为：%s" % title[:60]}

    def _cap_session_delete(self, args):
        sid = (args.get("id") or "").strip()
        if not sid:
            return {"ok": False, "text": "要 id 参数"}
        if not os.path.exists(self.sessions.path(sid)):
            return {"ok": False, "text": "没有这个会话：%s" % sid}
        self.sessions.delete(sid)
        if sid == self.session_id:
            self.chat.clear()
            self.history = []
            self.session_id = None
        self.refresh_sessions()
        return {"ok": True, "text": "已删除会话 %s" % sid}

    def _cap_session_export(self, args):
        sid = (args.get("id") or "").strip() or (self.session_id or "")
        path = (args.get("path") or "").strip()
        if not sid:
            return {"ok": False, "text": "没有可导出的会话"}
        if not path:
            path = os.path.join(os.path.expanduser("~"), "Desktop", "%s.md" % self.sessions.title_of(sid)) if os.name == "nt" else os.path.join("/tmp", "%s.md" % sid)
        try:
            self.sessions.export_md(sid, path)
        except Exception as e:
            return {"ok": False, "text": "导出失败：%s" % str(e)[:200]}
        return {"ok": True, "text": "已导出：%s" % path}

    def _cap_chat_clear(self, args):
        if self.busy:
            return {"ok": False, "text": "任务还在跑，先停止"}
        self.clear_chat()
        return {"ok": True, "text": "当前对话已清空（本地会话文件还在）"}

    def _cap_quote(self, args):
        text = (args.get("text") or "").strip()
        if not text:
            return {"ok": False, "text": "要 text 参数"}
        self.composer.insert_quote(text)
        return {"ok": True, "text": "已放进输入框当引用"}

    def _cap_voice(self, args):
        text = (args.get("text") or "").strip()
        if not text:
            return {"ok": False, "text": "要 text 参数"}
        self.voice.speak(text[:3000], on_done=lambda r: self.q.put(("voice_msg", r)))
        return {"ok": True, "text": "已交给语音朗读（%d 字）" % len(text[:3000])}

    def _cap_plugin(self, args):
        try:
            from core import plugins as pluglib
            res = pluglib.reload(self.cfg)
        except Exception as e:
            return {"ok": False, "text": "重载失败：%s" % str(e)[:200]}
        self.ext_panel.refresh_plugins()
        return {"ok": True, "text": res.get("text") or "插件已重载"}

    def _cap_sched_run(self, args):
        sid = (args.get("id") or "").strip()
        item = self.sched_store.get(sid)
        if not item:
            return {"ok": False, "text": "没有这条定时任务：%s" % sid}
        if self.busy:
            return {"ok": False, "text": "当前有任务在跑，跑定时会撞一起；先等它结束或点停止"}
        threading.Thread(target=self.run_scheduled, args=(item, True), daemon=True).start()
        return {"ok": True, "text": "已开跑：%s（结果会进它的会话，跑完会在对话里提示）" % (item.get("title") or sid)}

    def _cap_sched_toggle(self, args):
        on = bool(args.get("on"))
        sc = self.cfg.get_dict("schedule")
        sc["enabled"] = on
        self.cfg.save()
        self.sched_panel.refresh()
        return {"ok": True, "text": "定时调度器：%s" % ("开" if on else "关")}

    def _cap_update(self, args):
        self.check_update()
        return {"ok": True, "text": "正在后台检查 GitHub 新版本，结果会写进「扩展」页并在对话里提示"}

    def _cap_hotkey(self, args):
        key = (args.get("key") or "").strip()
        if not key:
            return {"ok": False, "text": "要 key 参数，例如 ctrl+alt+l"}
        hk = self.cfg.get_dict("hotkey")
        hk["key"] = key
        hk["enabled"] = True
        self.cfg.save()
        self.apply_hotkey()
        self.ext_panel.refresh_hotkey()
        return {"ok": True, "text": "热键已设为 %s，%s" % (key, "生效" if self.hotkey_ok else ("没生效：" + (self.hotkey_err or "被占用")))}

    def _cap_skill(self, args):
        self.refresh_admin()
        return {"ok": True, "text": "技能已刷新：%d 个" % len(self.skill_panel.items)}

    def cap_action(self, name, args):
        evt = threading.Event()
        box = {"v": None}
        self.q.put(("cap", (name, dict(args or {}), evt, box)))
        evt.wait(timeout=120)
        if box["v"] is None:
            return {"ok": False, "text": "%s 等界面回应超时（窗口可能被最小化到托盘）" % name}
        return box["v"]

    def cap_dispatch(self, name, args, evt, box):
        cap = capabilities.get(name)
        try:
            if cap is None or not cap.get("run"):
                box["v"] = {"ok": False, "text": "没有这个界面能力：%s" % name}
                return
            res = cap["run"](args or {}, {})
            if isinstance(res, str):
                res = {"ok": True, "text": res}
            box["v"] = res if isinstance(res, dict) else {"ok": True, "text": str(res)}
        except Exception as e:
            box["v"] = {"ok": False, "text": "%s 出错：%s" % (name, str(e)[:300])}
        finally:
            evt.set()

    def attach_text(self, item):
        p = item.get("path") or ""
        ext = os.path.splitext(p)[1].lower()
        if item.get("kind") == "image" or ext in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"):
            return self.attach_image(item)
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

    def attach_image(self, item):
        p = item.get("path") or ""
        name = item.get("name") or os.path.basename(p)
        try:
            size = os.path.getsize(p)
        except Exception:
            size = 0
        if size > 8 * 1024 * 1024:
            return {"name": name, "text": "（图片 %s 超过 8MB，没读）" % name}
        info = "?"
        try:
            from PIL import Image
            with Image.open(p) as im:
                info = "%dx%d %s" % (im.width, im.height, im.mode)
        except Exception:
            pass
        ocr = ""
        note = ""
        try:
            from core import screen as screenlib
            ocr, note = screenlib.ocr_text(p)
        except Exception as e:
            note = str(e)[:160]
        body = "[图片附件] %s\n路径：%s\n尺寸：%s" % (name, p, info)
        if (ocr or "").strip():
            body += "\n图里的文字（OCR）：\n" + ocr.strip()[:6000]
        elif note:
            body += "\n（OCR 没读出字：%s）" % note
        body += "\n要更细地看这张图，可以调 image_read(path)。"
        return {"name": name, "text": body}

    def quote_text(self, text):
        text = (text or "").strip()
        if not text:
            return
        self.composer.insert_quote(text)
        self.toast("已引用，接着写你要改的地方")

    def delete_messages(self, msgs):
        if self.busy:
            self.toast("先停止当前任务再删消息")
            return
        msgs = [m for m in (msgs or []) if m]
        if not msgs:
            return
        if len(msgs) > 1 and not messagebox.askyesno("删除消息", "删掉这 %d 条消息？当前会话文件里的对应记录也会一起删。" % len(msgs)):
            return
        for m in list(msgs):
            self.chat.remove_msg(m)
            if self.session_id:
                self.sessions.delete_record(self.session_id, "assistant" if m.get("role") == "assistant" else "user", m.get("text") or "")
            self._drop_history(m)
        self.refresh_sessions()
        self.toast("已删除 %d 条消息" % len(msgs))

    def _drop_history(self, m):
        role = "assistant" if m.get("role") == "assistant" else "user"
        want = (m.get("text") or "").strip()
        for i, h in enumerate(self.history):
            if h.get("role") != role:
                continue
            if (h.get("content") or "").strip() == want:
                self.history.pop(i)
                return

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
        io.task = lambda task: self.q.put(("task_update", task))
        io.act = self.cap_action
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
            self.chat.append_system(commands.tools_text(toolmod, arg))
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
        elif name in ("search", "find"):
            self.open_search()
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
        elif name == "task":
            self.task_command(arg)
        elif name == "plugin":
            self.plugin_command(arg)
        elif name == "cap":
            self.cap_command(arg)
        elif name == "skill":
            self.skill_command(arg)
        elif name == "rule":
            self.rule_command(arg)
        elif name == "hook":
            self.hook_command(arg)
        elif name == "checkpoint":
            self.checkpoint_command(arg)
        elif name == "update":
            self.check_update()
        elif name == "about":
            try:
                from lizard_agent import VERSION
            except Exception:
                VERSION = "?"
            wd = (self.cfg.get("workdir") or "").strip() or "未设置（用当前目录）"
            self.chat.append_system("蜥蜴AI Agent v%s\n线路：%s · 模型：%s\n工具：%d 个\n工作目录：%s\n上下文预算：%d 字（现在 %d 字）\n权限：%s" % (VERSION, self.cfg.get("provider"), self.cfg.get("model"), len(toolmod.TOOLS), wd, context.budget(self.cfg), context.chars(self.history), policy.describe(self.cfg)))
        else:
            self.chat.append_system("没有 /%s 这个命令，输入 /help 看清单" % name)

    def quick_rule(self, tool, action):
        names = {"allow": "免确认", "ask": "每次问", "deny": "禁止"}
        if not tool:
            return
        if not messagebox.askyesno("权限规则", "把工具 %s 设为「%s」？\n以后所有调用都按这条规则走，可在 /rule 里删。" % (tool, names.get(action, action))):
            return
        res = ruleslib.add(self.cfg, action, tool, "", "来自对话卡片")
        self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
        self.refresh_admin()
        self.update_status()

    def cap_command(self, arg):
        arg = (arg or "").strip()
        if not arg:
            self.chat.append_system(capabilities.listing())
            return
        name, _sep, rest = arg.partition(" ")
        cap = capabilities.get(name)
        if cap is None:
            self.chat.append_system("没有这个能力：%s。输入 /cap 看全部" % name)
            return
        args = {}
        rest = rest.strip()
        if rest:
            try:
                args = json.loads(rest)
            except Exception:
                self.chat.append_system("参数要 JSON，例如 /cap panel {\"page\": \"日志\"}")
                return
            if not isinstance(args, dict):
                self.chat.append_system("参数要一个 JSON 对象")
                return
        if cap.get("ui"):
            try:
                res = cap["run"](args, {})
            except Exception as e:
                res = {"ok": False, "text": str(e)[:300]}
        else:
            res = capabilities.run(name, args, {"cfg": self.cfg, "owner": self.session_id or "adhoc"})
        if isinstance(res, str):
            res = {"ok": True, "text": res}
        self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + name + "\n" + str(res.get("text") or ""))

    def _split_args(self, arg):
        arg = (arg or "").strip()
        if not arg:
            return []
        try:
            parts = shlex.split(arg, posix=(os.name != "nt"))
        except Exception:
            parts = arg.split()
        out = []
        for p in parts:
            if len(p) >= 2 and p[0] == p[-1] and p[0] in ("\"", "'"):
                p = p[1:-1]
            out.append(p)
        return out

    def refresh_admin(self):
        self.skill_panel.refresh()
        self.rules_panel.refresh()

    def skill_command(self, arg):
        arg = (arg or "").strip()
        if not arg:
            self.chat.append_system(skillslib.brief(self.cfg)["text"])
            return
        low = arg.lower()
        if low in ("open", "dir"):
            self.skill_panel.open_dir()
            return
        if low in ("reload", "refresh"):
            self.refresh_admin()
            self.chat.append_system("技能已刷新：%d 个。" % len(self.skill_panel.items))
            return
        parts = self._split_args(arg)
        if parts and parts[0] in ("read", "show") and len(parts) > 1:
            res = skillslib.read(parts[1], self.cfg)
            self.chat.append_system(res.get("text") or "")
            return
        if parts and parts[0] in ("on", "off") and len(parts) > 1:
            res = skillslib.toggle(self.cfg, " ".join(parts[1:]), parts[0] == "on")
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.refresh_admin()
            return
        if parts and parts[0] in ("del", "rm", "delete") and len(parts) > 1:
            name = " ".join(parts[1:])
            if not messagebox.askyesno("删除技能", "删除技能「%s」及整个目录？不可恢复。" % name):
                return
            res = skillslib.remove(self.cfg, name)
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.refresh_admin()
            return
        self.chat.append_system("用法：/skill 列表、/skill open、/skill reload、/skill read 名称、/skill on|off 名称、/skill del 名称")

    def rule_command(self, arg):
        parts = self._split_args(arg)
        if not parts:
            self.chat.append_system(ruleslib.listing(self.cfg))
            return
        sub = parts[0].lower()
        if sub == "add":
            if len(parts) < 3:
                self.chat.append_system("用法：/rule add allow|ask|deny 工具 \"匹配\" [备注]")
                return
            pattern = " ".join(parts[3:])
            res = ruleslib.add(self.cfg, parts[1], parts[2], pattern, "")
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.refresh_admin()
            return
        if sub in ("del", "rm", "delete"):
            if len(parts) < 2:
                self.chat.append_system("用法：/rule del 规则id")
                return
            res = ruleslib.remove(self.cfg, parts[1])
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.refresh_admin()
            return
        if sub in ("on", "off"):
            if len(parts) < 2:
                self.chat.append_system("用法：/rule on|off 规则id")
                return
            res = ruleslib.toggle(self.cfg, parts[1], sub == "on")
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.refresh_admin()
            return
        if sub == "test":
            if len(parts) < 2:
                self.chat.append_system("用法：/rule test 工具 [args JSON]，例如 /rule test sh_run {\"command\": \"git status\"}")
                return
            args = {}
            tool = parts[1]
            pos = arg.find(tool)
            raw = arg[pos + len(tool):].strip() if pos >= 0 else ""
            if raw:
                try:
                    args = json.loads(raw)
                except Exception:
                    self.chat.append_system("✗ 后面要跟一个 JSON 对象，例如 {\"command\": \"git status\"}")
                    return
                if not isinstance(args, dict):
                    self.chat.append_system("✗ 后面要跟一个 JSON 对象")
                    return
            res = ruleslib.test(self.cfg, parts[1], args)
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            return
        self.chat.append_system(ruleslib.listing(self.cfg))

    def hook_command(self, arg):
        parts = self._split_args(arg)
        if not parts:
            self.chat.append_system(hookslib.listing(self.cfg))
            return
        sub = parts[0].lower()
        if sub == "add":
            if len(parts) < 4:
                self.chat.append_system("用法：/hook add before_tool|after_tool|turn_end \"匹配\" \"命令\" [超时秒] [async]")
                return
            tail = parts[3:]
            async_ = False
            if tail and tail[-1].lower() == "async":
                async_ = True
                tail.pop()
            timeout = 20
            if len(tail) > 1 and str(tail[-1]).isdigit():
                timeout = int(tail.pop())
            res = hookslib.add(self.cfg, parts[1], parts[2], " ".join(tail), timeout, "", async_)
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.refresh_admin()
            return
        if sub in ("on", "off"):
            if len(parts) < 2:
                self.chat.append_system("用法：/hook on|off 钩子id（全部开关用 /hook all on|off）")
                return
            res = hookslib.toggle(self.cfg, parts[1], sub == "on")
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.refresh_admin()
            return
        if sub == "all":
            if len(parts) < 2:
                self.chat.append_system("用法：/hook all on|off")
                return
            res = hookslib.set_global(self.cfg, parts[1].lower() in ("on", "1", "true", "开"))
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.refresh_admin()
            return
        if sub == "async":
            if len(parts) < 3:
                self.chat.append_system("用法：/hook async 钩子id on|off")
                return
            res = hookslib.toggle_async(self.cfg, parts[1], parts[2].lower() in ("on", "1", "true", "开"))
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.refresh_admin()
            return
        if sub in ("del", "rm", "delete"):
            if len(parts) < 2:
                self.chat.append_system("用法：/hook del 钩子id")
                return
            res = hookslib.remove(self.cfg, parts[1])
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.refresh_admin()
            return
        self.chat.append_system(hookslib.listing(self.cfg))

    def checkpoint_command(self, arg):
        parts = self._split_args(arg)
        if not parts:
            items = cplib.list_checkpoints(self.cfg, None, 20)
            if not items:
                self.chat.append_system("还没有检查点。AI 每轮改文件前会自动留快照。")
                return
            lines = ["检查点 %d 个：" % len(items)]
            for it in items:
                lines.append("- #%s %s" % (it["id"], cplib.describe(it)))
            self.chat.append_system("\n".join(lines))
            return
        sub = parts[0].lower()
        if sub in ("diff", "预览", "preview"):
            if len(parts) < 2:
                self.chat.append_system("用法：/checkpoint diff 检查点id [文件路径或文件名]")
                return
            res = cplib.diff_checkpoint(self.cfg, parts[1], parts[2:] or None)
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            return
        if sub in ("restore", "回滚", "undo"):
            if self.busy:
                self.toast("先等当前任务跑完")
                return
            if len(parts) < 2:
                self.chat.append_system("用法：/checkpoint restore 检查点id [文件路径或文件名]")
                return
            target = ("选中的 %d 个文件" % len(parts[2:])) if len(parts) > 2 else "全部文件"
            if not messagebox.askyesno("回滚检查点", "把检查点 #%s 的%s恢复成改动前？当前内容会被覆盖。" % (parts[1], target)):
                return
            res = cplib.restore(self.cfg, parts[1], parts[2:] or None)
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.cp_panel.refresh()
            return
        if sub in ("drop", "del", "删"):
            if self.busy:
                self.toast("先等当前任务跑完")
                return
            if len(parts) < 2:
                self.chat.append_system("用法：/checkpoint drop 检查点id")
                return
            if not messagebox.askyesno("删除检查点", "删掉检查点 #%s 和它的备份？被记录的文件不会被改动。" % parts[1]):
                return
            res = cplib.drop(self.cfg, parts[1])
            self.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))
            self.cp_panel.refresh()
            return
        if sub in ("clear", "清空"):
            if self.busy:
                self.toast("先等当前任务跑完")
                return
            if not messagebox.askyesno("清空检查点", "删掉所有检查点和备份？不可恢复。"):
                return
            res = cplib.clear(self.cfg)
            self.chat.append_system(res.get("text", ""))
            self.cp_panel.refresh()
            return
        self.chat.append_system("用法：/checkpoint 列表、/checkpoint diff id [文件]、/checkpoint restore id [文件]、/checkpoint drop id、/checkpoint clear")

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
        try:
            from core import asr as asrmod
        except Exception as e:
            self.toast("语音组件不可用：%s" % str(e)[:80])
            return
        if not asrmod.model_ready():
            self.nb.select(self.voice_panel)
            self.voice_panel.refresh_state()
            if messagebox.askyesno("语音模型未下载", "离线语音识别模型约 240MB，还没下载。\n现在去「语音」页下载吗？", parent=self):
                self.voice_panel.download_model()
            return
        try:
            rec = asrmod.Recorder()
            if not rec.start():
                self.toast("开麦失败：%s" % (rec.err or "没有输入设备"))
                self.voice_panel.say("开麦失败：%s" % (rec.err or "没有输入设备"))
                self.nb.select(self.voice_panel)
                return
            self.rec = rec
            self.mic_on = True
            self.mic_done = 0
            self.mic_t0 = time.time()
            self.mic_recognizer = asrmod.shared()
            try:
                self.mic_win = float((self.cfg.get("asr") or {}).get("window") or 2.5)
            except Exception:
                self.mic_win = 2.5
            self.composer.set_mic(True, 0)
            self.toast("录音中，再点一次结束")
            self.after(600, self.mic_tick)
        except Exception as e:
            self.toast("开麦异常：%s" % str(e)[:100])
            self.voice_panel.say("开麦异常：%s" % e)
            self.nb.select(self.voice_panel)

    def mic_tick(self):
        if not getattr(self, "mic_on", False):
            return
        try:
            from core import asr as asrmod
            sec = int(time.time() - getattr(self, "mic_t0", time.time()))
            self.composer.set_mic(True, sec)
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
        except Exception as e:
            self.mic_on = False
            self.composer.set_mic(False)
            self.toast("录音中断：%s" % str(e)[:100])
            return
        self.after(600, self.mic_tick)

    def mic_stop_now(self):
        if not getattr(self, "mic_on", False):
            return
        self.mic_on = False
        rest = b""
        try:
            pcm = self.rec.snapshot()
            rest = pcm[self.mic_done:]
            self.rec.stop()
        except Exception:
            try:
                self.rec.stop()
            except Exception:
                pass
        self.composer.set_mic(False)
        if not rest or len(rest) <= 16000:
            self.q.put(("mic_state", "录音太短，按住说完再点停止"))
            return
        rec = self.mic_recognizer

        def work(cancel):
            txt = rec.transcribe(rest)
            if txt:
                self.q.put(("mic_text", txt))
                self.q.put(("mic_state", "已转成文字，可编辑后发送"))
            else:
                self.q.put(("mic_state", "没识别出文字：%s" % (rec.err or "太短或噪音太多")))

        if self.tasks.spawn("mic", work) is None:
            self.q.put(("mic_state", "上一段还在转写"))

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
        if kind == "ui_action":
            self._apply_ui_action(payload.get("action"), payload.get("arg") or "")
        elif kind == "ui_post":
            try:
                payload()
            except Exception:
                pass
        elif kind == "ui_call":
            self._run_ui_call(payload)
        elif kind == "stream":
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
            self.chat.tool_card(payload)
        elif kind == "tool_result":
            self.chat.card_result(payload)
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
            if payload.get("ok"):
                self.toast("朗读完成")
            elif payload.get("err"):
                self.toast("朗读失败：" + payload["err"][:80])
                self.nb.select(self.voice_panel)
        elif kind == "voice_gen":
            self.voice_panel.on_gen(payload)
            if payload.get("ok"):
                self.toast("音频已生成")
            else:
                self.toast("生成失败：" + (payload.get("err") or "")[:80])
                self.nb.select(self.voice_panel)
        elif kind == "asr_prog":
            self.voice_panel.on_prog(payload)
        elif kind == "asr_done":
            self.voice_panel.on_done(payload)
        elif kind == "mic_test":
            self.voice_panel.on_mic_test(payload)
        elif kind == "asr_file":
            self.voice_panel.on_asr_file(payload)
        elif kind == "diag":
            self.diag_panel.show_rows(payload)
        elif kind == "comp_status":
            self.comp_panel.show_status(payload)
        elif kind == "comp_progress":
            self.comp_panel.on_progress(payload)
        elif kind == "comp_done":
            self.comp_panel.on_done(payload)
        elif kind == "comp_remove_done":
            self.comp_panel.on_remove_done(payload)
        elif kind == "settings_git":
            win = payload.get("win")
            try:
                if win is not None and win.winfo_exists():
                    win.show_git(payload.get("rows"), payload.get("err") or "")
            except Exception:
                pass
        elif kind == "settings_go":
            win = payload.get("win")
            try:
                if win is not None and win.winfo_exists():
                    win.show_go(payload.get("rows"), payload.get("err") or "")
            except Exception:
                pass
        elif kind == "settings_java":
            win = payload.get("win")
            try:
                if win is not None and win.winfo_exists():
                    win.show_java(payload.get("rows"), payload.get("err") or "")
            except Exception:
                pass
        elif kind == "settings_build":
            win = payload.get("win")
            try:
                if win is not None and win.winfo_exists():
                    win.show_build(payload.get("data"), payload.get("err") or "")
            except Exception:
                pass
        elif kind == "mic_text":
            self.composer.append_voice(payload)
            try:
                self.composer.text.focus_set()
            except Exception:
                pass
        elif kind == "mic_state":
            self.toast(payload)
            if "失败" in payload or "没识别" in payload or "太短" in payload:
                self.voice_panel.say(payload)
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
        elif kind == "task_update":
            self.plan_panel.load_task(payload)
        elif kind == "cap":
            name, args, evt, box = payload
            self.cap_dispatch(name, args, evt, box)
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
        elif kind == "sched_done":
            self.sched_panel.refresh()
            self.refresh_sessions()
            self.update_status()
            tag = "✓" if payload.get("ok") else "✗"
            head = (payload.get("text") or payload.get("err") or "").strip().splitlines()
            first = head[0][:90] if head else ""
            self.chat.append_system("⏰ 定时任务「%s」跑完 %s %s\n结果会话：%s（左侧搜这个名字可看全文）" % (payload.get("title"), tag, first, payload.get("sid")))
            self.toast("定时任务完成：%s" % (payload.get("title") or ""))
        elif kind == "sched_ev":
            typ = payload.get("type")
            if typ == "due":
                LOG.info("schedule", "到点开跑：%s" % payload.get("title"))
            elif typ == "done":
                LOG.info("schedule", "跑完：%s %s" % ("ok" if payload.get("ok") else "fail", (payload.get("note") or "")[:120]))
            elif typ == "defer":
                self.toast("定时任务顺延：当前有任务在跑")
        elif kind == "update_checked":
            res = payload.get("res") or {}
            self.ext_panel.set_update(res)
            u = self.cfg.get_dict("update")
            u["last_check"] = int(time.time())
            self.cfg.save()
            if res.get("ok") and res.get("newer"):
                self.chat.append_system("发现新版本 v%s（当前 v%s），在「扩展」页可以下载更新。" % (res.get("latest"), res.get("current")))
                self.toast("有新版本 v%s" % res.get("latest"))
            elif res.get("ok"):
                if not payload.get("silent"):
                    self.toast("已是最新版本 v%s" % res.get("latest"))
            else:
                self.toast(res.get("text") or "检查更新失败")
        elif kind == "update_prog":
            got, total = payload
            self.ext_panel.progress(got, total)
        elif kind == "update_ready":
            res = payload or {}
            if not res.get("ok"):
                self.ext_panel.state.configure(text="下载失败", fg=theme.ERR)
                self.chat.append_error(res.get("text") or "下载失败")
                self.toast("下载失败")
                return
            self.ext_panel.set_notes("已下载：%s\n%.1f MB\nSHA256：%s" % (res.get("path"), res.get("size", 0) / 1048576.0, res.get("sha256")))
            self.chat.append_system("新版本已下载：%s" % res.get("path"))
            self.apply_update(res.get("path"))
        elif kind == "hotkey":
            self.on_hotkey()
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
            try:
                self.cp_panel.refresh()
            except Exception:
                pass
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


    def run_scheduled(self, item, manual=False):
        if self.busy:
            return False
        if not self.sched_lock.acquire(False):
            return False
        try:
            return self._run_scheduled_locked(item, manual)
        except Exception as e:
            LOG.err("schedule", "定时轮次异常：%s" % e)
            return {"ok": False, "note": str(e)[:200]}
        finally:
            self.sched_lock.release()

    def _run_scheduled_locked(self, item, manual=False):
        sid = item.get("session") or ("定时-" + time.strftime("%Y%m%d-%H%M%S"))
        if not item.get("session"):
            try:
                self.sched_store.update(item["id"], session=sid)
                item = dict(item)
                item["session"] = sid
            except Exception:
                pass
        history = []
        for r in self.sessions.load(sid)[-40:]:
            if r.get("role") in ("user", "assistant") and (r.get("text") or "").strip():
                history.append({"role": r["role"], "content": r["text"]})
        self.sessions.append(sid, {"role": "user", "text": item.get("prompt") or "", "ts": int(time.time()), "scheduled": True})
        box = {"text": "", "err": ""}
        io = IO()
        io.on_final = lambda t: box.__setitem__("text", t)
        io.on_error = lambda t: box.__setitem__("err", t)
        agent = Agent(self.cfg, history=history, io=io, runner=Runner(self.cfg), session_id=sid)
        try:
            agent.run_turn(item.get("prompt") or "", [])
        except Exception as e:
            box["err"] = str(e)
        text = (box.get("text") or "").strip()
        if text:
            self.sessions.append(sid, {"role": "assistant", "text": text, "ts": int(time.time())})
        ok = bool(text) and not box.get("err")
        self.q.put(("sched_done", {"id": item["id"], "title": item.get("title"), "ok": ok, "text": text, "err": box.get("err") or "", "sid": sid, "manual": manual}))
        note = (text.splitlines()[0][:150] if text else (box.get("err") or "没有产出"))[:200]
        return {"ok": ok, "note": note}

    def task_command(self, arg):
        parts = (arg or "").split(None, 2)
        sub = parts[0].lower() if parts else ""
        if sub in ("add", "加", "new"):
            body = (arg or "")[len(parts[0]):].strip()
            if "|" not in body:
                self.chat.append_system("写法：/task add 每天 09:30 | 汇总今天的待办\n时间写法：每30分钟 / 每天 09:30 / 工作日 09:30 / 每周一 09:30 / 2026-12-27 10:00")
                return
            when, prompt = [x.strip() for x in body.split("|", 1)]
            item, msg = self.sched_store.add("", when, prompt)
            if msg:
                self.chat.append_system("没加上：" + msg)
                return
            self.chat.append_system("已加定时任务 #%s：%s，下次 %s" % (item["id"], schedlib.describe(item["spec"]), schedlib.fmt_ts(item["next_run"])))
            self.sched_panel.refresh()
            return
        if sub in ("del", "rm", "删") and len(parts) >= 2:
            ok = self.sched_store.remove(parts[1].lstrip("#"))
            self.chat.append_system("已删除" if ok else "没有这个任务")
            self.sched_panel.refresh()
            return
        if sub in ("run", "跑") and len(parts) >= 2:
            it = self.sched_store.get(parts[1].lstrip("#"))
            if not it:
                self.chat.append_system("没有这个任务")
                return
            if self.busy:
                self.chat.append_system("当前对话在跑，等它完再手动跑定时任务")
                return

            def work(cancel):
                self.run_scheduled(it, manual=True)

            self.tasks.spawn("sched_manual", work, exclusive=True)
            self.chat.append_system("已在后台开跑：%s" % it["title"])
            return
        if sub in ("on", "off") and len(parts) >= 2:
            it, msg = self.sched_store.set_enabled(parts[1].lstrip("#"), sub == "on")
            self.chat.append_system(msg or ("已%s" % ("启用" if sub == "on" else "停用")))
            self.sched_panel.refresh()
            return
        rows = self.sched_store.all()
        if not rows:
            self.chat.append_system("还没有定时任务。\n用法：/task add 每天 09:30 汇总今天要做的事\n　　/task run 任务id　/task del 任务id　/task on|off 任务id")
            return
        lines = ["定时任务 %d 个：" % len(rows)]
        for it in rows:
            lines.append("- #%s［%s］%s｜%s｜下次 %s" % (it["id"], "开" if it.get("enabled", True) else "停", it["title"], schedlib.describe(it.get("spec") or {}), schedlib.fmt_ts(it.get("next_run")) if it.get("enabled", True) else "停用"))
        lines.append("\n用法：/task add 时间 提示词　/task run id　/task del id　/task on|off id")
        self.chat.append_system("\n".join(lines))

    def plugin_command(self, arg):
        from core import plugins
        sub = (arg or "").strip().lower()
        if sub in ("reload", "重载"):
            res = plugins.reload(self.cfg)
            self.ext_panel.refresh_plugins()
            self.chat.append_system(res.get("text") or "已重载")
            return
        if sub in ("dir", "目录"):
            path = plugins.dir_path(self.cfg)
            toolmod.run("app_open", {"target": path})
            self.chat.append_system("插件目录：%s" % path)
            return
        if sub in ("example", "示例"):
            path, made = plugins.install_example(self.cfg)
            self.ext_panel.refresh_plugins()
            self.chat.append_system(("已写入示例：%s" % path) if made else ("示例已存在：%s" % path))
            return
        self.chat.append_system(plugins.listing(self.cfg) + "\n\n用法：/plugin reload 重载　/plugin dir 打开目录　/plugin example 生成示例")

    def maybe_auto_update(self):
        u = self.cfg.get_dict("update")
        if not u.get("auto_check", True):
            return
        try:
            last = float(u.get("last_check") or 0)
        except Exception:
            last = 0
        if time.time() - last < 86400:
            return
        self.after(2500, lambda: self.check_update(silent=True))

    def check_update(self, silent=False):
        if self.tasks.alive("update_check"):
            return

        def work(cancel):
            try:
                from lizard_agent import VERSION
            except Exception:
                VERSION = "?"
            res = updatelib.check(VERSION, self.cfg)
            self.q.put(("update_checked", {"res": res, "silent": silent}))

        self.toast("正在检查更新…")
        self.tasks.spawn("update_check", work, exclusive=True)

    def download_update(self, asset):
        if self.tasks.alive("update_download"):
            self.toast("已经在下了")
            return
        dest = os.path.join(updatelib.update_dir(), asset.get("name") or "update.bin")

        def work(cancel):
            res = updatelib.download(asset.get("url") or "", dest, on_progress=lambda g, t: self.q.put(("update_prog", (g, t))), cancel=cancel, cfg=self.cfg, expect_size=asset.get("size") or 0)
            self.q.put(("update_ready", res))

        self.tasks.spawn("update_download", work, exclusive=True)

    def apply_update(self, path):
        target = path
        if str(path).lower().endswith(".zip"):
            import zipfile
            outdir = os.path.join(updatelib.update_dir(), "unpack")
            try:
                with zipfile.ZipFile(path) as z:
                    z.extractall(outdir)
            except Exception as e:
                self.chat.append_error("解压失败：%s" % e)
                return
            found = ""
            for root, _dirs, files in os.walk(outdir):
                for f in files:
                    if f.lower().endswith(".exe"):
                        found = os.path.join(root, f)
                        break
                if found:
                    break
            if not found:
                self.chat.append_error("包里没有 exe，可能下错了资产")
                return
            target = found
        res = updatelib.apply(target)
        if not res.get("ok"):
            self.chat.append_system(res.get("text") or "更新没做成")
            self.toast("更新没做成")
            return
        if not messagebox.askyesno("更新", "新版本已就绪，现在重启换成新版？\n（会关掉当前窗口，几秒后自动打开）"):
            self.chat.append_system("更新脚本已生成：%s\n下次退出后运行它会换上新版。" % res.get("bat"))
            return
        if updatelib.launch(res.get("bat")):
            self.on_close()
        else:
            self.chat.append_error("启动更新脚本失败：%s" % res.get("bat"))

    def apply_hotkey(self):
        try:
            from core import hotkey as hk
            conf = self.cfg.get_dict("hotkey")
            if self.hotkey is not None:
                try:
                    self.hotkey.stop()
                except Exception:
                    pass
            self.hotkey = None
            self.hotkey_ok = False
            self.hotkey_err = ""
            if not conf.get("enabled", True):
                self.hotkey_err = "已在设置里关掉"
                return False, self.hotkey_err
            h = hk.Hotkey(conf.get("key") or "ctrl+alt+l", lambda: self.q.put(("hotkey", None)))
            ok, err = h.start()
            self.hotkey = h
            self.hotkey_ok = ok
            self.hotkey_err = err
            if ok:
                LOG.info("ui", "全局热键已生效：%s" % hk.label(conf.get("key")))
            else:
                LOG.warn("ui", "全局热键没生效：%s" % err)
            return ok, err
        except Exception as e:
            self.hotkey_ok = False
            self.hotkey_err = str(e)
            return False, str(e)

    def on_hotkey(self):
        try:
            if self.state() in ("withdrawn", "iconic"):
                self.deiconify()
                self.lift()
                self.focus_force()
                self.toast("已唤回窗口")
                return
            if self.hotkey_ok:
                self.withdraw()
                return
            self.deiconify()
            self.lift()
            self.focus_force()
        except Exception:
            pass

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
        try:
            self.scheduler.stop(1.0)
        except Exception:
            pass
        try:
            if self.hotkey is not None:
                self.hotkey.stop()
        except Exception:
            pass
        self.tasks.cancel_all()
        try:
            from core import jobs as _jobs
            _jobs.cancel_all()
        except Exception:
            pass
        self.tasks.join_all(1.5)
        try:
            from core import mcp as _mcp
            _mcp.close_all()
        except Exception:
            pass
        try:
            from core import term as _term
            _term.close_all()
        except Exception:
            pass
        self.destroy()


def main():
    app = App()
    app.mainloop()
