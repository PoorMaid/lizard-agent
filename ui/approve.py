import json
import tkinter as tk

from core import diff as diffmod

from . import theme

RISK_TEXT = {
    "sh_run": "要在这台电脑上执行命令",
    "fs_write": "要写入或覆盖文件",
    "fs_edit": "要修改这个文件的指定片段",
    "fs_mkdir": "要新建目录",
    "app_open": "要打开外部程序或网址",
}


class ApproveDialog(tk.Toplevel):
    def __init__(self, master, name, args, on_done):
        tk.Toplevel.__init__(self, master)
        self.on_done = on_done
        self.title("需要你确认")
        self.configure(bg=theme.PANEL)
        self.transient(master)
        self.resizable(True, True)
        w, h = theme.px(640), theme.px(420)
        try:
            x = master.winfo_rootx() + (master.winfo_width() - w) // 2
            y = master.winfo_rooty() + (master.winfo_height() - h) // 3
            self.geometry("%dx%d+%d+%d" % (w, h, x, y))
        except Exception:
            self.geometry("%dx%d" % (w, h))
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(16), pady=(theme.px(14), theme.px(6)))
        theme.label(head, RISK_TEXT.get(name, "要执行敏感动作"), "h1", fg=theme.WARN).pack(side="left")
        path = (args or {}).get("path")
        theme.label(self, "工具：%s%s" % (name, ("　·　" + str(path)) if path else ""), "small", fg=theme.SUB).pack(fill="x", padx=theme.px(16))

        body = theme.text_widget(self, height=10, mono=True)
        body.pack(fill="both", expand=True, padx=theme.px(16), pady=theme.px(10))
        body.tag_configure("add", foreground=theme.ACCENT)
        body.tag_configure("rm", foreground=theme.ERR)
        body.tag_configure("hd", foreground=theme.SUB)

        text = self._preview(name, args)
        for line in text.splitlines():
            tag = ()
            if line.startswith("+") and not line.startswith("+++"):
                tag = ("add",)
            elif line.startswith("-") and not line.startswith("---"):
                tag = ("rm",)
            elif line.startswith("@@"):
                tag = ("hd",)
            body.insert("end", line + "\n", tag)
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

    def _preview(self, name, args):
        args = args or {}
        try:
            if name == "fs_edit":
                return diffmod.preview_file(str(args.get("path")), str(args.get("old") or ""), str(args.get("new") or ""))
            if name == "fs_write":
                content = str(args.get("content") or "")
                mode = args.get("mode") or "append"
                head = "文件：%s\n模式：%s　%d 字\n\n" % (args.get("path"), mode, len(content))
                lines = content.splitlines() or [""]
                shown = lines[:40]
                tail = "" if len(lines) <= 40 else "\n…（共 %d 行，只显示前 40 行）" % len(lines)
                return head + "\n".join(shown) + tail
            if name == "sh_run":
                return "命令：\n%s\n\n目录：%s" % (args.get("command"), args.get("cwd") or "（默认）")
        except Exception as e:
            return "预览失败：%s\n\n%s" % (e, json.dumps(args, ensure_ascii=False, indent=2)[:2000])
        return json.dumps(args, ensure_ascii=False, indent=2)

    def done(self, ok):
        try:
            self.grab_release()
        except Exception:
            pass
        self.destroy()
        self.on_done(ok)
