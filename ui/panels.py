import tkinter as tk
from tkinter import ttk

from . import theme


def style_ttk(root):
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except Exception:
        pass
    st.configure("TNotebook", background=theme.PANEL, borderwidth=0)
    st.configure("TNotebook.Tab", background=theme.PANEL2, foreground=theme.SUB, padding=(theme.px(7), theme.px(5)), font=theme.FONTS["small"])
    st.map("TNotebook.Tab", background=[("selected", theme.CARD)], foreground=[("selected", theme.ACCENT)])
    st.configure("TCombobox", fieldbackground=theme.PANEL2, background=theme.PANEL2, foreground=theme.TEXT, arrowcolor=theme.SUB)
    st.configure("TScrollbar", background=theme.PANEL2, troughcolor=theme.PANEL, borderwidth=0)


class StepsPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        top = theme.frame(self)
        top.pack(fill="x", padx=theme.px(8), pady=(theme.px(4), theme.px(4)))
        theme.label(top, "每步可见：思考 / 工具 / 结果 / 重试", "tiny", fg=theme.DIM).pack(side="left")
        theme.button(top, "清空", self.clear, small=True).pack(side="right")
        wrap = theme.frame(self)
        wrap.pack(fill="both", expand=True, padx=theme.px(8))
        self.listbox = tk.Listbox(wrap, bg=theme.PANEL, fg=theme.TEXT, selectbackground="#26455c", selectforeground="#ffffff", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none")
        self.steps_scroll = tk.Scrollbar(wrap, orient="vertical", command=self.listbox.yview, bg=theme.CARD, troughcolor=theme.PANEL2, activebackground=theme.ACCENT, bd=0, highlightthickness=0, width=theme.px(10))
        self.listbox.configure(yscrollcommand=self.steps_scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        self.steps_scroll.pack(side="right", fill="y")
        self.listbox.bind("<<ListboxSelect>>", self.on_select)
        self.detail = theme.text_widget(self, height=9, mono=True)
        self.detail.pack(fill="both", expand=True, padx=theme.px(8), pady=(theme.px(6), theme.px(8)))
        self.detail.configure(state="disabled")
        self.n = 0
        self.data = []
        self.cap = 400

    def add(self, item):
        self.n += 1
        cost = " %.1fs" % item["cost"] if item.get("cost") else ""
        line = "%2d  %-8s %s%s" % (self.n, item.get("kind", ""), (item.get("title") or "")[:44], cost)
        tag = () if item.get("ok", True) else ("bad",)
        self.listbox.insert("end", line)
        if tag:
            self.listbox.itemconfigure("end", foreground=theme.ERR)
        self.data.append(item)
        if len(self.data) > self.cap:
            drop = len(self.data) - self.cap
            self.data = self.data[drop:]
            self.listbox.delete(0, drop - 1)
        self.listbox.see("end")

    def on_select(self, _e=None):
        sel = self.listbox.curselection()
        if not sel:
            return
        item = self.data[sel[0]] if sel[0] < len(self.data) else {}
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", item.get("detail") or "")
        self.detail.configure(state="disabled")

    def clear(self):
        self.listbox.delete(0, "end")
        self.data = []
        self.n = 0
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.configure(state="disabled")


class WorkPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.text = theme.text_widget(self, height=16, mono=True)
        self.text.pack(fill="both", expand=True, padx=theme.px(8), pady=(theme.px(8), theme.px(4)))
        self.text.configure(state="disabled")
        bar = theme.frame(self)
        bar.pack(fill="x", padx=theme.px(8), pady=(0, theme.px(8)))
        theme.button(bar, "复制全过程", self.copy_all, small=True).pack(side="left")
        theme.button(bar, "导出 .md", self.export, small=True).pack(side="left", padx=theme.px(6))
        theme.button(bar, "清空", self.clear, small=True).pack(side="right")
        self.turn = 0

    def new_turn(self, title):
        self.turn += 1
        self.write("┌─ 任务 %d：%s" % (self.turn, (title or "")[:60].replace("\n", " ")))

    def add(self, item):
        kind = item.get("kind")
        title = item.get("title") or ""
        if kind == "tool":
            self.write("│  ├─ " + title)
        elif kind == "llm":
            self.write("│  ├─ " + title)
        elif kind == "llm_done":
            self.write("│  │   " + (item.get("detail") or "")[:160].replace("\n", " "))
        elif kind == "note":
            self.write("│  ⚠ " + title)
        else:
            self.write("│  · " + title)

    def end_turn(self, ok=True):
        self.write("└─ " + ("结束" if ok else "中断"))

    def body(self):
        return self.text.get("1.0", "end").strip()

    def copy_all(self):
        data = self.body()
        if not data:
            return
        self.clipboard_clear()
        self.clipboard_append(data)
        self.app.toast("已复制全过程 %d 字" % len(data))

    def export(self):
        from tkinter import filedialog
        import time as _t
        data = self.body()
        if not data:
            self.app.toast("还没有过程可导出")
            return
        p = filedialog.asksaveasfilename(defaultextension=".md", initialfile="工作流-%s.md" % _t.strftime("%m%d-%H%M"))
        if not p:
            return
        try:
            with open(p, "w", encoding="utf-8") as f:
                f.write("# 蜥蜴AI 任务过程\n\n```\n" + data + "\n```\n")
            self.app.toast("已导出：" + p)
        except Exception as e:
            self.app.toast("导出失败：%s" % e)

    def write(self, line):
        self.text.configure(state="normal")
        self.text.insert("end", line + "\n")
        total = int(self.text.index("end-1c").split(".")[0])
        if total > 3000:
            self.text.delete("1.0", "1200.0")
        self.text.see("end")
        self.text.configure(state="disabled")

    def clear(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")
        self.turn = 0


class LogPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.text = theme.text_widget(self, height=18, mono=True)
        self.text.pack(fill="both", expand=True, padx=theme.px(8), pady=(theme.px(8), theme.px(4)))
        self.text.tag_configure("warn", foreground=theme.WARN)
        self.text.tag_configure("err", foreground=theme.ERR)
        bar = theme.frame(self)
        bar.pack(fill="x", padx=theme.px(8), pady=(0, theme.px(8)))
        theme.button(bar, "刷新", self.refresh, small=True).pack(side="left")
        theme.button(bar, "打开日志目录", self.open_dir, small=True).pack(side="left", padx=theme.px(6))
        theme.button(bar, "复制日志", self.copy_all, small=True).pack(side="left", padx=theme.px(6))
        theme.label(bar, "实时运行日志", "tiny", fg=theme.DIM).pack(side="right")
        self.pos = None
        self.refresh()
        self.auto()

    def auto(self):
        try:
            self.refresh()
        except Exception:
            pass
        self.after(3000, self.auto)

    def _tag(self, line):
        if "[ERR]" in line:
            return ("err",)
        if "[WARN]" in line:
            return ("warn",)
        return ()

    def refresh(self):
        from core.logs import LOG
        buf = list(LOG.buf)
        self.text.configure(state="normal")
        if self.pos is None or len(buf) < self.pos:
            self.text.delete("1.0", "end")
            chunk = buf[-400:]
            self.pos = len(buf)
        else:
            chunk = buf[self.pos:]
            self.pos = len(buf)
        for line in chunk:
            self.text.insert("end", line + "\n", self._tag(line))
        total = int(self.text.index("end-1c").split(".")[0])
        if total > 1200:
            self.text.delete("1.0", "%d.0" % (total - 1000))
        self.text.see("end")
        self.text.configure(state="disabled")

    def copy_all(self):
        data = self.text.get("1.0", "end").strip()
        if not data:
            return
        self.clipboard_clear()
        self.clipboard_append(data)
        self.app.toast("已复制日志 %d 行" % len(data.splitlines()))

    def open_dir(self):
        import os
        from core.config import LOG_DIR
        try:
            os.startfile(LOG_DIR)
        except Exception:
            pass


class MemoryPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        core = theme.frame(self)
        core.pack(fill="x", padx=theme.px(8), pady=(theme.px(8), theme.px(2)))
        head = theme.frame(core)
        head.pack(fill="x")
        theme.label(head, "固定记忆（每轮都带进上下文）", "tiny", fg=theme.SUB).pack(side="left")
        theme.button(head, "编辑", self.edit_core, small=True).pack(side="right")
        self.core_lbl = theme.label(core, "", "small", fg=theme.TEXT, wraplength=theme.px(390), justify="left")
        self.core_lbl.pack(anchor="w", pady=(theme.px(2), theme.px(2)))
        self.core_meta = theme.label(core, "", "tiny", fg=theme.DIM)
        self.core_meta.pack(anchor="w", pady=(0, theme.px(4)))
        top = theme.frame(self)
        top.pack(fill="x", padx=theme.px(8), pady=(theme.px(6), theme.px(4)))
        self.q = theme.entry(top, width=18)
        self.q.pack(side="left", fill="x", expand=True, ipady=theme.px(3))
        self.q.bind("<Return>", lambda e: self.reload())
        theme.button(top, "搜索", self.reload, small=True).pack(side="left", padx=theme.px(6))
        wrap = theme.frame(self)
        wrap.pack(fill="both", expand=True, padx=theme.px(8))
        self.listbox = tk.Listbox(wrap, bg=theme.PANEL2, fg=theme.TEXT, selectbackground="#26455c", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none")
        self.scroll = tk.Scrollbar(wrap, orient="vertical", command=self.listbox.yview, bg=theme.CARD, troughcolor=theme.PANEL2, activebackground=theme.ACCENT, bd=0, highlightthickness=0, width=theme.px(10))
        self.listbox.configure(yscrollcommand=self.scroll.set)
        self.listbox.pack(side="left", fill="both", expand=True)
        self.scroll.pack(side="right", fill="y")
        self.listbox.bind("<Double-Button-1>", self.on_double)
        self.listbox.bind("<MouseWheel>", self._on_wheel)
        self.listbox.bind("<Button-4>", self._on_wheel)
        self.listbox.bind("<Button-5>", self._on_wheel)
        bar = theme.frame(self)
        bar.pack(fill="x", padx=theme.px(8), pady=theme.px(8))
        theme.button(bar, "新增", self.add_memory, small=True).pack(side="left")
        theme.button(bar, "编辑", self.edit_memory, small=True).pack(side="left", padx=(theme.px(6), 0))
        theme.button(bar, "删除选中", self.del_memory, small=True, kind="danger").pack(side="left", padx=(theme.px(6), 0))
        theme.button(bar, "导入", self.import_file, small=True).pack(side="right")
        theme.button(bar, "导出", self.export, small=True).pack(side="right", padx=(0, theme.px(6)))
        self.items = []
        self.reload()

    def _on_wheel(self, event):
        if getattr(event, "num", None) == 4:
            step = -3
        elif getattr(event, "num", None) == 5:
            step = 3
        else:
            step = -3 if getattr(event, "delta", 0) > 0 else 3
        self.listbox.yview_scroll(step, "units")
        return "break"

    def edit_core(self):
        from core.memory import MEM
        win = tk.Toplevel(self)
        win.title("固定记忆")
        win.configure(bg=theme.PANEL)
        win.geometry("%dx%d" % (theme.px(460), theme.px(300)))
        theme.label(win, "这里的内容每轮都会出现在提示词里，只放长期稳定的事实。", "tiny", fg=theme.DIM, bg=theme.PANEL).pack(anchor="w", padx=theme.px(10), pady=(theme.px(8), theme.px(2)))
        t = theme.text_widget(win, height=8)
        t.pack(fill="both", expand=True, padx=theme.px(10), pady=theme.px(6))
        t.insert("1.0", MEM.core())
        row = theme.frame(win)
        row.pack(fill="x", padx=theme.px(10), pady=(0, theme.px(10)))

        def ok():
            MEM.core_set(t.get("1.0", "end").strip())
            win.destroy()
            self.reload()

        theme.button(row, "保存", ok, kind="primary").pack(side="right")
        theme.button(row, "取消", win.destroy).pack(side="right", padx=theme.px(6))

    def reload(self):
        from core.memory import MEM
        cur = MEM.core()
        self.core_lbl.configure(text=(cur[:220] + ("…" if len(cur) > 220 else "")) if cur else "（空）AI 会把长期约定写在这里，也可点编辑自己写")
        st = MEM.stats()
        self.core_meta.configure(text="%d 条事实 · %d 条摘要 · 固定记忆 %d/1500 字" % (st["facts"], st["summaries"], st["core"]))
        q = self.q.get().strip()
        self.items = MEM.search(q, 60) if q else sorted(MEM.all(), key=lambda x: -x.get("ts", 0))[:200]
        self.listbox.delete(0, "end")
        for f in self.items:
            tags = ("#" + ",".join(f.get("tags") or [])) if f.get("tags") else ""
            self.listbox.insert("end", "%s %s" % ((f.get("text") or "")[:42], tags))

    def add_memory(self):
        from core.memory import MEM
        win = tk.Toplevel(self)
        win.title("新增记忆")
        win.configure(bg=theme.PANEL)
        win.geometry("%dx%d" % (theme.px(420), theme.px(230)))
        t = theme.text_widget(win, height=5)
        t.pack(fill="both", expand=True, padx=theme.px(10), pady=theme.px(10))
        row = theme.frame(win)
        row.pack(fill="x", padx=theme.px(10), pady=(0, theme.px(10)))

        def ok():
            MEM.add(t.get("1.0", "end").strip(), ["手动"], "ui")
            win.destroy()
            self.reload()

        theme.button(row, "保存", ok, kind="primary").pack(side="right")
        theme.button(row, "取消", win.destroy).pack(side="right", padx=theme.px(6))

    def del_memory(self):
        from core.memory import MEM
        sel = self.listbox.curselection()
        if not sel:
            return
        MEM.remove(self.items[sel[0]].get("id"))
        self.reload()

    def edit_memory(self):
        sel = self.listbox.curselection()
        if not sel:
            self.app.toast("先选一条记忆")
            return
        item = self.items[sel[0]]
        from core.memory import MEM
        win = tk.Toplevel(self)
        win.title("编辑记忆")
        win.configure(bg=theme.PANEL)
        win.geometry("%dx%d" % (theme.px(460), theme.px(280)))
        t = theme.text_widget(win, height=6)
        t.pack(fill="both", expand=True, padx=theme.px(10), pady=(theme.px(10), theme.px(4)))
        t.insert("1.0", item.get("text") or "")
        tagrow = theme.frame(win)
        tagrow.pack(fill="x", padx=theme.px(10), pady=theme.px(4))
        theme.label(tagrow, "标签（逗号分隔）", "tiny", fg=theme.DIM).pack(side="left")
        tag_e = theme.entry(tagrow, width=24)
        tag_e.pack(side="left", fill="x", expand=True, padx=theme.px(6))
        tag_e.insert(0, ",".join(item.get("tags") or []))
        row = theme.frame(win)
        row.pack(fill="x", padx=theme.px(10), pady=(theme.px(4), theme.px(10)))

        def ok():
            tags = [x.strip() for x in tag_e.get().split(",") if x.strip()]
            MEM.update(item.get("id"), t.get("1.0", "end").strip(), tags)
            win.destroy()
            self.reload()

        theme.button(row, "保存", ok, kind="primary").pack(side="right")
        theme.button(row, "取消", win.destroy).pack(side="right", padx=theme.px(6))

    def on_double(self, _e=None):
        self.edit_memory()

    def import_file(self):
        from core.memory import MEM
        from tkinter import filedialog, messagebox
        p = filedialog.askopenfilename(title="导入记忆", filetypes=[("JSON", "*.json"), ("全部", "*.*")])
        if not p:
            return
        replace = messagebox.askyesno("导入记忆", "是否覆盖现有记忆？\n\n选「是」先清空再导入。\n选「否」合并追加，重复内容自动跳过。", parent=self)
        try:
            r = MEM.import_file(p, merge=not replace)
        except Exception as e:
            messagebox.showerror("导入失败", str(e)[:500], parent=self)
            return
        self.reload()
        self.app.chat.append_system("记忆已导入：新增 %d 条，跳过 %d 条，无效 %d 条，现有 %d 条" % (r["added"], r["skipped"], r["bad"], r["total"]))

    def export(self):
        from core.memory import MEM
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if not p:
            return
        try:
            r = MEM.export(p)
        except Exception as e:
            from tkinter import messagebox
            messagebox.showerror("导出失败", str(e)[:500], parent=self)
            return
        self.app.chat.append_system("记忆已导出：%s（%d 条事实，%d 条摘要）" % (p, r["facts"], r["summaries"]))
