import time
import tkinter as tk
from . import theme


SCOPES = [("全部", "all"), ("标题", "title"), ("我的提问", "user"), ("AI 回复", "assistant")]


class SearchWindow(tk.Toplevel):
    def __init__(self, app):
        tk.Toplevel.__init__(self, app)
        self.app = app
        self.items = []
        self.title("搜索会话")
        self.configure(bg=theme.PANEL)
        self.transient(app)
        w = theme.px(760)
        h = theme.px(600)
        self.geometry("%dx%d" % (w, h))
        self.minsize(theme.px(560), theme.px(420))
        self._center(w, h)

        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(12), pady=(theme.px(12), theme.px(4)))
        theme.label(head, "搜索会话", "h2").pack(side="left")
        self.count = theme.label(head, "输入关键词后回车", "tiny", fg=theme.DIM)
        self.count.pack(side="left", padx=theme.px(10))

        bar = theme.frame(self)
        bar.pack(fill="x", padx=theme.px(12), pady=(0, theme.px(6)))
        self.q = theme.entry(bar, width=30)
        self.q.pack(side="left", fill="x", expand=True, ipady=theme.px(4))
        self.q.bind("<Return>", lambda e: self.run_search())
        self.scope_val = tk.StringVar(self, value=SCOPES[0][0])
        self.scope = tk.OptionMenu(bar, self.scope_val, *[x[0] for x in SCOPES], command=lambda v: self.run_search())
        self.scope.configure(bg=theme.CARD, fg=theme.TEXT, activebackground=theme.PANEL2, activeforeground=theme.TEXT, relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], padx=theme.px(6), pady=theme.px(3))
        self.scope["menu"].configure(bg=theme.PANEL2, fg=theme.TEXT, activebackground=theme.ACCENT, activeforeground="#07130c", font=theme.FONTS["small"], tearoff=0)
        self.scope.pack(side="left", padx=theme.px(6))
        theme.button(bar, "搜索", self.run_search, kind="primary", small=True).pack(side="left")

        self.list = tk.Listbox(self, bg=theme.PANEL2, fg=theme.TEXT, selectbackground="#26455c", selectforeground="#ffffff", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none")
        self.list.pack(fill="both", expand=True, padx=theme.px(12), pady=(0, theme.px(6)))
        self.list.bind("<<ListboxSelect>>", self.show)
        self.list.bind("<Double-Button-1>", lambda e: self.open())

        self.detail = theme.text_widget(self, height=9, mono=False)
        self.detail.pack(fill="x", padx=theme.px(12), pady=(0, theme.px(6)))
        self.detail.configure(state="disabled")

        row = theme.frame(self)
        row.pack(fill="x", padx=theme.px(12), pady=(0, theme.px(12)))
        theme.button(row, "关闭", self.destroy, small=True).pack(side="right")
        theme.button(row, "打开会话", self.open, kind="primary").pack(side="right", padx=theme.px(6))
        theme.button(row, "复制摘要", self.copy_snippet, small=True).pack(side="left")

        self.bind("<Escape>", lambda e: self.destroy())
        self.bind("<Down>", lambda e: self._move(1))
        self.bind("<Up>", lambda e: self._move(-1))
        self.q.focus_set()
        self.after(60, lambda: self.q.focus_force())

    def _center(self, w, h):
        try:
            self.update_idletasks()
            x = self.app.winfo_rootx() + max(0, (self.app.winfo_width() - w) // 2)
            y = self.app.winfo_rooty() + max(0, (self.app.winfo_height() - h) // 2)
            self.geometry("+%d+%d" % (x, y))
        except Exception:
            pass

    def _scope(self):
        name = self.scope_val.get()
        for label, value in SCOPES:
            if label == name:
                return value
        return "all"

    def _move(self, step):
        if not self.items:
            return
        sel = self.list.curselection()
        i = (sel[0] if sel else -1) + step
        i = max(0, min(len(self.items) - 1, i))
        self.list.selection_clear(0, "end")
        self.list.selection_set(i)
        self.list.see(i)
        self.show()

    def run_search(self, _e=None):
        q = self.q.get().strip()
        if not q:
            self.app.toast("先输入要搜的词")
            return
        self.count.configure(text="搜索中…")
        self.update_idletasks()
        try:
            items = self.app.sessions.search(q, 60, self._scope())
        except Exception as e:
            items = []
            self.app.toast("搜索失败：%s" % e)
        self.items = items
        self.list.delete(0, "end")
        for it in items:
            when = time.strftime("%m-%d %H:%M", time.localtime(it.get("last_ts") or it.get("mtime") or 0))
            hits = it.get("hits") or 0
            self.list.insert("end", "%s  %s  (%d 条 / 命中 %d)" % (when, (it.get("title") or "")[:30], it.get("msgs") or 0, hits))
        if items:
            self.list.selection_set(0)
            self.show()
        else:
            self.detail.configure(state="normal")
            self.detail.delete("1.0", "end")
            self.detail.insert("end", "没有找到包含「%s」的会话。" % q)
            self.detail.configure(state="disabled")
        self.count.configure(text="找到 %d 个会话" % len(items))

    def selected(self):
        sel = self.list.curselection()
        if not sel or sel[0] >= len(self.items):
            return None
        return self.items[sel[0]]

    def show(self, _e=None):
        it = self.selected()
        if it is None:
            return
        role = {"user": "我的提问", "assistant": "AI 回复", "title": "标题", "line": "正文"}.get(it.get("snippet_role") or "", it.get("snippet_role") or "-")
        when = time.strftime("%Y-%m-%d %H:%M", time.localtime(it.get("last_ts") or it.get("mtime") or 0))
        lines = ["会话：%s" % (it.get("title") or it.get("id")), "时间：%s　消息：%s 条　命中：%s 次　来源：%s" % (when, it.get("msgs") or 0, it.get("hits") or 0, role), "", it.get("snippet") or "（标题命中）", "", "双击结果或点「打开会话」直接跳过去；id=%s" % it.get("id")]
        self.detail.configure(state="normal")
        self.detail.delete("1.0", "end")
        self.detail.insert("end", "\n".join(lines))
        self.detail.configure(state="disabled")

    def open(self):
        it = self.selected()
        if it is None:
            self.app.toast("先选中一个结果")
            return
        if getattr(self.app, "busy", False):
            self.app.toast("先等当前任务跑完再切会话")
            return
        self.app.load_session(it["id"])
        self.app.refresh_sessions()
        self.destroy()

    def copy_snippet(self):
        it = self.selected()
        if it is None:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(it.get("snippet") or it.get("title") or "")
            self.app.toast("摘要已复制")
        except Exception as e:
            self.app.toast("复制失败：%s" % e)
