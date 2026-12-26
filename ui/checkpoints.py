import os
import subprocess
import time
import tkinter as tk
from tkinter import messagebox

from core import checkpoints
from . import theme


class CheckpointsPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.items = []
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(10), pady=(theme.px(10), theme.px(4)))
        theme.label(head, "文件检查点", "h2").pack(side="left")
        self.count = theme.label(head, "", "tiny", fg=theme.DIM)
        self.count.pack(side="left", padx=theme.px(8))
        theme.button(head, "打开目录", self.open_dir, small=True).pack(side="right")
        theme.button(head, "刷新", self.refresh, small=True).pack(side="right", padx=theme.px(4))
        theme.button(head, "清空", self.clear, small=True).pack(side="right")
        theme.label(self, "每轮里 AI 改文件（fs_write / fs_edit）前自动留快照；回滚会把文件恢复成改动前。", "tiny", fg=theme.DIM, wraplength=theme.px(400)).pack(anchor="w", padx=theme.px(10))
        self.list = tk.Listbox(self, bg=theme.PANEL, fg=theme.TEXT, selectbackground="#26455c", selectforeground="#ffffff", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none", height=8)
        self.list.pack(fill="both", expand=True, padx=theme.px(10), pady=(theme.px(4), theme.px(4)))
        self.list.bind("<<ListboxSelect>>", self.show)
        self.detail = theme.text_widget(self, height=11, mono=True)
        self.detail.pack(fill="both", expand=True, padx=theme.px(10), pady=(0, theme.px(4)))
        self.detail.configure(state="disabled")
        row = theme.frame(self)
        row.pack(fill="x", padx=theme.px(10), pady=(0, theme.px(8)))
        theme.button(row, "回滚选中的检查点", self.restore, kind="primary").pack(side="right")
        self.refresh()

    def refresh(self, _e=None):
        self.items = checkpoints.list_checkpoints(self.app.cfg, None, 30)
        self.list.delete(0, "end")
        for it in self.items:
            self.list.insert("end", "#%s %s" % (it["id"], checkpoints.describe(it)))
        self.count.configure(text="%d 个 · %s" % (len(self.items), checkpoints.root(self.app.cfg)))
        if self.items:
            self.list.selection_clear(0, "end")
            self.list.selection_set(0)
            self.show()

    def show(self, _e=None):
        sel = self.list.curselection()
        if not sel or sel[0] >= len(self.items):
            return
        it = self.items[sel[0]]
        lines = ["#%s  %s" % (it["id"], it.get("title") or "（无标题）"), "时间：%s　会话：%s　文件：%d" % (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(it.get("ts") or time.time())), it.get("session") or "-", len(it.get("files") or [])), "文件："]
        for f in it.get("files") or []:
            lines.append("  %s%s%s" % (f.get("path"), ("　[%s]" % f.get("note")) if f.get("note") else "", "（太大未备份）" if f.get("too_big") else ""))
        if it.get("restored"):
            lines.append("已回滚过：%s" % ("成功" if it.get("restore_ok") else "有失败"))
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", "\n".join(lines))
        self.detail.configure(state="disabled")

    def restore(self):
        if getattr(self.app, "busy", False):
            self.app.toast("先等当前任务跑完")
            return
        sel = self.list.curselection()
        if not sel or sel[0] >= len(self.items):
            self.app.toast("先选一个检查点")
            return
        it = self.items[sel[0]]
        n = len(it.get("files") or [])
        if not messagebox.askyesno("回滚检查点", "把 %d 个文件恢复成「%s」之前的样子？\n当前内容会被覆盖，之后的手工修改也会丢。" % (n, it.get("title") or it["id"])):
            return
        res = checkpoints.restore(self.app.cfg, it["id"])
        self.refresh()
        self.app.chat.append_system(("✓ " if res.get("ok") else "✗ ") + res.get("text", ""))

    def clear(self):
        if getattr(self.app, "busy", False):
            self.app.toast("先等当前任务跑完")
            return
        if not messagebox.askyesno("清空检查点", "删掉所有检查点和备份文件？不可恢复。"):
            return
        res = checkpoints.clear(self.app.cfg)
        self.refresh()
        self.app.toast(res.get("text", ""))

    def open_dir(self):
        path = checkpoints.root(self.app.cfg)
        try:
            os.makedirs(path, exist_ok=True)
            if os.name == "nt":
                os.startfile(path)
            else:
                subprocess.Popen(["xdg-open", path])
        except Exception as e:
            self.app.toast("打不开目录：%s" % e)
