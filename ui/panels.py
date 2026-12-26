import tkinter as tk
from tkinter import ttk

from . import theme


def style_ttk(root):
    st = ttk.Style(root)
    try:
        st.theme_use("clam")
    except Exception:
        pass
    st.configure("Treeview", background=theme.PANEL, fieldbackground=theme.PANEL, foreground=theme.TEXT, rowheight=theme.px(24), borderwidth=0, font=theme.FONTS["small"])
    st.configure("Treeview.Heading", background=theme.PANEL2, foreground=theme.SUB, relief="flat", font=theme.FONTS["small"])
    st.map("Treeview", background=[("selected", "#26455c")], foreground=[("selected", "#ffffff")])
    st.configure("TNotebook", background=theme.PANEL, borderwidth=0)
    st.configure("TNotebook.Tab", background=theme.PANEL2, foreground=theme.SUB, padding=(theme.px(12), theme.px(6)), font=theme.FONTS["small"])
    st.map("TNotebook.Tab", background=[("selected", theme.CARD)], foreground=[("selected", theme.ACCENT)])
    st.configure("TCombobox", fieldbackground=theme.PANEL2, background=theme.PANEL2, foreground=theme.TEXT, arrowcolor=theme.SUB)
    st.configure("TScrollbar", background=theme.PANEL2, troughcolor=theme.PANEL, borderwidth=0)


class StepsPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        top = theme.frame(self)
        top.pack(fill="x", padx=theme.px(8), pady=(theme.px(8), theme.px(4)))
        theme.label(top, "每步可见：思考 / 工具 / 结果 / 重试", "tiny", fg=theme.DIM).pack(side="left")
        theme.button(top, "清空", self.clear, small=True).pack(side="right")
        cols = ("no", "kind", "title", "cost")
        self.tree = ttk.Treeview(self, columns=cols, show="headings", height=8)
        for c, w, t in (("no", 36, "#"), ("kind", 66, "类型"), ("title", 200, "动作"), ("cost", 56, "耗时")):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=theme.px(w), anchor="w", stretch=(c == "title"))
        self.tree.pack(fill="both", expand=True, padx=theme.px(8))
        self.tree.bind("<<TreeviewSelect>>", self.on_select)
        self.detail = theme.text_widget(self, height=9, mono=True)
        self.detail.pack(fill="both", expand=True, padx=theme.px(8), pady=(theme.px(6), theme.px(8)))
        self.detail.configure(state="disabled")
        self.n = 0
        self.data = {}

    def add(self, item):
        self.n += 1
        cost = "%.1fs" % item["cost"] if item.get("cost") else ""
        iid = self.tree.insert("", "end", values=(self.n, item.get("kind", ""), (item.get("title") or "")[:80], cost))
        self.data[iid] = item
        self.tree.see(iid)
        if not item.get("ok", True):
            self.tree.tag_configure("bad", foreground=theme.ERR)
            self.tree.item(iid, tags=("bad",))

    def on_select(self, _e=None):
        sel = self.tree.selection()
        if not sel:
            return
        item = self.data.get(sel[0]) or {}
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("1.0", item.get("detail") or "")
        self.detail.configure(state="disabled")

    def clear(self):
        for i in self.tree.get_children():
            self.tree.delete(i)
        self.data = {}
        self.n = 0
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.configure(state="disabled")


class WorkPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.text = theme.text_widget(self, height=18, mono=True)
        self.text.pack(fill="both", expand=True, padx=theme.px(8), pady=theme.px(8))
        self.text.configure(state="disabled")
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

    def write(self, line):
        self.text.configure(state="normal")
        self.text.insert("end", line + "\n")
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
        theme.label(bar, "实时运行日志", "tiny", fg=theme.DIM).pack(side="right")
        self.refresh()
        self.auto()

    def auto(self):
        try:
            self.refresh()
        except Exception:
            pass
        self.after(4000, self.auto)

    def refresh(self):
        from core.logs import LOG
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for line in LOG.tail(400):
            tag = ("err",) if "[ERR]" in line else (("warn",) if "[WARN]" in line else ())
            self.text.insert("end", line + "\n", tag)
        self.text.see("end")
        self.text.configure(state="disabled")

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
        top = theme.frame(self)
        top.pack(fill="x", padx=theme.px(8), pady=(theme.px(8), theme.px(4)))
        self.q = theme.entry(top, width=18)
        self.q.pack(side="left", fill="x", expand=True, ipady=theme.px(3))
        self.q.bind("<Return>", lambda e: self.reload())
        theme.button(top, "搜索", self.reload, small=True).pack(side="left", padx=theme.px(6))
        self.listbox = tk.Listbox(self, bg=theme.PANEL2, fg=theme.TEXT, selectbackground="#26455c", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none")
        self.listbox.pack(fill="both", expand=True, padx=theme.px(8))
        self.listbox.bind("<Double-Button-1>", self.on_double)
        bar = theme.frame(self)
        bar.pack(fill="x", padx=theme.px(8), pady=theme.px(8))
        theme.button(bar, "新增", self.add_memory, small=True).pack(side="left")
        theme.button(bar, "删除选中", self.del_memory, small=True, kind="danger").pack(side="left", padx=theme.px(6))
        theme.button(bar, "导出", self.export, small=True).pack(side="right")
        self.items = []
        self.reload()

    def reload(self):
        from core.memory import MEM
        q = self.q.get().strip()
        self.items = MEM.search(q, 60) if q else sorted(MEM.all(), key=lambda x: -x.get("ts", 0))[:200]
        self.listbox.delete(0, "end")
        for f in self.items:
            tags = ("#" + ",".join(f.get("tags") or [])) if f.get("tags") else ""
            self.listbox.insert("end", "%s %s" % ((f.get("text") or "")[:70], tags))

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

    def on_double(self, _e=None):
        sel = self.listbox.curselection()
        if sel:
            self.app.chat.append_system("记忆：" + (self.items[sel[0]].get("text") or ""))

    def export(self):
        from core.memory import MEM
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if p:
            MEM.export(p)
            self.app.chat.append_system("记忆已导出：" + p)
