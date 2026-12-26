import os
import sys
import traceback

VERSION = "1.12.0"
ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.config import ensure_dirs
from core.logs import LOG


def run():
    ensure_dirs()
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
        raise


if __name__ == "__main__":
    run()
