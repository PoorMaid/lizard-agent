import tkinter as tk

from core import plan as planlib

from . import theme


class PlanPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.items = []
        top = theme.frame(self)
        top.pack(fill="x", padx=theme.px(8), pady=(theme.px(8), theme.px(4)))
        self.head = theme.label(top, "计划板还是空的", "small", fg=theme.SUB)
        self.head.pack(side="left")
        theme.button(top, "清空", self.clear, small=True).pack(side="right")
        self.canvas = tk.Canvas(self, bg=theme.PANEL, highlightthickness=0)
        self.bar = tk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.inner = theme.frame(self.canvas, bg=theme.PANEL)
        self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.canvas.configure(yscrollcommand=self.bar.set)
        self.canvas.pack(side="left", fill="both", expand=True, padx=(theme.px(8), 0))
        self.bar.pack(side="right", fill="y", padx=(0, theme.px(4)))
        self.inner.bind("<Configure>", lambda e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        theme.label(self, "AI 用 plan_set 写清单；做完一项自己勾一项。", "tiny", fg=theme.DIM).pack(anchor="w", padx=theme.px(8), pady=(0, theme.px(8)))
        self.session_id = ""
        self.load_for("")

    def load_for(self, sid):
        self.session_id = sid or ""
        self.update_items(planlib.load(self.session_id))

    def update_items(self, items):
        self.items = planlib.normalize({"items": items})
        self.persist()
        for w in self.inner.winfo_children():
            w.destroy()
        s = planlib.stats(self.items)
        if not self.items:
            self.head.configure(text="计划板还是空的", fg=theme.SUB)
            return
        self.head.configure(text="%d/%d 完成%s" % (s["done"], s["total"], ("　进行中 %d" % s["doing"]) if s["doing"] else ""), fg=theme.ACCENT if s["done"] == s["total"] else theme.SUB)
        for i, it in enumerate(self.items, 1):
            row = theme.frame(self.inner, bg=theme.CARD if it["status"] != "done" else theme.PANEL2)
            row.pack(fill="x", padx=theme.px(2), pady=theme.px(2))
            color = {"done": theme.ACCENT, "doing": theme.WARN, "blocked": theme.ERR}.get(it["status"], theme.SUB)
            tk.Label(row, text=planlib.ICON.get(it["status"], "○"), bg=row["bg"], fg=color, font=theme.FONTS["body"]).pack(side="left", padx=(theme.px(6), theme.px(4)), pady=theme.px(4))
            tk.Label(row, text="%d. %s" % (i, it["text"]), bg=row["bg"], fg=theme.TEXT if it["status"] != "done" else theme.SUB, font=theme.FONTS["small"], anchor="w", justify="left", wraplength=theme.px(300)).pack(side="left", fill="x", expand=True)

    def persist(self):
        try:
            planlib.save(self.items, self.session_id)
        except Exception:
            pass

    def clear(self, keep_file=True):
        self.items = []
        if keep_file:
            self.update_items([])
        else:
            for w in self.inner.winfo_children():
                w.destroy()
            self.head.configure(text="计划板还是空的", fg=theme.SUB)
