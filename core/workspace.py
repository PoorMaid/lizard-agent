import os
import re
import threading

DRIVE_RE = re.compile(r"^[A-Za-z]:[\\/]")


class _State(threading.local):
    def __init__(self):
        self.workdir = ""


_STATE = _State()


def clean(path):
    p = str(path if path is not None else "").strip().strip('"').strip("'")
    return os.path.expandvars(os.path.expanduser(p)) if p else ""


def workdir():
    return getattr(_STATE, "workdir", "") or ""


def set_workdir(path):
    old = workdir()
    p = clean(path)
    _STATE.workdir = p if p and os.path.isdir(p) else ""
    return old


def is_abs(p):
    return bool(os.path.isabs(p) or DRIVE_RE.match(p) or p.startswith("\\\\"))


def resolve(path, default=""):
    p = clean(path)
    if not p:
        p = clean(default)
    if not p:
        return workdir() or os.getcwd()
    if is_abs(p):
        return os.path.normpath(p)
    wd = workdir()
    if wd:
        return os.path.normpath(os.path.join(wd, p))
    return os.path.normpath(os.path.abspath(p))


class scope(object):
    def __init__(self, path):
        self.path = path
        self.old = ""

    def __enter__(self):
        self.old = set_workdir(self.path)
        return self

    def __exit__(self, *_a):
        _STATE.workdir = self.old
        return False
