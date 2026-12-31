import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import commands, context, diff, errors, plan, policy, project, prompts, questions, toolgroups, toolparse, tools, undo, workspace
from core.agent import Agent
from core.config import CONFIG_VERSION, Sessions, Store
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
    ck("config.validate", st.get("max_steps") == 30 and st.get("provider") == "nokeep" and len(iss) >= 2, iss)
    st.set("temperature", "abc")
    st.validate()
    ck("config.bad_value", abs(st.get_float("temperature") - 0.6) < 1e-6)
    ck("config.version", int(st.get("config_version")) == CONFIG_VERSION)
    ck("config.mcp_default", isinstance(st.get("mcp_servers"), list))
    ck("config.verify_default", isinstance(st.get("verify"), dict) and isinstance(st.get("recipes"), list))
    ck("config.task_resume_default", st.get_bool("task_auto_resume") is False)
    ck("config.ext_default", isinstance(st.get("schedule"), dict) and isinstance(st.get("plugins"), dict) and isinstance(st.get("update"), dict) and (st.get("hotkey") or {}).get("key") == "ctrl+alt+l")
    ck("config.tool_count", len(tools.TOOLS) == 115, len(tools.TOOLS))
    ck("config.admin_default", isinstance(st.get("skills"), dict) and "seeded" in st.get("skills") and isinstance(st.get("hooks"), dict) and st.get("hooks", {}).get("enabled") is True and isinstance(st.get("checkpoints"), dict) and st.get("checkpoints", {}).get("enabled") is True)


def test_toolgroups():
    groups = tools.grouped()
    names = []
    for _group, items in groups:
        names.extend(items)
    ck("tools.group_all", sorted(names) == sorted(tools.TOOLS.keys()), (len(names), len(tools.TOOLS)))
    ck("tools.group_http", toolgroups.group_of("http_request") == "网络", toolgroups.group_of("http_request"))
    ck("tools.group_copy", toolgroups.group_of("fs_copy") == "文件" and toolgroups.group_of("fs_move") == "文件")
    ck("tools.group_unknown", toolgroups.group_of("nope") == "其他")
    text = commands.tools_text(tools)
    ck("tools.group_ui", "【文件】" in text and "http_request" in text and "【扩展】" in text)
    net = commands.tools_text(tools, "网络")
    ck("tools.filter", "http_request" in net and "fs_read" not in net and "【工具 7 个" in net, net[:80])


def test_sessions():
    d = tempfile.mkdtemp()
    s = Sessions(root=os.path.join(d, "s"), titles=os.path.join(d, "t.json"))
    s.append("s1", {"role": "user", "text": "整理本周报错日志", "ts": 1})
    s.append("s1", {"role": "assistant", "text": "已按模块分组，重点看 TimeoutError", "ts": 2})
    s.rename("s1", "日志整理")
    ck("session.list", s.list()[0]["title"] == "日志整理")
    ck("session.search_title", len(s.search("日志")) == 1)
    ck("session.search_body", len(s.search("timeouterror")) == 1)
    ck("session.search_snippet", "TimeoutError" in s.search("timeouterror")[0].get("snippet", ""))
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
    yn = questions.normalize({"title": "t", "questions": [{"question": "要不要单文件", "options": [{"label": "是", "desc": "方便分发"}, {"label": "否", "desc": "便于维护"}]}]})
    ck("ask.short_keep", [o["label"] for o in yn["questions"][0]["options"]] == ["是", "否"], yn)
    ph = questions.normalize({"title": "t", "questions": [{"question": "选语言", "options": [{"label": "A", "desc": "Python 生态"}, {"label": "B", "desc": "Go 部署方便"}]}]})
    ck("ask.placeholder_promote", ph["questions"][0]["options"][0]["label"].startswith("Python"), ph)
    b = questions.normalize_batch({"asks": [{"title": "一", "questions": [{"question": "q", "options": ["x", "y"]}]}, {"title": "二", "questions": [{"question": "q2", "options": ["z"]}]}]})
    ck("ask.batch", len(b) == 2 and b[1]["title"] == "二")
    ck("ask.batch_empty", questions.normalize_batch({"asks": []}) == [])
    flat = questions.normalize({"title": "你想清理哪类文件？", "questions": [{"title": "删日志", "desc": "旧日志"}, {"title": "清下载", "desc": "下载目录"}]})
    ck("ask.flat_options", [o["label"] for o in flat["questions"][0]["options"]] == ["删日志", "清下载"], flat)
    dup = questions.normalize({"title": "t", "questions": [{"id": "x", "question": "a", "options": ["1", "2"]}, {"id": "x", "question": "b", "options": ["3", "4"]}]})
    ck("ask.unique_ids", len({q["id"] for q in dup["questions"]}) == 2, dup)


def test_recipes():
    import tempfile
    from core.config import Store
    from core import recipes
    c = Store(path=os.path.join(tempfile.mkdtemp(), "c.json"))
    ck("recipe.empty", recipes.all(c) == [])
    rec, err = recipes.upsert(c, "review", "审一遍 {args}", "审查")
    ck("recipe.add", not err and rec["name"] == "review", err)
    ck("recipe.render", recipes.render(rec["body"], "重点看异常") == "审一遍 重点看异常")
    ck("recipe.render_none", recipes.render("固定内容") == "固定内容")
    ck("recipe.render_append", recipes.render("固定内容", "补充") .endswith("补充"))
    bad, err = recipes.upsert(c, "含空格 名字", "x")
    ck("recipe.bad_name", bad is None and "名字" in err, err)
    recipes.upsert(c, "review", "新版", "")
    ck("recipe.overwrite", recipes.find(c, "review")["body"] == "新版")
    ck("recipe.remove", recipes.remove(c, "review") and not recipes.all(c))
    ck("recipe.remove_missing", recipes.remove(c, "ghost") is False)


def test_project_check():
    import tempfile
    from core.config import Store
    from core import tools
    c = Store(path=os.path.join(tempfile.mkdtemp(), "c.json"))
    ck("check.unconfigured", tools.run("project_check", {}, cfg=c)["ok"] is False)
    c.set("verify", {"commands": ["python3 -c \"print('ok')\"", "python3 -c \"raise SystemExit(2)\""], "auto": False})
    out = tools.run("project_check", {}, cfg=c)
    ck("check.mixed", out["ok"] is False and "有失败" in out["text"], out["text"][:120])
    one = tools.run("project_check", {"command": "python3 -c \"print(42)\""}, cfg=c)
    ck("check.pass", one["ok"] is True and "42" in one["text"], one["text"][:120])


def test_repomap():
    import tempfile
    from core import repomap
    d = tempfile.mkdtemp()
    with open(os.path.join(d, "alpha.py"), "w", encoding="utf-8") as f:
        f.write("def shared_helper(x):\n    return x\n\nclass Alpha:\n    def run(self):\n        return shared_helper(1)\n")
    with open(os.path.join(d, "beta.py"), "w", encoding="utf-8") as f:
        f.write("from alpha import shared_helper\n\ndef use_it():\n    return shared_helper(2)\n")
    with open(os.path.join(d, "gamma.js"), "w", encoding="utf-8") as f:
        f.write("export function ping(){ return 1 }\nclass Widget {}\n")
    out = repomap.build(d, budget=4000)
    ck("repo.ok", out["ok"], out)
    ck("repo.py_sig", "def shared_helper(x)" in out["text"], out["text"][:200])
    ck("repo.class", "class Alpha" in out["text"], out["text"][:200])
    ck("repo.js", "class Widget" in out["text"] or "function ping" in out["text"], out["text"])
    ck("repo.rank", out["text"].index("alpha.py") < out["text"].index("gamma.js"), out["text"][:200])
    small = repomap.build(d, budget=1400)
    ck("repo.budget", len(small["text"]) < 2600, len(small["text"]))
    focus = repomap.build(d, budget=4000, focus="use_it")
    ck("repo.focus", "beta.py" in focus["text"], focus["text"][:200])
    empty = repomap.build(tempfile.mkdtemp(), budget=2000)
    ck("repo.empty", empty["ok"] is False)


def test_core_memory():
    import tempfile
    from core.memory import Memory
    m = Memory(path=os.path.join(tempfile.mkdtemp(), "m.json"))
    ck("core.empty", m.render_core() == "")
    m.core_append("用户叫老狼")
    m.core_append("机器是 Windows 11")
    ck("core.append", "老狼" in m.render_core() and "Windows" in m.render_core())
    m2 = Memory(path=m.path)
    ck("core.persist", "老狼" in m2.core())
    m.core_set("y" * 4000)
    ck("core.clamp", len(m.core()) == 1500, len(m.core()))
    m.core_set("")
    ck("core.clear", m.core() == "")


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
    ck("policy.auto_term", policy.needs_approval(cfg, "term_send", risky) and policy.needs_approval(cfg, "term_start", risky))
    ck("policy.auto_http", policy.needs_approval(cfg, "http_request", risky))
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
    ck("agent.scope_hint", a._scope_hint("清理一下").startswith("【本轮前置约束】"))
    ck("agent.scope_target", a._scope_hint("清理 C 盘下载目录") == "")
    ck("agent.scope_delegated", a._scope_hint("清理一下，你看着办") == "")


def test_workspace():
    d = tempfile.mkdtemp()
    with workspace.scope(d):
        ck("workspace.relative", workspace.resolve("a/b.txt") == os.path.normpath(os.path.join(d, "a", "b.txt")))
        ck("workspace.absolute", workspace.resolve(d) == os.path.normpath(d))
        out = tools.fs_write("sub/hello.txt", "hi", "overwrite")
        ck("workspace.write", out["ok"] and os.path.isfile(os.path.join(d, "sub", "hello.txt")), out)
        out = tools.fs_read("sub/hello.txt")
        ck("workspace.read", out["ok"] and "hi" in out["text"])
        out = tools.fs_tree(".", 2, 50)
        ck("workspace.tree", out["ok"] and "hello.txt" in out["text"])
        ck("workspace.exists", tools.fs_exists("sub/hello.txt")["ok"] and not tools.fs_exists("nope.txt")["ok"])
    ck("workspace.restored", workspace.resolve("x") == os.path.normpath(os.path.abspath("x")))


def test_encoding():
    undo.clear()
    d = tempfile.mkdtemp()
    p = os.path.join(d, "gbk.txt")
    with open(p, "wb") as f:
        f.write("标题 中文\n正文 ABC\n".encode("gbk"))
    out = tools.fs_read(p)
    ck("encoding.read", out["ok"] and "标题 中文" in out["text"], out["text"][:80])
    out = tools.fs_edit(p, "正文 ABC", "正文 改过")
    raw = open(p, "rb").read()
    ck("encoding.edit", out["ok"] and "正文 改过".encode("gbk") in raw)
    out = tools.fs_write(p, "补一行\n", "append")
    ck("encoding.append", out["ok"] and "补一行".encode("gbk") in open(p, "rb").read())
    p2 = os.path.join(d, "u8.txt")
    tools.fs_write(p2, "正常 UTF-8 中文", "overwrite")
    ck("encoding.utf8", "正常 UTF-8 中文" in open(p2, encoding="utf-8").read())
    undo.clear()


def test_undo():
    undo.clear()
    d = tempfile.mkdtemp()
    p = os.path.join(d, "f.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("old")
    undo.snap(p, "t")
    with open(p, "w", encoding="utf-8") as f:
        f.write("new")
    res = undo.undo()
    ck("undo.content", res["ok"] and open(p, encoding="utf-8").read() == "old", res)
    p2 = os.path.join(d, "new.txt")
    undo.snap(p2, "create")
    open(p2, "w", encoding="utf-8").write("x")
    res = undo.undo()
    ck("undo.created", res["ok"] and not os.path.exists(p2), res)
    undo.clear()


def test_context():
    d = tempfile.mkdtemp()
    cfg = Store(path=os.path.join(d, "c.json"))
    cfg.set("context_budget", 6000)
    hist = []
    for i in range(12):
        hist.append({"role": "user", "content": "问题%d" % i})
        hist.append({"role": "assistant", "content": "回答%d" % i})
    older, tail = context.fold(hist, 4)
    ck("context.fold", len(tail) == 4 and tail[0]["role"] == "user" and len(older) == 20)
    ck("context.chars", context.chars(hist) == sum(len(m["content"]) for m in hist))
    ck("context.budget", context.budget(cfg) == 6000)
    ck("context.block", "摘要" in context.block("做过 A", 3) and "3" in context.block("做过 A", 3))
    sid = "t" + str(int(time.time()))
    ck("context.save", context.save_digest(sid, "摘要内容") and context.load_digest(sid) == "摘要内容")
    context.clear_digest(sid)
    ck("context.clear", context.load_digest(sid) == "")
    ck("context.summary_msgs", "用户：" in context.summary_messages(hist)[1]["content"])


def test_commands():
    ck("cmd.parse", commands.parse("/mode 自动")["cmd"] == "mode")
    ck("cmd.alias", commands.parse("/h")["cmd"] == "help")
    ck("cmd.none", commands.parse("你好") is None and commands.parse("/") is None)
    ck("cmd.mode", commands.mode_value("放开") == "yolo" and commands.mode_value("x") is None)
    ck("cmd.plan", commands.plan_value("开") is True and commands.plan_value("关") is False)
    ck("cmd.help", "/compact" in commands.help_text() and "/undo" in commands.help_text())
    ck("cmd.tools", "fs_tree" in commands.tools_text(tools))


def test_toolparse():
    ck("toolparse.fence", (toolparse.parse('```json\n{"tool":"fs_list","args":{}}\n```') or {}).get("tool") == "fs_list")
    leak = "先看一下。\n```lizard\n{\"tool\":\"ask_batch\",\"args\":{\"asks\":[{\"title\":\"x\"}]}}\n```\n再说。"
    ck("toolparse.tool_block", toolparse.has_tool_block(leak) is True)
    ck("toolparse.strip_block", "tool" not in toolparse.strip_tool_blocks(leak) and "先看一下" in toolparse.strip_tool_blocks(leak), toolparse.strip_tool_blocks(leak))
    cut = '{"tool":"ask_user","args":{"title":"选","questions":[{"question":"去哪","options":[{"label":"A","desc":"本地'
    obj = toolparse.salvage(cut)
    ck("toolparse.salvage", isinstance(obj, dict) and obj.get("tool") == "ask_user", obj)
    ck("toolparse.none", toolparse.parse("直接回答") is None)
    ck("toolparse.multi", len(toolparse.calls('```json\n{"tool":"fs_list","args":{}}\n```\n```json\n{"tool":"sys_info","args":{}}\n```')) == 2)
    nested = '前\n```lizard\n{"tool":"ask_batch","args":{"asks":[{"title":"x","questions":[{"question":"q","options":[{"label":"A","desc":"a"}]}]}]}}\n```\n后\n```json\n{"tool":"fs_list","args":{}}\n```\n'
    ck("toolparse.nested", [c["tool"] for c in toolparse.calls(nested)] == ["ask_batch", "fs_list"], toolparse.calls(nested))
    ck("toolparse.strip_nested", "tool" not in toolparse.strip_tool_blocks(nested) and "前" in toolparse.strip_tool_blocks(nested) and "后" in toolparse.strip_tool_blocks(nested), toolparse.strip_tool_blocks(nested))


def test_plan_store():
    plan.save([{"text": "甲", "status": "doing"}], "s1")
    ck("plan.store", plan.load("s1")[0]["text"] == "甲" and plan.load("s2") == [])
    plan.forget()
    ck("plan.forget", plan.load("s1") == [])


def test_memory_rank():
    from core.memory import Memory
    d = tempfile.mkdtemp()
    mem = Memory(path=os.path.join(d, "m.json"))
    hot = mem.add("常用命令", ["工具"], "user")
    for i in range(5):
        mem.add("琐事%d" % i, [], "agent")
    mem.data["facts"][1]["hits"] = 9
    hot["hits"] = 20
    from core.memory import _keep_score
    ck("memory.score", _keep_score(hot) > _keep_score(mem.data["facts"][1]))


def test_memory_io():
    import tempfile
    from core.memory import Memory
    d = tempfile.mkdtemp()
    src = Memory(path=os.path.join(d, "src.json"))
    src.add("用户喜欢深色界面", ["偏好"], "user")
    src.core_set("用户叫老狼")
    path = os.path.join(d, "dump.json")
    r = src.export(path)
    ck("memory.export", r["facts"] == 1 and r["core"] == 5, r)
    dst = Memory(path=os.path.join(d, "dst.json"))
    dst.add("本地已有", [], "user")
    got = dst.import_file(path, merge=True)
    ck("memory.import_merge", got["added"] == 1 and got["total"] == 2, got)
    ck("memory.import_core", "老狼" in dst.core())
    again = dst.import_file(path, merge=True)
    ck("memory.import_dedupe", again["added"] == 0 and again["skipped"] >= 1, again)
    repl = Memory(path=os.path.join(d, "repl.json"))
    repl.import_file(path, merge=False)
    ck("memory.import_replace", len(repl.all()) == 1 and "老狼" in repl.core())
    rec = dst.all()[0]
    dst.update(rec["id"], "改过的记忆", ["新标签"])
    ck("memory.update", dst.all()[0]["text"] == "改过的记忆" and dst.all()[0]["tags"] == ["新标签"])


def test_diagnostics():
    from core import diagnostics
    rows = diagnostics.run({})
    names = [r["name"] for r in rows]
    ck("diag.rows", "语音识别" in names and "数据目录" in names and "内置工具" in names and "Git" in names, names)
    ck("diag.status", all(r["status"] in ("ok", "warn", "fail") for r in rows))
    ck("diag.render", "蜥蜴AI 体检" in diagnostics.render(rows))


def main():
    test_config()
    test_toolgroups()
    test_sessions()
    test_tasks()
    test_errors()
    test_tools()
    test_questions()
    test_recipes()
    test_project_check()
    test_repomap()
    test_core_memory()
    test_plan()
    test_policy()
    test_project()
    test_diff()
    test_agent_special()
    test_prompts()
    test_memory()
    test_dedupe_parse()
    test_workspace()
    test_encoding()
    test_undo()
    test_context()
    test_commands()
    test_toolparse()
    test_plan_store()
    test_memory_rank()
    test_memory_io()
    test_diagnostics()
    print("\n失败 %d 项" % len(FAILS))
    if FAILS:
        print("失败项：" + ", ".join(FAILS))
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
