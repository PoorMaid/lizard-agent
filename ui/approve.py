import json
import tkinter as tk

from . import theme

RISK_TEXT = {
    "sh_run": "要在这台电脑上执行命令",
    "fs_write": "要写入或覆盖文件",
    "app_open": "要打开外部程序或网址",
}


class ApproveDialog(tk.Toplevel):
    def __init__(self, master, name, args, on_done):
        tk.Toplevel.__init__(self, master)
        self.on_done = on_done
        self.title("需要你确认")
        self.configure(bg=theme.PANEL)
        self.transient(master)
        self.resizable(False, False)
        w, h = theme.px(560), theme.px(350)
        try:
            x = master.winfo_rootx() + (master.winfo_width() - w) // 2
            y = master.winfo_rooty() + (master.winfo_height() - h) // 3
            self.geometry("%dx%d+%d+%d" % (w, h, x, y))
        except Exception:
            self.geometry("%dx%d" % (w, h))
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(16), pady=(theme.px(14), theme.px(6)))
        theme.label(head, RISK_TEXT.get(name, "要执行敏感动作"), "h1", fg=theme.WARN).pack(side="left")
        theme.label(self, "工具：%s" % name, "small", fg=theme.SUB).pack(fill="x", padx=theme.px(16))
        body = theme.text_widget(self, height=8, mono=True)
        body.pack(fill="both", expand=True, padx=theme.px(16), pady=theme.px(10))
        try:
            body.insert("1.0", json.dumps(args, ensure_ascii=False, indent=2))
        except Exception:
            body.insert("1.0", str(args))
        body.configure(state="disabled")
        row = theme.frame(self)
        row.pack(fill="x", padx=theme.px(16), pady=(0, theme.px(14)))
        theme.label(row, "Esc 取消 · Enter 允许", "tiny", fg=theme.DIM).pack(side="left")
        theme.button(row, "拒绝", lambda: self.done(False), kind="danger").pack(side="right")
        theme.button(row, "允许一次", lambda: self.done(True), kind="primary").pack(side="right", padx=theme.px(8))
        self.bind("<Escape>", lambda e: self.done(False))
        self.bind("<Return>", lambda e: self.done(True))
        self.protocol("WM_DELETE_WINDOW", lambda: self.done(False))
        self.grab_set()

    def done(self, ok):
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()
        self.on_done(ok)
