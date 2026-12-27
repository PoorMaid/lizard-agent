import tkinter as tk
from tkinter import messagebox

from core import components
from . import theme


class InstallBar(tk.Canvas):
    def __init__(self, master):
        tk.Canvas.__init__(self, master, height=theme.px(4), bg=theme.PANEL2, highlightthickness=0, bd=0)
        self.pct = 0
        self.bind("<Configure>", lambda e: self.paint())

    def set(self, pct):
        self.pct = max(0, min(100, int(pct or 0)))
        self.paint()

    def paint(self):
        self.delete("all")
        w = max(1, self.winfo_width())
        h = max(1, self.winfo_height())
        self.create_rectangle(0, 0, w, h, fill=theme.PANEL2, outline="")
        if self.pct:
            self.create_rectangle(0, 0, int(w * self.pct / 100.0), h, fill=theme.ACCENT, outline="")


class ComponentsPanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.cards = {}
        self.pending = False
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(8), pady=(theme.px(8), theme.px(2)))
        theme.label(head, "按需安装，不装也能聊天", "small", fg=theme.SUB).pack(side="left")
        theme.button(head, "全部安装", self.install_all, small=True, kind="primary").pack(side="right")
        theme.button(head, "刷新", self.refresh, small=True).pack(side="right", padx=(theme.px(6), 0))
        theme.button(head, "取消", self.cancel_current, small=True).pack(side="right", padx=(theme.px(6), 0))
        self.note = theme.label(self, "正在检查组件状态…", "tiny", fg=theme.DIM, wraplength=theme.px(390), justify="left")
        self.note.pack(fill="x", padx=theme.px(10), pady=(0, theme.px(4)))
        for item in components.catalog():
            self._build_card(item)
        self.log = theme.text_widget(self, height=5, mono=True)
        self.log.pack(fill="both", expand=True, padx=theme.px(8), pady=(theme.px(4), theme.px(8)))
        self.log.configure(state="disabled")
        self.bind("<Map>", lambda e: self.refresh())

    def _build_card(self, item):
        card = theme.frame(self, bg=theme.CARD)
        card.pack(fill="x", padx=theme.px(8), pady=theme.px(3))
        top = theme.frame(card, bg=theme.CARD)
        top.pack(fill="x", padx=theme.px(8), pady=(theme.px(6), 0))
        title = theme.label(top, item["name"], "small", fg=theme.TEXT, bg=theme.CARD)
        title.pack(side="left")
        badge = theme.label(top, "检查中", "tiny", fg=theme.DIM, bg=theme.CARD)
        badge.pack(side="right")
        desc = theme.label(card, item["desc"], "tiny", fg=theme.SUB, bg=theme.CARD, wraplength=theme.px(390), justify="left")
        desc.pack(fill="x", padx=theme.px(8), pady=(theme.px(2), theme.px(4)))
        row = theme.frame(card, bg=theme.CARD)
        row.pack(fill="x", padx=theme.px(8), pady=(0, theme.px(3)))
        detail = theme.label(row, "大小：%s" % item["size"], "tiny", fg=theme.DIM, bg=theme.CARD, wraplength=theme.px(230), justify="left")
        detail.pack(side="left", fill="x", expand=True)
        remove_btn = theme.button(row, "删除", lambda c=item["id"]: self.remove(c), small=True, kind="danger")
        remove_btn.pack(side="right")
        install_btn = theme.button(row, "安装", lambda c=item["id"]: self.install(c), small=True, kind="primary")
        install_btn.pack(side="right", padx=(0, theme.px(6)))
        bar = InstallBar(card)
        bar.pack(fill="x", padx=theme.px(8), pady=(0, theme.px(5)))
        self.cards[item["id"]] = {"item": item, "badge": badge, "detail": detail, "install": install_btn, "remove": remove_btn, "bar": bar, "active": False}

    def say(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def refresh(self):
        if self.app.tasks.alive("comp_status"):
            self.pending = True
            return
        self.note.configure(text="正在检查组件状态…", fg=theme.DIM)

        def work(cancel):
            try:
                rows = components.status(self.app.cfg)
                self.app.q.put(("comp_status", {"ok": True, "rows": rows}))
            except Exception as e:
                self.app.q.put(("comp_status", {"ok": False, "err": str(e)[:200]}))

        self.app.tasks.spawn("comp_status", work)

    def show_status(self, payload):
        if not payload.get("ok"):
            self.note.configure(text="检查失败：%s" % (payload.get("err") or ""), fg=theme.ERR)
            return
        rows = {r["id"]: r for r in payload.get("rows") or []}
        on = 0
        for cid, card in self.cards.items():
            r = rows.get(cid) or {}
            installed = bool(r.get("installed"))
            supported = bool(r.get("supported", True))
            if installed:
                on += 1
                card["badge"].configure(text="已安装", fg=theme.ACCENT)
            elif not supported:
                card["badge"].configure(text="不支持", fg=theme.DIM)
            else:
                card["badge"].configure(text="未安装", fg=theme.WARN)
            card["detail"].configure(text=r.get("detail") or "大小：%s" % card["item"]["size"])
            card["install"].configure(state="normal" if supported and not card["active"] else "disabled")
            card["install"].configure(text="修复" if installed and cid == "skills" else ("重新安装" if installed else "安装"))
            card["remove"].configure(state="normal" if r.get("can_remove") and supported and not card["active"] else "disabled")
        self.note.configure(text="%d/%d 已就绪；安装位置在数据目录，语音模型和便携 Git 可随时删除释放空间。" % (on, len(self.cards)), fg=theme.DIM)
        if self.pending:
            self.pending = False
            self.refresh()

    def _set_busy(self, cid, busy, text=""):
        card = self.cards.get(cid)
        if not card:
            return
        card["active"] = busy
        card["install"].configure(state="disabled" if busy else "normal")
        card["remove"].configure(state="disabled" if busy else "normal")
        if text:
            card["badge"].configure(text=text, fg=theme.WARN if busy else theme.ACCENT)

    def install(self, cid):
        name = "component:" + cid
        if cid == "asr" and self.app.tasks.alive("asr_dl"):
            self.app.toast("语音页正在下载模型")
            return
        if self.app.tasks.alive(name):
            self.app.toast("这个组件正在安装")
            return
        card = self.cards.get(cid)
        if card:
            card["bar"].set(0)
        self._set_busy(cid, True, "安装中")
        self.say("开始安装：%s" % self.cards[cid]["item"]["name"])

        def work(cancel):
            try:
                r = components.install(cid, self.app.cfg, progress=lambda ev: self.app.q.put(("comp_progress", ev)), cancel=cancel)
            except Exception as e:
                r = {"ok": False, "text": str(e)[:240]}
            self.app.q.put(("comp_done", {"id": cid, "result": r}))

        self.app.tasks.spawn(name, work, exclusive=True)

    def install_all(self):
        if self.app.tasks.alive("component:all"):
            self.app.toast("批量安装还在跑")
            return
        if not messagebox.askyesno("安装全部组件", "会依次安装离线语音识别、Windows 中文 OCR、本地技能示例和便携 Git。\n语音模型约 240MB，Git 约 50MB，OCR 会弹管理员确认。继续吗？", parent=self):
            return
        self.say("开始批量安装")
        self.note.configure(text="批量安装中…", fg=theme.WARN)

        def work(cancel):
            try:
                results = components.install_all(self.app.cfg, progress=lambda ev: self.app.q.put(("comp_progress", ev)), cancel=cancel)
            except Exception as e:
                results = [{"id": "all", "ok": False, "text": str(e)[:240]}]
            self.app.q.put(("comp_done", {"id": "all", "results": results}))

        self.app.tasks.spawn("component:all", work, exclusive=True)

    def on_progress(self, ev):
        cid = ev.get("id")
        card = self.cards.get(cid)
        if card is None:
            return
        if "pct" in ev:
            card["bar"].set(ev.get("pct"))
        elif ev.get("stage") in ("install", "detect"):
            card["bar"].set(25)
        text = ev.get("text") or ""
        if text:
            card["badge"].configure(text=text[:18], fg=theme.WARN)
            self.note.configure(text=text, fg=theme.WARN)

    def on_done(self, payload):
        cid = payload.get("id")
        result = payload.get("result") or {}
        if cid == "all":
            for card in self.cards.values():
                card["active"] = False
                card["install"].configure(state="normal")
                card["remove"].configure(state="normal" if card["item"].get("can_remove") else "disabled")
            results = payload.get("results") or []
            for r in results:
                self.say("%s：%s" % (r.get("name") or r.get("id"), r.get("text") or ("成功" if r.get("ok") else "失败")))
            self.app.toast("批量安装结束，成功 %d 项" % len([r for r in results if r.get("ok")]))
        else:
            card = self.cards.get(cid)
            if card:
                card["bar"].set(100 if result.get("ok") else 0)
                card["badge"].configure(text="已安装" if result.get("ok") else "未完成", fg=theme.ACCENT if result.get("ok") else theme.ERR)
                card["active"] = False
                self._set_busy(cid, False)
            self.say("%s：%s" % (self.cards[cid]["item"]["name"] if cid in self.cards else cid, result.get("text") or ("成功" if result.get("ok") else "失败")))
            self.app.toast(result.get("text") or ("安装完成" if result.get("ok") else "安装失败"))
        try:
            self.app.voice_panel.refresh_state()
        except Exception:
            pass
        self.refresh()

    def remove(self, cid):
        card = self.cards.get(cid)
        if not card:
            return
        if cid == "asr" and getattr(self.app, "mic_on", False):
            self.app.toast("先停止录音，再删除语音模型")
            return
        if not messagebox.askyesno("删除组件", "删除「%s」？\n只删这个可选组件，不影响聊天和已有配置。" % card["item"]["name"], parent=self):
            return
        name = "component:remove:" + cid
        if self.app.tasks.alive(name):
            self.app.toast("这个组件正在删除")
            return
        card["bar"].set(0)
        self._set_busy(cid, True, "删除中")
        self.say("开始删除：%s" % card["item"]["name"])

        def work(cancel):
            try:
                r = components.remove(cid, self.app.cfg)
            except Exception as e:
                r = {"ok": False, "text": str(e)[:240]}
            self.app.q.put(("comp_remove_done", {"id": cid, "result": r}))

        self.app.tasks.spawn(name, work, exclusive=True)

    def on_remove_done(self, payload):
        cid = payload.get("id")
        result = payload.get("result") or {}
        card = self.cards.get(cid)
        if card:
            card["active"] = False
            card["bar"].set(0)
            card["badge"].configure(text="已删除" if result.get("ok") else "删除失败", fg=theme.ACCENT if result.get("ok") else theme.ERR)
            self._set_busy(cid, False)
        name = card["item"]["name"] if card else cid
        self.say("%s：%s" % (name, result.get("text") or ("已删除" if result.get("ok") else "删除失败")))
        self.app.toast(result.get("text") or ("已删除" if result.get("ok") else "删除失败"))
        try:
            self.app.mic_recognizer = None
            self.app.voice_panel.refresh_state()
        except Exception:
            pass
        self.refresh()

    def cancel_current(self):
        hit = False
        for cid in self.cards:
            if self.app.tasks.cancel("component:" + cid):
                hit = True
                self.say("已请求取消：%s" % self.cards[cid]["item"]["name"])
            if self.app.tasks.cancel("component:remove:" + cid):
                hit = True
                self.say("已请求取消删除：%s" % self.cards[cid]["item"]["name"])
        if self.app.tasks.cancel("component:all"):
            hit = True
            self.say("已请求取消：批量安装")
        if self.app.tasks.cancel("asr_dl"):
            hit = True
            self.say("已请求取消：语音页模型下载")
        if hit:
            self.app.toast("已请求取消，正在等当前块结束")
        else:
            self.app.toast("没有正在安装的组件")
