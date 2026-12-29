import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import providers, taskrun, tools, undo, verify, workspace
from core.agent import Agent, IO
from core.config import Store

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def write(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def test_detect(d):
    py = os.path.join(d, "py")
    write(os.path.join(py, "pyproject.toml"), "[tool.ruff]\nline-length = 100\n")
    write(os.path.join(py, "tests", "test_a.py"), "def test_a():\n    assert 1 == 1\n")
    plan = verify.detect(py, available={"python"})
    cmds = [x["cmd"] for x in plan["commands"]]
    ck("detect.python.ok", plan.get("ok"), plan)
    ck("detect.python.pytest", any("pytest" in x for x in cmds), cmds)
    ck("detect.python.ruff", any("ruff" in x for x in cmds), cmds)

    node = os.path.join(d, "node")
    write(os.path.join(node, "package.json"), json.dumps({"scripts": {"test": "vitest run", "lint": "eslint .", "build": "tsc"}}))
    plan = verify.detect(node, available={"npm"})
    cmds = [x["cmd"] for x in plan["commands"]]
    ck("detect.node.scripts", plan.get("ok") and any(x.endswith("test") for x in cmds) and any("lint" in x for x in cmds) and any("build" in x for x in cmds), cmds)

    go = os.path.join(d, "go")
    write(os.path.join(go, "go.mod"), "module example.com/x\n")
    plan = verify.detect(go, available={"go"})
    ck("detect.go", plan.get("ok") and any("go test" in x["cmd"] for x in plan["commands"]), plan)

    rust = os.path.join(d, "rust")
    write(os.path.join(rust, "Cargo.toml"), "[package]\nname = \"x\"\n")
    plan = verify.detect(rust, available={"cargo"})
    ck("detect.rust", plan.get("ok") and any("cargo test" in x["cmd"] for x in plan["commands"]), plan)

    java = os.path.join(d, "java")
    write(os.path.join(java, "build.gradle"), "plugins { id 'java' }\n")
    write(os.path.join(java, "gradlew.bat"), "@echo off\n")
    plan = verify.detect(java, available={"java"})
    ck("detect.java.gradlew", plan.get("ok") and plan["commands"] and "gradlew.bat" in plan["commands"][0]["cmd"] and plan["commands"][0]["source"] == "gradlew", plan)
    maven = os.path.join(d, "maven")
    write(os.path.join(maven, "pom.xml"), "<project/>\n")
    write(os.path.join(maven, "mvnw.cmd"), "@echo off\n")
    plan = verify.detect(maven, available={"java"})
    ck("detect.java.mvnw", plan.get("ok") and plan["commands"] and "mvnw.cmd" in plan["commands"][0]["cmd"] and plan["commands"][0]["source"] == "mvnw", plan)
    empty = os.path.join(d, "empty")
    os.makedirs(empty, exist_ok=True)
    plan = verify.detect(empty, available={"python", "npm"})
    ck("detect.empty", not plan.get("ok") and not plan.get("commands"), plan)
    ck("detect.empty.hint", "校验命令" in (plan.get("text") or ""), plan.get("text"))


def test_parse():
    pytest_out = """tests/test_a.py::test_a FAILED
FAILED tests/test_a.py::test_a - AssertionError: assert 1 == 2
1 failed, 2 passed in 0.12s
"""
    p = verify.parse(pytest_out, "pytest")
    ck("parse.pytest.count", p["failed"] == 1 and p["passed"] == 2, p)
    ck("parse.pytest.file", any(x["file"] == "tests/test_a.py" for x in p["failures"]), p["failures"])

    ruff_out = "core/x.py:12:5: F401 `os` imported but unused\nFound 1 error.\n"
    p = verify.parse(ruff_out, "ruff")
    ck("parse.ruff.code", p["failures"] and p["failures"][0]["line"] == 12 and p["failures"][0]["code"] == "F401", p["failures"])

    tsc_out = "src/a.ts(3,7): error TS2322: Type 'string' is not assignable to type 'number'.\n"
    p = verify.parse(tsc_out, "tsc")
    ck("parse.tsc", p["failures"] and p["failures"][0]["file"] == "src/a.ts" and p["failures"][0]["col"] == 7 and p["failures"][0]["code"] == "TS2322", p["failures"])

    go_out = "main.go:10:2: undefined: foo\n"
    p = verify.parse(go_out, "go test")
    ck("parse.go", p["failures"] and p["failures"][0]["file"] == "main.go" and p["failures"][0]["line"] == 10, p["failures"])


def test_run(d):
    cmds = [{"cmd": "fake test", "kind": "test", "source": "test"}]
    res = verify.run(d, cmds, runner=lambda cmd, cwd="", timeout=90: {"ok": False, "text": "core/x.py:3:1: F401 bad\n1 failed, 1 passed"})
    ck("run.fail", not res.get("ok") and res.get("failures"), res)
    ck("run.render", "失败位置" in res.get("text", "") and "core/x.py:3:1" in res.get("text", ""), res.get("text"))
    res = verify.run(d, cmds, runner=lambda cmd, cwd="", timeout=90: {"ok": True, "text": "3 passed in 0.1s"})
    ck("run.pass", res.get("ok") and res["commands"][0]["passed"] == 3, res)


def test_project_check(d):
    tmp = os.path.join(d, "check")
    os.makedirs(tmp, exist_ok=True)
    cfg = Store(os.path.join(d, "config.json"))
    cfg.set("workdir", tmp)
    cmd = "%s -c \"import sys; print('core/x.py:3:1: F401 bad'); sys.exit(1)\"" % sys.executable
    with workspace.scope(tmp):
        out = tools.project_check(command=cmd, cfg=cfg)
    ck("project_check.fail", not out.get("ok") and out.get("failures"), out)
    ck("project_check.parse", out["failures"][0].get("file") == "core/x.py", out.get("failures"))
    empty = os.path.join(d, "empty-check")
    os.makedirs(empty, exist_ok=True)
    cfg.set("workdir", empty)
    with workspace.scope(empty):
        out = tools.project_check(cfg=cfg)
    ck("project_check.skip", out.get("skipped") is True and not out.get("ok"), out)


def test_auto_loop(d):
    tmp = os.path.join(d, "auto")
    os.makedirs(tmp, exist_ok=True)
    cfg = Store(os.path.join(d, "auto.json"))
    cfg.set("workdir", tmp)
    cfg.set("max_steps", 8)
    cfg.set("approve_mode", "yolo")
    cfg.set("verify", {"commands": [], "auto": True, "detect": True, "max_rounds": 3})
    calls = []

    class Reply(object):
        def __init__(self, text):
            self.text = text
            self.model = "fake"

    class Fake(object):
        key = "fake"
        name = "假引擎"
        def __init__(self, script):
            self.script = list(script)
            self.sent = []
        def chat(self, messages, cfg, on_delta=None, cancel=None):
            self.sent.append([dict(m) for m in messages])
            item = self.script.pop(0)
            if on_delta:
                on_delta(item)
            return Reply(item)

    fake = Fake([
        '```json\n{"tool":"fs_write","args":{"path":"a.txt","content":"a","mode":"overwrite"}}\n```',
        '```json\n{"tool":"fs_write","args":{"path":"b.txt","content":"b","mode":"overwrite"}}\n```',
        '```json\n{"tool":"fs_write","args":{"path":"c.txt","content":"c","mode":"overwrite"}}\n```',
        '```json\n{"tool":"fs_write","args":{"path":"d.txt","content":"d","mode":"overwrite"}}\n```',
        "先停在这里。",
    ])
    orig_run = tools.run
    orig_build = providers.build

    def fake_run(name, args, allow_shell=True, allow_write=True, cfg=None):
        if name == "project_check":
            calls.append(1)
            return {"ok": False, "text": "core/x.py:1:1: F401 bad\n1 failed, 0 passed"}
        return orig_run(name, args, allow_shell=allow_shell, allow_write=allow_write, cfg=cfg)

    providers.build = lambda cfg: fake
    tools.run = fake_run
    try:
        steps = []
        io = IO()
        io.on_step = steps.append
        store = taskrun.Store(os.path.join(d, "auto-tasks"))
        task = taskrun.new(store, "auto", "连续改文件", "改完并跑通校验", ["校验通过"])
        agent = Agent(cfg, history=[], io=io, session_id="auto", task_store=store)
        agent.task = task
        agent.run_turn("连续改四个文件")
    finally:
        providers.build = orig_build
        tools.run = orig_run
        undo.clear()
    ck("auto_loop.calls", len(calls) == 3, calls)
    ck("auto_loop.limit", any("到上限" in (x.get("title") or "") for x in steps), [x.get("title") for x in steps])
    ck("auto_loop.feedback", any("自动校验（第 1/3 轮" in (m.get("content") or "") for m in fake.sent[-1]), fake.sent[-1])
    ck("auto_loop.task_verify", (task.get("verification") or {}).get("ok") is False, task.get("verification"))
    ck("auto_loop.recovery", len(task.get("recovery") or []) >= 1 and any((x.get("checkpoint") or "") for x in task.get("recovery") or []), task.get("recovery"))


def main():
    with tempfile.TemporaryDirectory(prefix="lizard-verify-") as d:
        test_detect(d)
        test_parse()
        test_run(d)
        test_project_check(d)
        test_auto_loop(d)
    if FAILS:
        print("失败 %d 项：%s" % (len(FAILS), "、".join(FAILS)))
        raise SystemExit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
