import threading
import tkinter as tk
from tkinter import ttk

from core import engines, squad
from . import icons, theme

TAG_COLORS = ["#4aa3ff", "#33d17a", "#f0b429", "#c084fc", "#ff8fab"]


class FleetPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.cfg = app.cfg
        self.vars = {}
        self.model_vars = {}
        self.status = {}
        self.notes = {}
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(10), pady=(theme.px(8), theme.px(4)))
        theme.label(head, "编队：主脑拆解 → 岗位子AI → 多站点并行 → 主脑裁决", "small", fg=theme.SUB).pack(side="left")
        theme.button(head, "体检", self.probe_all, small=True).pack(side="right")
        theme.button(head, "岗位手册", self.open_roles, small=True).pack(side="right", padx=(0, theme.px(6)))
        theme.button(head, "保存", self.save, small=True).pack(side="right", padx=(0, theme.px(6)))
        crow = theme.frame(self)
        crow.pack(fill="x", padx=theme.px(10), pady=(0, theme.px(3)))
        theme.label(crow, "主脑", "small", fg=theme.SUB, bg=theme.PANEL).pack(side="left")
        self.lead_var = tk.StringVar(value="agent123")
        self.lead_box = ttk.Combobox(crow, width=12, values=list(engines.ORDER), textvariable=self.lead_var, state="readonly")
        self.lead_box.pack(side="left", padx=(theme.px(4), theme.px(10)))
        theme.label(crow, "同时跑", "small", fg=theme.SUB, bg=theme.PANEL).pack(side="left")
        self.max_var = tk.StringVar(value="5")
        tk.Spinbox(crow, from_=1, to=5, width=4, textvariable=self.max_var, bg=theme.CARD, fg=theme.TEXT, relief="flat", bd=0, highlightthickness=0).pack(side="left", padx=(theme.px(4), theme.px(10)))
        theme.label(crow, "岗位：侦察 / 资料 / 方案 / 实现 / 反例 / 验收 / 成稿", "tiny", fg=theme.DIM, bg=theme.PANEL).pack(side="left")
        for eid in engines.ORDER:
            p = engines.PRESETS[eid]
            row = theme.frame(self, bg=theme.PANEL2)
            row.pack(fill="x", padx=theme.px(10), pady=theme.px(3))
            v = tk.BooleanVar(value=True)
            cb = tk.Checkbutton(row, text="", variable=v, bg=theme.PANEL2, activebackground=theme.PANEL2, selectcolor=theme.CARD, bd=0, highlightthickness=0, fg=theme.TEXT)
            cb.pack(side="left")
            self.vars[eid] = v
            theme.label(row, p["label"], "small", bg=theme.PANEL2).pack(side="left", padx=(theme.px(2), theme.px(6)))
            mv = tk.StringVar(value=p.get("model") or "")
            ent = theme.entry(row, width=17, textvariable=mv)
            ent.pack(side="left", padx=theme.px(4))
            self.model_vars[eid] = mv
            st = theme.label(row, "未测", "tiny", fg=theme.DIM, bg=theme.PANEL2)
            st.pack(side="left", padx=theme.px(6))
            self.status[eid] = st
            note = theme.label(self, p.get("note") or "", "tiny", fg=theme.DIM)
            note.pack(fill="x", padx=theme.px(18), pady=(0, theme.px(2)))
            self.notes[eid] = note
        theme.separator(self).pack(fill="x", padx=theme.px(10), pady=theme.px(6))
        self.text = theme.text_widget(self, height=14, mono=False)
        self.text.pack(fill="both", expand=True, padx=theme.px(8), pady=(0, theme.px(8)))
        self.text.tag_configure("head", foreground=theme.ACCENT, font=theme.FONTS["small"])
        self.text.tag_configure("dim", foreground=theme.DIM, font=theme.FONTS["tiny"])
        self.text.tag_configure("err", foreground=theme.ERR)
        self.text.tag_configure("ok", foreground=theme.ACCENT)
        for i, c in enumerate(TAG_COLORS):
            self.text.tag_configure("w%d" % i, foreground=c, font=theme.FONTS["small"])
        self.text.configure(state="disabled")
        self.load()

    def open_roles(self):
        win = tk.Toplevel(self)
        win.title("岗位手册 · 每个子 AI 的身份、工具与验收")
        win.configure(bg=theme.PANEL)
        try:
            icons.apply(win)
        except Exception:
            pass
        win.geometry("%dx%d" % (theme.px(760), theme.px(620)))
        head = theme.frame(win)
        head.pack(fill="x", padx=theme.px(12), pady=(theme.px(10), theme.px(4)))
        theme.label(head, "主脑只调度；下面 7 个岗位各自带身份、只读工具和验收标准，越权工具会被记失败。", "small", fg=theme.SUB).pack(side="left")
        body = theme.frame(win)
        body.pack(fill="both", expand=True, padx=theme.px(10), pady=(0, theme.px(10)))
        bar = tk.Scrollbar(body, orient="vertical", bg=theme.CARD, troughcolor=theme.PANEL2, activebackground=theme.ACCENT, bd=0, highlightthickness=0, width=theme.px(10))
        bar.pack(side="right", fill="y")
        txt = theme.text_widget(body, height=24, mono=False)
        txt.configure(yscrollcommand=bar.set)
        bar.configure(command=txt.yview)
        txt.pack(side="left", fill="both", expand=True)
        rows = []
        for rid in ("lead", "scout", "researcher", "analyst", "builder", "critic", "verifier", "writer"):
            p = squad.PROFILES.get(rid)
            if not p:
                continue
            rows.append("%s · %s（%s）" % (p.get("name"), p.get("title"), rid))
            rows.append("身份：%s" % p.get("identity"))
            rows.append("职责：%s" % p.get("charter"))
            rows.append("工具：%s" % ("、".join(p.get("tools") or ()) or "不执行工具"))
            rows.append("交付：%s" % p.get("output"))
            rows.append("步数上限：%d　字数上限：%d" % (int(p.get("max_steps") or 0), int(p.get("words") or 0)))
        txt.insert("1.0", "\n\n".join(rows))
        txt.configure(state="disabled")
        theme.button(head, "关闭", win.destroy, small=True).pack(side="right")

    def load(self):
        fe = self.cfg.get("fleet") or {}
        conf = fe.get("engines") or {}
        self.lead_var.set(str(fe.get("lead") or "agent123"))
        self.max_var.set(str(fe.get("max_workers") or 5))
        for eid in engines.ORDER:
            c = conf.get(eid) or {}
            self.vars[eid].set(bool(c.get("on", True)))
            self.model_vars[eid].set(c.get("model") or engines.default_model(eid))

    def save(self):
        conf = {}
        for eid in engines.ORDER:
            conf[eid] = {"on": bool(self.vars[eid].get()), "model": (self.model_vars[eid].get() or "").strip() or engines.default_model(eid)}
        fe = dict(self.cfg.get("fleet") or {})
        fe["engines"] = conf
        fe["lead"] = self.lead_var.get() or "agent123"
        try:
            fe["max_workers"] = max(1, min(5, int(self.max_var.get() or 5)))
        except Exception:
            fe["max_workers"] = 5
        self.cfg.set("fleet", fe)
        self.cfg.save()
        self.app.toast("编队设置已保存")

    def probe_all(self):
        conf = {}
        for eid in engines.ORDER:
            conf[eid] = {"on": bool(self.vars[eid].get()), "model": (self.model_vars[eid].get() or "").strip()}
        fe = dict(self.cfg.get("fleet") or {})
        fe["engines"] = conf
        self.cfg.set("fleet", fe)
        for eid in engines.ORDER:
            self.status[eid].configure(text="测试中…", fg=theme.WARN)

        def work(cancel=None):
            for eid in engines.ORDER:
                if not self.vars[eid].get():
                    self.app.q.put(("fleet_ping", {"id": eid, "ok": False, "skip": True}))
                    continue
                r = engines.ping(eid, self.cfg, self.model_vars[eid].get().strip() or None, timeout=40)
                self.app.q.put(("fleet_ping", r))

        self.app.tasks.spawn("fleet_ping", work, exclusive=True)

    def apply_ping(self, r):
        st = self.status.get(r.get("id"))
        if not st:
            return
        if r.get("skip"):
            st.configure(text="未启用", fg=theme.DIM)
            return
        if r.get("ok"):
            st.configure(text="在线 %.1fs %s" % (r.get("sec") or 0, (r.get("model") or "")[:26]), fg=theme.ACCENT)
        else:
            st.configure(text="失败：%s" % (r.get("err") or "")[:40], fg=theme.ERR)

    def write(self, text, tag="dim"):
        self.text.configure(state="normal")
        self.text.insert("end", text, tag)
        self.text.see("end")
        self.text.configure(state="disabled")

    def clear(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")

    def on_event(self, ev):
        kind = ev.get("kind")
        if kind == "plan":
            self.clear()
            self.write("主脑拆解 · %s\n" % (ev.get("lead") or ""), "head")
            for i, s in enumerate(ev.get("steps") or []):
                self.write("  %d. %s[%s] · %s\n" % (i + 1, s.get("role"), s.get("role_id") or "-", s.get("goal")), "w%d" % (i % len(TAG_COLORS)))
            self.write("多站点并行执行中\n", "head")
        elif kind == "worker_start":
            idx = (int(ev.get("tag") or "1") - 1) % len(TAG_COLORS)
            tools = ("工具 " + "/".join(ev.get("tools") or [])) if ev.get("tools") else "无工具"
            self.write("\n[%s路] %s · %s · %s · %s\n" % (ev.get("tag"), ev.get("role"), ev.get("engine"), ev.get("model") or "-", tools), "w%d" % idx)
        elif kind == "worker_probe":
            idx = (int(ev.get("tag") or "1") - 1) % len(TAG_COLORS)
            self.write("   %s %s\n" % (ev.get("tool") or "", (ev.get("text") or "")[:120]), "w%d" % idx)
        elif kind == "worker_failover":
            self.write("   %s 换线：%s\n" % (ev.get("engine"), (ev.get("err") or "")[:100]), "err")
        elif kind == "worker_delta":
            idx = (int(ev.get("tag") or "1") - 1) % len(TAG_COLORS)
            self.write(ev.get("text") or "", "w%d" % idx)
        elif kind == "worker_done":
            self.write("\n  %s %.1fs %s\n" % ("完成" if ev.get("ok") else "失败", ev.get("sec") or 0, (ev.get("err") or "")[:80]), "ok" if ev.get("ok") else "err")
        elif kind == "merge_start":
            self.write("\n主脑合并\n", "head")
        elif kind == "merge_done":
            self.write("\n合并完成\n", "ok")
