import os
import subprocess
import tkinter as tk

from core import hooks, rules, skills
from . import theme


class SkillsPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.items = []
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(10), pady=(theme.px(10), theme.px(4)))
        theme.label(head, "本地技能", "h2").pack(side="left")
        self.count = theme.label(head, "", "tiny", fg=theme.DIM)
        self.count.pack(side="left", padx=theme.px(8))
        theme.button(head, "打开目录", self.open_dir, small=True).pack(side="right")
        theme.button(head, "示例", self.example, small=True).pack(side="right", padx=theme.px(4))
        theme.button(head, "刷新", self.refresh, small=True).pack(side="right", padx=theme.px(4))
        theme.button(head, "删除", self.remove, small=True).pack(side="right", padx=theme.px(4))
        theme.button(head, "启停", self.toggle, small=True).pack(side="right")
        theme.label(self, "一个文件夹一个技能：SKILL.md 写用法，目录里的脚本可由 AI 用 skill_run 执行。", "tiny", fg=theme.DIM).pack(anchor="w", padx=theme.px(10))
        self.list = tk.Listbox(self, bg=theme.PANEL, fg=theme.TEXT, selectbackground="#26455c", selectforeground="#ffffff", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none", height=7)
        self.list.pack(fill="both", expand=True, padx=theme.px(10), pady=(theme.px(4), theme.px(4)))
        self.list.bind("<<ListboxSelect>>", self.show)
        self.detail = theme.text_widget(self, height=10, mono=True)
        self.detail.pack(fill="both", expand=True, padx=theme.px(10), pady=(0, theme.px(4)))
        self.detail.configure(state="disabled")
        theme.separator(self).pack(fill="x", padx=theme.px(10), pady=theme.px(4))
        self.rules_lbl = theme.label(self, "", "tiny", fg=theme.SUB, wraplength=theme.px(360))
        self.rules_lbl.pack(anchor="w", padx=theme.px(10))
        self.hooks_lbl = theme.label(self, "", "tiny", fg=theme.SUB, wraplength=theme.px(360))
        self.hooks_lbl.pack(anchor="w", padx=theme.px(10), pady=(0, theme.px(8)))
        self.refresh()

    def refresh(self, _e=None):
        self.items = skills.list_skills(self.app.cfg)
        self.list.delete(0, "end")
        for it in self.items:
            tail = ("  [%s]" % "、".join(it["scripts"])) if it["scripts"] else ""
            self.list.insert("end", "%s%s%s" % ("" if it["on"] else "[停] ", it["name"], tail))
        sc = skills.counts(self.app.cfg)
        self.count.configure(text="%d 个（停 %d） · %s" % (sc["all"], sc["off"], skills.root(self.app.cfg)))
        rc = rules.counts(self.app.cfg)
        self.rules_lbl.configure(text="权限规则 %d 条（%s）：/rule 查看，/rule add allow sh_run \"git *\"" % (rc["all"], rules.digest(self.app.cfg) or "无"))
        self.hooks_lbl.configure(text="事件钩子 %d 条：/hook 查看，before_tool 退出码 2 可拦下工具调用" % len(hooks._cfg_list(self.app.cfg)))
        if self.items:
            self.list.selection_clear(0, "end")
            self.list.selection_set(0)
            self.show()

    def show(self, _e=None):
        sel = self.list.curselection()
        if not sel or sel[0] >= len(self.items):
            return
        it = self.items[sel[0]]
        res = skills.read(it["name"], self.app.cfg)
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", res.get("text") or "")
        self.detail.configure(state="disabled")

    def toggle(self):
        sel = self.list.curselection()
        if not sel or sel[0] >= len(self.items):
            self.app.toast("先选一个技能")
            return
        it = self.items[sel[0]]
        res = skills.toggle(self.app.cfg, it["name"], not it["on"])
        self.refresh()
        self.app.toast(res.get("text", ""))

    def remove(self):
        sel = self.list.curselection()
        if not sel or sel[0] >= len(self.items):
            self.app.toast("先选一个技能")
            return
        it = self.items[sel[0]]
        from tkinter import messagebox
        if not messagebox.askyesno("删除技能", "删除技能「%s」及整个目录？不可恢复。" % it["name"]):
            return
        res = skills.remove(self.app.cfg, it["name"])
        self.refresh()
        self.app.toast(res.get("text", ""))

    def open_dir(self):
        path = skills.root(self.app.cfg)
        try:
            if os.name == "nt":
                os.startfile(path)
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as e:
            self.app.toast("打不开目录：%s" % e)

    def example(self):
        path = skills.ensure_example(self.app.cfg, force=True)
        if path:
            self.refresh()
            self.app.toast("示例技能已放到：%s" % path)
        else:
            self.app.toast("写示例失败，看日志")
