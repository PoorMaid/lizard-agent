import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import context, engines, plan, providers, toolparse, tools, undo, workspace
from core.agent import Agent, IO
from core.config import Store

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


class Reply(object):
    def __init__(self, text):
        self.text = text
        self.model = "fake"


class FakeProvider(object):
    key = "fake"
    name = "假引擎"

    def __init__(self, script, always=None):
        self.script = list(script)
        self.always = always
        self.sent = []

    def chat(self, messages, cfg, on_delta=None, cancel=None):
        self.sent.append([dict(m) for m in messages])
        if self.always is not None:
            raise self.always
        if not self.script:
            return Reply("（没了）")
        item = self.script.pop(0)
        if isinstance(item, Exception):
            raise item
        if on_delta:
            on_delta(item)
        return Reply(item)


def make_cfg(d):
    cfg = Store(path=os.path.join(d, "c.json"))
    cfg.set("workdir", d)
    cfg.set("max_steps", 4)
    cfg.set("approve_mode", "yolo")
    return cfg


def test_loop_tool():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    undo.clear()
    fake = FakeProvider([
        '```json\n{"tool":"fs_write","args":{"path":"note.txt","content":"你好","mode":"overwrite"}}\n```',
        "已经写好了，文件在 note.txt。",
    ])
    providers_build = providers.build
    providers.build = lambda cfg: fake
    try:
        finals = []
        io = IO()
        io.on_final = finals.append
        a = Agent(cfg, history=[], io=io)
        a.run_turn("写个文件")
    finally:
        providers.build = providers_build
    ck("loop.tool_file", os.path.isfile(os.path.join(d, "note.txt")))
    ck("loop.final", finals and "写好了" in finals[0], finals)
    ck("loop.tool_obs", any("工具观察 fs_write" in (m.get("content") or "") for m in fake.sent[-1]))
    ck("loop.undo_stack", bool(undo.last(1)))
    res = undo.undo()
    ck("loop.undo_created", res["ok"] and not os.path.exists(os.path.join(d, "note.txt")), res)


def test_loop_failover():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    bad = FakeProvider([], always=providers.ProviderError("429 限流", 429, True))
    good = FakeProvider(["换个线路也能答。"])
    providers_build = providers.build
    makers = engines.make
    providers.build = lambda cfg: bad
    engines.make = lambda eid, cfg, model=None: (good, cfg)
    try:
        finals = []
        notes = []
        io = IO()
        io.on_final = finals.append
        io.on_step = notes.append
        a = Agent(cfg, history=[], io=io)
        a.run_turn("随便问一句")
    finally:
        providers.build = providers_build
        engines.make = makers
    ck("failover.final", finals and "换个线路" in finals[0], finals)
    ck("failover.note", any("换线" in (n.get("title") or "") for n in notes), [n.get("title") for n in notes])


def test_loop_compact():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    cfg.set("context_budget", 4000)
    cfg.set("max_history", 30)
    hist = []
    for i in range(8):
        hist.append({"role": "user", "content": ("很早的问题%d" % i) * 100})
        hist.append({"role": "assistant", "content": ("很早的回答%d" % i) * 100})
    fake = FakeProvider(["这是旧对话摘要：做过 A 与 B。", "继续干。"])
    providers_build = providers.build
    providers.build = lambda cfg: fake
    try:
        finals = []
        steps = []
        io = IO()
        io.on_final = finals.append
        io.on_step = steps.append
        a = Agent(cfg, history=hist, io=io)
        a.run_turn("接着上回继续")
    finally:
        providers.build = providers_build
    ck("compact.final", finals and "继续干" in finals[0], finals)
    ck("compact.digest", a.digest.startswith("这是旧对话摘要"), a.digest)
    ck("compact.block_sent", any("更早对话摘要" in (m.get("content") or "") for m in fake.sent[-1]))
    ck("compact.note", any("压成摘要" in (s.get("title") or "") for s in steps))


def test_loop_plan_save():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    plan.forget()

    class IO3(IO):
        pass

    io = IO3()
    seen = []
    io.plan = lambda items: seen.append(items)
    a = Agent(cfg, io=io)
    a._special("plan_set", {"items": [{"text": "第一步", "status": "doing"}]})
    plan.save(seen[0], "")
    ck("plan.saved", plan.load("") and plan.load("")[0]["text"] == "第一步")
    plan.forget()


def main():
    test_loop_tool()
    test_loop_failover()
    test_loop_compact()
    test_loop_plan_save()
    print("\n失败 %d 项" % len(FAILS))
    if FAILS:
        print("失败项：" + ", ".join(FAILS))
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
