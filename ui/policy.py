import json
import time
import tkinter as tk
from tkinter import messagebox

from core import hooks, rules
from . import theme


class PolicyPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.rules = []
        self.hooks = []
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(10), pady=(theme.px(10), theme.px(2)))
        theme.label(head, "规则与钩子", "h2").pack(side="left")
        self.count = theme.label(head, "", "tiny", fg=theme.DIM)
        self.count.pack(side="left", padx=theme.px(8))
        theme.button(head, "刷新", self.refresh, small=True).pack(side="right")
        theme.label(self, "规则决定工具是否免确认/每次问/禁止；钩子在工具前后和每轮结束跑命令。", "tiny", fg=theme.DIM, wraplength=theme.px(400)).pack(anchor="w", padx=theme.px(10))

        theme.label(self, "权限规则", "tiny", fg=theme.SUB).pack(anchor="w", padx=theme.px(10), pady=(theme.px(6), 0))
        self.rule_list = self._listbox(6)
        self.rule_list.bind("<<ListboxSelect>>", self.show_rule)
        row = theme.frame(self)
        row.pack(fill="x", padx=theme.px(10), pady=theme.px(4))
        theme.button(row, "新增", self.new_rule, small=True).pack(side="left")
        theme.button(row, "启停", self.toggle_rule, small=True).pack(side="left", padx=theme.px(4))
        theme.button(row, "删除", self.del_rule, small=True).pack(side="left")
        theme.button(row, "测试", self.test_rule, small=True).pack(side="left", padx=theme.px(4))
        self.rule_detail = theme.label(self, "选一条规则看详情", "tiny", fg=theme.SUB, wraplength=theme.px(400))
        self.rule_detail.pack(anchor="w", padx=theme.px(10))

        theme.label(self, "事件钩子", "tiny", fg=theme.SUB).pack(anchor="w", padx=theme.px(10), pady=(theme.px(8), 0))
        self.hook_list = self._listbox(5)
        self.hook_list.bind("<<ListboxSelect>>", self.show_hook)
        row2 = theme.frame(self)
        row2.pack(fill="x", padx=theme.px(10), pady=theme.px(4))
        theme.button(row2, "新增", self.new_hook, small=True).pack(side="left")
        theme.button(row2, "启停", self.toggle_hook, small=True).pack(side="left", padx=theme.px(4))
        theme.button(row2, "异步", self.async_hook, small=True).pack(side="left")
        theme.button(row2, "删除", self.del_hook, small=True).pack(side="left", padx=theme.px(4))
        theme.button(row2, "全部暂停/恢复", self.pause_hooks, small=True).pack(side="left")

        theme.label(self, "最近钩子运行", "tiny", fg=theme.SUB).pack(anchor="w", padx=theme.px(10), pady=(theme.px(6), 0))
        self.recent = theme.text_widget(self, height=6, mono=True)
        self.recent.pack(fill="both", expand=True, padx=theme.px(10), pady=(theme.px(2), theme.px(8)))
        self.recent.configure(state="disabled")
        self.refresh()

    def _listbox(self, height):
        box = tk.Listbox(self, bg=theme.PANEL, fg=theme.TEXT, selectbackground="#26455c", selectforeground="#ffffff", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none", height=height)
        box.pack(fill="x", padx=theme.px(10), pady=theme.px(2))
        return box

    def refresh(self, _e=None):
        self.rules = rules.items(self.app.cfg)
        self.rule_list.delete(0, "end")
        for r in self.rules:
            self.rule_list.insert("end", "[%s] %s %s  #%s%s" % (rules.LABEL[r["action"]], r["tool"], r["pattern"] or "*", r["id"], "" if r["enabled"] else "（停用）"))
        self.hooks = hooks.items(self.app.cfg)
        self.hook_list.delete(0, "end")
        for h in self.hooks:
            tag = "停" if not h["enabled"] else ("异步" if h["async"] else "同步")
            self.hook_list.insert("end", "[%s] %s → %s  #%s（%s）" % (hooks.LABEL[h["event"]], h["match"], h["cmd"], h["id"], tag))
        rc = rules.counts(self.app.cfg)
        hc = hooks.counts(self.app.cfg)
        self.count.configure(text="规则 %d · 钩子 %d%s" % (rc["all"], hc["all"], "（钩子已暂停）" if hc["paused"] else ""))
        lines = []
        for rec in hooks.recent(12):
            stamp = time.strftime("%H:%M:%S", time.localtime(rec.get("ts") or time.time()))
            if rec.get("pending"):
                code = "后台…"
            elif rec.get("async"):
                code = "后台✓" if rec.get("ok") else "后台✗%s" % rec.get("code")
            else:
                code = "✓" if rec.get("ok") else "✗%s" % rec.get("code")
            lines.append("%s %s %s #%s %s %sms %s" % (stamp, rec.get("event", ""), rec.get("tool", "") or "-", rec.get("id", ""), code, rec.get("ms", 0), (rec.get("out") or "")[:60].replace("\n", " ")))
        self.recent.configure(state="normal")
        self.recent.delete("1.0", "end")
        self.recent.insert("end", "\n".join(lines) or "（还没跑过钩子）")
        self.recent.configure(state="disabled")

    def _pick(self, box, items):
        sel = box.curselection()
        if not sel or sel[0] >= len(items):
            self.app.toast("先在列表里选一条")
            return None
        return items[sel[0]]

    def show_rule(self, _e=None):
        r = self._pick(self.rule_list, self.rules)
        if not r:
            return
        self.rule_detail.configure(text="#%s [%s] 工具 %s 匹配 %s%s" % (r["id"], rules.LABEL[r["action"]], r["tool"], r["pattern"] or "*", ("　备注：" + r["note"]) if r["note"] else ""))

    def show_hook(self, _e=None):
        h = self._pick(self.hook_list, self.hooks)
        if h:
            self.app.toast("#%s %s → %s" % (h["id"], h["match"], h["cmd"]))

    def new_rule(self):
        win = self._win("新增权限规则", "320x230")
        body = theme.frame(win)
        body.pack(fill="both", expand=True, padx=theme.px(12), pady=theme.px(10))
        action = tk.StringVar(value="allow")
        tool = tk.StringVar(value="")
        pattern = tk.StringVar(value="")
        note = tk.StringVar(value="")
        self._field(body, "动作", tk.OptionMenu(body, action, "allow", "ask", "deny"))
        self._field(body, "工具", theme.entry(body, textvariable=tool, width=30))
        self._field(body, "匹配", theme.entry(body, textvariable=pattern, width=30))
        self._field(body, "备注", theme.entry(body, textvariable=note, width=30))
        theme.label(body, "工具支持 * 通配；匹配留空=该工具全部调用；re: 开头按正则。", "tiny", fg=theme.DIM).pack(anchor="w", pady=(theme.px(4), 0))

        def save():
            res = rules.add(self.app.cfg, action.get(), tool.get().strip() or "*", pattern.get().strip(), note.get().strip())
            if res.get("ok"):
                win.destroy()
                self.refresh()
                self.app.toast(res["text"])
            else:
                messagebox.showwarning("规则", res.get("text", ""), parent=win)

        self._actions(win, save)

    def test_rule(self):
        win = self._win("测试规则", "340x230")
        body = theme.frame(win)
        body.pack(fill="both", expand=True, padx=theme.px(12), pady=theme.px(10))
        tool = tk.StringVar(value="")
        args = tk.StringVar(value="")
        self._field(body, "工具", theme.entry(body, textvariable=tool, width=30))
        self._field(body, "参数 JSON", theme.entry(body, textvariable=args, width=30))
        out = theme.label(body, "填工具名，参数可留空", "tiny", fg=theme.DIM, wraplength=theme.px(300))
        out.pack(anchor="w", pady=theme.px(6))

        def run():
            raw = (args.get() or "").strip()
            data = {}
            if raw:
                try:
                    data = json.loads(raw)
                except Exception:
                    out.configure(text="参数不是合法 JSON")
                    return
                if not isinstance(data, dict):
                    out.configure(text="参数要是 JSON 对象")
                    return
            res = rules.test(self.app.cfg, tool.get().strip(), data)
            out.configure(text=res.get("text", ""))

        theme.button(body, "测试", run, small=True).pack(anchor="w")
        theme.button(win, "关闭", win.destroy, small=True).pack(anchor="e", padx=theme.px(12), pady=theme.px(8))

    def toggle_rule(self):
        r = self._pick(self.rule_list, self.rules)
        if not r:
            return
        res = rules.toggle(self.app.cfg, r["id"], not r["enabled"])
        self.refresh()
        self.app.toast(res.get("text", ""))

    def del_rule(self):
        r = self._pick(self.rule_list, self.rules)
        if not r:
            return
        if not messagebox.askyesno("删除规则", "删除 #%s [%s] %s？" % (r["id"], rules.LABEL[r["action"]], r["tool"])):
            return
        res = rules.remove(self.app.cfg, r["id"])
        self.refresh()
        self.app.toast(res.get("text", ""))

    def new_hook(self):
        win = self._win("新增事件钩子", "420x300")
        body = theme.frame(win)
        body.pack(fill="both", expand=True, padx=theme.px(12), pady=theme.px(10))
        event = tk.StringVar(value="after_tool")
        match = tk.StringVar(value="*")
        cmd = tk.StringVar(value="")
        timeout = tk.StringVar(value="20")
        async_ = tk.BooleanVar(value=False)
        self._field(body, "事件", tk.OptionMenu(body, event, "before_tool", "after_tool", "turn_end"))
        self._field(body, "匹配", theme.entry(body, textvariable=match, width=32))
        self._field(body, "命令", theme.entry(body, textvariable=cmd, width=32))
        self._field(body, "超时秒", theme.entry(body, textvariable=timeout, width=8))
        tk.Checkbutton(body, text="异步执行（before_tool 不支持）", variable=async_, bg=theme.PANEL, fg=theme.TEXT, selectcolor=theme.PANEL2, activebackground=theme.PANEL, activeforeground=theme.TEXT, highlightthickness=0).pack(anchor="w", pady=theme.px(2))
        theme.label(body, "可用环境变量：LIZARD_EVENT/TOOL/ARGS/OK/TEXT/SESSION；before_tool 退出码 2 拦下调用。", "tiny", fg=theme.DIM, wraplength=theme.px(380)).pack(anchor="w", pady=(theme.px(4), 0))

        def save():
            res = hooks.add(self.app.cfg, event.get(), match.get().strip() or "*", cmd.get().strip(), timeout.get(), "", async_.get())
            if res.get("ok"):
                win.destroy()
                self.refresh()
                self.app.toast(res["text"])
            else:
                messagebox.showwarning("钩子", res.get("text", ""), parent=win)

        self._actions(win, save)

    def toggle_hook(self):
        h = self._pick(self.hook_list, self.hooks)
        if not h:
            return
        res = hooks.toggle(self.app.cfg, h["id"], not h["enabled"])
        self.refresh()
        self.app.toast(res.get("text", ""))

    def async_hook(self):
        h = self._pick(self.hook_list, self.hooks)
        if not h:
            return
        res = hooks.toggle_async(self.app.cfg, h["id"], not h["async"])
        self.refresh()
        self.app.toast(res.get("text", ""))

    def del_hook(self):
        h = self._pick(self.hook_list, self.hooks)
        if not h:
            return
        if not messagebox.askyesno("删除钩子", "删除 #%s %s → %s？" % (h["id"], h["match"], h["cmd"])):
            return
        res = hooks.remove(self.app.cfg, h["id"])
        self.refresh()
        self.app.toast(res.get("text", ""))

    def pause_hooks(self):
        on = hooks.counts(self.app.cfg)["paused"]
        res = hooks.set_global(self.app.cfg, on)
        self.refresh()
        self.app.toast(res.get("text", ""))

    def _win(self, title, size):
        win = tk.Toplevel(self)
        win.title(title)
        win.configure(bg=theme.PANEL)
        win.geometry("%s+%d+%d" % (size, self.winfo_rootx() + 40, self.winfo_rooty() + 60))
        win.transient(self)
        win.grab_set()
        return win

    def _field(self, parent, text, widget):
        row = theme.frame(parent)
        row.pack(fill="x", pady=theme.px(3))
        lab = theme.label(row, text, "small", fg=theme.SUB)
        lab.configure(width=8)
        lab.pack(side="left")
        widget.pack(side="left", fill="x", expand=True)

    def _actions(self, win, save):
        row = theme.frame(win)
        row.pack(fill="x", padx=theme.px(12), pady=theme.px(8))
        theme.button(row, "保存", save).pack(side="right")
        theme.button(row, "取消", win.destroy).pack(side="right", padx=theme.px(6))
