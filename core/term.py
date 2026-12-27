import atexit
import os
import re
import subprocess
import threading
import time

from . import workspace
from .providers import short_err

IS_WIN = os.name == "nt"
ANSI = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")
LOCK = threading.RLock()
SESS = {}
MAX_SESSIONS = 3
MAX_BUFFER = 300000


class Session(object):
    def __init__(self, sid, cwd):
        self.id = sid
        self.cwd = cwd
        self.data = bytearray()
        self.hold = b""
        self.started = time.time()
        self.p = None
        self.thread = None
        self.closed = False
        self._spawn()

    def _cmd(self):
        if IS_WIN:
            return ["powershell", "-NoProfile", "-NoLogo", "-Command", "-"]
        for path in ("/bin/bash", "/bin/sh"):
            if os.path.exists(path):
                return [path]
        return ["/bin/sh"]

    def _spawn(self):
        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"
        env["PYTHONUTF8"] = "1"
        kw = {}
        if IS_WIN:
            kw["creationflags"] = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
        else:
            kw["start_new_session"] = True
        self.p = subprocess.Popen(
            self._cmd(),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            bufsize=0,
            cwd=self.cwd,
            env=env,
            **kw
        )
        self.thread = threading.Thread(target=self._reader, daemon=True)
        self.thread.name = "term-" + self.id
        self.thread.start()

    def _reader(self):
        fd = self.p.stdout.fileno()
        while not self.closed:
            try:
                chunk = os.read(fd, 8192)
            except Exception:
                break
            if not chunk:
                break
            with LOCK:
                self.data.extend(chunk)
                if len(self.data) > MAX_BUFFER:
                    del self.data[:len(self.data) - MAX_BUFFER]

    def alive(self):
        return self.p is not None and self.p.poll() is None

    def send(self, text):
        with LOCK:
            if not self.alive():
                return False
            try:
                line = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
                if not line.endswith("\n"):
                    line += "\n"
                self.p.stdin.write(line.encode("utf-8"))
                self.p.stdin.flush()
                return True
            except Exception:
                return False

    def _decode(self, raw):
        if raw.startswith(b"\xff\xfe"):
            return raw.decode("utf-16", errors="replace")
        for codec in ("utf-8", "gb18030"):
            try:
                return raw.decode(codec)
            except UnicodeDecodeError as e:
                if e.reason.startswith("unexpected end of data") or e.reason.startswith("incomplete multibyte sequence"):
                    keep = len(raw) - e.start
                    if 0 < keep <= 4:
                        self.hold = raw[e.start:]
                        return raw[:e.start].decode(codec, errors="replace")
                continue
            except Exception:
                continue
        return raw.decode("utf-8", errors="replace")

    def take(self):
        with LOCK:
            raw = self.hold + bytes(self.data)
            self.hold = b""
            self.data.clear()
            if not raw:
                return ""
            text = self._decode(raw)
            return ANSI.sub("", text).replace("\r\n", "\n").replace("\r", "\n")

    def stop(self):
        with LOCK:
            self.closed = True
            proc = self.p
        if proc is None:
            return
        try:
            if proc.poll() is None:
                if IS_WIN:
                    subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"], capture_output=True, timeout=10)
                else:
                    proc.terminate()
        except Exception:
            pass
        try:
            proc.wait(timeout=2)
        except Exception:
            try:
                proc.kill()
            except Exception:
                pass
        with LOCK:
            if self.p is proc:
                self.p = None


def _sid(value):
    sid = re.sub(r"[^0-9A-Za-z_\-\u4e00-\u9fa5]", "", str(value or "main"))[:24]
    return sid or "main"


def _get(sid):
    with LOCK:
        return SESS.get(_sid(sid))


def start(sid="main", cwd="", **kw):
    sid = _sid(kw.pop("id", sid))
    with LOCK:
        old = SESS.get(sid)
    if old is not None and old.alive():
        return {"ok": False, "text": "终端「%s」已经开着，直接用 term_send / term_read；要重开先 term_stop。" % sid}
    if old is not None:
        old.stop()
    if len([s for s in SESS.values() if s.alive()]) >= MAX_SESSIONS:
        return {"ok": False, "text": "终端最多同时开 %d 个，先 term_stop 一个。" % MAX_SESSIONS}
    target = workspace.resolve(cwd) if (cwd or "").strip() else (workspace.workdir() or os.getcwd())
    if not os.path.isdir(target):
        return {"ok": False, "text": "终端目录不存在：%s" % target}
    try:
        sess = Session(sid, target)
    except Exception as e:
        return {"ok": False, "text": "终端启动失败：" + short_err(e)}
    with LOCK:
        SESS[sid] = sess
    time.sleep(0.5)
    out = sess.take()
    return {"ok": True, "text": "终端「%s」已启动，目录 %s%s\n%s" % (sid, target, "" if IS_WIN else "（bash/sh）", ("\n" + out.strip()[:2000]) if out.strip() else "")}


def send(command="", sid="main", wait=0.6, **kw):
    sid = kw.pop("id", sid)
    sess = _get(sid)
    if sess is None or not sess.alive():
        return {"ok": False, "text": "终端「%s」没开着，先 term_start。" % _sid(sid)}
    cmd = str(command or "").strip()
    if not cmd:
        return {"ok": False, "text": "命令为空"}
    try:
        wait = min(5.0, max(0.0, float(wait or 0.6)))
    except Exception:
        wait = 0.6
    if not sess.send(cmd):
        return {"ok": False, "text": "写入终端失败，可能已经退出；用 term_stop 后重开。"}
    time.sleep(wait)
    out = sess.take()
    alive = sess.alive()
    tail = "终端还在运行" if alive else "终端已退出，退出码 %s" % (sess.p.poll() if sess.p else "?")
    return {"ok": alive, "text": "已在终端「%s」执行：%s\n%s\n%s" % (sess.id, cmd[:200], tail, out.strip()[:6000] if out.strip() else "（暂无新输出，稍后用 term_read 再看）")}


def read(sid="main", wait=1.0, max_chars=6000, **kw):
    sid = kw.pop("id", sid)
    sess = _get(sid)
    if sess is None:
        return {"ok": False, "text": "终端「%s」没开着，先 term_start。" % _sid(sid)}
    try:
        wait = min(10.0, max(0.0, float(wait or 1.0)))
    except Exception:
        wait = 1.0
    end = time.time() + wait
    out = ""
    while time.time() < end:
        out = sess.take()
        if out.strip():
            break
        time.sleep(0.1)
    if not out:
        out = sess.take()
    alive = sess.alive()
    code = sess.p.poll() if sess.p else None
    state = "运行中" if alive else ("已退出，退出码 %s" % code)
    try:
        limit = min(20000, max(500, int(max_chars or 6000)))
    except Exception:
        limit = 6000
    return {"ok": True, "text": "终端「%s」· %s\n%s" % (sess.id, state, out.strip()[:limit] if out.strip() else "（暂无新输出）")}


def stop(sid="main", **kw):
    sid = kw.pop("id", sid)
    sess = _get(sid)
    if sess is None:
        return {"ok": True, "text": "终端「%s」本来就没开。" % _sid(sid)}
    out = sess.take()
    sess.stop()
    with LOCK:
        SESS.pop(sess.id, None)
    return {"ok": True, "text": "已关闭终端「%s」。%s" % (sess.id, ("\n最后输出：\n" + out.strip()[:3000]) if out.strip() else "")}


def close_all():
    for sess in list(SESS.values()):
        try:
            sess.stop()
        except Exception:
            pass
    with LOCK:
        SESS.clear()


atexit.register(close_all)
