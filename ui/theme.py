import ctypes
import tkinter as tk
from tkinter import font as tkfont

BG = "#0e1114"
PANEL = "#141a1f"
PANEL2 = "#182027"
CARD = "#1d262f"
LINE = "#28333d"
TEXT = "#e8eef4"
SUB = "#9aa7b4"
DIM = "#6b7885"
ACCENT = "#33d17a"
ACCENT2 = "#4aa3ff"
WARN = "#f0b429"
ERR = "#ff6b6b"
USER_BG = "#1f3140"
BOT_BG = "#182027"

SCALE = 1.0
PXF = 1.0
FONTS = {}


def dpi_aware():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
        return True
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
            return True
        except Exception:
            return False


def init_scale(root):
    global SCALE, PXF
    try:
        SCALE = max(1.0, root.winfo_fpixels("1i") / 96.0)
    except Exception:
        SCALE = 1.0
    PXF = min(SCALE, 1.6)
    build_fonts(root)
    return SCALE


def px(v):
    return int(round(v * PXF))


def build_fonts(root):
    family = "Microsoft YaHei UI"
    mono = "Consolas"
    FONTS["h1"] = tkfont.Font(root=root, family=family, size=13, weight="bold")
    FONTS["h2"] = tkfont.Font(root=root, family=family, size=11, weight="bold")
    FONTS["body"] = tkfont.Font(root=root, family=family, size=10)
    FONTS["small"] = tkfont.Font(root=root, family=family, size=9)
    FONTS["tiny"] = tkfont.Font(root=root, family=family, size=8)
    FONTS["mono"] = tkfont.Font(root=root, family=mono, size=9)
    return FONTS


def text_widget(parent, height=10, wrap="word", mono=False, bg=PANEL, fg=TEXT):
    return tk.Text(parent, height=height, wrap=wrap, bg=bg, fg=fg, insertbackground=ACCENT, selectbackground="#2c4a63", relief="flat", bd=0, highlightthickness=0, padx=px(10), pady=px(8), font=FONTS["mono"] if mono else FONTS["body"], spacing1=px(2), spacing3=px(2))


def button(parent, text, cmd, kind="ghost", width=None, small=False, icon=None):
    bg, fg, active = CARD, TEXT, PANEL2
    if kind == "primary":
        bg, fg, active = ACCENT, "#07130c", "#2bb76a"
    elif kind == "danger":
        bg, fg, active = "#3a2226", "#ff9b9b", "#4a2a2f"
    b = tk.Button(parent, text=text, command=cmd, bg=bg, fg=fg, activebackground=active, activeforeground=fg, relief="flat", bd=0, highlightthickness=0, cursor="hand2", padx=px(10) if small else px(14), pady=px(4) if small else px(7), font=FONTS["small"] if small else FONTS["body"])
    if width:
        b.configure(width=width)
    if icon:
        try:
            from . import icons
            ph = icons.photo(icon, 15 if small else 17, parent)
            if ph is not None:
                b.configure(image=ph, compound="left")
                b._icon = ph
        except Exception:
            pass
    b.bind("<Enter>", lambda e: b.configure(bg=active))
    b.bind("<Leave>", lambda e: b.configure(bg=bg))
    return b


def entry(parent, width=20, show=None, textvariable=None):
    return tk.Entry(parent, width=width, bg=PANEL2, fg=TEXT, insertbackground=ACCENT, relief="flat", bd=0, highlightthickness=1, highlightbackground=LINE, highlightcolor=ACCENT, font=FONTS["body"], show=show or "", textvariable=textvariable)


def label(parent, text, kind="body", fg=None, bg=None, **kw):
    kw.setdefault("anchor", "w")
    kw.setdefault("justify", "left")
    return tk.Label(parent, text=text, bg=bg or PANEL, fg=fg or TEXT, font=FONTS.get(kind, FONTS["body"]), **kw)


def frame(parent, bg=None, **kw):
    return tk.Frame(parent, bg=bg or PANEL, **kw)


def separator(parent, bg=None, height=1):
    return tk.Frame(parent, bg=bg or LINE, height=height)
