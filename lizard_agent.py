import os
import sys
import traceback

VERSION = "1.15.1"
ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.config import ensure_dirs
from core.logs import LOG


def selftest(with_ui=False):
    try:
        import ui.app
        from core import voice, screen, asr
        import miniaudio
        if getattr(voice, "miniaudio", None) is None:
            raise RuntimeError("miniaudio 不可用：%s" % (getattr(voice, "MINI_ERR", "") or "未知"))
        if with_ui:
            from ui import theme
            theme.dpi_aware()
            from ui.app import App
            app = App()
            app.update()
            if not getattr(app, "_app_icon", None):
                raise RuntimeError("应用图标没有加载，assets/icons/app.png 可能没打进包")
            from ui import icons as iconlib
            if not os.path.isfile(iconlib.path("app")) or iconlib.photo("app", 16, app) is None:
                raise RuntimeError("图标资源缺失或无法读取")
            app.chat.start_assistant()
            app.chat.thinking_start()
            app.update_idletasks()
            app.chat.thinking_start()
            app.update_idletasks()
            body = app.chat.text.get("1.0", "end-1c")
            if body.count("思考中") != 1:
                raise RuntimeError("思考状态行叠加：%d" % body.count("思考中"))
            app.chat.tool_card({"tool": "fs_tree", "args": {"path": ".", "depth": 2}})
            app.chat.card_result({"tool": "fs_tree", "ok": True, "text": "ok"})
            app.chat.thinking_start()
            app.chat.thinking_stop()
            app.chat.end_assistant()
            app.update_idletasks()
            if app.nb.winfo_width() < 260:
                raise RuntimeError("右栏宽度异常：%d" % app.nb.winfo_width())
            if app.chat.winfo_width() < 300:
                raise RuntimeError("聊天区宽度异常：%d" % app.chat.winfo_width())
            if not app.mem.scroll.winfo_exists():
                raise RuntimeError("记忆页缺少滚动条")
            if not app.steps.steps_scroll.winfo_exists():
                raise RuntimeError("步骤页缺少滚动条")
            if not app.diag_panel.winfo_exists():
                raise RuntimeError("诊断页缺失")
            if not app.comp_panel.winfo_exists():
                raise RuntimeError("组件页缺失")
            if not app.file_panel.winfo_exists() or not app.file_panel.tree.winfo_exists():
                raise RuntimeError("文件页缺失")
            if len(app.nb.pages) != 15:
                raise RuntimeError("右栏页签数量错误：%d" % len(app.nb.pages))
            if not hasattr(app.composer, "add_path") or not hasattr(app.composer, "add_paths"):
                raise RuntimeError("输入栏缺少附件入口")
            if not hasattr(app, "attach_paths"):
                raise RuntimeError("应用缺少批量附件入口")
            from core import capabilities
            if not capabilities.get("policy_set") or not capabilities.get("policy_set").get("risky"):
                raise RuntimeError("权限切换没有走确认")
            from ui.settings import Settings
            st = Settings(app, app, "环境")
            st.update_idletasks()
            if not st.py_out.winfo_exists() or not st.py_bar.winfo_exists() or not st.py_cancel_btn.winfo_exists():
                raise RuntimeError("环境页 Python 管理控件缺失")
            if not st.node_out.winfo_exists() or not st.node_bar.winfo_exists() or not st.node_cancel_btn.winfo_exists():
                raise RuntimeError("环境页 Node 管理控件缺失")
            if not st.git_line.winfo_exists():
                raise RuntimeError("环境页 Git 状态控件缺失")
            if not st.go_line.winfo_exists():
                raise RuntimeError("环境页 Go 状态控件缺失")
            if not st.java_line.winfo_exists() or not st.java_install_btn.winfo_exists():
                raise RuntimeError("环境页 Java 管理控件缺失")
            if not st.build_line.winfo_exists() or not st.maven_install_btn.winfo_exists() or not st.gradle_install_btn.winfo_exists():
                raise RuntimeError("环境页构建工具控件缺失")
            st.destroy()
            app.open_search()
            app.update_idletasks()
            win = getattr(app, "search_win", None)
            if win is not None:
                win.update_idletasks()
                win.destroy()
            app.destroy()
        LOG.info("selftest", "打包自检通过%s" % ("（含界面）" if with_ui else ""))
        return 0
    except Exception:
        LOG.err("selftest", "打包自检失败\n" + traceback.format_exc())
        return 1


def run():
    ensure_dirs()
    if "--selftest-ui" in sys.argv:
        return selftest(with_ui=True)
    if "--selftest" in sys.argv:
        return selftest()
    try:
        from ui import theme
        theme.dpi_aware()
        from ui.app import App
        app = App()
        app.mainloop()
    except Exception:
        LOG.err("main", "启动失败\n" + traceback.format_exc())
        try:
            import tkinter.messagebox as mb
            mb.showerror("蜥蜴AI Agent 启动失败", traceback.format_exc()[-1200:])
        except Exception:
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(run())
