import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import questions


def main():
    if sys.platform != "win32":
        print("跳过 UI 选择题测试：只在 Windows 桌面运行")
        return 0
    try:
        import tkinter as tk
        from ui import ask, theme
    except Exception as e:
        print("跳过 UI 选择题测试：%s" % e)
        return 0
    try:
        root = tk.Tk()
    except Exception as e:
        print("跳过 UI 选择题测试：%s" % e)
        return 0
    root.geometry("900x620")
    root.update()
    theme.init_scale(root)
    spec = questions.normalize({"title": "选一个", "questions": [{"question": "用哪个", "options": [{"label": "甲", "desc": "第一个"}, {"label": "乙", "desc": "第二个"}]}]})
    result = {}
    dialog = ask.AskDialog(root, spec, lambda res: (result.update(res), root.quit()))
    root.update()
    rows = dialog.options[spec["questions"][0]["id"]]
    if len(rows) != 2:
        print("选项数量错误")
        return 1
    rows[1].click()
    for _ in range(30):
        root.update()
        time.sleep(0.02)
        if not dialog.winfo_exists():
            break
    if result.get("answers", {}).get(spec["questions"][0]["id"]) != "乙" or result.get("skipped"):
        print("单选没有自动关闭或结果错误：%r" % result)
        return 1
    if dialog.winfo_exists():
        print("单选后弹窗没有自动关闭")
        return 1
    spec2 = questions.normalize({"title": "多选", "questions": [{"question": "选哪些", "multi": True, "options": [{"label": "A"}, {"label": "B"}]}]})
    result2 = {}
    dialog2 = ask.AskDialog(root, spec2, lambda res: (result2.update(res), root.quit()))
    root.update()
    rows2 = dialog2.options[spec2["questions"][0]["id"]]
    rows2[0].click()
    rows2[1].click()
    root.update()
    if dialog2.winfo_exists() is False:
        print("多选不应自动关闭")
        return 1
    if result2:
        print("多选未确认就回传了")
        return 1
    dialog2.ok_btn.invoke()
    for _ in range(30):
        root.update()
        time.sleep(0.02)
        if not dialog2.winfo_exists():
            break
    if result2.get("answers", {}).get(spec2["questions"][0]["id"]) != ["A", "B"]:
        print("多选结果错误：%r" % result2)
        return 1
    if dialog2.winfo_exists():
        print("多选确认后弹窗没有关闭")
        return 1
    root.destroy()
    print("ui_ask ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
