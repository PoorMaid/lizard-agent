import tkinter as tk

from core import plugins
from . import theme


class ExtPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.update_res = None
        self.asset = None
        try:
            from lizard_agent import VERSION
        except Exception:
            VERSION = "?"
        self.version = VERSION
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(10), pady=(theme.px(10), theme.px(4)))
        theme.label(head, "蜥蜴AI Agent v%s" % VERSION, "h2").pack(side="left")
        self.state = theme.label(head, "", "tiny", fg=theme.DIM)
        self.state.pack(side="right")
        urow = theme.frame(self)
        urow.pack(fill="x", padx=theme.px(10))
        theme.button(urow, "检查更新", self.check, small=True).pack(side="left")
        self.dl_btn = theme.button(urow, "下载并更新", self.download, small=True)
        self.dl_btn.pack(side="left", padx=theme.px(6))
        try:
            self.dl_btn.configure(state="disabled")
        except Exception:
            pass
        self.uro = theme.label(urow, "", "tiny", fg=theme.DIM)
        self.uro.pack(side="right")
        self.notes = theme.text_widget(self, height=7, mono=True)
        self.notes.pack(fill="both", expand=True, padx=theme.px(10), pady=(theme.px(6), theme.px(4)))
        self.notes.configure(state="disabled")
        theme.separator(self).pack(fill="x", padx=theme.px(10), pady=theme.px(4))
        prow = theme.frame(self)
        prow.pack(fill="x", padx=theme.px(10))
        theme.label(prow, "本地插件（.py 放进去就是新工具）", "small", fg=theme.SUB).pack(side="left")
        theme.button(prow, "重新加载", self.reload_plugins, small=True).pack(side="right")
        theme.button(prow, "打开目录", self.open_dir, small=True).pack(side="right", padx=theme.px(4))
        theme.button(prow, "示例", self.example, small=True).pack(side="right")
        self.plug_list = tk.Listbox(self, bg=theme.PANEL, fg=theme.TEXT, selectbackground="#26455c", selectforeground="#ffffff", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none", height=6)
        self.plug_list.pack(fill="both", expand=True, padx=theme.px(10), pady=(theme.px(4), theme.px(4)))
        self.plug_note = theme.label(self, "", "tiny", fg=theme.DIM, wraplength=theme.px(360))
        self.plug_note.pack(fill="x", padx=theme.px(10))
        theme.separator(self).pack(fill="x", padx=theme.px(10), pady=theme.px(6))
        hrow = theme.frame(self)
        hrow.pack(fill="x", padx=theme.px(10), pady=(0, theme.px(10)))
        theme.label(hrow, "全局热键", "small", fg=theme.SUB).pack(side="left")
        self.hk_e = theme.entry(hrow, width=14)
        self.hk_e.pack(side="left", padx=theme.px(6), ipady=theme.px(2))
        theme.button(hrow, "应用", self.apply_hotkey, small=True).pack(side="left")
        self.hk_state = theme.label(hrow, "", "tiny", fg=theme.DIM)
        self.hk_state.pack(side="left", padx=theme.px(6))
        self.refresh_hotkey()
        self.refresh_plugins()

    def check(self):
        self.state.configure(text="正在查…")
        self.app.check_update()

    def set_update(self, res):
        self.update_res = res
        self.asset = None
        if not res.get("ok"):
            self.state.configure(text=res.get("text") or "检查失败", fg=theme.ERR)
            self.set_notes(res.get("text") or "")
            return
        if res.get("newer"):
            self.state.configure(text="有新版本 v%s" % res.get("latest"), fg=theme.ACCENT)
            from core import update as up
            self.asset = up.pick(res.get("assets") or [])
            self.uro.configure(text=(up.asset_line(res.get("assets") or [])) if self.asset else "没挂资产")
            try:
                self.dl_btn.configure(state="normal")
            except Exception:
                pass
            self.set_notes((res.get("notes") or "")[:3000])
        else:
            self.state.configure(text="已是最新 v%s" % res.get("latest"), fg=theme.SUB)
            self.uro.configure(text="")
            try:
                self.dl_btn.configure(state="disabled")
            except Exception:
                pass
            self.set_notes("当前就是最新版。\n\n这个版本说明：\n" + (res.get("notes") or "")[:2000])

    def set_notes(self, text):
        self.notes.configure(state="normal")
        self.notes.delete("1.0", "end")
        self.notes.insert("1.0", text or "")
        self.notes.configure(state="disabled")

    def progress(self, got, total):
        if total:
            self.uro.configure(text="%.0f%% · %.1f/%.1f MB" % (got * 100.0 / total, got / 1048576.0, total / 1048576.0))
        else:
            self.uro.configure(text="已下 %.1f MB" % (got / 1048576.0))

    def download(self):
        if not self.asset:
            self.app.toast("先检查更新，确认有新版")
            return
        self.state.configure(text="正在下载…")
        try:
            self.dl_btn.configure(state="disabled")
        except Exception:
            pass
        self.app.download_update(self.asset)

    def refresh_plugins(self):
        self.plug_list.delete(0, "end")
        items = plugins.load_all(self.app.cfg)
        good = 0
        for it in items:
            if it.get("ok"):
                good += 1
                self.plug_list.insert("end", "✓ %s　%s" % (it["key"], (it.get("desc") or "")[:36]))
            else:
                self.plug_list.insert("end", "✗ %s　%s" % (it.get("name"), (it.get("err") or "")[:40]))
                self.plug_list.itemconfigure("end", foreground=theme.ERR)
        self.plug_note.configure(text="目录：%s　可用 %d 个" % (plugins.dir_path(self.app.cfg), good))

    def reload_plugins(self):
        res = plugins.reload(self.app.cfg)
        self.refresh_plugins()
        self.app.toast(res.get("text") or "已重新加载")
        self.app.chat.append_system(res.get("text") or "插件已重新加载")

    def open_dir(self):
        from core import tools as toolmod
        out = toolmod.run("app_open", {"target": plugins.dir_path(self.app.cfg)})
        if not out.get("ok"):
            self.app.toast(out.get("text") or "打不开")

    def example(self):
        path, made = plugins.install_example(self.app.cfg)
        if not made:
            self.app.toast("示例已经在：%s" % path)
        else:
            self.app.toast("已写入示例插件，点重新加载就能用")
        self.refresh_plugins()

    def refresh_hotkey(self):
        try:
            from core import hotkey as hk
            spec = (self.app.cfg.get_dict("hotkey") or {}).get("key") or "ctrl+alt+l"
            self.hk_e.delete(0, "end")
            self.hk_e.insert(0, spec)
            self.hk_state.configure(text=("已生效 " + hk.label(spec)) if getattr(self.app, "hotkey_ok", False) else ("未生效" + (": " + getattr(self.app, "hotkey_err", "") if getattr(self.app, "hotkey_err", "") else "")))
        except Exception:
            pass

    def apply_hotkey(self):
        spec = self.hk_e.get().strip()
        try:
            from core import hotkey as hk
            spec = hk.label(spec)
        except Exception as e:
            self.app.toast("热键不合法：%s" % e)
            return
        hkcfg = self.app.cfg.get_dict("hotkey")
        hkcfg["key"] = spec.lower()
        hkcfg["enabled"] = True
        self.app.cfg.save()
        ok, err = self.app.apply_hotkey()
        self.refresh_hotkey()
        self.app.toast(("热键已生效：" + spec) if ok else ("热键没生效：%s" % err))
