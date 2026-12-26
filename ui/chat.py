import os
import time
import tkinter as tk
from tkinter import filedialog

from . import theme


def human_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return "%.1f%s" % (n, unit)
        n /= 1024.0


class ChatView(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.BG)
        self.app = app
        self.text = theme.text_widget(self, height=20, bg=theme.BG, wrap="word")
        self.text.pack(fill="both", expand=True)
        self.text.configure(state="disabled", cursor="arrow")
        self.text.tag_configure("role_user", foreground=theme.ACCENT2, font=theme.FONTS["h2"], spacing1=theme.px(10))
        self.text.tag_configure("role_ai", foreground=theme.ACCENT, font=theme.FONTS["h2"], spacing1=theme.px(10))
        self.text.tag_configure("role_sys", foreground=theme.DIM, font=theme.FONTS["tiny"], spacing1=theme.px(8))
        self.text.tag_configure("body", foreground=theme.TEXT, font=theme.FONTS["body"], lmargin1=theme.px(14), lmargin2=theme.px(14), spacing3=theme.px(6))
        self.text.tag_configure("meta", foreground=theme.DIM, font=theme.FONTS["tiny"], lmargin1=theme.px(14))
        self.text.tag_configure("code", foreground="#b7e4c7", background="#111a20", font=theme.FONTS["mono"], lmargin1=theme.px(22), lmargin2=theme.px(22))
        self.text.tag_configure("err", foreground=theme.ERR, lmargin1=theme.px(14), lmargin2=theme.px(14), spacing3=theme.px(6))
        self.text.tag_configure("warn", foreground=theme.WARN, lmargin1=theme.px(14), lmargin2=theme.px(14))
        self.text.tag_configure("rule", foreground=theme.LINE)
        self.text.tag_configure("h2", foreground=theme.TEXT, font=theme.FONTS["h2"], lmargin1=theme.px(14), lmargin2=theme.px(14), spacing1=theme.px(6))
        self.buf = ""
        self.flush_job = None
        self.stream_start = None
        self.think_idx = None
        self.think_job = None
        self.think_t0 = 0.0
        self.max_lines = 3000
        self.menu = tk.Menu(self, tearoff=0, bg=theme.PANEL2, fg=theme.TEXT, activebackground="#26455c", activeforeground="#ffffff", bd=0)
        self.menu.add_command(label="复制选中", command=self.copy_sel)
        self.menu.add_command(label="复制整段回答", command=self.copy_last)
        self.menu.add_command(label="朗读这段", command=self.read_sel)
        self.menu.add_separator()
        self.menu.add_command(label="重试上次", command=lambda: self.app.retry_last())
        self.menu.add_command(label="清空对话", command=lambda: self.app.clear_chat())
        self.text.bind("<Button-3>", self.popup)
        self.text.bind("<Control-c>", lambda e: self.copy_sel())
        self._welcome()

    def thinking_start(self):
        self.thinking_stop()
        self.think_t0 = time.time()
        self.text.configure(state="normal")
        self.think_idx = self.text.index("end-1c")
        self.text.insert("end", "▍思考中 0s", "meta")
        self.text.configure(state="disabled")
        self.text.see("end")
        self._think_tick()

    def _think_tick(self):
        if self.think_idx is None:
            return
        sec = int(time.time() - self.think_t0)
        try:
            self.text.configure(state="normal")
            self.text.delete(self.think_idx, "end")
            self.text.insert(self.think_idx, "▍思考中 %ds" % sec, "meta")
            self.text.configure(state="disabled")
        except Exception:
            pass
        self.think_job = self.after(1000, self._think_tick)

    def thinking_stop(self):
        if self.think_job is not None:
            try:
                self.after_cancel(self.think_job)
            except Exception:
                pass
            self.think_job = None
        if self.think_idx is not None:
            try:
                self.text.configure(state="normal")
                self.text.delete(self.think_idx, "end")
                self.text.configure(state="disabled")
            except Exception:
                pass
            self.think_idx = None

    def _welcome(self):
        self.text.configure(state="normal")
        self.text.insert("end", "蜥蜴AI Agent", "role_ai")
        self.text.insert("end", "\n本地桌面智能体 · 免登录 · 全后台注入 · 每一步可见\n", "body")
        self.text.insert("end", "直接说你要做什么：读屏幕、整理文件、写代码、跑命令、查网页、记住偏好。\n", "meta")
        self.text.insert("end", "─" * 46 + "\n", "rule")
        self.text.configure(state="disabled")

    def popup(self, e):
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    def copy_sel(self):
        try:
            data = self.text.get("sel.first", "sel.last")
        except Exception:
            data = ""
        if not data:
            data = getattr(self.app, "last_answer", "") or ""
        if data:
            self.clipboard_clear()
            self.clipboard_append(data)
            self.app.toast("已复制 %d 字" % len(data))
        return "break"

    def copy_last(self):
        data = getattr(self.app, "last_answer", "") or ""
        if data:
            self.clipboard_clear()
            self.clipboard_append(data)
            self.app.toast("已复制整段回答 %d 字" % len(data))

    def read_sel(self):
        try:
            data = self.text.get("sel.first", "sel.last")
        except Exception:
            data = ""
        if not data:
            data = getattr(self.app, "last_answer", "") or ""
        if not data:
            self.app.toast("没有可朗读的内容")
            return
        self.app.voice.speak(data[:2000], on_done=lambda r: self.app.q.put(("voice_msg", r)))

    def trim(self, force=False):
        try:
            total = int(self.text.index("end-1c").split(".")[0])
        except Exception:
            return
        if total <= self.max_lines:
            return
        cut = total - int(self.max_lines * 0.6)
        try:
            self.text.configure(state="normal")
            self.text.delete("1.0", "%d.0" % max(2, cut))
            self.text.configure(state="disabled")
        except Exception:
            pass

    def _at_bottom(self):
        try:
            return self.text.yview()[1] > 0.97
        except Exception:
            return True

    def insert(self, text, tag="body"):
        stick = self._at_bottom()
        self.text.configure(state="normal")
        self.text.insert("end", text, tag)
        self.text.configure(state="disabled")
        if stick:
            self.text.see("end")

    def append_user(self, text, files=None):
        self.trim()
        self.text.configure(state="normal")
        self.text.insert("end", "你\n", "role_user")
        self.text.insert("end", (text or "") + "\n", "body")
        if files:
            for f in files:
                self.text.insert("end", "  附件 %s  %s\n" % (f.get("name"), f.get("size", "")), "meta")
        self.text.insert("end", time.strftime("%H:%M") + "\n", "meta")
        self.text.configure(state="disabled")
        self.text.see("end")

    def start_assistant(self, label="蜥蜴AI"):
        self.text.configure(state="normal")
        self.text.insert("end", label + "\n", "role_ai")
        self.stream_start = self.text.index("end-1c")
        self.buf = ""
        self.text.configure(state="disabled")
        self.text.see("end")

    def stream_append(self, piece):
        self.thinking_stop()
        self.buf += piece
        if self.flush_job is None:
            self.flush_job = self.after(70, self._flush)

    def _flush(self):
        self.flush_job = None
        if not self.buf:
            return
        data, self.buf = self.buf, ""
        stick = self._at_bottom()
        self.text.configure(state="normal")
        self.text.insert("end", data, "body")
        self.text.configure(state="disabled")
        if stick:
            self.text.see("end")

    def flush_now(self):
        if self.flush_job is not None:
            try:
                self.after_cancel(self.flush_job)
            except Exception:
                pass
            self.flush_job = None
        self._flush()

    def stream_reset(self):
        self.thinking_stop()
        self.flush_now()
        if not self.stream_start:
            return
        try:
            self.text.configure(state="normal")
            self.text.delete(self.stream_start, "end")
            self.text.configure(state="disabled")
        except Exception:
            pass
        self.stream_start = None
        self.buf = ""

    def render_formatted(self, text):
        self.thinking_stop()
        self.flush_now()
        if self.stream_start:
            self.text.configure(state="normal")
            self.text.delete(self.stream_start, "end")
            self.text.configure(state="disabled")
        self.text.configure(state="normal")
        in_code = False
        for line in (text or "").splitlines():
            stripped = line.strip()
            if stripped.startswith("```"):
                in_code = not in_code
                continue
            if in_code:
                self.text.insert("end", line + "\n", "code")
                continue
            if stripped.startswith("#"):
                self.text.insert("end", stripped.lstrip("#").strip() + "\n", "h2")
                continue
            clean = line.replace("**", "").replace("`", "")
            self.text.insert("end", clean + "\n", "body")
        self.text.configure(state="disabled")
        self.stream_start = None
        self.text.see("end")

    def end_assistant(self, meta=""):
        self.flush_now()
        self.trim()
        if meta:
            self.insert("\n" + meta + "\n", "meta")
        self.insert("\n", "body")
        self.stream_start = None

    def append_system(self, text):
        self.insert("· " + text + "\n", "role_sys")

    def append_error(self, text):
        self.insert("⚠ " + text + "\n", "err")

    def append_meta(self, text):
        self.insert(text + "\n", "meta")

    def append_warn(self, text):
        self.insert("· " + text + "\n", "warn")

    def clear(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")
        self.stream_start = None
        self.buf = ""


class Composer(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.files = []
        self.chips = theme.frame(self)
        self.chips.pack(fill="x", padx=theme.px(12), pady=(theme.px(8), 0))
        box = theme.frame(self, bg=theme.PANEL2)
        box.pack(fill="both", expand=False, padx=theme.px(12), pady=theme.px(10))
        self.text = theme.text_widget(box, height=3, bg=theme.PANEL2)
        self.text.pack(side="left", fill="both", expand=True)
        self.text.bind("<Return>", self._on_return)
        self.text.bind("<Control-Return>", lambda e: self.send_now())
        right = theme.frame(box, bg=theme.PANEL2)
        right.pack(side="right", fill="y", padx=(0, theme.px(8)), pady=theme.px(8))
        self.send_btn = theme.button(right, "发送", self.send_now, kind="primary")
        self.send_btn.pack(fill="x")
        self.stop_btn = theme.button(right, "停止", self.stop_now, kind="danger", small=True)
        self.stop_btn.pack(fill="x", pady=(theme.px(6), 0))
        bar = theme.frame(self)
        bar.pack(fill="x", padx=theme.px(12), pady=(0, theme.px(8)))
        theme.button(bar, "＋ 文件", self.pick_files, small=True).pack(side="left")
        theme.button(bar, "读屏幕", self.quick_screen, small=True).pack(side="left", padx=theme.px(6))
        self.retry_btn = theme.button(bar, "重试上次", self.retry_last, small=True)
        self.retry_btn.pack(side="left", padx=(theme.px(6), 0))
        self.retry_btn.configure(state="disabled")
        theme.button(bar, "撤销改动", self.undo_now, small=True).pack(side="left", padx=(theme.px(6), 0))
        self.mode_btn = theme.button(bar, self._mode_text(), self.toggle_mode, small=True)
        self.mode_btn.pack(side="left", padx=(theme.px(6), 0))
        self.perm_btn = theme.button(bar, self._perm_text(), self.perm_now, small=True)
        self.perm_btn.pack(side="left", padx=(theme.px(6), 0))
        self.plan_btn = theme.button(bar, self._plan_text(), self.plan_now, small=True)
        self.plan_btn.pack(side="left", padx=(theme.px(6), 0))
        self.mic_btn = theme.button(bar, "🎤 语音", self.mic_now, small=True)
        self.mic_btn.pack(side="left", padx=(theme.px(6), 0))
        self.read_btn = theme.button(bar, self._read_text(), self.read_now, small=True)
        self.read_btn.pack(side="left", padx=(theme.px(6), 0))
        theme.button(bar, "清空对话", self.clear_chat, small=True).pack(side="right")
        theme.label(bar, "Enter 发送 · /help 看命令", "tiny", fg=theme.DIM).pack(side="right", padx=theme.px(8))
        self.text.focus_set()

    def _on_return(self, e):
        if e.state & 0x0001:
            return None
        self.send_now()
        return "break"

    def pick_files(self):
        paths = filedialog.askopenfilenames(title="选择要交给 AI 的文件")
        for p in paths:
            try:
                size = os.path.getsize(p)
            except Exception:
                size = 0
            if size > 2 * 1024 * 1024:
                self.app.toast("文件超过 2MB，只附前后片段")
            self.files.append({"path": p, "name": os.path.basename(p), "size": human_size(size)})
        self.render_chips()

    def render_chips(self):
        for w in self.chips.winfo_children():
            w.destroy()
        for i, f in enumerate(self.files):
            chip = theme.frame(self.chips, bg=theme.CARD)
            chip.pack(side="left", padx=(0, theme.px(6)))
            theme.label(chip, "%s %s" % (f["name"], f["size"]), "tiny", bg=theme.CARD).pack(side="left", padx=(theme.px(8), theme.px(4)), pady=theme.px(4))
            x = tk.Label(chip, text="×", bg=theme.CARD, fg=theme.SUB, font=theme.FONTS["tiny"], cursor="hand2")
            x.pack(side="left", padx=(0, theme.px(6)))
            x.bind("<Button-1>", lambda e, idx=i: self.remove_file(idx))

    def remove_file(self, idx):
        if 0 <= idx < len(self.files):
            self.files.pop(idx)
            self.render_chips()

    def quick_screen(self):
        self.text.insert("end", "看一下我屏幕上的内容，把文字读出来并告诉我这是什么。")
        self.send_now()

    def clear_chat(self):
        self.app.clear_chat()

    def send_now(self):
        text = self.text.get("1.0", "end").strip()
        if not text and not self.files:
            return
        self.text.delete("1.0", "end")
        self.app.send(text, list(self.files))
        self.files = []
        self.render_chips()

    def stop_now(self):
        self.app.stop()


    def mic_now(self):
        self.app.mic_toggle()

    def set_mic(self, on):
        self.mic_btn.configure(text="🎤 停止录音" if on else "🎤 语音")

    def append_voice(self, text):
        cur = self.text.get("1.0", "end").strip()
        sep = "" if not cur else (" " if not cur.endswith(("。", "，", "！", "？")) else "")
        self.text.insert("end", sep + text)
        self.text.see("end")

    def _read_text(self):
        vc = self.app.cfg.get("voice") or {}
        return "🔊 自动朗读：开" if vc.get("auto_read") else "🔊 朗读上条"

    def set_auto_read(self, on):
        self.read_btn.configure(text="🔊 自动朗读：开" if on else "🔊 朗读上条")

    def read_now(self):
        vc = self.app.cfg.get("voice") or {}
        if vc.get("auto_read"):
            self.app.toggle_auto_read()
        else:
            self.app.read_last()

    def _mode_text(self):
        return "编队：开" if (self.app.cfg.get("mode") or "solo").lower() == "fleet" else "编队：关"

    def toggle_mode(self):
        cur = (self.app.cfg.get("mode") or "solo").lower()
        nxt = "solo" if cur == "fleet" else "fleet"
        self.app.cfg.set("mode", nxt)
        self.app.cfg.save()
        self.mode_btn.configure(text=self._mode_text())
        self.app.update_status()
        if nxt == "fleet":
            self.app.toast("编队开：主脑拆解 + 多引擎并行 + 主脑合并")
        else:
            self.app.toast("编队关：单脑带工具执行")

    def _perm_text(self):
        from core import policy
        return "权限：" + policy.SHORT.get(policy.mode_of(self.app.cfg), "严格")

    def perm_now(self):
        self.app.cycle_policy()

    def _plan_text(self):
        from core import policy
        return "计划：开" if policy.plan_mode(self.app.cfg) else "计划：关"

    def plan_now(self):
        self.app.toggle_plan_mode()

    def sync_policy(self):
        try:
            self.perm_btn.configure(text=self._perm_text())
            self.plan_btn.configure(text=self._plan_text())
        except Exception:
            pass

    def retry_last(self):
        self.app.retry_last()

    def undo_now(self):
        self.app.undo_file("1")

    def set_busy(self, busy):
        self.send_btn.configure(state="disabled" if busy else "normal")
