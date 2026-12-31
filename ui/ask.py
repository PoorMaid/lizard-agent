import tkinter as tk
from . import theme, icons


class Option(tk.Frame):
    def __init__(self, master, q, label, desc, multi, on_pick):
        tk.Frame.__init__(self, master, bg=theme.CARD, cursor="hand2")
        self.q = q
        self.label = label
        self.multi = multi
        self.on_pick = on_pick
        self.picked = False
        self.marker = tk.Label(self, text="○", bg=theme.CARD, fg=theme.SUB, font=theme.FONTS["h2"], width=2)
        self.marker.pack(side="left", padx=(theme.px(8), 0), pady=theme.px(6))
        box = theme.frame(self, bg=theme.CARD)
        box.pack(side="left", fill="x", expand=True, pady=theme.px(6))
        self.name = theme.label(box, label, "body", bg=theme.CARD)
        self.name.pack(anchor="w")
        self.desc = None
        if desc:
            self.desc = theme.label(box, desc, "tiny", fg=theme.SUB, bg=theme.CARD, wraplength=theme.px(430), justify="left")
            self.desc.pack(anchor="w")
        self._bind_tree(self)

    def _bind_tree(self, w):
        w.bind("<Button-1>", self.click)
        for child in w.winfo_children():
            self._bind_tree(child)

    def click(self, _e=None):
        if self.multi:
            self.set_picked(not self.picked)
            self.on_pick(self.q, self.label, self.picked)
        else:
            self.on_pick(self.q, self.label, True)

    def set_picked(self, on):
        self.picked = on
        self.marker.configure(text="●" if on else "○", fg=theme.ACCENT if on else theme.SUB)
        color = "#20313d" if on else theme.CARD
        def paint(w):
            try:
                w.configure(bg=color)
            except Exception:
                pass
            for child in w.winfo_children():
                paint(child)
        paint(self)


class AskDialog(tk.Toplevel):
    def __init__(self, master, spec, on_done):
        tk.Toplevel.__init__(self, master)
        self.spec = spec
        self.on_done = on_done
        self.answers = {}
        self.options = {}
        self._closed = False
        self._auto_job = None
        total = int(spec.get("total") or 0)
        idx = int(spec.get("index") or 0)
        self.step_note = ("第 %d/%d 步 · " % (idx, total)) if total > 1 else ""
        self.title(self.step_note + (spec.get("title") or "需要你选一下"))
        try:
            icons.apply(self)
        except Exception:
            pass
        self.configure(bg=theme.PANEL)
        self.transient(master)
        w = theme.px(600)
        h = theme.px(220 + 130 * len(spec.get("questions") or []))
        h = min(h, theme.px(760))
        try:
            x = master.winfo_rootx() + (master.winfo_width() - w) // 2
            y = master.winfo_rooty() + max(0, (master.winfo_height() - h) // 4)
            self.geometry("%dx%d+%d+%d" % (w, h, x, y))
        except Exception:
            self.geometry("%dx%d" % (w, h))
        self.minsize(theme.px(520), theme.px(300))

        theme.label(self, self.step_note + (spec.get("title") or "需要你选一下"), "h1", bg=theme.PANEL).pack(anchor="w", padx=theme.px(16), pady=(theme.px(14), theme.px(2)))
        theme.label(self, "AI 需要你定一下方向。选完它会照着继续做。" + ("还有下一步等着。" if total > 1 and idx < total else ""), "tiny", fg=theme.DIM, bg=theme.PANEL).pack(anchor="w", padx=theme.px(16))
        trail = str(spec.get("trail") or "").strip()
        if trail:
            theme.label(self, "已选：" + trail[:120], "tiny", fg=theme.ACCENT, bg=theme.PANEL, wraplength=theme.px(540), justify="left").pack(anchor="w", padx=theme.px(16), pady=(theme.px(4), 0))

        area = theme.frame(self, bg=theme.PANEL)
        area.pack(fill="both", expand=True, padx=theme.px(12), pady=theme.px(8))
        canvas = tk.Canvas(area, bg=theme.PANEL, highlightthickness=0)
        bar = tk.Scrollbar(area, orient="vertical", command=canvas.yview)
        inner = theme.frame(canvas, bg=theme.PANEL)
        inner_id = canvas.create_window((0, 0), window=inner, anchor="nw")
        canvas.configure(yscrollcommand=bar.set)
        canvas.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.canvas = canvas
        self.inner = inner
        self.inner_id = inner_id

        def fit(_e=None):
            try:
                width = max(theme.px(300), canvas.winfo_width() - theme.px(6))
                canvas.itemconfigure(inner_id, width=width)
            except Exception:
                pass

        def scroll(event):
            try:
                if getattr(event, "num", None) == 4:
                    canvas.yview_scroll(-1, "units")
                elif getattr(event, "num", None) == 5:
                    canvas.yview_scroll(1, "units")
                else:
                    delta = int(getattr(event, "delta", 0) or 0)
                    if delta:
                        canvas.yview_scroll(-1 if delta > 0 else 1, "units")
            except Exception:
                pass
            return "break"

        canvas.bind("<Configure>", fit)
        inner.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        self._scroll = scroll
        self.canvas.bind("<Enter>", lambda e: fit())

        for q in spec.get("questions") or []:
            theme.label(inner, q["question"], "body", bg=theme.PANEL, wraplength=theme.px(520), justify="left").pack(anchor="w", padx=theme.px(4), pady=(theme.px(10), theme.px(4)))
            if q.get("multi"):
                theme.label(inner, "可多选", "tiny", fg=theme.DIM, bg=theme.PANEL).pack(anchor="w", padx=theme.px(4))
            group = []
            for o in q["options"]:
                row = Option(inner, q["id"], o["label"], o.get("desc"), q.get("multi"), self.pick)
                row.pack(fill="x", padx=theme.px(4), pady=theme.px(3))
                group.append(row)
            self.options[q["id"]] = group

        self._bind_scroll(inner)

        foot = theme.frame(self, bg=theme.PANEL)
        foot.pack(fill="x", padx=theme.px(16), pady=(0, theme.px(14)))
        theme.button(foot, "跳过（让它按默认继续）", lambda: self.done(True), small=True).pack(side="left")
        self.picked_lbl = theme.label(foot, "还没选（点整行或按数字；单选选完自动继续）", "tiny", fg=theme.DIM, bg=theme.PANEL, wraplength=theme.px(260), justify="left")
        self.picked_lbl.pack(side="left", padx=theme.px(10))
        self.ok_btn = theme.button(foot, "选好了，继续", lambda: self.done(False), kind="primary")
        self.ok_btn.pack(side="right")
        self.bind("<Escape>", lambda e: self.done(True))
        self.bind("<Return>", lambda e: self.done(False))
        self.bind("<Key>", self._hotkey)
        self.protocol("WM_DELETE_WINDOW", lambda: self.done(True))
        self.grab_set()
        self.after(20, self._focus)
        self.after(30, fit)

    def _bind_scroll(self, widget):
        try:
            widget.bind("<MouseWheel>", self._scroll)
            widget.bind("<Button-4>", self._scroll)
            widget.bind("<Button-5>", self._scroll)
        except Exception:
            pass
        for child in widget.winfo_children():
            self._bind_scroll(child)

    def _focus(self):
        try:
            self.lift()
            self.focus_force()
        except Exception:
            pass

    def _hotkey(self, event):
        ch = str(getattr(event, "char", "") or getattr(event, "keysym", "") or "")
        if not ch.isdigit():
            return ""
        idx = int(ch) - 1
        qs = self.spec.get("questions") or []
        if idx < 0 or not qs:
            return ""
        q = qs[0]
        for item in qs:
            if self.answers.get(item.get("id")) in (None, "", []):
                q = item
                break
        group = self.options.get(q.get("id")) or []
        if idx < len(group):
            group[idx].click()
            return "break"
        return ""

    def pick(self, qid, label, on):
        group = self.options.get(qid) or []
        if on and group and not group[0].multi:
            for row in group:
                row.set_picked(row.label == label)
            self.answers[qid] = label
            self.note()
            self._maybe_auto()
            return
        if on and group and group[0].multi:
            cur = self.answers.get(qid) or []
            if label not in cur:
                cur.append(label)
            self.answers[qid] = cur
            self.note()
            return
        if group and group[0].multi:
            cur = [x for x in (self.answers.get(qid) or []) if x != label]
            self.answers[qid] = cur
            self.note()

    def _maybe_auto(self):
        qs = self.spec.get("questions") or []
        if not qs:
            return
        for q in qs:
            if q.get("multi"):
                return
            if self.answers.get(q.get("id")) in (None, "", []):
                return
        if self._auto_job is None:
            self._auto_job = self.after(140, lambda: self.done(False))

    def note(self):
        parts = []
        for value in self.answers.values():
            if isinstance(value, list):
                parts.extend([str(x) for x in value])
            elif value:
                parts.append(str(value))
        text = "；".join(parts)
        if len(text) > 46:
            text = text[:46] + "…"
        try:
            self.picked_lbl.configure(text=("已选：" + text) if text else "还没选", fg=theme.ACCENT if text else theme.DIM)
        except Exception:
            pass

    def done(self, skipped):
        if self._closed:
            return
        if not skipped:
            missing = [q for q in (self.spec.get("questions") or []) if self.answers.get(q.get("id")) in (None, "", [])]
            if missing:
                try:
                    self.picked_lbl.configure(text="还有 %d 个没选：先选完，或点左下角「跳过」让它按默认继续。" % len(missing), fg=theme.WARN)
                except Exception:
                    pass
                return
        self._closed = True
        if self._auto_job is not None:
            try:
                self.after_cancel(self._auto_job)
            except Exception:
                pass
            self._auto_job = None
        try:
            self.grab_release()
        except Exception:
            pass
        res = {"answers": dict(self.answers), "skipped": bool(skipped and not self.answers)}
        try:
            self.destroy()
        except Exception:
            pass
        self.on_done(res)
