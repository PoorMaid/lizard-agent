import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import diff, errors, plan, policy, project, prompts, questions, tools
from core.agent import Agent
from core.config import Sessions, Store
from core.memory import MEM
from core.tasks import TaskManager

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def test_config():
    d = tempfile.mkdtemp()
    st = Store(path=os.path.join(d, "c.json"))
    ck("config.typed", st.get_int("max_steps", 8, 1, 30) == 8 and st.get_bool("stream") is True)
    st.set("max_steps", 999)
    st.set("provider", "nope")
    iss = st.validate()
    ck("config.validate", st.get("max_steps") == 30 and st.get("provider") == "pollinations" and len(iss) >= 2, iss)
    st.set("temperature", "abc")
    st.validate()
    ck("config.bad_value", abs(st.get_float("temperature") - 0.6) < 1e-6)
    ck("config.version", int(st.get("config_version")) == 3)


def test_sessions():
    d = tempfile.mkdtemp()
    s = Sessions(root=os.path.join(d, "s"), titles=os.path.join(d, "t.json"))
    s.append("s1", {"role": "user", "text": "整理本周报错日志", "ts": 1})
    s.append("s1", {"role": "assistant", "text": "已按模块分组，重点看 TimeoutError", "ts": 2})
    s.rename("s1", "日志整理")
    ck("session.list", s.list()[0]["title"] == "日志整理")
    ck("session.search_title", len(s.search("日志")) == 1)
    ck("session.search_body", len(s.search("timeouterror")) == 1)
    p = s.export_md("s1", os.path.join(d, "a.md"))
    body = open(p, encoding="utf-8").read()
    ck("session.export", "# 日志整理" in body and "TimeoutError" in body)


def test_tasks():
    tm = TaskManager()
    state = {"n": 0}

    def slow(cancel):
        for _ in range(30):
            if cancel.is_set():
                return
            state["n"] += 1
            time.sleep(0.02)

    t = tm.spawn("a", slow, exclusive=True)
    ck("task.started", t is not None and tm.alive("a"))
    ck("task.exclusive", tm.spawn("a", slow, exclusive=True) is None)
    tm.cancel("a")
    tm.join_all(2)
    ck("task.cancelled", not tm.alive("a") and state["n"] < 30, state["n"])

    def boom(cancel):
        raise ValueError("坏掉了")

    evs = []
    tm2 = TaskManager(on_event=evs.append)
    tm2.spawn("b", boom)
    tm2.join_all(2)
    ck("task.error_event", any(e.get("type") == "task_end" and not e.get("ok") for e in evs))
    ck("task.active_empty", tm2.active() == [])


def test_errors():
    ck("errors.rate", errors.humanize(Exception("429 太频繁"))["kind"] == "rate")
    ck("errors.missing", errors.humanize(FileNotFoundError("x"))["kind"] == "missing")
    ck("errors.text", "网络" in errors.humanize(TimeoutError("超时"))["title"])


def test_tools():
    ck("tools.count", len(tools.TOOLS) >= 20, len(tools.TOOLS))
    d = tempfile.mkdtemp()
    r = tools.run("fs_mkdir", {"path": os.path.join(d, "a/b"), "oops": 1})
    ck("tools.mkdir_ignore_extra", r["ok"] and "忽略" in r["text"], r)
    f = os.path.join(d, "x.txt")
    tools.fs_write(f, "第一行\n第二行", "overwrite")
    r = tools.run("fs_read", {"path": f, "limit": 5})
    ck("tools.read", "第二行" in r["text"], r["text"][:60])
    r = tools.run("fs_read", {"path": f, "nonsense": True})
    ck("tools.bad_arg", r["ok"] and "忽略" in r["text"], r)
    try:
        import docx
        doc = docx.Document()
        doc.add_paragraph("框架化测试")
        p = os.path.join(d, "t.docx")
        doc.save(p)
        r = tools.run("doc_read", {"path": p})
        ck("tools.docx", r["ok"] and "框架化测试" in r["text"], r)
    except ImportError:
        print("SKIP tools.docx (no python-docx)")


def test_prompts():
    sysmsg = prompts.agent_system("fs_list: 列目录", "【记忆】用户喜欢短句")
    ck("prompt.agent", "lizard" in sysmsg and "用户喜欢短句" in sysmsg and "fs_list" in sysmsg)
    ck("prompt.fleet", "3" in prompts.fleet_plan(3) and "角色" in prompts.fleet_work("调研", "找三个方案", "做个方案"))


def test_memory():
    MEM.add("单元测试偏好：回答要短", ["测试"], "unit")
    hit = MEM.search("单元测试偏好", 3)
    ck("memory.add_search", any("单元测试偏好" in (x.get("text") or "") for x in hit))


def test_dedupe_parse():
    a = Agent.__new__(Agent)
    ck("agent.parse_fence", (a._parse_tool('```lizard\n{"tool":"fs_list","args":{"path":"."}}\n```') or {}).get("tool") == "fs_list")
    ck("agent.parse_plain", a._parse_tool("直接给答案") is None)


def test_questions():
    spec = questions.normalize({"title": "要不要备份", "questions": [
        {"question": "备份到哪", "options": [{"label": "D 盘", "desc": "本机第二块盘"}, {"label": "移动硬盘", "desc": "要插上"}], "multi": False},
        {"question": "备份哪些", "options": ["文档", "照片", "全部"], "multi": True},
    ]})
    ck("ask.normalize", len(spec["questions"]) == 2 and spec["questions"][1]["multi"] and spec["questions"][1]["options"][0]["label"] == "文档")
    ck("ask.invalid", questions.is_valid({"title": "x"}) is False)
    payload = questions.payload_for_model(spec, {"q1": "D 盘", "q2": ["文档", "照片"]})
    ck("ask.payload", "D 盘" in payload and "文档、照片" in payload)
    ck("ask.skip", "跳过了" in questions.payload_for_model(spec, {}, True))


def test_plan():
    items = plan.normalize({"items": [{"text": "读代码", "status": "done"}, {"text": "改配置", "status": "doing"}, {"text": "跑测试", "status": "weird"}]})
    ck("plan.normalize", [x["status"] for x in items] == ["done", "doing", "pending"])
    ck("plan.stats", plan.stats(items)["left"] == 2)
    ck("plan.render", "1/3" in plan.payload_for_model(items), plan.render(items))


def test_policy():
    d = tempfile.mkdtemp()
    cfg = Store(path=os.path.join(d, "c.json"))
    risky = {"risky": True}
    safe = {"risky": False}
    cfg.set("approve_mode", "strict")
    ck("policy.strict", policy.needs_approval(cfg, "sh_run", risky) and not policy.needs_approval(cfg, "fs_list", safe))
    cfg.set("approve_mode", "auto")
    ck("policy.auto", policy.needs_approval(cfg, "sh_run", risky) and not policy.needs_approval(cfg, "fs_write", risky))
    cfg.set("approve_mode", "yolo")
    ck("policy.yolo", not policy.needs_approval(cfg, "sh_run", risky))
    cfg.set("plan_mode", True)
    ck("policy.plan", policy.blocked_by_plan(cfg, "fs_edit", risky) and policy.describe(cfg).startswith("计划模式"))


def test_project():
    d = tempfile.mkdtemp()
    cfg = Store(path=os.path.join(d, "c.json"))
    open(os.path.join(d, "AGENTS.md"), "w", encoding="utf-8").write("代码不要写注释")
    cfg.set("workdir", d)
    block = project.rules_block(cfg)
    ck("project.rules", "代码不要写注释" in block and "AGENTS.md" in block)


def test_diff():
    d = diff.make("a\nb\nc", "a\nB\nc")
    ck("diff.make", "-b" in d and "+B" in d)
    ck("diff.summary", diff.summary("a\nb", "a\nb\nc") == (1, 0))


def test_agent_special():
    d = tempfile.mkdtemp()
    cfg = Store(path=os.path.join(d, "c.json"))
    seen = {"plan": None}

    class IO2(object):
        def __init__(self):
            self.ask = None
            self.answers = {"answers": {"q1": "D 盘"}, "skipped": False}
            self.ask = lambda spec: self.answers
            self.plan = lambda items: seen.__setitem__("plan", items)

    a = Agent(cfg, io=IO2())
    out = a._special("ask_user", {"title": "选", "questions": [{"question": "备份到哪", "options": ["D 盘", "移动硬盘"]}]})
    ck("agent.ask", "D 盘" in out, out)
    out = a._special("ask_user", {"title": "空"})
    ck("agent.ask_once", "不要再问" in out, out)
    a2 = Agent(cfg, io=IO2())
    ck("agent.ask_invalid", a2._special("ask_user", {"title": "空"}).startswith("（失败"))
    out = a._special("plan_set", {"items": [{"text": "第一步", "status": "doing"}]})
    ck("agent.plan", seen["plan"] and "第一步" in out)


def main():
    test_config()
    test_sessions()
    test_tasks()
    test_errors()
    test_tools()
    test_questions()
    test_plan()
    test_policy()
    test_project()
    test_diff()
    test_agent_special()
    test_prompts()
    test_memory()
    test_dedupe_parse()
    print("\n失败 %d 项" % len(FAILS))
    if FAILS:
        print("失败项：" + ", ".join(FAILS))
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
