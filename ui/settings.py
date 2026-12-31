import json
import os
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk, messagebox

from core import appcontrol, buildtools, engines, gitenv, goenv, javaenv, nodeenv, providers, pythonenv, sites
from core.config import ROOT
from core.memory import MEM
from . import theme, icons


def field(parent, label, row, value="", width=46, secret=False):
    theme.label(parent, label, "small", fg=theme.SUB).grid(row=row, column=0, sticky="w", padx=(0, theme.px(10)), pady=theme.px(5))
    e = theme.entry(parent, width=width, show="•" if secret else None)
    e.insert(0, str(value if value is not None else ""))
    e.grid(row=row, column=1, sticky="we", pady=theme.px(5))
    return e


def check(parent, label, row, value=True, col=0):
    v = tk.BooleanVar(value=bool(value))
    c = tk.Checkbutton(parent, text=label, variable=v, bg=theme.PANEL, fg=theme.TEXT, selectcolor=theme.PANEL2, activebackground=theme.PANEL, activeforeground=theme.ACCENT, font=theme.FONTS["small"], bd=0, highlightthickness=0)
    c.grid(row=row, column=col, sticky="w", pady=theme.px(3))
    return v


class Settings(tk.Toplevel):
    def __init__(self, master, app, tab=""):
        tk.Toplevel.__init__(self, master)
        self.app = app
        self.cfg = app.cfg
        self.title("设置")
        try:
            icons.apply(self)
        except Exception:
            pass
        self.configure(bg=theme.PANEL)
        self.geometry("%dx%d" % (theme.px(820), theme.px(740)))
        self.minsize(theme.px(700), theme.px(560))
        self.transient(master)
        nb = ttk.Notebook(self)
        nb.pack(fill="both", expand=True, padx=theme.px(10), pady=theme.px(10))
        self.nb = nb
        self.tab_engine = theme.frame(nb)
        self.tab_inject = theme.frame(nb)
        self.tab_sites = theme.frame(nb)
        self.tab_behavior = theme.frame(nb)
        self.tab_env = theme.frame(nb)
        self.tab_data = theme.frame(nb)
        nb.add(self.tab_engine, text="引擎")
        nb.add(self.tab_inject, text="网页注入")
        nb.add(self.tab_sites, text="站点库")
        nb.add(self.tab_behavior, text="行为")
        nb.add(self.tab_env, text="环境")
        nb.add(self.tab_data, text="数据")
        self.build_engine()
        self.build_inject()
        self.build_sites()
        self.build_behavior()
        self.build_env()
        self.build_data()
        bottom = theme.frame(self)
        bottom.pack(fill="x", padx=theme.px(12), pady=(0, theme.px(12)))
        theme.button(bottom, "保存", self.save, kind="primary").pack(side="right")
        theme.button(bottom, "取消", self.destroy).pack(side="right", padx=theme.px(8))
        theme.button(bottom, "恢复默认引擎", self.reset_engine, small=True).pack(side="left")
        if tab:
            self.select_tab(tab)

    def select_tab(self, tab):
        for name, child in (("引擎", self.tab_engine), ("网页注入", self.tab_inject), ("站点库", self.tab_sites), ("站点", self.tab_sites), ("行为", self.tab_behavior), ("环境", self.tab_env), ("数据", self.tab_data)):
            if name == tab or tab in name:
                try:
                    self.nb.select(child)
                except Exception:
                    pass
                break

    def build_engine(self):
        p = self.tab_engine
        p.columnconfigure(1, weight=1)
        self.pvar = tk.StringVar(value=self.cfg.get("provider"))
        row = theme.frame(p)
        row.grid(row=0, column=0, columnspan=3, sticky="w", pady=(theme.px(8), theme.px(4)))
        theme.label(row, "线路", "h2").pack(side="left", padx=(0, theme.px(10)))
        for key, txt in (("nokeep", "nokeep"), ("chagpt", "chagpt.ai"), ("gptme", "gpt.me"), ("pollinations", "Pollinations"), ("agent123", "Agent123（改版失效）"), ("custom", "OpenAI 兼容（自填）"), ("inject", "网页注入")):
            tk.Radiobutton(row, text=txt, value=key, variable=self.pvar, command=self.on_provider, bg=theme.PANEL, fg=theme.TEXT, selectcolor=theme.PANEL2, activebackground=theme.PANEL, activeforeground=theme.ACCENT, font=theme.FONTS["small"], bd=0, highlightthickness=0).pack(side="left", padx=(0, theme.px(8)))
        theme.label(p, "nokeep / chagpt / gpt.me / Pollinations 免登录直连；nokeep 自动解 PBKDF2 工作量证明并带 x-freeguard 重试。Agent123 2026-12 改版后 /chat/pre 下发音噪，已默认停用；站点库可看 31 个站点的实测状态。", "tiny", fg=theme.DIM).grid(row=1, column=0, columnspan=3, sticky="w", pady=(0, theme.px(8)))
        self.model_e = field(p, "模型", 2, self.cfg.get("model"))
        theme.button(p, "拉列表", self.fetch_models, small=True).grid(row=2, column=2, sticky="w")
        theme.label(p, "温度", "small", fg=theme.SUB).grid(row=3, column=0, sticky="w", pady=theme.px(5))
        self.temp_e = theme.entry(p, width=10)
        self.temp_e.insert(0, str(self.cfg.get("temperature")))
        self.temp_e.grid(row=3, column=1, sticky="w")
        theme.label(p, "最大输出 token", "small", fg=theme.SUB).grid(row=4, column=0, sticky="w", pady=theme.px(5))
        self.max_e = theme.entry(p, width=10)
        self.max_e.insert(0, str(self.cfg.get("max_tokens")))
        self.max_e.grid(row=4, column=1, sticky="w")
        self.stream_v = check(p, "流式输出（更快看到字）", 5, self.cfg.get("stream"))
        cc = self.cfg.get("custom") or {}
        self.base_e = field(p, "自定义 base_url", 6, cc.get("base_url"), width=52)
        self.key_e = field(p, "自定义 key", 7, cc.get("key"), secret=True)
        self.cmodel_e = field(p, "自定义模型", 8, cc.get("model"))
        theme.label(p, "base_url 例：https://xxx/v1 或 https://xxx/v1/chat/completions", "tiny", fg=theme.DIM).grid(row=9, column=1, sticky="w")
        theme.button(p, "测这条线路", self.test_engine).grid(row=10, column=1, sticky="w", pady=theme.px(8))
        self.test_out = theme.text_widget(p, height=8, mono=True)
        self.test_out.grid(row=11, column=0, columnspan=3, sticky="we", pady=theme.px(4))
        self.on_provider()

    def on_provider(self):
        key = self.pvar.get()
        state = "normal" if key == "custom" else "disabled"
        for e in (self.base_e, self.key_e, self.cmodel_e):
            e.configure(state=state)
        presets = {"agent123": "auto", "nokeep": "auto", "pollinations": "openai-fast", "gptme": "gpt-6-1-terra", "chagpt": ""}
        cur = (self.model_e.get() or "").strip()
        known = ("", "auto", "openai-fast", "gpt-6-1-terra")
        if key in presets and (not cur or cur in known):
            self.model_e.delete(0, "end")
            self.model_e.insert(0, presets[key])

    def ui(self, fn):
        try:
            self.app.ui_post(fn)
        except Exception:
            try:
                self.after(0, fn)
            except Exception:
                pass

    def fetch_models(self):
        self.collect()
        cfg = dict(self.cfg.data)

        def work():
            prov = providers.build(cfg)
            rows = []
            if isinstance(prov, providers.Codenews):
                self.ui(lambda: self.write_test("Agent123 由站点自动分配模型，模型填 auto 即可；不用拉列表"))
                return
            if isinstance(prov, providers.Nokeep):
                self.ui(lambda: self.write_test("nokeep 由站点自动分配模型，模型填 auto 即可；首次会先解 PBKDF2 题再出 SSE"))
                return
            if isinstance(prov, providers.Pollinations):
                rows = prov.models(cfg)
            else:
                info = providers.probe_openai(self.base_e.get().strip(), cfg, self.key_e.get().strip())
                rows = [{"name": m, "tier": "", "vision": False} for m in info.get("models", [])]
                if not info.get("ok"):
                    self.ui(lambda: self.write_test("拉列表失败：" + info.get("note", "")))
                    return
            if not rows:
                self.ui(lambda: self.write_test("没取到模型列表，可以直接手填模型名"))
                return
            text = "\n".join("%s  %s%s" % (r.get("name"), r.get("tier") or "", "  [视觉]" if r.get("vision") else "") for r in rows[:40])
            self.ui(lambda: self.write_test("可用模型：\n" + text))

        self.app.tasks.spawn("settings_models", lambda cancel: work(), exclusive=True)

    def write_test(self, text):
        self.test_out.configure(state="normal")
        self.test_out.delete("1.0", "end")
        self.test_out.insert("1.0", text)
        self.test_out.configure(state="disabled")

    def test_engine(self):
        self.write_test("测试中…")
        self.collect()
        cfg = dict(self.cfg.data)

        def work():
            try:
                prov = providers.build(cfg)
                res = prov.chat([{"role": "user", "content": "用一句中文回答：你在吗"}], cfg)
                msg = "线路连通 ✓\n模型：%s\n用时：%.1fs\n回复：%s" % (res.model or cfg.get("model"), res.latency, (res.text or "").strip()[:300])
            except Exception as e:
                msg = "失败 ✗\n" + str(e)
            self.ui(lambda: self.write_test(msg))

        self.app.tasks.spawn("settings_test", lambda cancel: work(), exclusive=True)

    def build_inject(self):
        p = self.tab_inject
        p.columnconfigure(1, weight=1)
        spec = self.cfg.sub("inject")
        theme.label(p, "把站点自己的对话请求复制进来，软件后台直连，界面完全自绘。", "small", fg=theme.SUB).grid(row=0, column=0, columnspan=3, sticky="w", pady=(theme.px(8), theme.px(6)))
        self.i_name = field(p, "名字", 1, spec.get("name"))
        self.i_base = field(p, "站点 base_url", 2, spec.get("base_url"), width=52)
        self.i_path = field(p, "对话接口路径", 3, spec.get("chat_path"), width=52)
        self.i_method = field(p, "方法", 4, spec.get("method") or "POST", width=10)
        self.i_mode = field(p, "流式模式 sse / json", 5, spec.get("stream_mode") or "sse", width=10)
        self.i_tpath = field(p, "流式取字路径", 6, spec.get("text_path") or "choices.0.delta.content", width=40)
        self.i_fpath = field(p, "整体取字路径", 7, spec.get("final_text_path") or "choices.0.message.content", width=40)
        theme.label(p, "headers（JSON）", "small", fg=theme.SUB).grid(row=8, column=0, sticky="nw", pady=theme.px(5))
        self.i_headers = theme.text_widget(p, height=4, mono=True)
        self.i_headers.grid(row=8, column=1, columnspan=2, sticky="we", pady=theme.px(4))
        self.i_headers.insert("1.0", json.dumps(spec.get("headers") or {}, ensure_ascii=False, indent=2))
        theme.label(p, "body 模板（留空自动按 messages 生成）", "small", fg=theme.SUB).grid(row=9, column=0, sticky="nw", pady=theme.px(5))
        self.i_body = theme.text_widget(p, height=5, mono=True)
        self.i_body.grid(row=9, column=1, columnspan=2, sticky="we", pady=theme.px(4))
        self.i_body.insert("1.0", spec.get("body_template") or "")
        theme.label(p, "模板占位：{{model}} {{prompt}} {{messages}}", "tiny", fg=theme.DIM).grid(row=10, column=1, columnspan=2, sticky="w")
        self.i_cookie = field(p, "Cookie（可选，整串粘贴）", 11, spec.get("cookie") or "", secret=True)
        prow = theme.frame(p)
        prow.grid(row=12, column=0, columnspan=3, sticky="w", pady=theme.px(8))
        theme.button(prow, "探测站点接口", self.probe_site).pack(side="left")
        theme.label(prow, "填 base_url 后点这里，抓首页与 JS 里的候选接口", "tiny", fg=theme.DIM).pack(side="left", padx=theme.px(8))
        self.probe_out = theme.text_widget(p, height=10, mono=True)
        self.probe_out.grid(row=13, column=0, columnspan=3, sticky="nsew", pady=theme.px(4))

    def probe_site(self):
        url = self.i_base.get().strip()
        self.probe_out.delete("1.0", "end")
        if not url:
            self.probe_out.insert("1.0", "先填站点 base_url，例如 https://站点域名")
            return
        self.probe_out.insert("1.0", "探测中…")
        cfg = dict(self.cfg.data)

        def work():
            from core import webprobe
            res = webprobe.probe_site(url, cfg)
            text = webprobe.render_probe(res)
            self.ui(lambda: (self.probe_out.delete("1.0", "end"), self.probe_out.insert("1.0", text)))

        self.app.tasks.spawn("webprobe", lambda cancel: work(), exclusive=True)

    def build_sites(self):
        p = self.tab_sites
        p.columnconfigure(0, weight=3)
        p.columnconfigure(1, weight=5)
        p.rowconfigure(1, weight=1)
        head = theme.frame(p)
        head.grid(row=0, column=0, columnspan=2, sticky="we", pady=(theme.px(8), theme.px(6)))
        theme.label(head, "站点库 · 安卓同源 31 个", "h2").pack(side="left")
        theme.label(head, sites.summary(), "tiny", fg=theme.DIM).pack(side="left", padx=theme.px(10))
        left = theme.frame(p, bg=theme.PANEL2)
        left.grid(row=1, column=0, sticky="nsew", padx=(0, theme.px(10)))
        self.site_list = tk.Listbox(left, bg=theme.PANEL2, fg=theme.TEXT, selectbackground="#26455c", selectforeground=theme.TEXT, relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], activestyle="none", exportselection=False)
        self.site_list.pack(side="left", fill="both", expand=True)
        sb = tk.Scrollbar(left, command=self.site_list.yview)
        sb.pack(side="right", fill="y")
        self.site_list.configure(yscrollcommand=sb.set)
        for s in sites.SITES:
            self.site_list.insert("end", s.line())
        self.site_list.bind("<<ListboxSelect>>", lambda e: self.on_site_pick())
        right = theme.frame(p)
        right.grid(row=1, column=1, sticky="nsew")
        right.columnconfigure(0, weight=1)
        self.site_name = theme.label(right, "", "h2")
        self.site_name.grid(row=0, column=0, sticky="w")
        self.site_meta = theme.label(right, "", "tiny", fg=theme.DIM)
        self.site_meta.grid(row=1, column=0, sticky="w", pady=(theme.px(2), theme.px(8)))
        self.site_note = theme.label(right, "", "body", fg=theme.SUB, wraplength=theme.px(420), justify="left")
        self.site_note.grid(row=2, column=0, sticky="w")
        self.site_feat = theme.label(right, "", "tiny", fg=theme.DIM, wraplength=theme.px(420), justify="left")
        self.site_feat.grid(row=3, column=0, sticky="w", pady=(theme.px(6), theme.px(4)))
        self.site_line = theme.label(right, "", "tiny", fg=theme.ACCENT)
        self.site_line.grid(row=4, column=0, sticky="w", pady=(0, theme.px(10)))
        brow = theme.frame(right)
        brow.grid(row=5, column=0, sticky="w", pady=(0, theme.px(8)))
        theme.button(brow, "打开站点", self.site_open).pack(side="left")
        self.site_fill_btn = theme.button(brow, "填入网页注入", self.site_fill)
        self.site_fill_btn.pack(side="left", padx=theme.px(8))
        self.site_set_btn = theme.button(brow, "设为线路", self.site_apply, kind="primary")
        self.site_set_btn.pack(side="left")
        self.site_test_btn = theme.button(brow, "测直连", self.site_test, small=True)
        self.site_test_btn.pack(side="left", padx=theme.px(8))
        theme.button(brow, "导出分析", self.export_sites, small=True).pack(side="left", padx=theme.px(8))
        theme.label(right, "直连站会按内置接口走；登录站、要浏览器站可先打开站点登录，再把请求填到网页注入。", "tiny", fg=theme.DIM, wraplength=theme.px(420), justify="left").grid(row=6, column=0, sticky="w")
        if sites.SITES:
            self.site_list.selection_set(0)
            self.site_list.activate(0)
            self.on_site_pick()

    def on_site_pick(self):
        cur = self.site_list.curselection()
        if not cur:
            return
        s = sites.SITES[int(cur[0])]
        self.site_sel = s
        self.site_name.configure(text=s.name)
        self.site_meta.configure(text="%s    %s" % (s.badge, s.home))
        self.site_note.configure(text=s.note or "暂无说明")
        self.site_feat.configure(text=("功能：" + s.feat) if s.feat else "")
        self.site_line.configure(text=("线路：" + s.provider) if s.provider else "当前只能打开站点或用网页注入")
        state = "normal" if s.provider else "disabled"
        self.site_set_btn.configure(state=state)
        self.site_test_btn.configure(state=state)

    def site_open(self):
        s = getattr(self, "site_sel", None)
        if not s:
            return
        try:
            webbrowser.open(s.home)
            self.write_test("已打开 " + s.home)
        except Exception as e:
            self.write_test("打开失败：" + str(e))

    def site_fill(self):
        s = getattr(self, "site_sel", None)
        if not s:
            return
        self.i_name.delete(0, "end")
        self.i_name.insert(0, s.name)
        self.i_base.delete(0, "end")
        self.i_base.insert(0, s.home)
        self.i_path.delete(0, "end")
        self.i_path.insert(0, "")
        self.nb.select(self.tab_inject)
        self.write_test("已填入 " + s.name + " 的站点地址，接着填对话接口路径与 Cookie；登录站先打开站点登录")

    def site_apply(self):
        s = getattr(self, "site_sel", None)
        if not s or not s.provider:
            return
        self.pvar.set(s.provider)
        self.model_e.delete(0, "end")
        self.model_e.insert(0, engines.PRESETS.get(s.provider, {}).get("model") or "auto")
        self.on_provider()
        self.nb.select(self.tab_engine)
        self.write_test("已选 " + s.name + " 的直连线路，保存后生效")

    def export_sites(self):
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(title="导出站点分析", defaultextension=".md", initialfile="站点分析.md", filetypes=[("Markdown", "*.md"), ("文本", "*.txt")], parent=self)
        if not p:
            return
        try:
            with open(p, "w", encoding="utf-8-sig", newline="\n") as f:
                f.write(sites.analysis())
            self.write_test("站点分析已导出：" + p)
        except Exception as e:
            self.write_test("导出失败：" + str(e)[:160])

    def site_test(self):
        s = getattr(self, "site_sel", None)
        if not s or not s.provider:
            return
        self.site_apply()
        self.test_engine()

    def build_behavior(self):
        p = self.tab_behavior
        p.columnconfigure(1, weight=1)
        self.steps_e = field(p, "最大步数", 0, self.cfg.get("max_steps"), width=12)
        self.inchars_e = field(p, "单次输入字符上限", 1, self.cfg.get("max_input_chars"), width=12)
        self.hist_e = field(p, "带多少条历史", 2, self.cfg.get("max_history"), width=12)
        self.ctx_e = field(p, "上下文预算（字符，超了自动压成摘要）", 3, self.cfg.get("context_budget"), width=12)
        self.retry_e = field(p, "失败重试次数", 4, self.cfg.get("retries"), width=12)
        self.interval_e = field(p, "两次请求最小间隔（秒，0=不限）", 5, self.cfg.get("min_interval"), width=12)
        self.tc_e = field(p, "连接超时（秒）", 6, self.cfg.get("timeout_connect"), width=12)
        self.tr_e = field(p, "读取超时（秒）", 7, self.cfg.get("timeout_read"), width=12)
        self.proxy_e = field(p, "代理（可选 host:port）", 8, self.cfg.get("proxy"), width=30)
        from core import policy as policy
        self.perm_var = tk.StringVar(value=policy.mode_of(self.cfg))
        r = theme.frame(p)
        r.grid(row=9, column=1, sticky="w", pady=theme.px(3))
        for val, txt in (("strict", "严格：每次确认"), ("auto", "自动：写入放行、命令仍问"), ("yolo", "放开：不再询问")):
            tk.Radiobutton(r, text=txt, value=val, variable=self.perm_var, bg=theme.PANEL, fg=theme.TEXT, selectcolor=theme.PANEL2, activebackground=theme.PANEL, font=theme.FONTS["small"], anchor="w").pack(anchor="w")
        theme.label(p, "权限模式", "small", fg=theme.SUB).grid(row=9, column=0, sticky="nw", pady=theme.px(6), padx=(0, theme.px(8)))
        self.plan_v = check(p, "计划模式：只读，先出方案再动手", 10, self.cfg.get("plan_mode"))
        self.shell_v = check(p, "允许执行命令", 11, self.cfg.get("allow_shell"))
        self.write_v = check(p, "允许写文件", 12, self.cfg.get("allow_write"))
        self.failover_v = check(p, "主线挂了自动换到备用线路继续", 13, self.cfg.get("auto_failover"))
        self.resume_v = check(p, "切回会话时自动续跑未完成任务（默认关，避免意外动手）", 15, self.cfg.get("task_auto_resume"))
        theme.label(p, "工作目录（AI 默认在这下面干活，AGENTS.md 会自动带上）", "small", fg=theme.SUB).grid(row=14, column=0, sticky="w", pady=theme.px(4))
        dirrow = theme.frame(p)
        dirrow.grid(row=14, column=1, sticky="we", pady=theme.px(4))
        self.workdir_e = theme.entry(dirrow, width=28)
        self.workdir_e.insert(0, self.cfg.get("workdir") or "")
        self.workdir_e.pack(side="left", fill="x", expand=True, ipady=theme.px(2))
        theme.button(dirrow, "选", self.pick_workdir, small=True).pack(side="left", padx=theme.px(4))
        theme.button(dirrow, "规则", self.edit_rules, small=True).pack(side="left")
        theme.label(p, "MCP 外接服务（接社区现成工具，JSON 数组：name/command/args/env）", "small", fg=theme.SUB).grid(row=16, column=0, sticky="w", pady=theme.px(4))
        mrow = theme.frame(p)
        mrow.grid(row=16, column=1, sticky="we", pady=theme.px(4))
        self.mcp_note = theme.label(mrow, "已配置 %d 台" % len(self.cfg.get("mcp_servers") or []), "tiny", fg=theme.DIM)
        self.mcp_note.pack(side="left")
        theme.button(mrow, "编辑", self.edit_mcp, small=True).pack(side="right")
        ver = self.cfg.get("verify") or {}
        self.verify_e = field(p, "校验命令（多条用 ; 分隔，AI 改完代码可自动跑）", 18, "; ".join(ver.get("commands") or []), width=46)
        self.verify_auto = check(p, "改完文件自动跑上面的校验命令", 19, ver.get("auto"))
        self.verify_detect = check(p, "没有配置命令时自动识别项目并选择测试/检查命令", 20, ver.get("detect", True))
        self.verify_rounds = field(p, "自动校验最多连续失败轮数（到上限停止，避免死循环）", 21, ver.get("max_rounds", 3), width=8)
        theme.label(p, "失败会退避重试；429 等更久。上下文超预算会先把旧对话压成摘要。改完点保存。", "tiny", fg=theme.DIM).grid(row=22, column=0, columnspan=2, sticky="w", pady=theme.px(6))

    def build_env(self):
        outer = self.tab_env
        outer.columnconfigure(0, weight=1)
        outer.rowconfigure(0, weight=1)
        canvas = tk.Canvas(outer, bg=theme.PANEL, highlightthickness=0)
        bar = ttk.Scrollbar(outer, orient="vertical", command=canvas.yview)
        canvas.configure(yscrollcommand=bar.set)
        canvas.grid(row=0, column=0, sticky="nsew")
        bar.grid(row=0, column=1, sticky="ns")
        p = theme.frame(canvas)
        win = canvas.create_window((0, 0), window=p, anchor="nw")
        p.columnconfigure(0, weight=1)
        p.bind("<Configure>", lambda e: canvas.configure(scrollregion=canvas.bbox("all")))
        canvas.bind("<Configure>", lambda e: canvas.itemconfigure(win, width=e.width))
        self._env_canvas = canvas
        self.bind("<MouseWheel>", self._wheel_env, add="+")
        head = theme.frame(p)
        head.grid(row=0, column=0, sticky="we", padx=theme.px(10), pady=(theme.px(10), theme.px(6)))
        head.columnconfigure(0, weight=1)
        theme.label(head, "软件自己用打包运行时，不需要装 Python。这里安装的是给项目、脚本和 AI 执行任务用的 Python / Node.js / Git / Go / Java，以及可选的 Maven / Gradle 构建工具；Python 默认用户级静默安装，Node / Git / Go / Java 为便携版，都不要求管理员。", "small", fg=theme.SUB, wraplength=theme.px(540), justify="left").grid(row=0, column=0, sticky="w")
        self.boot_btn = theme.button(head, "一键补齐缺失", self.bootstrap_env, kind="primary", small=True)
        self.boot_btn.grid(row=0, column=1, sticky="e", padx=(theme.px(8), 0))
        self.boot_cancel_btn = theme.button(head, "停止补齐", self.cancel_bootstrap, small=True)
        self.boot_cancel_btn.grid(row=0, column=2, sticky="e", padx=(theme.px(6), 0))
        self.boot_cancel_btn.configure(state="disabled")
        self.py_out = theme.text_widget(p, height=8, mono=True)
        self.py_out.grid(row=1, column=0, sticky="nsew", padx=theme.px(10))
        p.rowconfigure(1, weight=1)
        row = theme.frame(p)
        row.grid(row=2, column=0, sticky="we", padx=theme.px(10), pady=theme.px(8))
        theme.button(row, "重新检测", self.refresh_python, small=True).pack(side="left")
        theme.button(row, "打开安装目录", self.open_python_dir, small=True).pack(side="left", padx=theme.px(6))
        self.py_state = theme.label(row, "准备就绪", "tiny", fg=theme.DIM)
        self.py_state.pack(side="left", padx=theme.px(10))
        pick = theme.frame(p)
        pick.grid(row=3, column=0, sticky="we", padx=theme.px(10), pady=(0, theme.px(6)))
        theme.label(pick, "版本", "small", fg=theme.SUB).pack(side="left")
        self.py_ver = ttk.Combobox(pick, width=14, values=list(pythonenv.FALLBACK))
        self.py_ver.set("3.14")
        self.py_ver.pack(side="left", padx=theme.px(6))
        theme.button(pick, "安装选中版本", self.install_python, kind="primary", small=True).pack(side="left")
        self.py_cancel_btn = theme.button(pick, "取消安装", self.cancel_python, small=True)
        self.py_cancel_btn.pack(side="left", padx=theme.px(6))
        self.py_cancel_btn.configure(state="disabled")
        theme.button(pick, "刷新可用版本", self.refresh_python, small=True).pack(side="left", padx=theme.px(6))
        self.py_bar = ttk.Progressbar(p, mode="determinate", maximum=100)
        self.py_bar.grid(row=4, column=0, sticky="we", padx=theme.px(10), pady=(0, theme.px(8)))
        self.py_detail = theme.label(p, "", "tiny", fg=theme.DIM, wraplength=theme.px(760), justify="left")
        self.py_detail.grid(row=5, column=0, sticky="w", padx=theme.px(10), pady=(0, theme.px(8)))
        theme.label(p, "Node.js 运行时（给 MCP 的 npx、前端项目和 JS 脚本用；便携版，不要求管理员）", "small", fg=theme.SUB, wraplength=theme.px(760), justify="left").grid(row=6, column=0, sticky="w", padx=theme.px(10), pady=(theme.px(6), theme.px(4)))
        self.node_out = theme.text_widget(p, height=4, mono=True)
        self.node_out.grid(row=7, column=0, sticky="nsew", padx=theme.px(10))
        nrow = theme.frame(p)
        nrow.grid(row=8, column=0, sticky="we", padx=theme.px(10), pady=theme.px(6))
        theme.button(nrow, "重新检测", self.refresh_node, small=True).pack(side="left")
        theme.button(nrow, "打开运行时目录", self.open_node_dir, small=True).pack(side="left", padx=theme.px(6))
        self.node_state = theme.label(nrow, "准备就绪", "tiny", fg=theme.DIM)
        self.node_state.pack(side="left", padx=theme.px(10))
        npick = theme.frame(p)
        npick.grid(row=9, column=0, sticky="we", padx=theme.px(10), pady=(0, theme.px(6)))
        theme.label(npick, "版本", "small", fg=theme.SUB).pack(side="left")
        self.node_ver = ttk.Combobox(npick, width=14, values=list(nodeenv.FALLBACK))
        self.node_ver.set(nodeenv.FALLBACK[0])
        self.node_ver.pack(side="left", padx=theme.px(6))
        theme.button(npick, "安装选中版本", self.install_node, kind="primary", small=True).pack(side="left")
        self.node_cancel_btn = theme.button(npick, "取消安装", self.cancel_node, small=True)
        self.node_cancel_btn.pack(side="left", padx=theme.px(6))
        self.node_cancel_btn.configure(state="disabled")
        theme.button(npick, "刷新可用版本", self.refresh_node, small=True).pack(side="left", padx=theme.px(6))
        self.node_bar = ttk.Progressbar(p, mode="determinate", maximum=100)
        self.node_bar.grid(row=10, column=0, sticky="we", padx=theme.px(10), pady=(0, theme.px(8)))
        self.node_detail = theme.label(p, "", "tiny", fg=theme.DIM, wraplength=theme.px(760), justify="left")
        self.node_detail.grid(row=11, column=0, sticky="w", padx=theme.px(10), pady=(0, theme.px(8)))
        self.git_line = theme.label(p, "Git：检查中…", "tiny", fg=theme.DIM, wraplength=theme.px(760), justify="left")
        self.git_line.grid(row=12, column=0, sticky="w", padx=theme.px(10), pady=(0, theme.px(8)))
        self.go_line = theme.label(p, "Go：检查中…", "tiny", fg=theme.DIM, wraplength=theme.px(760), justify="left")
        self.go_line.grid(row=13, column=0, sticky="w", padx=theme.px(10), pady=(0, theme.px(8)))
        jrow = theme.frame(p)
        jrow.grid(row=14, column=0, sticky="we", padx=theme.px(10), pady=(0, theme.px(8)))
        self.java_line = theme.label(jrow, "Java：检查中…", "tiny", fg=theme.DIM, wraplength=theme.px(330), justify="left")
        self.java_line.pack(side="left", fill="x", expand=True)
        self.java_ver = ttk.Combobox(jrow, width=7, values=("21", "17", "25"))
        self.java_ver.set("21")
        self.java_ver.pack(side="left", padx=theme.px(6))
        self.java_install_btn = theme.button(jrow, "安装 JDK", self.install_java, kind="primary", small=True)
        self.java_install_btn.pack(side="left")
        self.java_cancel_btn = theme.button(jrow, "取消", self.cancel_java, small=True)
        self.java_cancel_btn.pack(side="left", padx=theme.px(4))
        self.java_cancel_btn.configure(state="disabled")
        brow = theme.frame(p)
        brow.grid(row=15, column=0, sticky="we", padx=theme.px(10), pady=(0, theme.px(8)))
        self.build_line = theme.label(brow, "构建工具：检查中…", "tiny", fg=theme.DIM, wraplength=theme.px(250), justify="left")
        self.build_line.pack(side="left", fill="x", expand=True)
        self.maven_install_btn = theme.button(brow, "安装 Maven", lambda: self.install_build("maven"), kind="primary", small=True)
        self.maven_install_btn.pack(side="left", padx=theme.px(4))
        self.gradle_install_btn = theme.button(brow, "安装 Gradle", lambda: self.install_build("gradle"), kind="primary", small=True)
        self.gradle_install_btn.pack(side="left", padx=theme.px(4))
        self.build_cancel_btn = theme.button(brow, "取消", self.cancel_build, small=True)
        self.build_cancel_btn.pack(side="left", padx=theme.px(4))
        self.build_cancel_btn.configure(state="disabled")
        self.build_bar = ttk.Progressbar(p, mode="determinate", maximum=100)
        self.build_bar.grid(row=16, column=0, sticky="we", padx=theme.px(10), pady=(0, theme.px(8)))
        self.build_cancel = threading.Event()
        self.build_busy = False
        self.java_cancel = threading.Event()
        self.java_busy = False
        self.py_cancel = threading.Event()
        self.py_busy = False
        self.node_cancel = threading.Event()
        self.node_busy = False
        self.boot_cancel = threading.Event()
        self.boot_busy = False
        self.refresh_python()
        self.refresh_node()
        self.refresh_git()
        self.refresh_go()
        self.refresh_java()
        self.refresh_build()

    def _wheel_env(self, event):
        canvas = getattr(self, "_env_canvas", None)
        try:
            if canvas is not None and self.nb.select() == str(self.tab_env):
                canvas.yview_scroll(int(-1 * (event.delta / 120)), "units")
        except Exception:
            pass
        return None

    def bootstrap_env(self):
        if self.boot_busy:
            self.app.toast("已经有运行环境补齐任务在跑")
            return
        if self.py_busy or self.node_busy or self.java_busy or self.build_busy:
            self.app.toast("先等当前运行时安装结束")
            return
        if not messagebox.askyesno("补齐运行环境", "会依次安装当前缺失的 Python、Node.js、Git、Go、Java：只装缺的，已就绪的不动。需要联网，下载和安装可能要几分钟。继续？", parent=self):
            return
        self.boot_busy = True
        self.boot_cancel.clear()
        self.boot_btn.configure(state="disabled")
        self.boot_cancel_btn.configure(state="normal")
        self.py_bar["value"] = 0
        self.py_detail.configure(text="一键补齐中：先检测 Python / Node.js / Git / Go / Java，再按缺失顺序安装。")

        def work(cancel):
            def progress(stage, pct, text):
                self.ui(lambda: self.bootstrap_progress(stage, pct, text))
            res = {"ok": False, "text": "补齐任务异常结束"}
            try:
                res = appcontrol.env_bootstrap(on_progress=progress, cancel=self.boot_cancel)
            except Exception as e:
                res = {"ok": False, "text": "补齐任务失败：%s" % e}
            finally:
                self.ui(lambda: self.bootstrap_done(res))

        task = self.app.tasks.spawn("env_bootstrap", lambda cancel: work(cancel), exclusive=True)
        if task is None:
            self.boot_busy = False
            self.boot_btn.configure(state="normal")
            self.boot_cancel_btn.configure(state="disabled")
            self.app.toast("已有运行环境任务在跑")

    def cancel_bootstrap(self):
        if not self.boot_busy:
            return
        self.boot_cancel.set()
        self.boot_cancel_btn.configure(state="disabled")
        self.py_detail.configure(text="已发出停止请求；当前下载分块结束后停止，剩余运行时不再安装。")

    def bootstrap_progress(self, stage, pct, text):
        try:
            self.py_bar["value"] = max(0, min(100, int(pct or 0)))
            self.py_state.configure(text=str(text or stage)[:90], fg=theme.ACCENT if stage in ("download", "install", "done") else theme.DIM)
            self.py_detail.configure(text=str(text or "")[:300])
        except Exception:
            pass

    def bootstrap_done(self, res):
        self.boot_busy = False
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        self.boot_btn.configure(state="normal")
        self.boot_cancel_btn.configure(state="disabled")
        text = (res or {}).get("text") or "补齐结束"
        self.py_detail.configure(text=text[:600])
        if (res or {}).get("ok"):
            self.py_bar["value"] = 100
            self.py_state.configure(text="环境已补齐", fg=theme.ACCENT)
            self.app.toast("运行环境补齐完成")
        else:
            self.py_state.configure(text="有运行时未装好", fg=theme.ERR)
            messagebox.showerror("补齐运行环境", text, parent=self)
        self.refresh_python()
        self.refresh_node()
        self.refresh_git()
        self.refresh_go()
        self.refresh_java()
        self.refresh_build()

    def refresh_git(self):
        try:
            self.git_line.configure(text="Git：检查中…", fg=theme.DIM)
        except Exception:
            return
        def work(cancel):
            try:
                rows = gitenv.installed()
                self.app.q.put(("settings_git", {"win": self, "rows": rows}))
            except Exception as e:
                self.app.q.put(("settings_git", {"win": self, "err": str(e)[:160]}))
        self.app.tasks.spawn("settings_git:%d" % id(self), work, exclusive=True)

    def show_git(self, rows=None, err=""):
        if err:
            self.git_line.configure(text="Git：检查失败 %s" % err, fg=theme.ERR)
            return
        rows = rows or []
        if rows:
            text = "Git：%d 个 · %s · %s；便携 Git 在右栏「组件」安装/删除" % (len(rows), rows[0].get("version"), rows[0].get("source"))
            self.git_line.configure(text=text, fg=theme.ACCENT)
        elif os.name == "nt":
            self.git_line.configure(text="Git：未安装；右栏「组件」可一键安装便携 MinGit，不需要管理员", fg=theme.WARN)
        else:
            self.git_line.configure(text="Git：未检测到；当前系统请用系统包管理器安装", fg=theme.DIM)

    def refresh_go(self):
        if getattr(self, "go_busy", False):
            return
        try:
            self.go_line.configure(text="Go：检查中…", fg=theme.DIM)
        except Exception:
            return
        def work(cancel):
            try:
                rows = goenv.installed()
                self.app.q.put(("settings_go", {"win": self, "rows": rows}))
            except Exception as e:
                self.app.q.put(("settings_go", {"win": self, "err": str(e)[:160]}))
        self.app.tasks.spawn("settings_go:%d" % id(self), work, exclusive=True)

    def show_go(self, rows=None, err=""):
        if err:
            self.go_line.configure(text="Go：检查失败 %s" % err, fg=theme.ERR)
            return
        rows = rows or []
        if rows:
            text = "Go：%d 个 · %s · %s；可用 go_install 或顶部一键补齐" % (len(rows), rows[0].get("version"), rows[0].get("source"))
            self.go_line.configure(text=text, fg=theme.ACCENT)
        elif os.name == "nt":
            self.go_line.configure(text="Go：未安装；顶部「一键补齐缺失」会补 Go，AI 也可用 go_install()", fg=theme.WARN)
        else:
            self.go_line.configure(text="Go：未检测到；当前系统请用系统包管理器安装", fg=theme.DIM)

    def refresh_java(self):
        if getattr(self, "java_busy", False):
            return
        try:
            self.java_line.configure(text="Java：检查中…", fg=theme.DIM)
        except Exception:
            return
        def work(cancel):
            try:
                rows = javaenv.installed()
                self.app.q.put(("settings_java", {"win": self, "rows": rows}))
            except Exception as e:
                self.app.q.put(("settings_java", {"win": self, "err": str(e)[:160]}))
        self.app.tasks.spawn("settings_java:%d" % id(self), work, exclusive=True)

    def show_java(self, rows=None, err=""):
        if err:
            self.java_line.configure(text="Java：检查失败 %s" % err, fg=theme.ERR)
            return
        rows = rows or []
        if rows:
            text = "Java：%d 个 · %s · %s" % (len(rows), rows[0].get("version"), rows[0].get("source"))
            self.java_line.configure(text=text, fg=theme.ACCENT)
        elif os.name == "nt":
            self.java_line.configure(text="Java：未安装；JDK 便携版约 140~205MB，装到数据目录，不需要管理员", fg=theme.WARN)
        else:
            self.java_line.configure(text="Java：未检测到；当前系统请用系统包管理器安装", fg=theme.DIM)

    def install_java(self):
        version = (self.java_ver.get() or "").strip() or "21"
        if self.java_busy:
            self.app.toast("已经有 Java 安装任务在跑")
            return
        if self.boot_busy or self.py_busy or self.node_busy or self.build_busy:
            self.app.toast("先等当前运行时安装结束")
            return
        if not messagebox.askyesno("安装 JDK", "将下载 JDK %s 便携版到数据目录，不需要管理员，也不会改系统 PATH。安装包约 140~205MB，完成后 Maven / Gradle / Java 项目可直接用。继续？" % version, parent=self):
            return
        self.java_busy = True
        self.java_cancel.clear()
        try:
            self.java_cancel_btn.configure(state="normal")
            self.java_install_btn.configure(state="disabled")
        except Exception:
            pass
        self.java_line.configure(text="Java：准备下载 JDK %s…" % version, fg=theme.ACCENT)

        def work(cancel):
            def progress(stage, pct, text):
                self.ui(lambda: self.java_progress(stage, pct, text))
            res = {"ok": False, "text": "安装任务异常结束"}
            try:
                res = javaenv.install(version, on_progress=progress, cancel=self.java_cancel)
            except Exception as e:
                res = {"ok": False, "text": "安装任务失败：%s" % e}
            finally:
                self.ui(lambda: self.java_done(res))

        task = self.app.tasks.spawn("java_install", lambda cancel: work(cancel), exclusive=True)
        if task is None:
            self.java_busy = False
            self.java_cancel_btn.configure(state="disabled")
            self.java_install_btn.configure(state="normal")
            self.app.toast("已有 Java 安装任务在跑")

    def java_progress(self, stage, pct, text):
        try:
            self.java_line.configure(text="Java：%s · %s%%" % (str(text or stage)[:80], int(pct or 0)), fg=theme.ACCENT if stage in ("download", "install", "done") else theme.DIM)
        except Exception:
            pass

    def cancel_java(self):
        if not self.java_busy:
            return
        self.java_cancel.set()
        self.java_cancel_btn.configure(state="disabled")
        self.java_line.configure(text="Java：已发出取消请求；当前下载分块结束后停止", fg=theme.DIM)

    def java_done(self, res):
        self.java_busy = False
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            self.java_cancel_btn.configure(state="disabled")
            self.java_install_btn.configure(state="normal")
        except Exception:
            pass
        text = (res or {}).get("text") or "安装结束"
        if (res or {}).get("ok"):
            self.java_line.configure(text=text[:160], fg=theme.ACCENT)
            self.app.toast(text[:120])
        elif "已取消" in text:
            self.java_line.configure(text="Java：已取消安装", fg=theme.DIM)
        else:
            self.java_line.configure(text=text[:160], fg=theme.ERR)
            messagebox.showerror("Java 安装", text, parent=self)
        self.refresh_java()

    def refresh_build(self):
        if getattr(self, "build_busy", False):
            return
        try:
            self.build_line.configure(text="构建工具：检查中…", fg=theme.DIM)
        except Exception:
            return

        def work(cancel):
            try:
                data = {"maven": buildtools.installed("maven"), "gradle": buildtools.installed("gradle")}
                self.app.q.put(("settings_build", {"win": self, "data": data}))
            except Exception as e:
                self.app.q.put(("settings_build", {"win": self, "err": str(e)[:160]}))
        self.app.tasks.spawn("settings_build:%d" % id(self), work, exclusive=True)

    def show_build(self, data=None, err=""):
        if err:
            self.build_line.configure(text="构建工具：检查失败 %s" % err, fg=theme.ERR)
            return
        data = data or {}
        maven = data.get("maven") or []
        gradle = data.get("gradle") or []
        parts = []
        if maven:
            parts.append("Maven %s" % maven[0].get("version"))
        else:
            parts.append("Maven 未安装")
        if gradle:
            parts.append("Gradle %s" % gradle[0].get("version"))
        else:
            parts.append("Gradle 未安装")
        text = "构建工具 · " + " · ".join(parts)
        if maven or gradle:
            self.build_line.configure(text=text, fg=theme.ACCENT)
        elif os.name == "nt":
            self.build_line.configure(text=text + "；需要时点右侧安装，依赖 JDK", fg=theme.WARN)
        else:
            self.build_line.configure(text=text + "；当前系统请用系统包管理器", fg=theme.DIM)

    def install_build(self, kind):
        label = "Maven" if kind == "maven" else "Gradle"
        version = buildtools.MAVEN_FALLBACK[0] if kind == "maven" else buildtools.GRADLE_FALLBACK[0]["version"]
        if self.build_busy:
            self.app.toast("已经有构建工具安装任务在跑")
            return
        if self.boot_busy or self.py_busy or self.node_busy or self.java_busy:
            self.app.toast("先等当前运行时安装结束")
            return
        size = "约 9MB" if kind == "maven" else "约 135MB"
        if not messagebox.askyesno("安装 " + label, "将把 %s %s 便携版装到数据目录（%s），需要 JDK，不需要管理员，也不会改系统 PATH。继续？" % (label, version, size), parent=self):
            return
        self.build_busy = True
        self.build_cancel.clear()
        try:
            self.maven_install_btn.configure(state="disabled")
            self.gradle_install_btn.configure(state="disabled")
            self.build_cancel_btn.configure(state="normal")
        except Exception:
            pass
        self.build_line.configure(text="构建工具：准备下载 %s %s…" % (label, version), fg=theme.ACCENT)
        self.build_bar["value"] = 0

        def work(cancel):
            def progress(stage, pct, text):
                self.ui(lambda: self.build_progress(stage, pct, text))
            res = {"ok": False, "text": "安装任务异常结束"}
            try:
                res = buildtools.install(kind, version, on_progress=progress, cancel=self.build_cancel)
            except Exception as e:
                res = {"ok": False, "text": "安装任务失败：%s" % e}
            finally:
                self.ui(lambda: self.build_done(res, kind))

        task = self.app.tasks.spawn("build_install", lambda cancel: work(cancel), exclusive=True)
        if task is None:
            self.build_busy = False
            self.build_cancel_btn.configure(state="disabled")
            self.maven_install_btn.configure(state="normal")
            self.gradle_install_btn.configure(state="normal")
            self.app.toast("已有构建工具任务在跑")

    def build_progress(self, stage, pct, text):
        try:
            self.build_bar["value"] = max(0, min(100, int(pct or 0)))
            self.build_line.configure(text="构建工具：%s · %s%%" % (str(text or stage)[:80], int(pct or 0)), fg=theme.ACCENT if stage in ("download", "install", "done") else theme.DIM)
        except Exception:
            pass

    def cancel_build(self):
        if not self.build_busy:
            return
        self.build_cancel.set()
        self.build_cancel_btn.configure(state="disabled")
        self.build_line.configure(text="构建工具：已发出取消请求；当前下载分块结束后停止", fg=theme.DIM)

    def build_done(self, res, kind=""):
        self.build_busy = False
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            self.build_cancel_btn.configure(state="disabled")
            self.maven_install_btn.configure(state="normal")
            self.gradle_install_btn.configure(state="normal")
        except Exception:
            pass
        text = (res or {}).get("text") or "安装结束"
        if (res or {}).get("ok"):
            self.build_line.configure(text=text[:160], fg=theme.ACCENT)
            self.app.toast(text[:120])
        elif "已取消" in text:
            self.build_line.configure(text="构建工具：已取消安装", fg=theme.DIM)
        else:
            self.build_line.configure(text=text[:160], fg=theme.ERR)
            messagebox.showerror("构建工具安装", text, parent=self)
        self.refresh_build()

    def refresh_node(self):
        if getattr(self, "node_busy", False):
            return
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            self.node_out.configure(state="normal")
            self.node_out.delete("1.0", "end")
            self.node_out.insert("1.0", "检测中…")
            self.node_out.configure(state="disabled")
        except Exception:
            pass
        self.node_progress("detect", 0, "正在检测本机 Node.js 和可用 LTS 版本")

        def work():
            rows = nodeenv.installed()
            versions = nodeenv.latest_versions(16)
            self.ui(lambda: self.show_node(rows, versions))

        self.app.tasks.spawn("node_env", lambda cancel: work(), exclusive=True)

    def show_node(self, rows, versions):
        try:
            self.node_out.configure(state="normal")
            self.node_out.delete("1.0", "end")
            self.node_out.insert("1.0", nodeenv.brief(rows))
            self.node_out.configure(state="disabled")
        except Exception:
            pass
        try:
            old = self.node_ver.get().strip()
            vals = versions or list(nodeenv.FALLBACK)
            self.node_ver.configure(values=vals)
            if old not in vals:
                self.node_ver.set(vals[0] if vals else nodeenv.FALLBACK[0])
        except Exception:
            pass
        self.node_progress("detect", 100, "已检测到 %d 个 Node.js，共 %d 个 LTS 版本" % (len(rows), len(versions)))

    def node_progress(self, stage, pct, text):
        try:
            self.node_bar["value"] = max(0, min(100, int(pct or 0)))
            self.node_state.configure(text=str(text or stage)[:90], fg=theme.ACCENT if stage in ("download", "install", "done") else theme.DIM)
        except Exception:
            pass

    def install_node(self):
        version = (self.node_ver.get() or "").strip()
        if not version:
            messagebox.showinfo("选择版本", "先选一个 Node.js LTS 版本；也可以直接输入 22 或 22.20.0。", parent=self)
            return
        if self.node_busy:
            self.app.toast("已经有 Node 安装任务在跑")
            return
        if not messagebox.askyesno("安装 Node.js", "将下载 Node.js %s 便携版到数据目录，不需要管理员，也不会改系统 PATH。安装期间可以继续用软件，完成后 MCP 的 npx 可直接用。继续？" % version, parent=self):
            return
        self.node_busy = True
        self.node_cancel.clear()
        try:
            self.node_cancel_btn.configure(state="normal")
        except Exception:
            pass
        self.node_progress("download", 0, "准备下载 Node.js %s" % version)
        self.node_detail.configure(text="正在下载 Node.js 压缩包；下载完成后解压到数据目录。可以点「取消安装」中止。")

        def work(cancel):
            def progress(stage, pct, text):
                self.ui(lambda: self.node_progress(stage, pct, text))
            res = {"ok": False, "text": "安装任务异常结束"}
            try:
                res = nodeenv.install(version, on_progress=progress, cancel=self.node_cancel)
            except Exception as e:
                res = {"ok": False, "text": "安装任务失败：%s" % e}
            finally:
                self.ui(lambda: self.node_done(res))

        task = self.app.tasks.spawn("node_install", lambda cancel: work(cancel), exclusive=True)
        if task is None:
            self.node_busy = False
            self.node_cancel_btn.configure(state="disabled")
            self.app.toast("已有 Node 安装任务在跑")

    def cancel_node(self):
        if not self.node_busy:
            return
        self.node_cancel.set()
        self.node_progress("cancel", 0, "正在取消安装任务")
        self.node_detail.configure(text="已发出取消请求；下载会在当前分块结束后停下。")

    def node_done(self, res):
        self.node_busy = False
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            self.node_cancel_btn.configure(state="disabled")
        except Exception:
            pass
        text = (res or {}).get("text") or "安装结束"
        self.node_detail.configure(text=text)
        if (res or {}).get("ok"):
            self.node_progress("done", 100, text)
            self.app.toast(text[:120])
        elif "已取消" in text:
            self.node_progress("cancelled", 0, "已取消安装")
        else:
            self.node_progress("done", 100, text)
            messagebox.showerror("Node.js 安装", text, parent=self)
        self.refresh_node()

    def open_node_dir(self):
        base = nodeenv.RUNTIME
        try:
            if os.path.isdir(base):
                if os.name == "nt":
                    os.startfile(base)
                else:
                    import subprocess
                    subprocess.Popen(["xdg-open", base], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            else:
                messagebox.showinfo("运行时目录", "还没有便携 Node 运行时：%s" % base, parent=self)
        except Exception as e:
            messagebox.showinfo("运行时目录", "%s\n%s" % (base, e), parent=self)

    def refresh_python(self):
        if getattr(self, "py_busy", False):
            return
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            self.py_out.configure(state="normal")
            self.py_out.delete("1.0", "end")
            self.py_out.insert("1.0", "检测中…")
            self.py_out.configure(state="disabled")
        except Exception:
            pass
        self.python_progress("detect", 0, "正在检测本机 Python 和可用版本")

        def work():
            rows = pythonenv.installed()
            versions = pythonenv.latest_versions(16)
            self.ui(lambda: self.show_python(rows, versions))

        self.app.tasks.spawn("python_env", lambda cancel: work(), exclusive=True)

    def show_python(self, rows, versions):
        try:
            self.py_out.configure(state="normal")
            self.py_out.delete("1.0", "end")
            self.py_out.insert("1.0", pythonenv.brief(rows))
            self.py_out.configure(state="disabled")
        except Exception:
            pass
        try:
            old = self.py_ver.get().strip()
            self.py_ver.configure(values=versions or list(pythonenv.FALLBACK))
            if old not in (versions or []):
                self.py_ver.set((versions or list(pythonenv.FALLBACK))[0] if versions else "3.14")
        except Exception:
            pass
        self.python_progress("detect", 100, "已检测到 %d 个 Python，共 %d 个可安装版本" % (len(rows), len(versions)))

    def python_progress(self, stage, pct, text):
        try:
            self.py_bar["value"] = max(0, min(100, int(pct or 0)))
            self.py_state.configure(text=str(text or stage)[:90], fg=theme.ACCENT if stage in ("download", "install", "done") else theme.DIM)
        except Exception:
            pass

    def install_python(self):
        version = (self.py_ver.get() or "").strip()
        if not version:
            messagebox.showinfo("选择版本", "先选一个 Python 版本；也可以直接输入 3.13 或 3.13.9。", parent=self)
            return
        if not pythonenv.valid_version(version):
            messagebox.showinfo("版本格式", "版本要写成 3.13 或 3.13.9，例如 3.14 / 3.13.9。", parent=self)
            return
        if self.py_busy:
            self.app.toast("已经有 Python 安装任务在跑")
            return
        if not messagebox.askyesno("安装 Python", "将下载并静默安装 Python %s（当前用户，不需要管理员）。安装期间可以继续用软件，完成后再刷新。继续？" % version, parent=self):
            return
        self.py_busy = True
        self.py_cancel.clear()
        try:
            self.py_cancel_btn.configure(state="normal")
        except Exception:
            pass
        self.python_progress("download", 0, "准备下载 Python %s" % version)
        self.py_detail.configure(text="正在下载安装包，网络慢时会久一点；下载完成后会自动静默安装。可以点「取消安装」中止。")

        def work(cancel):
            def progress(stage, pct, text):
                self.ui(lambda: self.python_progress(stage, pct, text))
            res = {"ok": False, "text": "安装任务异常结束"}
            try:
                res = pythonenv.install(version, on_progress=progress, cancel=self.py_cancel)
            except Exception as e:
                res = {"ok": False, "text": "安装任务失败：%s" % e}
            finally:
                self.ui(lambda: self.python_done(res))

        task = self.app.tasks.spawn("python_install", lambda cancel: work(cancel), exclusive=True)
        if task is None:
            self.py_busy = False
            self.py_cancel_btn.configure(state="disabled")
            self.app.toast("已有 Python 安装任务在跑")

    def cancel_python(self):
        if not self.py_busy:
            return
        self.py_cancel.set()
        self.python_progress("cancel", 0, "正在取消安装任务")
        self.py_detail.configure(text="已发出取消请求；下载会在当前分块结束后停下，安装器会尝试终止。")

    def python_done(self, res):
        self.py_busy = False
        try:
            if not self.winfo_exists():
                return
        except Exception:
            return
        try:
            self.py_cancel_btn.configure(state="disabled")
        except Exception:
            pass
        text = (res or {}).get("text") or "安装结束"
        self.py_detail.configure(text=text)
        if (res or {}).get("ok"):
            self.python_progress("done", 100, text)
            self.app.toast(text[:120])
        elif "已取消" in text:
            self.python_progress("cancelled", 0, "已取消安装")
        else:
            self.python_progress("done", 100, text)
            messagebox.showerror("Python 安装", text, parent=self)
        self.refresh_python()

    def open_python_dir(self):
        import os as _os
        base = _os.path.join(_os.environ.get("LOCALAPPDATA") or _os.path.expanduser("~"), "Programs", "Python")
        try:
            if _os.path.isdir(base):
                _os.startfile(base)
            else:
                messagebox.showinfo("安装目录", "还没有用户级 Python 目录：%s" % base, parent=self)
        except Exception as e:
            messagebox.showinfo("安装目录", "%s\n%s" % (base, e), parent=self)

    def build_data(self):
        p = self.tab_data
        theme.label(p, "本地数据目录：%s" % ROOT, "small", fg=theme.SUB).pack(anchor="w", padx=theme.px(10), pady=(theme.px(10), theme.px(6)))
        row = theme.frame(p)
        row.pack(anchor="w", padx=theme.px(10))
        theme.button(row, "打开目录", self.open_root, small=True).pack(side="left")
        theme.button(row, "导出记忆", self.export_memory, small=True).pack(side="left", padx=theme.px(8))
        theme.button(row, "清空记忆", self.clear_memory, small=True, kind="danger").pack(side="left")
        theme.label(p, "记忆在本地 memory.json，网页那侧的会话摘要会一起注入提示词。", "tiny", fg=theme.DIM).pack(anchor="w", padx=theme.px(10), pady=theme.px(10))

    def edit_mcp(self):
        import json as _json
        top = tk.Toplevel(self)
        top.title("MCP 外接服务")
        top.configure(bg=theme.PANEL)
        top.transient(self)
        top.geometry("%dx%d" % (theme.px(720), theme.px(460)))
        theme.label(top, "每台一行对象，例：", "small", fg=theme.SUB, bg=theme.PANEL).pack(anchor="w", padx=theme.px(12), pady=(theme.px(10), 0))
        theme.label(top, '[{"name":"fs","command":"npx","args":["-y","@modelcontextprotocol/server-filesystem","D:\\work"],"env":{}}]', "tiny", fg=theme.DIM, bg=theme.PANEL).pack(anchor="w", padx=theme.px(12))
        box = tk.Text(top, bg=theme.PANEL2, fg=theme.TEXT, insertbackground=theme.TEXT, relief="flat", font=theme.FONTS["mono"], wrap="word")
        box.pack(fill="both", expand=True, padx=theme.px(12), pady=theme.px(8))
        box.insert("1.0", _json.dumps(self.cfg.get("mcp_servers") or [], ensure_ascii=False, indent=2))
        def save_it():
            try:
                data = _json.loads(box.get("1.0", "end").strip() or "[]")
                if not isinstance(data, list):
                    raise ValueError("最外层要是数组")
                clean = []
                for it in data:
                    if isinstance(it, dict) and it.get("name") and it.get("command"):
                        clean.append({"name": str(it["name"]), "command": str(it["command"]), "args": [str(a) for a in (it.get("args") or [])], "env": it.get("env") or {}, "enabled": it.get("enabled", True)})
                self.cfg.set("mcp_servers", clean)
                self.cfg.save()
                self.mcp_note.configure(text="已配置 %d 台" % len(clean))
                top.destroy()
            except Exception as e:
                from tkinter import messagebox
                messagebox.showerror("格式不对", str(e), parent=top)
        brow = theme.frame(top, bg=theme.PANEL)
        brow.pack(fill="x", padx=theme.px(12), pady=(0, theme.px(10)))
        theme.button(brow, "保存", save_it, small=True).pack(side="right")
        theme.button(brow, "取消", top.destroy, small=True).pack(side="right", padx=theme.px(8))

    def pick_workdir(self):
        from tkinter import filedialog
        p = filedialog.askdirectory(title="选一个工作目录")
        if p:
            self.workdir_e.delete(0, "end")
            self.workdir_e.insert(0, p)

    def edit_rules(self):
        from core import project
        p = project.ensure_global(self.cfg)
        try:
            os.startfile(p)
        except Exception:
            try:
                import subprocess
                subprocess.Popen(["notepad", p])
            except Exception as e:
                messagebox.showinfo("规则文件", "规则文件在：\n%s\n\n%s" % (p, e), parent=self)

    def open_root(self):
        try:
            os.startfile(ROOT)
        except Exception:
            pass

    def export_memory(self):
        from tkinter import filedialog
        p = filedialog.asksaveasfilename(defaultextension=".json", filetypes=[("JSON", "*.json")])
        if p:
            MEM.export(p)
            messagebox.showinfo("完成", "已导出到 " + p, parent=self)

    def clear_memory(self):
        if messagebox.askyesno("确认", "清空全部本地记忆？", parent=self):
            MEM.clear()
            self.app.refresh_memory()

    def collect(self):
        c = self.cfg
        c.set("provider", self.pvar.get())
        c.set("model", self.model_e.get().strip())
        try:
            c.set("temperature", float(self.temp_e.get() or 0.6))
        except Exception:
            c.set("temperature", 0.6)
        try:
            c.set("max_tokens", int(self.max_e.get() or 1400))
        except Exception:
            c.set("max_tokens", 1400)
        c.set("stream", bool(self.stream_v.get()))
        custom = c.sub("custom")
        custom["base_url"] = self.base_e.get().strip()
        custom["key"] = self.key_e.get().strip()
        custom["model"] = self.cmodel_e.get().strip()
        spec = c.sub("inject")
        spec["name"] = self.i_name.get().strip()
        spec["base_url"] = self.i_base.get().strip()
        spec["chat_path"] = self.i_path.get().strip()
        spec["method"] = self.i_method.get().strip() or "POST"
        spec["stream_mode"] = self.i_mode.get().strip() or "sse"
        spec["text_path"] = self.i_tpath.get().strip()
        spec["final_text_path"] = self.i_fpath.get().strip()
        try:
            spec["headers"] = json.loads(self.i_headers.get("1.0", "end").strip() or "{}")
        except Exception:
            spec["headers"] = {"Content-Type": "application/json"}
        spec["body_template"] = self.i_body.get("1.0", "end").strip()
        spec["cookie"] = self.i_cookie.get().strip()
        for key, e, cast, dflt in (("max_steps", self.steps_e, int, 8), ("max_input_chars", self.inchars_e, int, 24000), ("max_history", self.hist_e, int, 30), ("retries", self.retry_e, int, 2), ("min_interval", self.interval_e, float, 0.0), ("timeout_connect", self.tc_e, float, 15.0), ("timeout_read", self.tr_e, float, 180.0)):
            try:
                c.set(key, cast(e.get()))
            except Exception:
                c.set(key, dflt)
        c.set("proxy", self.proxy_e.get().strip())
        mode = self.perm_var.get() if hasattr(self, "perm_var") else "strict"
        c.set("approve_mode", mode)
        c.set("auto_approve", mode == "yolo")
        c.set("plan_mode", bool(self.plan_v.get()))
        c.set("workdir", self.workdir_e.get().strip() if hasattr(self, "workdir_e") else c.get("workdir") or "")
        if hasattr(self, "ctx_e"):
            c.set("context_budget", self.ctx_e.get().strip() or c.get("context_budget"))
        if hasattr(self, "failover_v"):
            c.set("auto_failover", bool(self.failover_v.get()))
        if hasattr(self, "resume_v"):
            c.set("task_auto_resume", bool(self.resume_v.get()))
        c.set("allow_shell", bool(self.shell_v.get()))
        c.set("allow_write", bool(self.write_v.get()))
        if hasattr(self, "verify_e"):
            raw = self.verify_e.get().strip()
            cmds = [x.strip() for x in raw.split(";") if x.strip()] if raw else []
            try:
                rounds = max(1, min(10, int(self.verify_rounds.get().strip() or 3)))
            except Exception:
                rounds = 3
            c.set("verify", {"commands": cmds, "auto": bool(self.verify_auto.get()), "detect": bool(self.verify_detect.get()), "max_rounds": rounds})

    def save(self):
        self.collect()
        self.cfg.save()
        self.app.on_config_saved()
        self.destroy()

    def reset_engine(self):
        self.pvar.set("nokeep")
        self.model_e.delete(0, "end")
        self.model_e.insert(0, "auto")
        self.on_provider()
        self.write_test("已切回 nokeep 免登录直连，保存后生效")
