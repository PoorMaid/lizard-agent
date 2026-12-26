import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import providers, screen, tools
from core.agent import Agent, IO
from core.config import Store
from core.memory import MEM

cfg = Store()
cfg.set("max_steps", 3)

print("== 环境 ==")
print(tools.sys_info()["text"])
print("OCR:", screen.ocr_status())

print("\n== 工具 ==")
print(tools.fs_list(ROOT)["text"][:300])
print(tools.fs_read(os.path.join(ROOT, "lizard_agent.py"), 0, 5)["text"][:400])
print(tools.run("memory_add", {"text": "测试记忆：蜥蜴AI Agent 用 Python + Tkinter 写", "tags": ["测试"]})["text"])
print(tools.run("memory_search", {"query": "Tkinter"})["text"][:200])
print(tools.sh_run("echo 蜥蜴在线")["text"][:200])
print(tools.fs_write(os.path.join(ROOT, "tests", "_w.txt"), "a\nb\nc\n", "overwrite")["text"])
print(tools.fs_read(os.path.join(ROOT, "tests", "_w.txt"), 0, 2)["text"])
print(tools.fs_search(ROOT, "sync", "*.py")["text"][:200])

print("\n== 引擎 ==")
prov = providers.build(cfg)
print("provider:", prov.key, cfg.get("model"))
try:
    res = prov.chat([{"role": "user", "content": "只回四个字：蜥蜴在线"}], cfg)
    print("reply:", (res.text or "").strip()[:120], "latency=%.1fs" % res.latency)
except Exception as e:
    print("engine fail:", e)

print("\n== Agent 单轮 ==")
events = []


def on_step(item):
    events.append(("step", item.get("title")))
    print("  step:", item.get("title"), "|", (item.get("detail") or "")[:80].replace("\n", " "))


io = IO()
io.on_step = on_step
io.on_final = lambda t: events.append(("final", t[:100]))
io.on_error = lambda t: events.append(("error", t[:200]))
io.on_retry = lambda n, e, w: print("  retry", n, e)
io.approve = lambda name, args: True
agent = Agent(cfg, io=io)
agent.run_turn("用 fs_list 看一下当前项目目录里有什么，然后用一句话总结。", [])
for e in events[-3:]:
    print(" →", e)
print("ok")
