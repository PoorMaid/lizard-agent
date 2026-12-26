import os
import sys
import traceback

VERSION = "1.14.1"
ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.config import ensure_dirs
from core.logs import LOG


def selftest():
    try:
        import ui.app
        from core import voice, screen, asr
        import miniaudio
        if getattr(voice, "miniaudio", None) is None:
            raise RuntimeError("miniaudio 不可用：%s" % (getattr(voice, "MINI_ERR", "") or "未知"))
        LOG.info("selftest", "打包自检通过")
        return 0
    except Exception:
        LOG.err("selftest", "打包自检失败\n" + traceback.format_exc())
        return 1


def run():
    ensure_dirs()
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
