import os
import tkinter as tk

from core import diagnostics
from core.config import ROOT
from . import theme


class DiagnosticsPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.rows = []
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(8), pady=(theme.px(8), theme.px(4)))
        theme.label(head, "运行体检", "small", fg=theme.SUB).pack(side="left")
        theme.button(head, "重新检查", self.refresh, small=True, kind="primary").pack(side="right")
        theme.button(head, "复制报告", self.copy, small=True).pack(side="right", padx=(theme.px(6), 0))
        theme.button(head, "打开数据目录", self.open_dir, small=True).pack(side="right", padx=(theme.px(6), 0))
        self.summary = theme.label(self, "点「重新检查」查看线路、语音、识别、OCR、插件与磁盘状态。", "tiny", fg=theme.DIM)
        self.summary.pack(fill="x", padx=theme.px(10), pady=(0, theme.px(4)))
        self.text = theme.text_widget(self, height=18)
        self.text.pack(fill="both", expand=True, padx=theme.px(8), pady=(0, theme.px(8)))
        self.text.tag_configure("ok", foreground=theme.ACCENT)
        self.text.tag_configure("warn", foreground=theme.WARN)
        self.text.tag_configure("fail", foreground=theme.ERR)
        self.text.tag_configure("hint", foreground=theme.DIM, font=theme.FONTS["tiny"], lmargin1=theme.px(16), lmargin2=theme.px(16))
        self.text.configure(state="disabled")

    def refresh(self):
        if self.app.tasks.alive("diag"):
            return
        self.summary.configure(text="检查中…", fg=theme.WARN)
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", "正在检查，请稍候…\n", "hint")
        self.text.configure(state="disabled")

        def work(cancel):
            try:
                rows = diagnostics.run(self.app.cfg)
                self.app.q.put(("diag", {"ok": True, "rows": rows}))
            except Exception as e:
                self.app.q.put(("diag", {"ok": False, "err": str(e)[:300]}))

        if self.app.tasks.spawn("diag", work, exclusive=True) is None:
            self.summary.configure(text="上一轮检查还在跑", fg=theme.WARN)

    def show_rows(self, payload):
        if not payload.get("ok"):
            self.summary.configure(text="检查失败：" + (payload.get("err") or ""), fg=theme.ERR)
            return
        self.rows = payload.get("rows") or []
        self.summary.configure(text="蜥蜴AI 体检 · " + diagnostics.summary(self.rows), fg=theme.ACCENT if not [r for r in self.rows if r["status"] == "fail"] else theme.ERR)
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        for r in self.rows:
            mark = {"ok": "✓", "warn": "!", "fail": "✗"}.get(r["status"], "·")
            self.text.insert("end", "%s %s：" % (mark, r["name"]), (r["status"], "body"))
            self.text.insert("end", "%s\n" % r["detail"], "body")
            if r.get("hint") and r["status"] != "ok":
                self.text.insert("end", "  建议：%s\n" % r["hint"], "hint")
        self.text.configure(state="disabled")

    def copy(self):
        if not self.rows:
            self.app.toast("先点重新检查")
            return
        data = diagnostics.render(self.rows)
        self.clipboard_clear()
        self.clipboard_append(data)
        self.app.toast("体检报告已复制")

    def open_dir(self):
        try:
            if os.name == "nt":
                os.startfile(ROOT)
            else:
                import subprocess
                subprocess.Popen(["xdg-open", ROOT])
        except Exception as e:
            self.app.toast("打开失败：%s" % str(e)[:80])
