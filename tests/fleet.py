import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import engines
from core.config import DEFAULTS
from core.fleet import Fleet, FleetIO


class Cfg:
    def __init__(self, data):
        self.data = data

    def get(self, k, d=None):
        return self.data.get(k, d)

    def set(self, k, v):
        self.data[k] = v


def main():
    data = dict(DEFAULTS)
    cfg = Cfg(data)
    print("== 引擎体检 ==")
    for r in engines.ping_all(cfg):
        print("  %-12s ok=%-5s %5.2fs %s %s" % (r["id"], r["ok"], r["sec"], r["model"], r["err"]))
    print("== 编队 ==")
    io = FleetIO()
    t0 = time.time()
    events = []

    def ev(e):
        events.append(e.get("kind"))
        k = e.get("kind")
        if k == "plan":
            print("  规划 %d 路：%s" % (len(e.get("steps") or []), [s["role"] for s in e["steps"]]))
        elif k == "worker_start":
            print("  开跑第 %s 路 %s @%s" % (e.get("tag"), e.get("role"), e.get("engine")))
        elif k == "worker_done":
            print("  %s 第 %s 路 %s %.1fs %s" % ("✓" if e.get("ok") else "✗", e.get("tag"), e.get("role"), e.get("sec") or 0, (e.get("err") or "")[:80]))
        elif k == "merge_start":
            print("  合并中 @%s" % e.get("engine"))

    io.on_event = ev
    final = {}

    def fin(t):
        final["text"] = t
        print("  最终 %d 字" % len(t))

    io.on_final = fin
    io.on_error = lambda t: print("  ERR", t)
    f = Fleet(cfg, io)
    f.run("给一个 Windows 上自动备份指定文件夹的可行做法，说清工具、命令和注意点")
    print("  用时 %.1fs 事件数 %d usage %s" % (time.time() - t0, len(events), f.usage))
    text = final.get("text") or ""
    print("== 结果前 400 字 ==")
    print(text[:400])
    assert text, "没有最终结果"
    assert "worker_done" in events, "没有工人完成事件"
    assert len([r for r in f.results if r and r.get("text")]) >= 2, "有效路子不足"
    print("ok")


if __name__ == "__main__":
    main()
