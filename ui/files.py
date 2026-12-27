import os
import queue
import subprocess
import threading
import time
import tkinter as tk
from tkinter import ttk

from . import theme

SKIP_DIRS = {".git", "node_modules", "__pycache__", ".venv", "venv"}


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


def search_tree(root, query, limit=300, max_seconds=8, cancel=None):
    q = str(query or "").strip().lower()
    if not q or not root or limit <= 0:
        return [], ""
    rows = []
    stop = ""
    started = time.monotonic()
    seen_dirs = 0
    for base, names, files in os.walk(root, onerror=lambda _e: None):
        if cancel is not None and cancel.is_set():
            return rows, "已取消"
        seen_dirs += 1
        if seen_dirs > 6000:
            stop = "目录过多，已停止"
            break
        if time.monotonic() - started > max_seconds:
            stop = "搜索超过 %d 秒，已停止" % max_seconds
            break
        names[:] = sorted([n for n in names if n not in SKIP_DIRS], key=str.lower)
        files.sort(key=str.lower)
        for name in names + files:
            if q not in name.lower():
                continue
            path = os.path.join(base, name)
            is_dir = os.path.isdir(path)
            try:
                size = "" if is_dir else _human(os.path.getsize(path))
            except Exception:
                size = ""
            rows.append({"name": name, "path": path, "rel": os.path.relpath(path, root), "dir": is_dir, "size": size})
            if len(rows) >= limit:
                stop = "结果超过 %d 条，已截断" % limit
                return rows, stop
    return rows, stop


class FilesPanel(tk.Frame):
    page_name = "文件"

    def __init__(self, master, app):
        tk.Frame.__init__(self, master, bg=theme.PANEL)
        self.app = app
        self.root = ""
        self.paths = {}
        self.query = tk.StringVar()
        self._search_stop = None
        self._search_q = None
        self._search_after = None
        self._search_token = 0
        head = theme.frame(self)
        head.pack(fill="x", padx=theme.px(8), pady=(theme.px(8), theme.px(4)))
        theme.label(head, "工作区文件", "small", fg=theme.SUB).pack(side="left")
        theme.button(head, "刷新", self.refresh, small=True).pack(side="right")
        theme.button(head, "上一级", self.up, small=True).pack(side="right", padx=(theme.px(4), 0))
        theme.button(head, "选择", self.pick_root, small=True).pack(side="right", padx=(theme.px(4), 0))
        theme.button(head, "打开", self.open_root, small=True).pack(side="right", padx=(theme.px(4), 0))
        srow = theme.frame(self)
        srow.pack(fill="x", padx=theme.px(8), pady=(0, theme.px(4)))
        self.query_ent = theme.entry(srow, width=18, textvariable=self.query)
        self.query_ent.pack(side="left", fill="x", expand=True)
        self.query_ent.bind("<Return>", lambda _e: self.search())
        theme.button(srow, "搜索", self.search, small=True).pack(side="left", padx=(theme.px(4), 0))
        theme.button(srow, "清除", self.clear_search, small=True).pack(side="left", padx=(theme.px(4), 0))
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
        self.tree = ttk.Treeview(box, columns=("size", "kind"), show="tree headings", selectmode="extended", style="Lizard.Treeview")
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
        if wd and os.path.isdir(wd):
            return wd
        home = os.path.expanduser("~")
        return home if home and os.path.isdir(home) else os.getcwd()

    def set_root(self, path):
        p = str(path or "").strip()
        self.root = p if p and os.path.isdir(p) else self.work_root()
        self.refresh()

    def _cancel_search(self):
        self._search_token += 1
        if self._search_stop is not None:
            self._search_stop.set()
            self._search_stop = None
        if self._search_after is not None:
            try:
                self.after_cancel(self._search_after)
            except Exception:
                pass
            self._search_after = None

    def refresh(self):
        self._cancel_search()
        self.query.set("")
        if not self.root or not os.path.isdir(self.root):
            self.root = self.work_root()
        self.tree.delete(*self.tree.get_children())
        self.paths = {}
        self.path_lbl.configure(text=self.root)
        self._load("", self.root)

    def search(self):
        q = self.query.get().strip()
        if not q:
            self.refresh()
            return
        self._cancel_search()
        self.tree.delete(*self.tree.get_children())
        self.paths = {}
        self.path_lbl.configure(text="搜索 “%s” …" % q)
        stop_event = threading.Event()
        self._search_stop = stop_event
        self._search_q = queue.Queue()
        token = self._search_token
        root = self.root or self.work_root()

        def work():
            rows, stop = search_tree(root, q, cancel=stop_event)
            if token == self._search_token:
                self._search_q.put((rows, stop))

        threading.Thread(target=work, daemon=True).start()
        self._poll_search(token)

    def _poll_search(self, token):
        if token != self._search_token or not self.winfo_exists():
            return
        try:
            rows, stop = self._search_q.get_nowait()
        except queue.Empty:
            self._search_after = self.after(80, lambda: self._poll_search(token))
            return
        for row in rows:
            iid = self.tree.insert("", "end", text=row.get("rel") or row["name"], values=(row["size"], "目录" if row["dir"] else "文件"))
            self.paths[iid] = row
        extra = " · " + stop if stop else ""
        self.path_lbl.configure(text="搜索 “%s”：%d 项%s" % (self.query.get().strip(), len(rows), extra))
        self._search_after = None

    def clear_search(self):
        self.query.set("")
        self.refresh()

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

    def selected_nodes(self):
        ids = list(self.tree.selection())
        if not ids:
            fid = self.tree.focus()
            if fid:
                ids = [fid]
        return [self.paths[i] for i in ids if i in self.paths]

    def on_double(self, _e=None):
        iid = self.tree.focus()
        node = self.paths.get(iid)
        if not node:
            return
        if node.get("dir"):
            if self.query.get().strip():
                self.set_root(node["path"])
            else:
                self.tree.item(iid, open=not self.tree.item(iid, "open"))
                if self.tree.item(iid, "open"):
                    self.on_open()
        else:
            self.use_file(True)

    def use_file(self, attach=True):
        nodes = self.selected_nodes()
        if attach:
            paths = [n["path"] for n in nodes if not n.get("dir")]
            if not paths:
                return
            try:
                if hasattr(self.app, "attach_paths"):
                    self.app.attach_paths(paths)
                else:
                    for p in paths:
                        self.app.attach_path(p)
            except Exception as e:
                self.app.toast("附加失败：%s" % str(e)[:80])
        elif nodes:
            self.open_path(nodes[0]["path"])

    def copy_path(self):
        nodes = self.selected_nodes()
        if not nodes:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append("\n".join(n["path"] for n in nodes))
            self.app.toast("路径已复制" if len(nodes) == 1 else "%d 条路径已复制" % len(nodes))
        except Exception:
            pass

    def pick_root(self):
        from tkinter import filedialog
        p = filedialog.askdirectory(title="选择工作目录", initialdir=self.root or None, mustexist=True, parent=self.winfo_toplevel())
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
            if iid not in self.tree.selection():
                self.tree.selection_set(iid)
            self.tree.focus(iid)
            try:
                self.menu.tk_popup(event.x_root, event.y_root)
            finally:
                self.menu.grab_release()
