import os
import time
import json
import tkinter as tk
from tkinter import filedialog


from core import toolcard
from core.config import ROOT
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
        self.text.tag_configure("thinkstatus", foreground=theme.DIM, font=theme.FONTS["small"], lmargin1=theme.px(14), lmargin2=theme.px(14), spacing1=theme.px(4), spacing3=theme.px(2))
        self.text.tag_configure("h2", foreground=theme.TEXT, font=theme.FONTS["h2"], lmargin1=theme.px(14), lmargin2=theme.px(14), spacing1=theme.px(6))
        self.buf = ""
        self.flush_job = None
        self.stream_start = None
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
        self.cards = {}
        self.card_seq = 0
        self.msgs = []
        self.msg_seq = 0
        self.sel = set()
        self.text.tag_configure("cardhead", foreground="#8fd3ff", background="#16222c", font=theme.FONTS["mono"], lmargin1=theme.px(14), lmargin2=theme.px(14), spacing1=theme.px(3))
        self.text.tag_configure("cardbody", foreground=theme.SUB, background="#101820", font=theme.FONTS["mono"], lmargin1=theme.px(26), lmargin2=theme.px(26), spacing3=theme.px(3))
        self.text.tag_configure("msgsel", background="#243544")
        self.text.bind("<Button-3>", self.popup)
        self.text.bind("<Control-c>", lambda e: self.copy_sel())
        self.text.bind("<Control-Button-1>", self.toggle_msg_sel)
        self._welcome()

    def _drop_think(self):
        try:
            rng = self.text.tag_ranges("thinkstatus")
            for i in range(len(rng) - 1, 0, -2):
                self.text.delete(rng[i - 1], rng[i])
        except Exception:
            pass

    def _line_start(self):
        self.text.configure(state="normal")
        try:
            if self.text.get("end-2c", "end-1c") not in ("\n", ""):
                self.text.insert("end", "\n", "body")
            self.text.mark_set("thinkline", "end-1c")
            self.text.mark_gravity("thinkline", "left")
        except Exception:
            pass

    def thinking_start(self):
        self.thinking_stop()
        self.flush_now()
        self.think_t0 = time.time()
        self.text.configure(state="normal")
        self._line_start()
        self.text.insert("thinkline", "  ◌ 思考中 0s\n", ("thinkstatus",))
        self.text.configure(state="disabled")
        self.text.see("end")
        self._think_tick()

    def _think_tick(self):
        if self.think_job is None and self.think_t0 <= 0:
            return
        sec = int(time.time() - self.think_t0)
        try:
            self.text.configure(state="normal")
            self._drop_think()
            self.text.insert("thinkline", "  ◌ 思考中 %ds\n" % sec, ("thinkstatus",))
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
        try:
            self.text.configure(state="normal")
            self._drop_think()
            self.text.configure(state="disabled")
        except Exception:
            pass
        self.think_t0 = 0.0

    def _welcome(self):
        self.text.configure(state="normal")
        self.text.insert("end", "蜥蜴AI Agent", "role_ai")
        self.text.insert("end", "\n本地桌面智能体 · 免登录 · 全后台注入 · 每一步可见\n", "body")
        self.text.insert("end", "直接说你要做什么：读屏幕、整理文件、写代码、跑命令、查网页、记住偏好。\n", "meta")
        self.text.insert("end", "每一步以独立时间线卡片展示，点标题展开参数与输出；Ctrl+B 收起右栏。\n", "meta")
        self.text.insert("end", "─" * 46 + "\n", "rule")
        self.text.configure(state="disabled")

    def popup(self, e):
        self.menu.delete(0, "end")
        idx = self.text.index("@%d,%d" % (e.x, e.y))
        msg = self._msg_at(idx)
        self.menu.add_command(label="复制选中", command=self.copy_sel)
        self.menu.add_command(label="复制整段回答", command=self.copy_last)
        if msg is not None:
            self.menu.add_separator()
            self.menu.add_command(label="引用这条", command=lambda m=msg: self.app.quote_text(m["text"]))
            self.menu.add_command(label="删除这条", command=lambda m=msg: self.app.delete_messages([m]))
        if self.sel:
            self.menu.add_separator()
            self.menu.add_command(label="删除选中的 %d 条" % len(self.sel), command=self.delete_selected)
            self.menu.add_command(label="取消多选", command=self.clear_sel)
        if self.cards:
            self.menu.add_separator()
            self.menu.add_command(label="展开全部工具卡", command=lambda: self.set_all_cards(True))
            self.menu.add_command(label="折叠全部工具卡", command=lambda: self.set_all_cards(False))
        self.menu.add_separator()
        self.menu.add_command(label="朗读这段", command=self.read_sel)
        self.menu.add_command(label="重试上次", command=lambda: self.app.retry_last())
        self.menu.add_command(label="清空对话", command=lambda: self.app.clear_chat())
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
        cut_idx = "%d.0" % max(2, cut)
        self._drop_cards_in("1.0", cut_idx)
        try:
            self.text.configure(state="normal")
            gone = []
            for m in self.msgs:
                try:
                    if self.text.compare(m["em"], "<=", cut_idx):
                        gone.append(m)
                except Exception:
                    gone.append(m)
            for m in gone:
                self.msgs.remove(m)
                self.sel.discard(m["n"])
                for mk in (m["sm"], m["em"]):
                    try:
                        self.text.mark_unset(mk)
                    except Exception:
                        pass
            self.text.delete("1.0", cut_idx)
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

    def _begin_msg(self, role):
        self.msg_seq += 1
        n = self.msg_seq
        sm = "ms%d" % n
        self.text.mark_set(sm, "end-1c")
        self.text.mark_gravity(sm, "left")
        return {"n": n, "role": role, "sm": sm, "em": "me%d" % n, "text": "", "tags": []}

    def _end_msg(self, msg, text):
        msg["text"] = text or ""
        self.text.mark_set(msg["em"], "end-1c")
        self.text.mark_gravity(msg["em"], "right")
        self.msgs.append(msg)
        if len(self.msgs) > 200:
            self.msgs = self.msgs[-200:]

    def append_user(self, text, files=None):
        self.trim()
        self.text.configure(state="normal")
        msg = self._begin_msg("user")
        self.text.insert("end", "你\n", "role_user")
        self.text.insert("end", (text or "") + "\n", "body")
        if files:
            for f in files:
                self.text.insert("end", "  附件 %s  %s\n" % (f.get("name"), f.get("size", "")), "meta")
        self.text.insert("end", time.strftime("%H:%M") + "\n", "meta")
        self._end_msg(msg, text)
        self.text.configure(state="disabled")
        self.text.see("end")

    def start_assistant(self, label="蜥蜴AI"):
        self.text.configure(state="normal")
        msg = self._begin_msg("assistant")
        self.text.insert("end", label + "\n", "role_ai")
        self._stream_to_end()
        self.msg_cur = msg
        self.msg_text = ""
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
        self.msg_text = text or ""
        self.text.see("end")

    def end_assistant(self, meta=""):
        self.flush_now()
        self.trim()
        if meta:
            self.insert("\n" + meta + "\n", "meta")
        self.insert("\n", "body")
        msg = getattr(self, "msg_cur", None)
        if msg is not None:
            data = (getattr(self, "msg_text", "") or "").strip()
            if not data:
                try:
                    data = self.text.get(msg["sm"], "end-1c")
                    data = data.split("\n", 1)[1] if "\n" in data else data
                except Exception:
                    data = ""
            self._end_msg(msg, data.strip())
            self.msg_cur = None
            self.msg_text = ""
        self.stream_start = None

    def _stream_to_end(self):
        self.text.mark_set("streamend", "end-1c")
        self.text.mark_gravity("streamend", "right")
        self.stream_start = "streamend"

    def _msg_at(self, idx):
        for m in self.msgs:
            try:
                if self.text.compare(m["sm"], "<=", idx) and self.text.compare(idx, "<=", m["em"]):
                    return m
            except Exception:
                return None
        return None

    def _drop_cards_in(self, start, end):
        gone = []
        for key, c in self.cards.items():
            rng = self.text.tag_ranges(c["ht"])
            if not rng:
                gone.append(key)
                continue
            try:
                if self.text.compare(start, "<=", rng[0]) and self.text.compare(rng[1], "<=", end):
                    gone.append(key)
            except Exception:
                gone.append(key)
        for key in gone:
            self.cards.pop(key, None)

    def tool_card(self, item):
        self.thinking_stop()
        self.flush_now()
        name = item.get("tool") or "工具"
        args = item.get("args") or {}
        self.card_seq += 1
        key = "c%d" % self.card_seq
        card = {"key": key, "name": name, "args": args, "ok": None, "out": None, "open": False, "t0": time.time(), "sec": 0.0, "ht": "cardh" + key, "bt": "cardb" + key}
        self.text.configure(state="normal")
        try:
            if self.text.get("end-2c", "end-1c") not in ("\n", ""):
                self.text.insert("end", "\n", "body")
        except Exception:
            pass
        self.text.insert("end", "\n", "body")
        self.text.insert("end", toolcard.head(name, args, "运行中"), ("cardhead", card["ht"]))
        self.text.insert("end", "\n", "body")
        self.text.insert("end", toolcard.body(name, args, None) + "\n", ("cardbody", card["bt"]))
        self.text.tag_configure(card["bt"], elide=True)
        self._stream_to_end()
        self.text.configure(state="disabled")
        self.cards[key] = card
        self.text.tag_bind(card["ht"], "<Button-1>", lambda e, k=key: self.toggle_card(k))
        self.text.tag_bind(card["ht"], "<Button-3>", lambda e, k=key: self.card_menu(e, k))
        self.text.see("end")

    def card_result(self, item):
        card = None
        for k in reversed(list(self.cards.keys())):
            c = self.cards[k]
            if c["name"] == item.get("tool") and c["ok"] is None:
                card = c
                break
        if card is None:
            return
        card["ok"] = bool(item.get("ok"))
        card["out"] = item.get("text") or ""
        card["sec"] = time.time() - card["t0"]
        rng = self.text.tag_ranges(card["bt"])
        if rng:
            self.text.configure(state="normal")
            try:
                self.text.delete(rng[0], rng[1])
                self.text.insert(rng[0], toolcard.body(card["name"], card["args"], card["out"], card["ok"]) + "\n", ("cardbody", card["bt"]))
            except Exception:
                pass
            self.text.configure(state="disabled")
        self._paint_card_head(card)

    def _paint_card_head(self, card):
        rng = self.text.tag_ranges(card["ht"])
        if not rng:
            return
        label = toolcard.head(card["name"], card["args"], ok=card["ok"], sec=card["sec"], state="运行中")
        if card["ok"] is None:
            label = ("▾" if card["open"] else "▸") + label[1:]
        self.text.configure(state="normal")
        try:
            self.text.delete(rng[0], rng[1])
            self.text.insert(rng[0], label, ("cardhead", card["ht"]))
        except Exception:
            pass
        self.text.configure(state="disabled")

    def set_all_cards(self, open_state):
        for key, card in list(self.cards.items()):
            card["open"] = bool(open_state)
            try:
                self.text.tag_configure(card["bt"], elide=not card["open"])
            except Exception:
                pass
            self._paint_card_head(card)
        self.app.toast("已展开全部工具卡" if open_state else "已折叠全部工具卡")

    def toggle_card(self, key):
        card = self.cards.get(key)
        if card is None:
            return
        card["open"] = not card["open"]
        self.text.tag_configure(card["bt"], elide=not card["open"])
        self._paint_card_head(card)

    def card_menu(self, e, key):
        card = self.cards.get(key)
        if card is None:
            return
        self.menu.delete(0, "end")
        self.menu.add_command(label="展开/收起", command=lambda: self.toggle_card(key))
        self.menu.add_command(label="复制命令", command=lambda: self._copy_text(card["name"] + " " + json.dumps(card["args"], ensure_ascii=False, indent=2), "已复制命令"))
        self.menu.add_command(label="复制输出", command=lambda: self._copy_text(card["out"] or "（还没输出）", "已复制输出"))
        self.menu.add_separator()
        self.menu.add_command(label="以后 %s 免确认" % card["name"], command=lambda: self.app.quick_rule(card["name"], "allow"))
        self.menu.add_command(label="以后 %s 每次问" % card["name"], command=lambda: self.app.quick_rule(card["name"], "ask"))
        self.menu.add_command(label="禁止 %s" % card["name"], command=lambda: self.app.quick_rule(card["name"], "deny"))
        try:
            self.menu.tk_popup(e.x_root, e.y_root)
        finally:
            self.menu.grab_release()

    def _copy_text(self, data, note):
        self.clipboard_clear()
        self.clipboard_append(data)
        self.app.toast(note)

    def toggle_msg_sel(self, e):
        idx = self.text.index("@%d,%d" % (e.x, e.y))
        msg = self._msg_at(idx)
        if msg is None:
            return "break"
        tag = "sel%d" % msg["n"]
        if msg["n"] in self.sel:
            self.sel.discard(msg["n"])
            self.text.tag_remove(tag, "1.0", "end")
        else:
            self.sel.add(msg["n"])
            self.text.tag_configure(tag, background="#243544")
            self.text.tag_add(tag, msg["sm"], msg["em"])
        self.app.toast("多选 %d 条（右键可删）" % len(self.sel))
        return "break"

    def clear_sel(self):
        for n in list(self.sel):
            self.text.tag_remove("sel%d" % n, "1.0", "end")
        self.sel = set()

    def delete_selected(self):
        msgs = [m for m in self.msgs if m["n"] in self.sel]
        self.sel = set()
        if msgs:
            self.app.delete_messages(msgs)

    def remove_msg(self, msg):
        self.flush_now()
        if msg not in self.msgs:
            return
        self._drop_cards_in(msg["sm"], msg["em"])
        self.text.configure(state="normal")
        try:
            self.text.delete(msg["sm"], msg["em"])
        except Exception:
            pass
        self.text.configure(state="disabled")
        self.text.tag_remove("sel%d" % msg["n"], "1.0", "end")
        self.sel.discard(msg["n"])
        for mk in (msg["sm"], msg["em"]):
            try:
                self.text.mark_unset(mk)
            except Exception:
                pass
        self.msgs.remove(msg)
        try:
            if self.stream_start and self.text.compare(self.stream_start, ">", "end-1c"):
                self.stream_start = None
        except Exception:
            self.stream_start = None

    def _block(self, text, tag):
        self.text.configure(state="normal")
        try:
            if self.text.get("end-2c", "end-1c") not in ("\n", ""):
                self.text.insert("end", "\n", "body")
        except Exception:
            pass
        self.text.insert("end", text, tag)
        self.text.configure(state="disabled")
        self.text.see("end")

    def append_system(self, text):
        self._block("· " + text + "\n", "role_sys")

    def append_error(self, text):
        self._block("⚠ " + text + "\n", "err")

    def append_meta(self, text):
        self._block(text + "\n", "meta")

    def append_warn(self, text):
        self._block("· " + text + "\n", "warn")

    def clear(self):
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")
        self.stream_start = None
        self.buf = ""
        self.cards = {}
        self.card_seq = 0
        self.msgs = []
        self.msg_seq = 0
        self.sel = set()
        self.msg_cur = None


class Composer(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.files = []
        self.thumbs = []
        self.chips = theme.frame(self)
        self.chips.pack(fill="x", padx=theme.px(12), pady=(theme.px(8), 0))
        box = theme.frame(self, bg=theme.PANEL2)
        box.pack(fill="both", expand=False, padx=theme.px(12), pady=theme.px(10))
        self.text = theme.text_widget(box, height=3, bg=theme.PANEL2)
        self.text.pack(side="left", fill="both", expand=True)
        self.text.bind("<Return>", self._on_return)
        self.text.bind("<Control-Return>", lambda e: self.send_now())
        self.text.bind("<Control-v>", self.paste_image)
        right = theme.frame(box, bg=theme.PANEL2)
        right.pack(side="right", fill="y", padx=(0, theme.px(8)), pady=theme.px(8))
        self.send_btn = theme.button(right, "发送", self.send_now, kind="primary", icon="send")
        self.send_btn.pack(fill="x")
        self.stop_btn = theme.button(right, "停止", self.stop_now, kind="danger", small=True)
        self.stop_btn.pack(fill="x", pady=(theme.px(6), 0))
        bar = theme.frame(self)
        bar.pack(fill="x", padx=theme.px(12), pady=(0, theme.px(8)))
        row1 = theme.frame(bar, bg=theme.PANEL)
        row1.pack(fill="x")
        theme.button(row1, "＋ 文件", self.pick_files, small=True, icon="attach").pack(side="left")
        theme.button(row1, "＋ 图片", self.pick_images, small=True, icon="attach").pack(side="left", padx=(theme.px(6), 0))
        theme.button(row1, "读屏幕", self.quick_screen, small=True).pack(side="left", padx=(theme.px(6), 0))
        self.retry_btn = theme.button(row1, "重试上次", self.retry_last, small=True)
        self.retry_btn.pack(side="left", padx=(theme.px(6), 0))
        self.retry_btn.configure(state="disabled")
        theme.button(row1, "撤销改动", self.undo_now, small=True).pack(side="left", padx=(theme.px(6), 0))
        row2 = theme.frame(bar, bg=theme.PANEL)
        row2.pack(fill="x", pady=(theme.px(6), 0))
        self.mode_btn = theme.button(row2, self._mode_text(), self.toggle_mode, small=True)
        self.mode_btn.pack(side="left")
        self.perm_btn = theme.button(row2, self._perm_text(), self.perm_now, small=True)
        self.perm_btn.pack(side="left", padx=(theme.px(6), 0))
        self.plan_btn = theme.button(row2, self._plan_text(), self.plan_now, small=True)
        self.plan_btn.pack(side="left", padx=(theme.px(6), 0))
        self.mic_btn = theme.button(row2, "语音", self.mic_now, small=True, icon="mic")
        self.mic_btn.pack(side="left", padx=(theme.px(6), 0))
        self.read_btn = theme.button(row2, self._read_text(), self.read_now, small=True)
        self.read_btn.pack(side="left", padx=(theme.px(6), 0))
        theme.button(row2, "清空对话", self.clear_chat, small=True).pack(side="right")
        self.text.focus_set()

    def _on_return(self, e):
        if e.state & 0x0001:
            return None
        self.send_now()
        return "break"

    def pick_files(self):
        paths = filedialog.askopenfilenames(title="选择要交给 AI 的文件")
        for p in paths:
            self._add_file(p, "text")
        self.render_chips()

    def pick_images(self):
        paths = filedialog.askopenfilenames(title="选择图片", filetypes=[("图片", "*.png *.jpg *.jpeg *.bmp *.gif *.webp"), ("全部", "*.*")])
        for p in paths:
            self._add_file(p, "image")
        self.render_chips()

    def add_paths(self, paths, kind="text"):
        if isinstance(paths, str):
            paths = [paths]
        for p in paths:
            self._add_file(p, kind)
        self.render_chips()

    def add_path(self, p, kind="text"):
        self.add_paths([p], kind)

    def _add_file(self, p, kind="text"):
        try:
            size = os.path.getsize(p)
        except Exception:
            size = 0
        ext = os.path.splitext(p)[1].lower()
        if kind == "image" or ext in (".png", ".jpg", ".jpeg", ".bmp", ".gif", ".webp"):
            kind = "image"
            if size > 8 * 1024 * 1024:
                self.app.toast("%s 超过 8MB，跳过" % os.path.basename(p))
                return
        elif size > 2 * 1024 * 1024:
            self.app.toast("文件超过 2MB，只附前后片段")
        self.files.append({"path": p, "name": os.path.basename(p), "size": human_size(size), "kind": kind})
        self.app.toast("%s 已附上（%s）" % (os.path.basename(p), "图片" if kind == "image" else "文件"))

    def paste_image(self, e=None):
        try:
            from PIL import ImageGrab, Image
            data = ImageGrab.grabclipboard()
        except Exception:
            return None
        if data is None:
            return None
        folder = os.path.join(ROOT, "paste")
        if not os.path.isdir(folder):
            try:
                os.makedirs(folder, exist_ok=True)
            except Exception:
                return None
        if isinstance(data, list):
            for p in data:
                if os.path.isfile(p):
                    self._add_file(p, "text")
            self.render_chips()
            return "break"
        try:
            path = os.path.join(folder, "paste-%s.png" % time.strftime("%H%M%S"))
            data.convert("RGB").save(path, "PNG")
        except Exception:
            return None
        self._add_file(path, "image")
        self.render_chips()
        return "break"

    def insert_quote(self, text):
        text = (text or "").strip()
        if not text:
            return
        block = "\n".join("＞ " + line for line in text.splitlines()[:12])
        cur = self.text.get("1.0", "end-1c")
        prefix = "" if not cur.strip() else ("\n" if not cur.endswith("\n") else "")
        self.text.insert("end", prefix + block + "\n")
        self.text.see("end")
        self.text.focus_set()

    def render_chips(self):
        for w in self.chips.winfo_children():
            w.destroy()
        self.thumbs = []
        for i, f in enumerate(self.files):
            chip = theme.frame(self.chips, bg=theme.CARD)
            chip.pack(side="left", padx=(0, theme.px(6)))
            if f.get("kind") == "image":
                try:
                    from PIL import Image, ImageTk
                    im = Image.open(f["path"])
                    im.thumbnail((46, 46))
                    ph = ImageTk.PhotoImage(im)
                    self.thumbs.append(ph)
                    pic = tk.Label(chip, image=ph, bg=theme.CARD)
                    pic.pack(side="left", padx=(theme.px(4), theme.px(4)), pady=theme.px(2))
                except Exception:
                    pass
            theme.label(chip, "%s %s" % (f["name"], f["size"]), "tiny", bg=theme.CARD).pack(side="left", padx=(theme.px(8) if f.get("kind") != "image" else 0, theme.px(4)), pady=theme.px(4))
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

    def set_mic(self, on, sec=None):
        if on:
            self.mic_btn.configure(text="停止录音" + (" %ds" % sec if sec is not None else ""))
        else:
            self.mic_btn.configure(text="语音")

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
