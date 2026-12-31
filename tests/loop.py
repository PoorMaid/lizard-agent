import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import context, engines, plan, providers, taskrun, toolparse, tools, undo, workspace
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
        steps = []
        io = IO()
        io.on_final = finals.append
        io.on_step = steps.append
        a = Agent(cfg, history=[], io=io)
        a.run_turn("写个文件")
    finally:
        providers.build = providers_build
    ck("loop.tool_file", os.path.isfile(os.path.join(d, "note.txt")))
    ck("loop.final", finals and "写好了" in finals[0], finals)
    done_steps = [x.get("title") for x in steps if x.get("kind") == "llm_done"]
    ck("loop.llm_one", len(done_steps) == 2 and len(set(done_steps)) == 2, done_steps)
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


def test_loop_flow():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    undo.clear()
    open(os.path.join(d, "old.txt"), "w", encoding="utf-8").write("旧内容")
    spec = {"tool": "flow_run", "args": {"title": "两路", "nodes": [
        {"id": "a", "tool": "fs_list", "args": {"path": "."}},
        {"id": "b", "tool": "fs_read", "args": {"path": "missing.txt"}},
        {"id": "c", "tool": "fs_write", "args": {"path": "make.txt", "content": "兜底", "mode": "overwrite"}, "deps": ["b"], "when": "b.fail"},
        {"id": "e", "tool": "fs_exists", "args": {"path": "make.txt"}, "deps": ["c"], "when": "c.ok"},
    ]}}
    fake = FakeProvider([
        "```json\n%s\n```" % json.dumps(spec, ensure_ascii=False),
        "流程跑完了，缺的文件已经补上。",
    ])
    providers_build = providers.build
    providers.build = lambda cfg: fake
    try:
        finals = []
        steps = []
        io = IO()
        io.on_final = finals.append
        io.on_step = steps.append
        a = Agent(cfg, history=[], io=io)
        a.run_turn("按流程补文件")
    finally:
        providers.build = providers_build
    ck("loop.flow_file", os.path.isfile(os.path.join(d, "make.txt")))
    ck("loop.flow_final", finals and "补上" in finals[0], finals)
    flow_steps = [x for x in steps if str(x.get("title", "")).startswith("流程 ")]
    ck("loop.flow_steps", len(flow_steps) >= 4, len(flow_steps))
    ck("loop.flow_obs", any("各节点输出" in (m.get("content") or "") or "流程「两路」" in (m.get("content") or "") for m in fake.sent[-1]))


def test_loop_ask_batch():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    spec = {"tool": "ask_batch", "args": {"asks": [
        {"title": "第一组", "questions": [{"question": "用什么语言", "options": ["Python", "Go"]}]},
        {"title": "第二组", "questions": [{"question": "要不要测试", "options": ["要", "不要"]}]},
    ]}}
    fake = FakeProvider([
        "```json\n%s\n```" % json.dumps(spec, ensure_ascii=False),
        "好，按你选的来。",
    ])
    providers_build = providers.build
    providers.build = lambda cfg: fake
    asked = []
    payloads = []

    class IO2(IO):
        pass

    try:
        io = IO2()
        def ask(spec):
            asked.append(spec.get("title"))
            payloads.append(dict(spec))
            return {"answers": {spec["questions"][0]["id"]: [spec["questions"][0]["options"][0]["label"]]}}
        io.ask = ask
        a = Agent(cfg, history=[], io=io)
        a.run_turn("两个问题")
    finally:
        providers.build = providers_build
    ck("loop.batch_twice", len(asked) == 2, asked)
    ck("loop.batch_number", [q for q in asked if q == "第一组"] and [q for q in asked if q == "第二组"], asked)
    ck("loop.batch_obs", any("连续答完了 2 步" in (m.get("content") or "") for m in fake.sent[-1]))
    ck("loop.batch_trail", len(payloads) == 2 and payloads[1].get("trail") == "Python", [p.get("trail") for p in payloads])


def test_loop_ask_each_turn():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    one = {"tool": "ask_user", "args": {"title": "选范围", "questions": [{"question": "清哪边", "options": [{"label": "日志", "desc": "只删日志"}, {"label": "下载", "desc": "清理下载"}]}]}}
    fake = FakeProvider([
        "```json\n%s\n```" % json.dumps(one, ensure_ascii=False), "第一轮好了。",
        "```json\n%s\n```" % json.dumps(one, ensure_ascii=False), "第二轮好了。",
    ])
    providers_build = providers.build
    providers.build = lambda cfg: fake
    asked = []
    try:
        io = IO()
        def ask(spec):
            asked.append(spec.get("title"))
            payloads.append(dict(spec))
            return {"answers": {spec["questions"][0]["id"]: [spec["questions"][0]["options"][0]["label"]]}}
        io.ask = ask
        a = Agent(cfg, history=[], io=io)
        a.run_turn("清理一下")
        a.run_turn("再清理一下")
    finally:
        providers.build = providers_build
    ck("loop.ask_each_turn", len(asked) == 2, asked)


def test_loop_scope_guard():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    scan = {"tool": "fs_list", "args": {"path": d}}
    ask = {"tool": "ask_user", "args": {"title": "选范围", "questions": [{"question": "清哪边", "options": [{"label": "日志", "desc": "只删日志"}, {"label": "下载", "desc": "清理下载"}]}]}}
    fake = FakeProvider([
        "```json\n%s\n```" % json.dumps(scan, ensure_ascii=False),
        "```json\n%s\n```" % json.dumps(ask, ensure_ascii=False),
        "按你选的做完了。",
    ])
    providers_build = providers.build
    providers.build = lambda cfg: fake
    asked = []
    try:
        io = IO()
        io.ask = lambda spec: asked.append(spec.get("title")) or {"answers": {"清哪边": ["日志"]}}
        a = Agent(cfg, history=[], io=io)
        a.run_turn("清理一下")
    finally:
        providers.build = providers_build
    ck("loop.scope_guard_ask", len(asked) == 1, asked)
    ck("loop.scope_guard_block", any("先别动手" in (m.get("content") or "") for m in fake.sent[-1]))


def test_loop_tool_leak():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    fake = FakeProvider([
        "先解释一下，然后再调用。\n```lizard\n{\"tool\":\"ask_batch\",\"args\":{\"asks\":[{\"title\":\"x\",\"questions\":[{\"title\":\"a\"}]}]}}\n```",
        "已经按正规格式处理好了。",
    ])
    providers_build = providers.build
    providers.build = lambda cfg: fake
    try:
        finals = []
        resets = []
        io = IO()
        io.on_final = finals.append
        io.on_stream_reset = lambda: resets.append(1)
        a = Agent(cfg, history=[], io=io)
        a.run_turn("清理一下")
    finally:
        providers.build = providers_build
    ck("loop.leak_final", finals and "正规格式" in finals[0], finals)
    ck("loop.leak_raw_hidden", finals and "\"tool\"" not in finals[0] and "```lizard" not in finals[0], finals)
    ck("loop.leak_reset", bool(resets), resets)


def test_loop_auto_verify():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    cfg.set("verify", {"commands": ["python3 -c \"print('VERIFY_OK')\""], "auto": True})
    undo.clear()
    fake = FakeProvider(['```json\n{"tool":"fs_write","args":{"path":"a.txt","content":"1","mode":"overwrite"}}\n```', "写完了。"])
    providers_build = providers.build
    providers.build = lambda cfg: fake
    try:
        io = IO()
        steps = []
        io.on_step = steps.append
        a = Agent(cfg, history=[], io=io)
        a.run_turn("写个文件")
    finally:
        providers.build = providers_build
    joined = "\n".join(m.get("content") or "" for m in fake.sent[-1])
    ck("loop.verify_ran", "自动校验" in joined and "VERIFY_OK" in joined, joined[-300:])
    ck("loop.verify_step", any("自动校验" in str(x.get("title")) for x in steps), [x.get("title") for x in steps])


def test_loop_approval_pause():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    cfg.set("approve_mode", "strict")
    undo.clear()
    store = taskrun.Store(os.path.join(d, "tasks"))
    task = taskrun.new(store, "pause", "等待确认", "写文件前要人工确认")
    fake = FakeProvider(['```json\n{"tool":"fs_write","args":{"path":"x.txt","content":"1","mode":"overwrite"}}\n```', "先停在这里。"])
    providers_build = providers.build
    providers.build = lambda cfg: fake
    try:
        io = IO()
        io.approve = lambda name, args: False
        a = Agent(cfg, history=[], io=io, session_id="pause", task_store=store)
        a.task = task
        a.run_turn("写文件")
    finally:
        providers.build = providers_build
    ck("loop.approval_pause", task.get("status") == "paused", task.get("status"))
    ck("loop.approval_note", "等待用户确认" in (task.get("version_note") or ""), task.get("version_note"))


def test_loop_auto_recover():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    fake = FakeProvider(['```json\n{"tool":"sys_info","args":{}}\n```', "环境看完了。"])
    providers_build = providers.build
    tools_run = tools.run
    hits = {"n": 0}

    def flaky(name, args, **kw):
        if name == "sys_info" and hits["n"] == 0:
            hits["n"] += 1
            return {"ok": False, "text": "连接超时，请稍后重试"}
        return tools_run(name, args, **kw)

    providers.build = lambda cfg: fake
    tools.run = flaky
    try:
        steps = []
        finals = []
        io = IO()
        io.on_step = steps.append
        io.on_final = finals.append
        a = Agent(cfg, history=[], io=io)
        a.run_turn("看看环境")
    finally:
        providers.build = providers_build
        tools.run = tools_run
    ck("loop.auto_recover_calls", hits["n"] == 1 and any("自动补偿" in str(x.get("title")) for x in steps), hits)
    ck("loop.auto_recover_final", finals and "环境看完了" in finals[-1], finals)


def test_loop_resume_intent():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    store = taskrun.Store(os.path.join(d, "tasks"))
    task = taskrun.new(store, "resume", "继续干", "把剩下的做完", steps=[{"text": "第一步", "status": "pending"}, {"text": "第二步", "status": "pending"}])
    taskrun.pause(task, "先停")
    fake = FakeProvider(["接着做完了。"])
    providers_build = providers.build
    providers.build = lambda cfg: fake
    try:
        a = Agent(cfg, history=[], io=IO(), session_id="resume", task_store=store)
        a.task = task
        a.run_turn("继续")
    finally:
        providers.build = providers_build
    ck("loop.resume_status", task.get("status") == "active", task.get("status"))
    ck("loop.resume_point", any("用户要求继续" in (x.get("title") or "") for x in task.get("recovery") or []), task.get("recovery"))


def test_loop_multi_tool():
    d = tempfile.mkdtemp()
    cfg = make_cfg(d)
    undo.clear()
    two = ("```lizard\n{\"tool\":\"fs_write\",\"args\":{\"path\":\"one.txt\",\"content\":\"1\",\"mode\":\"overwrite\"}}\n```\n"
           "```lizard\n{\"tool\":\"fs_write\",\"args\":{\"path\":\"two.txt\",\"content\":\"2\",\"mode\":\"overwrite\"}}\n```")
    fake = FakeProvider([two, "两个文件都写好了。"])
    providers_build = providers.build
    providers.build = lambda cfg: fake
    try:
        finals = []
        io = IO()
        io.on_final = finals.append
        a = Agent(cfg, history=[], io=io)
        a.run_turn("一次写两个文件")
    finally:
        providers.build = providers_build
    ck("loop.multi_files", os.path.isfile(os.path.join(d, "one.txt")) and os.path.isfile(os.path.join(d, "two.txt")))
    ck("loop.multi_one_call", len(fake.sent) == 2, len(fake.sent))
    ck("loop.multi_final", finals and "写好了" in finals[0], finals)


def main():
    test_loop_tool()
    test_loop_failover()
    test_loop_compact()
    test_loop_plan_save()
    test_loop_flow()
    test_loop_ask_batch()
    test_loop_ask_each_turn()
    test_loop_scope_guard()
    test_loop_tool_leak()
    test_loop_auto_verify()
    test_loop_approval_pause()
    test_loop_auto_recover()
    test_loop_resume_intent()
    test_loop_multi_tool()
    print("\n失败 %d 项" % len(FAILS))
    if FAILS:
        print("失败项：" + ", ".join(FAILS))
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
