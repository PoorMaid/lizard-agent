import os
import sys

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
    rows[0].desc.event_generate("<Button-1>", x=2, y=2)
    root.update()
    if dialog.answers.get(spec["questions"][0]["id"]) != "甲":
        print("点击说明文字没有写入答案：%r" % dialog.answers)
        return 1
    rows[1].click()
    root.update()
    if dialog.answers.get(spec["questions"][0]["id"]) != "乙":
        print("点击没有写入答案：%r" % dialog.answers)
        return 1
    if rows[1].marker.cget("text") != "●":
        print("选中标记没有更新")
        return 1
    dialog.event_generate("<Key>", keysym="1")
    root.update()
    if dialog.answers.get(spec["questions"][0]["id"]) != "甲":
        print("数字键没有写入答案：%r" % dialog.answers)
        return 1
    rows[1].click()
    root.update()
    dialog.done(False)
    root.update()
    if result.get("answers", {}).get(spec["questions"][0]["id"]) != "乙" or result.get("skipped"):
        print("提交结果错误：%r" % result)
        return 1
    root.destroy()
    print("ui_ask ok")
    return 0


if __name__ == "__main__":
    sys.exit(main())
