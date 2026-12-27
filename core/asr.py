import array
import json
import os
import threading
import time
import urllib.request

from .config import ROOT
from .logs import LOG

MODEL_DIR = os.path.join(ROOT, "models", "sense-voice")
FILES = [
    ("model.int8.onnx", 239233841),
    ("tokens.txt", 315894),
]
MIRRORS = [
    "https://huggingface.co/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/",
    "https://hf-mirror.com/csukuangfj/sherpa-onnx-sense-voice-zh-en-ja-ko-yue-2024-07-17/resolve/main/",
]
SR = 16000


def verify_model():
    for name, size in FILES:
        p = os.path.join(MODEL_DIR, name)
        if not os.path.exists(p) or os.path.getsize(p) != size:
            return False
    return True


def model_ready():
    return verify_model()


def model_size():
    tot = 0
    for f, _ in FILES:
        p = os.path.join(MODEL_DIR, f)
        if os.path.exists(p):
            tot += os.path.getsize(p)
    return tot


def _download(url, dest, expect, on_progress=None, cancel=None):
    os.makedirs(os.path.dirname(dest), exist_ok=True)
    if os.path.exists(dest) and os.path.getsize(dest) == expect:
        try:
            os.remove(dest + ".part")
        except Exception:
            pass
        if on_progress:
            on_progress(expect, expect)
        return
    part = dest + ".part"
    have = os.path.getsize(part) if os.path.exists(part) else 0
    if have >= expect:
        os.replace(part, dest)
        if on_progress:
            on_progress(expect, expect)
        return
    headers = {"User-Agent": "Mozilla/5.0"}
    if have:
        headers["Range"] = "bytes=%d-" % have
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        mode = "ab" if have and r.status == 206 else "wb"
        if mode == "wb":
            have = 0
            try:
                os.remove(part)
            except Exception:
                pass
        with open(part, mode) as f:
            while True:
                if cancel is not None and cancel.is_set():
                    raise RuntimeError("已取消")
                chunk = r.read(262144)
                if not chunk:
                    break
                f.write(chunk)
                have += len(chunk)
                if on_progress:
                    on_progress(have, expect)
    if os.path.getsize(part) != expect:
        raise RuntimeError("下载不完整：%s 应为 %d 字节，实际 %d" % (os.path.basename(dest), expect, os.path.getsize(part)))
    os.replace(part, dest)


def download_model(on_progress=None, cancel=None):
    os.makedirs(MODEL_DIR, exist_ok=True)
    if model_ready():
        for name, _size in FILES:
            try:
                os.remove(os.path.join(MODEL_DIR, name + ".part"))
            except Exception:
                pass
        return {"ok": True, "dir": MODEL_DIR}
    last = None
    for base in MIRRORS:
        if cancel is not None and cancel.is_set():
            return {"ok": False, "cancelled": True, "err": "已取消"}
        try:
            for name, size in FILES:
                dest = os.path.join(MODEL_DIR, name)

                sent = [0]

                def prog(a, b, _n=name):
                    if on_progress and (a >= b or a - sent[0] >= 1048576):
                        sent[0] = a
                        on_progress(_n, a, b)

                _download(base + name, dest, size, prog, cancel)
            if model_ready():
                return {"ok": True, "dir": MODEL_DIR}
            last = "文件不完整"
        except Exception as e:
            if cancel is not None and cancel.is_set():
                return {"ok": False, "cancelled": True, "err": "已取消"}
            last = "%s: %s" % (type(e).__name__, e)
            LOG.warn("asr", "下载源失败 %s（%s）" % (base.split("/")[2], last))
            continue
    return {"ok": False, "err": last or "未知错误"}


class Recognizer(object):
    def __init__(self):
        self.rec = None
        self.lock = threading.Lock()
        self.err = ""

    def load(self):
        with self.lock:
            if self.rec is not None:
                return True
            if not model_ready():
                self.err = "语音模型还没下载"
                return False
            try:
                import sherpa_onnx
                self.rec = sherpa_onnx.OfflineRecognizer.from_sense_voice(
                    model=os.path.join(MODEL_DIR, "model.int8.onnx"),
                    tokens=os.path.join(MODEL_DIR, "tokens.txt"),
                    num_threads=2,
                    use_itn=True,
                )
                return True
            except Exception as e:
                self.err = str(e)[:200]
                LOG.err("asr", "模型加载失败 %s" % e)
                return False

    def transcribe(self, pcm16):
        if not self.load():
            return ""
        try:
            import numpy as np
        except Exception as e:
            self.err = "缺 numpy：%s" % e
            return ""
        samples = np.frombuffer(pcm16, dtype=np.int16).astype(np.float32) / 32768.0
        if samples.size < SR // 4:
            return ""
        try:
            s = self.rec.create_stream()
            s.accept_waveform(SR, samples)
            self.rec.decode_stream(s)
            return (s.result.text or "").strip()
        except Exception as e:
            self.err = str(e)[:200]
            LOG.err("asr", "识别失败 %s" % e)
            return ""


def unload():
    global _SHARED
    _SHARED = None


def rms(pcm16):
    n = len(pcm16) // 2
    if n <= 0:
        return 0.0
    a = array.array("h")
    a.frombytes(pcm16[:n * 2])
    if not n:
        return 0.0
    tot = 0
    step = max(1, n // 2000)
    cnt = 0
    for i in range(0, n, step):
        v = a[i]
        tot += v * v
        cnt += 1
    return (tot / max(1, cnt)) ** 0.5


class Recorder(object):
    def __init__(self):
        self.dev = None
        self.gen = None
        self.buf = bytearray()
        self.lock = threading.Lock()
        self.running = False
        self.err = ""

    def start(self):
        if self.running:
            return True
        try:
            import miniaudio
        except Exception as e:
            self.err = "缺 miniaudio：%s" % e
            return False
        self.buf = bytearray()

        def gen():
            while True:
                try:
                    chunk = yield
                except GeneratorExit:
                    return
                if chunk:
                    with self.lock:
                        self.buf.extend(array.array("h", chunk).tobytes())

        self.gen = gen()
        next(self.gen)
        try:
            self.dev = miniaudio.CaptureDevice(input_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=SR, buffersize_msec=100)
            self.dev.start(self.gen)
            self.running = True
            self.err = ""
            return True
        except Exception as e:
            self.err = str(e)[:200]
            LOG.err("asr", "开麦失败 %s" % e)
            try:
                self.dev.close()
            except Exception:
                pass
            self.dev = None
            self.running = False
            return False

    def snapshot(self):
        with self.lock:
            return bytes(self.buf)

    def cut(self, nbytes):
        with self.lock:
            if nbytes >= len(self.buf):
                self.buf = bytearray()
            else:
                self.buf = self.buf[nbytes:]

    def duration(self):
        with self.lock:
            return len(self.buf) / 2.0 / SR

    def stop(self):
        self.running = False
        try:
            if self.gen:
                self.gen.close()
        except Exception:
            pass
        self.gen = None
        try:
            if self.dev:
                self.dev.close()
        except Exception:
            pass
        self.dev = None


def transcribe_file(path):
    try:
        import miniaudio
        dec = miniaudio.decode_file(path, output_format=miniaudio.SampleFormat.SIGNED16, nchannels=1, sample_rate=SR)
        pcm = dec.samples.tobytes()
    except Exception as e:
        return {"ok": False, "text": "读音频失败：%s" % (str(e)[:160])}
    r = shared()
    text = r.transcribe(pcm)
    if not text:
        return {"ok": False, "text": "没识别出文字（%s）" % (r.err or "音频过短或全是噪音")}
    return {"ok": True, "text": text, "seconds": round(len(pcm) / 2.0 / SR, 1)}


_SHARED = None


def shared():
    global _SHARED
    if _SHARED is None:
        _SHARED = Recognizer()
    return _SHARED
