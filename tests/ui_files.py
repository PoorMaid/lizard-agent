import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)


class FakeApp:
    def __init__(self, root):
        self.cfg = type("Cfg", (), {"get": lambda self, k: root})()
        self.attached = []
        self.toasts = []

    def toast(self, text):
        self.toasts.append(str(text))

    def attach_path(self, path):
        self.attached.append(path)

    def attach_paths(self, paths):
        self.attached.extend(paths)


def main():
    d = tempfile.mkdtemp(prefix="lizard-files-")
    os.mkdir(os.path.join(d, "子目录"))
    with open(os.path.join(d, "a.txt"), "w", encoding="utf-8") as f:
        f.write("hello")
    with open(os.path.join(d, "b.py"), "w", encoding="utf-8") as f:
        f.write("print(1)")
    try:
        from ui.files import list_children, search_tree
        rows, err = list_children(d)
        if err or len(rows) != 3 or rows[0]["name"] != "子目录" or not rows[0]["dir"]:
            print("文件页目录排序/识别错误：%r %r" % (rows, err))
            return 1
        sd = tempfile.mkdtemp(prefix="lizard-search-")
        os.mkdir(os.path.join(sd, "nested"))
        with open(os.path.join(sd, "nested", "deep-note.txt"), "w", encoding="utf-8") as f:
            f.write("deep")
        hits, stop = search_tree(sd, "deep-note")
        if len(hits) != 1 or not hits[0]["path"].endswith("deep-note.txt") or stop:
            print("文件页搜索错误：%r %r" % (hits, stop))
            return 1
        hits, stop = search_tree(sd, "deep-note", limit=0)
        if hits:
            print("文件页搜索上限错误")
            return 1
        import threading
        ev = threading.Event()
        ev.set()
        hits, stop = search_tree(sd, "deep-note", cancel=ev)
        if stop != "已取消":
            print("文件页搜索取消错误：%r" % (stop,))
            return 1
    except Exception as e:
        print("文件页列表函数错误：%s" % e)
        return 1
    if sys.platform != "win32":
        print("ui_files.list ok；跳过图形界面部分")
        return 0
    try:
        import tkinter as tk
        from ui import theme
        from ui.files import FilesPanel
    except Exception as e:
        print("跳过 UI 文件页测试：%s" % e)
        return 0
    try:
        root = tk.Tk()
    except Exception as e:
        print("跳过 UI 文件页测试：%s" % e)
        return 0
    root.geometry("900x620")
    root.update()
    theme.init_scale(root)
    app = FakeApp(d)
    panel = FilesPanel(root, app)
    panel.pack(fill="both", expand=True)
    root.update()
    panel.set_root(d)
    root.update()
    items = panel.tree.get_children("")
    if len(items) != 3:
        print("文件页根目录数量错误：%r" % (items,))
        return 1
    dirs = [i for i in items if panel.paths[i]["dir"]]
    if len(dirs) != 1:
        print("目录识别错误")
        return 1
    panel.tree.item(dirs[0], open=True)
    panel.tree.focus(dirs[0])
    panel.on_open()
    root.update()
    if len(panel.tree.get_children(dirs[0])) != 0:
        print("空目录不应有伪子项")
        return 1
    files = [i for i in items if not panel.paths[i]["dir"]]
    panel.tree.selection_set(files)
    panel.tree.focus(files[0])
    panel.use_file(True)
    root.update()
    if len(app.attached) != 2 or not app.attached[0].endswith(".txt") or not app.attached[1].endswith(".py"):
        print("批量附到输入栏失败：%r" % (app.attached,))
        return 1
    panel.tree.selection_set(files[1])
    panel.tree.focus(files[1])
    panel.copy_path()
    root.update()
    panel.up()
    root.update()
    root.destroy()
    print("ui_files ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
