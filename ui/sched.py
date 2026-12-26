import tkinter as tk

from core import schedule as sched
from . import theme


class SchedPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.store = sched.Schedule()
        self.items = []
        top = theme.frame(self)
        top.pack(fill="x", padx=theme.px(8), pady=(theme.px(8), theme.px(4)))
        theme.label(top, "到点自动跑一轮对话（结果存单独的会话）", "tiny", fg=theme.SUB).pack(side="left")
        self.cap = theme.label(top, "", "tiny", fg=theme.DIM)
        self.cap.pack(side="right")
        self.on_v = tk.BooleanVar(value=bool((app.cfg.get("schedule") or {}).get("enabled", True)))
        tk.Checkbutton(top, text="启用调度", variable=self.on_v, command=self.toggle_global, bg=theme.PANEL, fg=theme.SUB, selectcolor=theme.PANEL2, activebackground=theme.PANEL, activeforeground=theme.TEXT, font=theme.FONTS["tiny"], bd=0, highlightthickness=0).pack(side="right", padx=theme.px(8))
        self.listbox = tk.Listbox(self, bg=theme.PANEL, fg=theme.TEXT, selectbackground="#26455c", selectforeground="#ffffff", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none")
        self.listbox.pack(fill="both", expand=True, padx=theme.px(8))
        self.listbox.bind("<<ListboxSelect>>", self.on_select)
        self.listbox.bind("<Double-Button-1>", lambda e: self.run_now())
        self.detail = theme.text_widget(self, height=8, mono=True)
        self.detail.pack(fill="both", expand=True, padx=theme.px(8), pady=(theme.px(6), theme.px(4)))
        self.detail.configure(state="disabled")
        bar = theme.frame(self)
        bar.pack(fill="x", padx=theme.px(8), pady=(0, theme.px(8)))
        theme.button(bar, "新建", self.add, kind="primary", small=True).pack(side="left")
        theme.button(bar, "启停", self.toggle, small=True).pack(side="left", padx=theme.px(4))
        theme.button(bar, "立即跑", self.run_now, small=True).pack(side="left")
        theme.button(bar, "删除", self.remove, kind="danger", small=True).pack(side="left", padx=theme.px(4))
        theme.button(bar, "刷新", self.refresh, small=True).pack(side="right")
        self.auto()
        self.refresh()

    def auto(self):
        try:
            self.refresh()
        except Exception:
            pass
        self.after(15000, self.auto)

    def toggle_global(self):
        cfg = self.app.cfg.get_dict("schedule")
        cfg["enabled"] = bool(self.on_v.get())
        self.app.cfg.save()
        self.app.toast("定时调度已%s" % ("启用" if cfg["enabled"] else "暂停"))

    def refresh(self):
        self.items = self.store.all()
        sel = self.listbox.curselection()
        keep = sel[0] if sel else -1
        self.listbox.delete(0, "end")
        for it in self.items:
            state = "●" if it.get("enabled", True) else "○"
            nxt = sched.fmt_ts(it.get("next_run")) if it.get("enabled", True) else "停用"
            self.listbox.insert("end", "%s %s  %s｜下次 %s" % (state, (it.get("title") or "")[:14], sched.describe(it.get("spec") or {}), nxt))
        if 0 <= keep < len(self.items):
            self.listbox.selection_set(keep)
        self.cap.configure(text="共 %d 个" % len(self.items))

    def on_select(self, _e=None):
        it = self.sel()
        if not it:
            return
        lines = ["#%s　%s" % (it["id"], it["title"]), "时间：%s（%s）" % (sched.describe(it.get("spec") or {}), it.get("when") or ""), "下次：%s　跑过 %d 次" % (sched.fmt_ts(it.get("next_run")), int(it.get("runs") or 0)), "模式：%s" % ("编队" if it.get("mode") == "fleet" else "单脑"), "", "提示词：", it.get("prompt") or ""]
        if it.get("last_note"):
            lines += ["", "上次结果：", it["last_note"]]
        if it.get("session"):
            lines += ["", "结果会话：%s（左侧会话列表里搜这个名字）" % it["session"]]
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", "\n".join(lines))
        self.detail.configure(state="disabled")

    def sel(self):
        s = self.listbox.curselection()
        if not s or s[0] >= len(self.items):
            return None
        return self.items[s[0]]

    def add(self):
        dlg = tk.Toplevel(self.app)
        dlg.title("新建定时任务")
        dlg.configure(bg=theme.PANEL)
        dlg.transient(self.app)
        dlg.grab_set()
        wrap = theme.frame(dlg)
        wrap.pack(fill="both", expand=True, padx=theme.px(14), pady=theme.px(12))
        theme.label(wrap, "标题（可留空）", "small", fg=theme.SUB).pack(anchor="w")
        title_e = theme.entry(wrap, width=44)
        title_e.pack(fill="x", ipady=theme.px(3), pady=(0, theme.px(8)))
        theme.label(wrap, "什么时候（每30分钟 / 每天 09:30 / 工作日 09:30 / 每周一 09:30 / 2026-12-27 10:00）", "small", fg=theme.SUB).pack(anchor="w")
        when_e = theme.entry(wrap, width=44)
        when_e.insert(0, "每天 09:00")
        when_e.pack(fill="x", ipady=theme.px(3), pady=(0, theme.px(8)))
        theme.label(wrap, "让 AI 做什么", "small", fg=theme.SUB).pack(anchor="w")
        prompt_t = theme.text_widget(wrap, height=6)
        prompt_t.pack(fill="both", expand=True, pady=(0, theme.px(6)))
        err = theme.label(wrap, "", "tiny", fg=theme.ERR)
        err.pack(anchor="w")
        bar = theme.frame(wrap)
        bar.pack(fill="x", pady=(theme.px(6), 0))

        def save():
            item, msg = self.store.add(title_e.get(), when_e.get(), prompt_t.get("1.0", "end"), "solo")
            if msg:
                err.configure(text=msg)
                return
            self.app.toast("已加定时任务，下次 %s" % sched.fmt_ts(item.get("next_run")))
            dlg.destroy()
            self.refresh()

        theme.button(bar, "保存", save, kind="primary", small=True).pack(side="right")
        theme.button(bar, "取消", dlg.destroy, small=True).pack(side="right", padx=theme.px(6))
        prompt_t.focus_set()

    def toggle(self):
        it = self.sel()
        if not it:
            self.app.toast("先选一个任务")
            return
        on = not it.get("enabled", True)
        _, msg = self.store.set_enabled(it["id"], on)
        if msg:
            self.app.toast(msg)
            return
        self.app.toast("已%s" % ("启用" if on else "停用"))
        self.refresh()

    def run_now(self):
        it = self.sel()
        if not it:
            return
        if self.app.busy:
            self.app.toast("当前对话在跑，等它完")
            return
        def work(cancel):
            self.app.run_scheduled(it, manual=True)

        if self.app.tasks.spawn("sched_manual", work, exclusive=True) is None:
            self.app.toast("已有一个定时轮次在跑，等它完")
            return
        self.app.toast("已开跑：%s" % it["title"])

    def remove(self):
        it = self.sel()
        if not it:
            return
        from tkinter import messagebox
        if not messagebox.askyesno("删除定时任务", "删掉「%s」？" % it.get("title")):
            return
        self.store.remove(it["id"])
        self.refresh()
        self.app.toast("已删除")
