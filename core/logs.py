import collections
import os
import threading
import time

from .config import LOG_DIR, ensure_dirs

LEVELS = ("DEBUG", "INFO", "WARN", "ERR")


class Logger(object):
    def __init__(self, name="app", keep=3000, max_bytes=2 * 1024 * 1024):
        ensure_dirs()
        self.name = name
        self.keep = keep
        self.max_bytes = max_bytes
        self.buf = collections.deque(maxlen=keep)
        self.lock = threading.RLock()
        self.path = os.path.join(LOG_DIR, name + ".log")
        self._rotate()

    def _rotate(self):
        try:
            if os.path.exists(self.path) and os.path.getsize(self.path) > self.max_bytes:
                os.replace(self.path, self.path + ".1")
        except Exception:
            pass

    def log(self, level, tag, msg):
        level = level if level in LEVELS else "INFO"
        ts = time.strftime("%H:%M:%S")
        line = "%s [%s] %s %s" % (ts, level, tag, msg)
        with self.lock:
            self.buf.append(line)
            try:
                with open(self.path, "a", encoding="utf-8") as f:
                    f.write(time.strftime("%Y-%m-%d ") + line + "\n")
            except Exception:
                pass
            self._rotate()
        return line

    def debug(self, tag, msg):
        return self.log("DEBUG", tag, msg)

    def info(self, tag, msg):
        return self.log("INFO", tag, msg)

    def warn(self, tag, msg):
        return self.log("WARN", tag, msg)

    def err(self, tag, msg):
        return self.log("ERR", tag, msg)

    def tail(self, n=200):
        with self.lock:
            items = list(self.buf)
        return items[-n:]

    def read_file(self, n=500):
        try:
            with open(self.path, "r", encoding="utf-8", errors="replace") as f:
                lines = f.readlines()
        except Exception:
            lines = []
        return [x.rstrip("\n") for x in lines[-n:]]


LOG = Logger("app")


def log(level, tag, msg):
    return LOG.log(level, tag, msg)
