import json
import re
import tkinter as tk

from core import diff as diffmod, git as gitlib

from . import theme

RISK_TEXT = {
    "sh_run": "要在这台电脑上执行命令",
    "term_start": "要打开一个持久终端",
    "term_send": "要在这台电脑的持久终端里执行命令",
    "fs_write": "要写入或覆盖文件",
    "fs_edit": "要修改这个文件的指定片段",
    "fs_mkdir": "要新建目录",
    "fs_copy": "要复制文件或目录",
    "fs_move": "要移动或重命名文件/目录",
    "app_open": "要打开外部程序或网址",
    "http_request": "要发一个 HTTP 请求",
    "git_add": "要把改动加入 Git 暂存区",
    "git_commit": "要提交 Git 版本（会写进历史）",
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
            if name in ("fs_copy", "fs_move"):
                over = args.get("overwrite")
                if isinstance(over, str):
                    over = over.strip().lower() in ("1", "true", "yes", "on", "是")
                return "源：%s\n目标：%s\n覆盖：%s" % (args.get("path"), args.get("dest"), "是" if over else "否")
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
            if name == "term_start":
                return "要打开持久终端：%s\n\n目录：%s\n\n终端会一直保留目录和环境，适合连续命令；关闭窗口会自动结束。" % (args.get("id") or "main", args.get("cwd") or "（工作目录）")
            if name == "term_send":
                return "终端：%s\n\n要发送的命令：\n%s\n\n每次发送都会单独确认。" % (args.get("id") or "main", args.get("command") or "")
            if name == "http_request":
                method = str(args.get("method") or "GET").upper()
                url = str(args.get("url") or "")
                headers = args.get("headers")
                if isinstance(headers, str):
                    try:
                        headers = json.loads(headers)
                    except Exception:
                        headers = {}
                rows = []
                if isinstance(headers, dict):
                    for k, v in headers.items():
                        val = "***" if re.search(r"(?i)(auth|cookie|token|key|secret|password)", str(k)) else str(v)
                        rows.append("  %s: %s" % (k, val))
                text = "方法：%s\n地址：%s\n" % (method, url)
                if rows:
                    text += "请求头：\n" + "\n".join(rows) + "\n"
                body = args.get("body")
                js = args.get("json_body")
                if js not in (None, ""):
                    text += "\nJSON 体：\n" + json.dumps(js, ensure_ascii=False, indent=2)[:2500]
                elif body:
                    text += "\n正文：\n" + str(body)[:2500]
                return text + "\n\n会真的发到目标地址，返回状态码和响应正文。"
            if name == "git_add":
                target = args.get("path") or "."
                st = gitlib.status()
                return "要暂存：%s\n\n当前仓库状态：\n%s" % (target, st.get("text") or "（没有结果）")
            if name == "git_commit":
                msg = str(args.get("message") or "")
                add = str(args.get("add_path") or "")
                head = "提交说明：%s\n" % (msg or "（空）")
                if add:
                    head += "提交前先暂存：%s\n" % add
                    d = gitlib.diff(path=add, max_chars=8000)
                else:
                    head += "提交范围：暂存区\n"
                    d = gitlib.diff(staged=True, max_chars=8000)
                return head + "\n差异预览：\n" + (d.get("text") or "（没有差异）")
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
