import array
import asyncio
import os
import subprocess
import sys
import threading
import time

try:
    import miniaudio
    MINI_ERR = ""
except Exception as e:
    miniaudio = None
    MINI_ERR = str(e)[:160]

from . import proc
from .config import ROOT
from .logs import LOG

AUDIO_DIR = os.path.join(ROOT, "audio")
DEFAULT_VOICE = "zh-CN-XiaoxiaoNeural"
VOICES = [
    ("zh-CN-XiaoxiaoNeural", "晓晓 · 女 · 通用自然"),
    ("zh-CN-XiaoyiNeural", "晓伊 · 女 · 活泼卡通"),
    ("zh-CN-YunxiNeural", "云希 · 男 · 年轻"),
    ("zh-CN-YunjianNeural", "云健 · 男 · 解说"),
    ("zh-CN-YunyangNeural", "云扬 · 男 · 新闻"),
    ("zh-CN-liaoning-XiaobeiNeural", "晓北 · 女 · 东北话"),
    ("zh-CN-shaanxi-XiaoniNeural", "晓妮 · 女 · 陕西话"),
    ("zh-TW-HsiaoChenNeural", "曉臻 · 女 · 台湾"),
    ("en-US-AriaNeural", "Aria · 女 · 英文"),
    ("en-US-GuyNeural", "Guy · 男 · 英文"),
]
IS_WIN = os.name == "nt"


def ensure_dir():
    try:
        os.makedirs(AUDIO_DIR, exist_ok=True)
    except Exception:
        pass


def clean_text(text):
    t = (text or "").replace("\r", "")
    for ch in ("```", "**", "##", "###", "|", "`"):
        t = t.replace(ch, "")
    out = []
    for line in t.split("\n"):
        line = line.strip()
        if not line or line.startswith("```"):
            continue
        out.append(line)
    return "\n".join(out)[:4000]


def edge_save(text, path, voice=DEFAULT_VOICE, rate="+0%", volume="+0%", pitch="+0Hz", timeout=60):
    import edge_tts

    async def go():
        c = edge_tts.Communicate(text, voice, rate=rate, volume=volume, pitch=pitch)
        await asyncio.wait_for(c.save(path), timeout=timeout)

    asyncio.run(go())
    return os.path.getsize(path)


def sapi_save(text, path):
    if not IS_WIN:
        raise RuntimeError("SAPI 只在 Windows 可用")
    wav = os.path.splitext(path)[0] + ".wav"
    safe = text.replace("'", "''")
    ps = "Add-Type -AssemblyName System.Speech; $s=New-Object System.Speech.Synthesis.SpeechSynthesizer; $s.Volume=100; $s.SetOutputToWaveFile('%s'); $s.Speak('%s'); $s.Dispose()" % (wav.replace("'", "''"), safe)
    r = proc.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], capture_output=True, timeout=120)
    if r.returncode != 0 or not os.path.exists(wav):
        raise RuntimeError("SAPI 合成失败：%s" % (r.stderr or b"")[:200])
    return wav


class Player(object):
    def __init__(self):
        self.stop_flag = threading.Event()
        self.dev = None
        self.lock = threading.Lock()

    def stop(self):
        self.stop_flag.set()
        with self.lock:
            d = self.dev
        if d:
            try:
                d.close()
            except Exception:
                pass
            self.dev = None

    def play(self, path, volume=1.0):
        if miniaudio is None:
            raise RuntimeError("音频播放组件没装好：%s" % (MINI_ERR or "miniaudio 不可用"))
        dec = miniaudio.decode_file(path, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=24000)
        pcm = dec.samples.tobytes()
        total = len(pcm)
        step = 4800
        done = threading.Event()
        self.stop_flag.clear()

        def gen():
            try:
                for i in range(0, total, step):
                    if self.stop_flag.is_set():
                        return
                    yield array.array("h", pcm[i:i + step])
            finally:
                done.set()

        g = gen()
        dev = miniaudio.PlaybackDevice(nchannels=1, sample_rate=24000)
        with self.lock:
            self.dev = dev
        dev.start(g)
        deadline = time.time() + total / 48000.0 + 30
        while not done.is_set() and time.time() < deadline and not self.stop_flag.is_set():
            time.sleep(0.05)
        try:
            dev.close()
        except Exception:
            pass
        with self.lock:
            if self.dev is dev:
                self.dev = None
        return not self.stop_flag.is_set()


class Voice(object):
    def __init__(self, cfg):
        self.cfg = cfg
        self.player = Player()
        self.lock = threading.Lock()
        self.busy = False

    def engine(self):
        return (self.cfg.get("voice") or {}).get("tts") or "edge"

    def voice_name(self):
        return (self.cfg.get("voice") or {}).get("name") or DEFAULT_VOICE

    def rate(self):
        try:
            r = int((self.cfg.get("voice") or {}).get("rate") or 0)
        except Exception:
            r = 0
        r = max(-50, min(80, r))
        return "%+d%%" % r

    def synth(self, text, path=None, voice=None, rate=None):
        ensure_dir()
        t = clean_text(text)
        if not t:
            raise RuntimeError("没有可朗读的文字")
        path = path or os.path.join(AUDIO_DIR, "tts-%s.mp3" % time.strftime("%Y%m%d-%H%M%S"))
        v = voice or self.voice_name()
        rt = rate or self.rate()
        mode = self.engine()
        err = None
        if mode in ("edge", "auto"):
            try:
                edge_save(t, path, v, rt)
                return {"ok": True, "path": path, "engine": "edge", "chars": len(t)}
            except Exception as e:
                err = e
                LOG.warn("voice", "edge 合成失败：%s" % e)
        if mode in ("sapi", "auto") and IS_WIN:
            try:
                wav = sapi_save(t, path)
                return {"ok": True, "path": wav, "engine": "sapi", "chars": len(t)}
            except Exception as e:
                err = e
                LOG.warn("voice", "sapi 合成失败：%s" % e)
        raise RuntimeError("语音合成失败：%s" % (err or "没有可用引擎"))

    def speak(self, text, on_done=None, voice=None, rate=None):
        def work():
            with self.lock:
                self.busy = True
            try:
                r = self.synth(text, voice=voice, rate=rate)
                self.player.play(r["path"])
                if on_done:
                    on_done({"ok": True, "path": r["path"], "engine": r["engine"]})
            except Exception as e:
                if on_done:
                    on_done({"ok": False, "err": str(e)[:200]})
            finally:
                with self.lock:
                    self.busy = False

        th = threading.Thread(target=work, daemon=True)
        th.start()
        return th

    def stop(self):
        self.player.stop()

    def save(self, text, path, voice=None, rate=None):
        return self.synth(text, path=path, voice=voice, rate=rate)


class _NullCfg(object):
    def get(self, key, default=None):
        return default


_CFG = None
_SERVICE = None


def bind(cfg):
    global _CFG, _SERVICE
    _CFG = cfg
    if _SERVICE is None:
        _SERVICE = Voice(cfg)
    else:
        _SERVICE.cfg = cfg
    return _SERVICE


def service():
    global _SERVICE
    if _SERVICE is None:
        _SERVICE = Voice(_CFG or _NullCfg())
    return _SERVICE
