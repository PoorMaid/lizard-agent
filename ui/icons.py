import os
import sys
import tkinter as tk

from PIL import Image, ImageTk

_CACHE = {}
_ROOT = None


def base():
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def path(name, ext="png"):
    return os.path.join(base(), "assets", "icons", "%s.%s" % (name, ext))


def photo(name, size=20, master=None):
    key = (name, int(size), id(master) if master is not None else 0)
    if key in _CACHE:
        return _CACHE[key]
    p = path(name)
    if not os.path.isfile(p):
        return None
    try:
        im = Image.open(p).convert("RGBA")
        im.thumbnail((int(size), int(size)), Image.LANCZOS)
        ph = ImageTk.PhotoImage(im, master=master) if master is not None else ImageTk.PhotoImage(im)
        _CACHE[key] = ph
        return ph
    except Exception:
        try:
            ph = tk.PhotoImage(file=p)
            _CACHE[key] = ph
            return ph
        except Exception:
            return None


def apply(root):
    global _ROOT
    _ROOT = root
    try:
        im = Image.open(path("app")).convert("RGBA")
        ph = ImageTk.PhotoImage(im, master=root)
        root.iconphoto(True, ph)
        root._app_icon = ph
    except Exception:
        try:
            root.iconphoto(True, tk.PhotoImage(file=path("app")))
        except Exception:
            pass
    try:
        root.iconbitmap(default=path("app", "ico"))
    except Exception:
        pass
    return root
