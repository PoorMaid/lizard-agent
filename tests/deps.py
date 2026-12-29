import os
import sys
import tempfile
from types import SimpleNamespace

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import deps, policy, toolgroups, tools

FAILED = []


def ck(name, ok, detail=""):
    if ok:
        print("PASS " + name)
    else:
        print("FAIL " + name + (" " + str(detail) if detail else ""))
        FAILED.append(name)


def main():
    root = tempfile.mkdtemp()
    with open(os.path.join(root, "requirements.txt"), "w", encoding="utf-8") as f:
        f.write("requests\n")
    with open(os.path.join(root, "package.json"), "w", encoding="utf-8") as f:
        f.write("{}\n")
    with open(os.path.join(root, "package-lock.json"), "w", encoding="utf-8") as f:
        f.write("{}\n")
    with open(os.path.join(root, "go.mod"), "w", encoding="utf-8") as f:
        f.write("module x\n")
    old = (deps._python, deps._npm, deps._which)
    try:
        deps._python = lambda: os.path.join(root, "python.exe")
        deps._npm = lambda: os.path.join(root, "npm.cmd")
        deps._which = lambda *names: os.path.join(root, "go.exe") if "go" in names else ""
        plan = deps.detect(root)
        labels = [x["label"] for x in plan["items"]]
        ck("deps.scan", plan["ok"] and any("Python" in x for x in labels) and any("Node" in x for x in labels) and any("Go" in x for x in labels), plan)
        node = [x for x in plan["items"] if x["manager"] == "npm"][0]
        ck("deps.npm_ci", node["argv"][-1] == "ci", node)
        go = [x for x in plan["items"] if x["manager"] == "go"][0]
        ck("deps.go_download", go["argv"][-2:] == ["mod", "download"], go)
        empty = tempfile.mkdtemp()
        ck("deps.empty", deps.detect(empty)["ok"] is False)
        old_win = deps.IS_WIN
        deps.IS_WIN = True
        ck("deps.cmd_wrap", deps._command(["npm.cmd", "ci"]) == ["cmd.exe", "/c", "npm.cmd", "ci"])
        deps.IS_WIN = old_win
        calls = []
        old_run = deps.proc.run
        def fake_run(argv, **kwargs):
            calls.append(argv)
            return SimpleNamespace(returncode=0, stdout=b"ok", stderr=b"")
        deps.proc.run = fake_run
        try:
            res = deps.install(root, timeout=30)
        finally:
            deps.proc.run = old_run
        ck("deps.install", res["ok"] and len(calls) == 3 and "全部依赖命令已跑完" in res["text"], (res, calls))
        wrap = tempfile.mkdtemp()
        open(os.path.join(wrap, "pom.xml"), "w", encoding="utf-8").close()
        open(os.path.join(wrap, "build.gradle"), "w", encoding="utf-8").close()
        open(os.path.join(wrap, "mvnw.cmd"), "w", encoding="utf-8").close()
        open(os.path.join(wrap, "gradlew.bat"), "w", encoding="utf-8").close()
        deps._which = lambda *names: os.path.join(wrap, "java.exe") if "java" in names else ""
        wplan = deps.detect(wrap)
        wmap = {x["manager"]: x for x in wplan["items"]}
        ck("deps.wrapper", "mvnw" in wmap and "gradlew" in wmap and wmap["mvnw"]["argv"][0].endswith("mvnw.cmd") and wmap["gradlew"]["argv"][0].endswith("gradlew.bat"), wplan)
    finally:
        deps._python, deps._npm, deps._which = old
    deps.LOCK.acquire()
    try:
        ck("deps.lock", deps.install(root)["ok"] is False)
    finally:
        deps.LOCK.release()
    ck("deps.tools", all(x in tools.TOOLS for x in ("deps_scan", "deps_install")))
    ck("deps.group", all(x in toolgroups.GROUPS["代码"] for x in ("deps_scan", "deps_install")))
    ck("deps.policy", "deps_install" in policy.ALWAYS_ASK)
    ck("deps.total", len(tools.TOOLS) == 105, len(tools.TOOLS))
    if FAILED:
        print("失败 %d 项" % len(FAILED))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
