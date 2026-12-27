import os
import subprocess
import tkinter as tk
from tkinter import ttk

from . import theme

def _human(n):
    try:
        n = float(n)
    except Exception:
        return ""
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return "%.1f%s" % (n, unit)
        n /= 1024.0
    return ""


def list_children(path, limit=500):
    rows = []
    try:
        with os.scandir(path) as it:
            items = list(it)
    except Exception as e:
        return [], "读取失败：%s" % e
    dirs = []
    files = []
    for it in items:
        try:
            if it.is_dir():
                dirs.append(it)
            else:
                files.append(it)
        except Exception:
            continue
    dirs.sort(key=lambda x: x.name.lower())
    files.sort(key=lambda x: x.name.lower())
    for it in dirs + files:
        if len(rows) >= limit:
            break
        try:
            is_dir = it.is_dir()
            size = "" if is_dir else _human(it.stat().st_size)
        except Exception:
            is_dir = False
            size = ""
        rows.append({"name": it.name, "path": it.path, "dir": is_dir, "size": size})
    return rows, ""


class FilesPanel(tk.Frame):
    page_name = "文件"

    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.root = ""
        self.paths = {}
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(8), pady=(theme.px(8), theme.px(4)))
        theme.label(head, "工作区文件", "small", fg=theme.SUB).pack(side="left")
        theme.button(head, "刷新", self.refresh, small=True).pack(side="right")
        theme.button(head, "上一级", self.up, small=True).pack(side="right", padx=(theme.px(4), 0))
        theme.button(head, "选择", self.pick_root, small=True).pack(side="right", padx=(theme.px(4), 0))
        theme.button(head, "打开", self.open_root, small=True).pack(side="right", padx=(theme.px(4), 0))
        self.path_lbl = theme.label(self, "", "tiny", fg=theme.DIM, wraplength=theme.px(390), justify="left")
        self.path_lbl.pack(fill="x", padx=theme.px(10), pady=(0, theme.px(4)))
        box = theme.frame(self)
        box.pack(fill="both", expand=True, padx=theme.px(6), pady=(0, theme.px(6)))
        style = ttk.Style(self)
        try:
            if "clam" in style.theme_names():
                style.theme_use("clam")
        except Exception:
            pass
        style.configure("Lizard.Treeview", background=theme.PANEL2, fieldbackground=theme.PANEL2, foreground=theme.TEXT, borderwidth=0, relief="flat", rowheight=theme.px(22), font=theme.FONTS["tiny"])
        style.map("Lizard.Treeview", background=[("selected", "#26455c")], foreground=[("selected", "#ffffff")])
        style.configure("Lizard.Treeview.Heading", background=theme.CARD, foreground=theme.SUB, relief="flat", borderwidth=0, font=theme.FONTS["tiny"])
        style.map("Lizard.Treeview.Heading", background=[("active", theme.PANEL2)])
        style.configure("Lizard.Vertical.TScrollbar", background=theme.CARD, troughcolor=theme.PANEL2, bordercolor=theme.PANEL2, arrowcolor=theme.SUB)
        self.tree = ttk.Treeview(box, columns=("size", "kind"), show="tree headings", selectmode="browse", style="Lizard.Treeview")
        self.tree.heading("#0", text="名称", anchor="w")
        self.tree.heading("size", text="大小", anchor="e")
        self.tree.heading("kind", text="类型", anchor="w")
        self.tree.column("#0", width=theme.px(230), minwidth=theme.px(120), stretch=True)
        self.tree.column("size", width=theme.px(70), minwidth=theme.px(50), anchor="e")
        self.tree.column("kind", width=theme.px(55), minwidth=theme.px(40), anchor="w")
        bar = ttk.Scrollbar(box, orient="vertical", command=self.tree.yview, style="Lizard.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=bar.set)
        self.tree.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.tree.bind("<<TreeviewOpen>>", self.on_open)
        self.tree.bind("<Double-1>", self.on_double)
        self.tree.bind("<Button-3>", self.popup)
        self.menu = tk.Menu(self, tearoff=0, bg=theme.PANEL2, fg=theme.TEXT, activebackground="#26455c", activeforeground="#ffffff", bd=0)
        self.menu.add_command(label="附到输入栏", command=lambda: self.use_file(True))
        self.menu.add_command(label="复制路径", command=self.copy_path)
        self.menu.add_command(label="用系统打开", command=lambda: self.use_file(False))
        self.menu.add_separator()
        self.menu.add_command(label="刷新", command=self.refresh)
        self.refresh()

    def work_root(self):
        try:
            wd = (self.app.cfg.get("workdir") or "").strip()
        except Exception:
            wd = ""
        return wd if wd and os.path.isdir(wd) else os.getcwd()

    def set_root(self, path):
        p = str(path or "").strip()
        self.root = p if p and os.path.isdir(p) else self.work_root()
        self.refresh()

    def refresh(self):
        if not self.root or not os.path.isdir(self.root):
            self.root = self.work_root()
        self.tree.delete(*self.tree.get_children())
        self.paths = {}
        self.path_lbl.configure(text=self.root)
        self._load("", self.root)

    def _load(self, parent, path):
        rows, err = list_children(path)
        if err:
            self.app.toast(err)
            return
        for row in rows:
            iid = self.tree.insert(parent, "end", text=row["name"], values=(row["size"], "目录" if row["dir"] else "文件"))
            self.paths[iid] = row
            if row["dir"]:
                self.tree.insert(iid, "end", text="…")

    def on_open(self, _e=None):
        iid = self.tree.focus()
        node = self.paths.get(iid)
        if not node or not node.get("dir"):
            return
        kids = self.tree.get_children(iid)
        if kids and self.tree.item(kids[0], "text") == "…":
            self.tree.delete(kids[0])
            self._load(iid, node["path"])

    def on_double(self, _e=None):
        iid = self.tree.focus()
        node = self.paths.get(iid)
        if not node:
            return
        if node.get("dir"):
            self.tree.item(iid, open=not self.tree.item(iid, "open"))
            if self.tree.item(iid, "open"):
                self.on_open()
        else:
            self.use_file(True)

    def use_file(self, attach=True):
        iid = self.tree.focus()
        node = self.paths.get(iid)
        if not node:
            return
        path = node["path"]
        if attach:
            if node.get("dir"):
                return
            try:
                self.app.attach_path(path)
            except Exception as e:
                self.app.toast("附加失败：%s" % str(e)[:80])
        else:
            self.open_path(path)

    def copy_path(self):
        iid = self.tree.focus()
        node = self.paths.get(iid)
        if not node:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append(node["path"])
            self.app.toast("路径已复制")
        except Exception:
            pass

    def pick_root(self):
        from tkinter import filedialog
        p = filedialog.askdirectory(title="选择工作目录", initialdir=self.root or None, mustexist=True)
        if not p:
            return
        self.set_root(p)
        try:
            self.app.cfg.set("workdir", os.path.normpath(p))
            self.app.cfg.save()
            self.app.toast("工作目录已切换")
        except Exception as e:
            self.app.toast("保存工作目录失败：%s" % str(e)[:80])

    def open_root(self):
        if self.root:
            self.open_path(self.root)

    def open_path(self, path):
        try:
            if os.name == "nt":
                os.startfile(path)
            else:
                subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception as e:
            self.app.toast("打开失败：%s" % str(e)[:80])

    def up(self):
        if not self.root:
            return
        parent = os.path.dirname(os.path.normpath(self.root))
        if parent and os.path.isdir(parent):
            self.set_root(parent)

    def popup(self, event):
        iid = self.tree.identify_row(event.y)
        if iid:
            self.tree.selection_set(iid)
            self.tree.focus(iid)
            try:
                self.menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.menu.grab_release()
