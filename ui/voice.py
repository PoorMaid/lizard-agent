import os
import threading
import tkinter as tk

from core import asr, voice
from . import theme


class VoicePanel(tk.Frame):
    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.cfg = app.cfg
        self.svc = voice.bind(self.cfg)
        self.build()
        self.refresh_state()

    def build(self):
        vc = self.cfg.get("voice") or {}
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(10), pady=(theme.px(8), theme.px(2)))
        theme.label(head, "朗读与合成（TTS）", "small", fg=theme.SUB).pack(side="left")
        theme.button(head, "停止朗读", self.stop_speak, small=True).pack(side="right")

        row = theme.frame(self, bg=theme.PANEL2)
        row.pack(fill="x", padx=theme.px(10), pady=theme.px(3))
        self.vv = tk.StringVar(value=self.svc.voice_name())
        theme.label(row, "音色", "small", bg=theme.PANEL2).pack(side="left", padx=(theme.px(6), theme.px(4)))
        self.combo = tk.OptionMenu(row, self.vv, *[k for k, _ in voice.VOICES])
        self.combo.configure(bg=theme.CARD, fg=theme.TEXT, activebackground=theme.PANEL2, activeforeground=theme.TEXT, highlightthickness=0, bd=0, font=theme.FONTS["small"])
        self.combo.pack(side="left")
        theme.label(row, " 语速", "small", bg=theme.PANEL2).pack(side="left")
        self.rate_e = theme.entry(row, width=5)
        self.rate_e.insert(0, str(vc.get("rate") or 0))
        self.rate_e.pack(side="left", padx=theme.px(4))
        theme.label(row, "%  -50~80", "tiny", fg=theme.DIM, bg=theme.PANEL2).pack(side="left")
        self.edge_v = tk.BooleanVar(value=(vc.get("tts") or "edge") != "sapi")
        tk.Checkbutton(row, text="优先 Edge 在线音色（更自然）", variable=self.edge_v, bg=theme.PANEL2, activebackground=theme.PANEL2, selectcolor=theme.CARD, fg=theme.TEXT, font=theme.FONTS["small"], bd=0, highlightthickness=0).pack(side="left", padx=theme.px(10))
        self.auto_v = tk.BooleanVar(value=bool(vc.get("auto_read")))
        tk.Checkbutton(row, text="AI 回答自动朗读", variable=self.auto_v, bg=theme.PANEL2, activebackground=theme.PANEL2, selectcolor=theme.CARD, fg=theme.TEXT, font=theme.FONTS["small"], bd=0, highlightthickness=0).pack(side="left")

        self.tts_text = theme.text_widget(self, height=4)
        self.tts_text.pack(fill="x", padx=theme.px(10), pady=theme.px(4))
        self.tts_text.insert("1.0", "把要念的文字放这里，点试听或生成音频。")
        btns = theme.frame(self)
        btns.pack(fill="x", padx=theme.px(10))
        theme.button(btns, "试听", self.preview, small=True, kind="primary").pack(side="left")
        theme.button(btns, "生成 mp3", self.gen_file, small=True).pack(side="left", padx=theme.px(6))
        theme.button(btns, "打开音频目录", self.open_dir, small=True).pack(side="left")
        self.tts_msg = theme.label(btns, "", "tiny", fg=theme.DIM)
        self.tts_msg.pack(side="left", padx=theme.px(8))

        theme.separator(self).pack(fill="x", padx=theme.px(10), pady=theme.px(6))
        head2 = theme.frame(self)
        head2.pack(fill="x", padx=theme.px(10))
        theme.label(head2, "语音识别（离线 SenseVoice）", "small", fg=theme.SUB).pack(side="left")
        theme.button(head2, "音频转文字", self.transcribe_audio, small=True).pack(side="right", padx=(theme.px(6), 0))
        self.model_btn = theme.button(head2, "安装模型", self.download_model, small=True, kind="primary")
        self.model_btn.pack(side="right")
        self.asr_msg = theme.label(self, "", "tiny", fg=theme.DIM)
        self.asr_msg.pack(fill="x", padx=theme.px(12), pady=(theme.px(2), 0))
        row2 = theme.frame(self, bg=theme.PANEL2)
        row2.pack(fill="x", padx=theme.px(10), pady=theme.px(4))
        theme.label(row2, "静音阈值", "small", bg=theme.PANEL2).pack(side="left", padx=(theme.px(6), theme.px(4)))
        ac = self.cfg.get("asr") or {}
        self.rms_e = theme.entry(row2, width=6)
        self.rms_e.insert(0, str(ac.get("rms") or 300))
        self.rms_e.pack(side="left")
        theme.label(row2, "  说话声小就调低；噪声多就调高", "tiny", fg=theme.DIM, bg=theme.PANEL2).pack(side="left")
        theme.button(row2, "麦克风测试", self.mic_test, small=True).pack(side="right", padx=theme.px(6))

        self.log = theme.text_widget(self, height=8)
        self.log.pack(fill="both", expand=True, padx=theme.px(10), pady=theme.px(6))
        self.log.configure(state="disabled")

    def say(self, text):
        self.log.configure(state="normal")
        self.log.insert("end", text + "\n")
        self.log.see("end")
        self.log.configure(state="disabled")

    def collect(self):
        vc = dict(self.cfg.get("voice") or {})
        vc["tts"] = "edge" if self.edge_v.get() else "sapi"
        vc["name"] = self.vv.get()
        try:
            vc["rate"] = int(float(self.rate_e.get() or 0))
        except Exception:
            vc["rate"] = 0
        vc["auto_read"] = bool(self.auto_v.get())
        self.cfg.set("voice", vc)
        ac = dict(self.cfg.get("asr") or {})
        try:
            ac["rms"] = int(float(self.rms_e.get() or 300))
        except Exception:
            ac["rms"] = 300
        self.cfg.set("asr", ac)
        self.cfg.set("asr_rms", ac.get("rms") or 300)
        self.cfg.save()

    def text_of(self):
        return self.tts_text.get("1.0", "end").strip()

    def preview(self):
        self.collect()
        t = self.text_of()
        if not t:
            self.tts_msg.configure(text="先写点字", fg=theme.WARN)
            return
        self.tts_msg.configure(text="合成中…", fg=theme.WARN)

        def done(r):
            if r.get("ok"):
                self.tts_msg.configure(text="已播放（%s）" % r.get("engine"), fg=theme.ACCENT)
                self.say("试听：%s" % os.path.basename(r.get("path") or ""))
            else:
                self.tts_msg.configure(text="失败：%s" % (r.get("err") or "")[:40], fg=theme.ERR)
                self.say("失败：%s" % (r.get("err") or ""))

        self.svc.speak(t, on_done=lambda r: self.app.q.put(("voice_msg", r)))

    def gen_file(self):
        self.collect()
        t = self.text_of()
        if not t:
            self.tts_msg.configure(text="先写点字", fg=theme.WARN)
            return
        self.tts_msg.configure(text="生成中…", fg=theme.WARN)

        def work():
            try:
                fn = "voice-%s.mp3" % __import__("time").strftime("%Y%m%d-%H%M%S")
                r = self.svc.save(t, os.path.join(voice.AUDIO_DIR, fn))
                self.app.q.put(("voice_gen", r))
            except Exception as e:
                self.app.q.put(("voice_gen", {"ok": False, "err": str(e)[:160]}))

        self.app.tasks.spawn("voice_gen", lambda cancel: work(), exclusive=True)

    def on_gen(self, r):
        if r.get("ok"):
            self.tts_msg.configure(text="已生成 %s" % os.path.basename(r.get("path") or ""), fg=theme.ACCENT)
            self.say("生成音频：%s（%d 字）" % (r.get("path"), r.get("chars") or 0))
        else:
            self.tts_msg.configure(text="失败：%s" % (r.get("err") or "")[:40], fg=theme.ERR)
            self.say("生成失败：%s" % (r.get("err") or ""))

    def on_speak(self, r):
        if r.get("ok"):
            self.tts_msg.configure(text="已播放", fg=theme.ACCENT)
        elif r.get("err"):
            self.tts_msg.configure(text="朗读失败：%s" % r["err"][:40], fg=theme.ERR)
            self.say("朗读失败：%s" % r["err"])

    def stop_speak(self):
        self.svc.stop()
        self.tts_msg.configure(text="已停止", fg=theme.DIM)

    def open_dir(self):
        voice.ensure_dir()
        try:
            if os.name == "nt":
                os.startfile(voice.AUDIO_DIR)
            else:
                __import__("subprocess").Popen(["xdg-open", voice.AUDIO_DIR])
        except Exception as e:
            self.say("打开失败：%s" % e)

    def refresh_state(self):
        if asr.model_ready():
            self.asr_msg.configure(text="模型就绪：%s（%.0f MB）" % (asr.MODEL_DIR, asr.model_size() / 1048576.0), fg=theme.ACCENT)
            self.model_btn.configure(text="重新安装")
        else:
            self.asr_msg.configure(text="模型未安装。点右边「安装模型」，约 240MB；不装也能正常聊天。", fg=theme.WARN)
            self.model_btn.configure(text="安装模型")

    def download_model(self):
        if self.app.tasks.alive("component:asr") or self.app.tasks.alive("component:all"):
            self.app.toast("组件页正在安装语音模型")
            return
        self.asr_msg.configure(text="下载中 … 0%", fg=theme.WARN)
        cancel = threading.Event()

        def prog(name, have, total):
            if total:
                self.app.q.put(("asr_prog", (name, have, total)))

        def work(_c=None):
            r = asr.download_model(on_progress=prog, cancel=cancel)
            self.app.q.put(("asr_done", r))

        if self.app.tasks.spawn("asr_dl", work, exclusive=True) is None:
            self.say("已经在下载了")

    def on_prog(self, payload):
        name, have, total = payload
        pct = (have * 100.0 / total) if total else 0
        self.asr_msg.configure(text="下载 %s  %.0f%%（%.0f/%.0f MB）" % (name, pct, have / 1048576.0, total / 1048576.0), fg=theme.WARN)

    def on_done(self, r):
        if r.get("ok"):
            self.asr_msg.configure(text="模型就绪：%s" % asr.MODEL_DIR, fg=theme.ACCENT)
            self.say("模型下载完成")
        else:
            self.asr_msg.configure(text="下载失败：%s" % (r.get("err") or "")[:60], fg=theme.ERR)

    def transcribe_audio(self):
        from tkinter import filedialog, messagebox
        p = filedialog.askopenfilename(title="选择要转文字的音频", filetypes=[("音频", "*.wav *.mp3 *.m4a *.flac *.ogg *.aac"), ("全部", "*.*")])
        if not p:
            return
        if not asr.model_ready():
            if messagebox.askyesno("语音模型未下载", "离线语音识别模型约 240MB，还没下载。\n现在下载吗？", parent=self):
                self.download_model()
            return
        self.say("转写音频：%s" % os.path.basename(p))
        self.asr_msg.configure(text="转写中…", fg=theme.WARN)

        def work(cancel):
            r = asr.transcribe_file(p)
            self.app.q.put(("asr_file", r))

        if self.app.tasks.spawn("asr_file", work, exclusive=True) is None:
            self.say("上一段音频还在转写")

    def on_asr_file(self, r):
        if r.get("ok"):
            text = r.get("text") or ""
            self.asr_msg.configure(text="转写完成：%d 字" % len(text), fg=theme.ACCENT)
            self.say("转写：%s" % text)
            self.app.composer.append_voice(text)
            self.app.toast("音频已转成文字，可编辑后发送")
        else:
            self.asr_msg.configure(text="转写失败：%s" % (r.get("text") or "")[:80], fg=theme.ERR)
            self.say("转写失败：%s" % (r.get("text") or ""))
            self.app.toast("音频转写失败")

    def mic_test(self):
        self.collect()
        self.say("麦克风测试：录 3 秒…")

        def work():
            rec = asr.Recorder()
            ok = rec.start()
            if not ok:
                self.app.q.put(("mic_test", {"ok": False, "err": rec.err}))
                return
            import time
            time.sleep(3.2)
            pcm = rec.snapshot()
            rec.stop()
            level = asr.rms(pcm)
            text = asr.shared().transcribe(pcm)
            self.app.q.put(("mic_test", {"ok": True, "level": level, "text": text, "bytes": len(pcm)}))

        def job(cancel):
            work()

        self.app.tasks.spawn("mic_test", job, exclusive=True)

    def on_mic_test(self, r):
        if not r.get("ok"):
            msg = "开麦失败：%s" % (r.get("err") or "")
            self.asr_msg.configure(text=msg, fg=theme.ERR)
            self.say(msg)
            self.app.toast(msg)
            return
        text = r.get("text") or "（没听清）"
        msg = "音量 %.0f（阈值 %s），识别：%s" % (r.get("level") or 0, self.rms_e.get(), text)
        self.asr_msg.configure(text=msg, fg=theme.ACCENT if r.get("text") else theme.WARN)
        self.say(msg)
        self.app.toast("麦克风正常，识别：%s" % text)
