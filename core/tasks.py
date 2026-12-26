import threading
import time
import traceback

from .errors import line
from .logs import LOG


class Task(object):
    def __init__(self, name, fn, on_event=None, daemon=True):
        self.name = name
        self.fn = fn
        self.on_event = on_event
        self.cancel = threading.Event()
        self.thread = threading.Thread(target=self._run, daemon=daemon)
        self.started = time.time()
        self.ended = None
        self.error = None
        self.thread.name = "task-" + name

    def _emit(self, ev):
        if not self.on_event:
            return
        try:
            self.on_event(ev)
        except Exception:
            pass

    def _run(self):
        self._emit({"type": "task_start", "name": self.name})
        try:
            self.fn(self.cancel)
            self._emit({"type": "task_end", "name": self.name, "ok": True, "sec": self.elapsed()})
        except Exception as e:
            self.error = e
            LOG.err("task", "%s 失败：%s" % (self.name, e))
            self._emit({"type": "task_end", "name": self.name, "ok": False, "sec": self.elapsed(), "text": line(e)})
            LOG.debug("task", traceback.format_exc()[-800:])
        finally:
            self.ended = time.time()
            self._emit({"type": "task_done", "name": self.name})

    def start(self):
        self.thread.start()
        return self

    def cancel_now(self):
        self.cancel.set()

    def alive(self):
        return self.thread.is_alive()

    def elapsed(self):
        return round((self.ended or time.time()) - self.started, 1)

    def join(self, timeout=None):
        self.thread.join(timeout)


class TaskManager(object):
    def __init__(self, on_event=None):
        self.on_event = on_event
        self.lock = threading.RLock()
        self.tasks = {}
        self.exclusive = set()

    def spawn(self, name, fn, exclusive=False):
        with self.lock:
            old = self.tasks.get(name)
            if old is not None and old.alive():
                if exclusive or name in self.exclusive:
                    return None
                old.cancel_now()
            task = Task(name, fn, on_event=self.on_event)
            self.tasks[name] = task
            if exclusive:
                self.exclusive.add(name)
        return task.start()

    def get(self, name):
        with self.lock:
            return self.tasks.get(name)

    def alive(self, name):
        t = self.get(name)
        return bool(t and t.alive())

    def cancel(self, name):
        t = self.get(name)
        if t and t.alive():
            t.cancel_now()
            return True
        return False

    def cancel_all(self):
        with self.lock:
            items = list(self.tasks.values())
        for t in items:
            if t.alive():
                t.cancel_now()

    def join_all(self, timeout=2.0):
        with self.lock:
            items = list(self.tasks.values())
        deadline = time.time() + timeout
        for t in items:
            left = max(0.0, deadline - time.time())
            try:
                t.join(left)
            except Exception:
                pass

    def active(self):
        with self.lock:
            return [{"name": t.name, "sec": t.elapsed()} for t in self.tasks.values() if t.alive()]

    def cleanup(self, keep=40):
        with self.lock:
            dead = [(n, t) for n, t in self.tasks.items() if not t.alive()]
            for n, t in dead[:max(0, len(dead) - keep)]:
                self.tasks.pop(n, None)
