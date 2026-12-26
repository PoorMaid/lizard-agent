import ctypes
import re
import sys
import threading

MODS = {"alt": 0x0001, "ctrl": 0x0002, "control": 0x0002, "shift": 0x0004, "win": 0x0008, "meta": 0x0008, "cmd": 0x0008}
EXTRA = {"space": 0x20, "enter": 0x0D, "tab": 0x09, "esc": 0x1B, "escape": 0x1B, "home": 0x24, "end": 0x23, "insert": 0x2D, "delete": 0x2E, "pageup": 0x21, "pagedown": 0x22, "up": 0x26, "down": 0x28, "left": 0x25, "right": 0x27, "`": 0xC0, "-": 0xBD, "=": 0xBB, "[": 0xDB, "]": 0xDD, ";": 0xBA, "'": 0xDE, ",": 0xBC, ".": 0xBE, "/": 0xBF, "\\": 0xDC}
for _i in range(1, 25):
    EXTRA["f%d" % _i] = 0x6F + _i


def parse(text):
    parts = [p for p in re.split(r"[+\-\s]+", str(text or "").strip().lower()) if p]
    if not parts:
        raise ValueError("热键是空的")
    mods = 0
    vk = None
    for p in parts:
        if p in MODS:
            mods |= MODS[p]
        elif len(p) == 1 and (p.isalpha() or p.isdigit()):
            vk = ord(p.upper())
        elif p in EXTRA:
            vk = EXTRA[p]
        else:
            raise ValueError("认不出按键：%s" % p)
    if not vk:
        raise ValueError("没有主键，比如 ctrl+alt+l")
    if not mods:
        raise ValueError("至少带一个修饰键（ctrl/alt/shift/win），否则会抢走普通打字")
    return mods, vk


def label(text):
    mods, vk = parse(text)
    order = [("Ctrl", 0x0002), ("Alt", 0x0001), ("Shift", 0x0004), ("Win", 0x0008)]
    names = [n for n, bit in order if mods & bit]
    if 0x41 <= vk <= 0x5A:
        key = chr(vk)
    elif 0x30 <= vk <= 0x39:
        key = chr(vk)
    else:
        key = next((k.upper() for k, v in EXTRA.items() if v == vk and len(k) <= 5), "?")
    return "+".join(names + [key])


class Hotkey(object):
    def __init__(self, spec="ctrl+alt+l", callback=None):
        self.spec = spec
        self.callback = callback
        self.thread = None
        self.ok = False
        self.err = ""
        self.thread_id = 0
        self._stop = threading.Event()

    def start(self):
        if sys.platform != "win32":
            self.err = "只有 Windows 支持全局热键"
            return False, self.err
        try:
            mods, vk = parse(self.spec)
        except ValueError as e:
            self.err = str(e)
            return False, self.err
        if self.thread is not None and self.thread.is_alive():
            self.stop()
        box = {"ok": False, "err": ""}
        ready = threading.Event()

        def loop():
            import ctypes.wintypes as wt
            self.thread_id = ctypes.windll.kernel32.GetCurrentThreadId()
            user32 = ctypes.windll.user32
            if not user32.RegisterHotKey(None, 1, mods | 0x4000, vk):
                box["err"] = "注册失败，可能被别的程序占用了这个组合"
                ready.set()
                return
            box["ok"] = True
            ready.set()
            msg = wt.MSG()
            while not self._stop.is_set():
                got = user32.GetMessageW(ctypes.byref(msg), None, 0, 0)
                if got == 0 or got == -1:
                    break
                if msg.message == 0x0312 and msg.wParam == 1:
                    try:
                        if self.callback:
                            self.callback()
                    except Exception:
                        pass
            user32.UnregisterHotKey(None, 1)

        self._stop.clear()
        self.thread = threading.Thread(target=loop, daemon=True)
        self.thread.name = "hotkey"
        self.thread.start()
        ready.wait(2.0)
        self.ok = box["ok"]
        self.err = box["err"]
        return self.ok, self.err

    def stop(self):
        self._stop.set()
        try:
            if self.thread_id:
                ctypes.windll.user32.PostThreadMessageW(self.thread_id, 0x0012, 0, 0)
        except Exception:
            pass
        if self.thread is not None:
            self.thread.join(1.0)
        self.thread = None
        self.thread_id = 0
        self.ok = False
