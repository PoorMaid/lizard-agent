import json
import os
import sys
import tempfile
import threading
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import flowgraph, workspace
from core.config import Store

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def make_cfg(d):
    cfg = Store(path=os.path.join(d, "c.json"))
    cfg.set("workdir", d)
    cfg.set("approve_mode", "yolo")
    return cfg


def nodes(*items):
    return [dict(i) for i in items]


def test_parse_errors():
    _, err = flowgraph.parse({"nodes": nodes({"id": "a", "tool": "fs_list", "args": {}})})
    ck("flow.parse_ok", not err, err)
    _, err = flowgraph.parse({"nodes": [{"id": "a", "tool": "fs_list", "args": {}}, {"id": "a", "tool": "fs_list", "args": {}}]})
    ck("flow.dup_id", err and "重复" in err, err)
    _, err = flowgraph.parse({"nodes": [{"id": "a", "tool": "rm_rf", "args": {}}]})
    ck("flow.bad_tool", err and "工具" in err, err)
    _, err = flowgraph.parse({"nodes": [{"id": "a", "tool": "ask_user", "args": {}}]})
    ck("flow.no_special", err is not None, err)
    _, err = flowgraph.parse({"nodes": [{"id": "a", "tool": "fs_list", "deps": ["b"]}, {"id": "b", "tool": "fs_list", "deps": ["a"]}]})
    ck("flow.cycle", err and "环" in err, err)
    _, err = flowgraph.parse({"nodes": [{"id": "a", "tool": "fs_list", "when": "b??"}]})
    ck("flow.bad_when", err is not None, err)
    many = [{"id": "n%d" % i, "tool": "fs_list", "args": {}} for i in range(14)]
    _, err = flowgraph.parse({"nodes": many})
    ck("flow.too_many", err is not None, err)
    _, err = flowgraph.parse({"nodes": []})
    ck("flow.empty", err is not None, err)


def test_next_edges():
    spec, err = flowgraph.parse({"nodes": [
        {"id": "a", "tool": "fs_list", "args": {}, "next": ["b"]},
        {"id": "b", "tool": "fs_list", "args": {}},
    ]})
    ck("flow.next_ok", not err, err)
    deps = spec["nodes"]["b"]["deps"]
    ck("flow.next_dep", deps == ["a"], deps)
    _, err = flowgraph.parse({"nodes": [
        {"id": "a", "tool": "fs_list", "args": {}, "next": ["ghost"]},
    ]})
    ck("flow.next_missing", err is not None, err)


def test_when_implies_dep():
    spec, err = flowgraph.parse({"nodes": [
        {"id": "a", "tool": "fs_list", "args": {}},
        {"id": "b", "tool": "fs_list", "args": {}, "when": "a.fail"},
    ]})
    ck("flow.when_dep", not err and spec["nodes"]["b"]["deps"] == ["a"], err or spec["nodes"]["b"]["deps"])
    _, err = flowgraph.parse({"nodes": [{"id": "a", "tool": "fs_list", "args": {}, "when": "a.ok"}]})
    ck("flow.when_self", err is not None, err)


def test_cond_eval():
    got = {"a": {"status": "ok", "text": "hello world"}, "b": {"status": "fail", "text": "boom"}}
    ck("flow.cond_ok", flowgraph.evaluate("a.ok", got) is True)
    ck("flow.cond_fail", flowgraph.evaluate("b.fail", got) is True)
    ck("flow.cond_and", flowgraph.evaluate("a.ok && b.fail", got) is True)
    ck("flow.cond_or", flowgraph.evaluate("a.fail || b.fail", got) is True)
    ck("flow.cond_not", flowgraph.evaluate("!a.fail", got) is True)
    ck("flow.cond_text", flowgraph.evaluate("a.text~=world", got) is True)
    ck("flow.cond_text_no", flowgraph.evaluate("a.text~=nope", got) is False)
    ck("flow.cond_unknown", flowgraph.evaluate("zz.ok", got) is False)


def test_run_branch(d):
    cfg = make_cfg(d)
    open(os.path.join(d, "src.txt"), "w", encoding="utf-8").write("abc")
    spec, err = flowgraph.parse({"title": "分支", "nodes": [
        {"id": "a", "tool": "fs_read", "args": {"path": "missing.txt"}},
        {"id": "b", "tool": "fs_write", "args": {"path": "fix.txt", "content": "补上", "mode": "overwrite"}, "deps": ["a"], "when": "a.fail"},
        {"id": "c", "tool": "fs_write", "args": {"path": "ok.txt", "content": "正常", "mode": "overwrite"}, "deps": ["a"], "when": "a.ok"},
        {"id": "e", "tool": "fs_exists", "args": {"path": "fix.txt"}, "deps": ["b", "c"], "when": "b.ok"},
    ]})
    ck("flow.run_parse", not err, err)
    seen = []
    res = flowgraph.run(spec, cfg, {"workdir": d, "emit": seen.append})
    status = {k: v["status"] for k, v in res["results"].items()}
    ck("flow.branch_fail", status["a"] == "fail", status)
    ck("flow.branch_take", status["b"] == "ok", status)
    ck("flow.branch_skip", status["c"] == "skip", status)
    ck("flow.branch_join", status["e"] == "ok", status)
    ck("flow.branch_file", os.path.isfile(os.path.join(d, "fix.txt")))
    ck("flow.branch_no_file", not os.path.isfile(os.path.join(d, "ok.txt")))
    ck("flow.branch_emit", len(seen) >= 4, len(seen))
    ck("flow.branch_summary", "成功" in res["text"] and "跳过" in res["text"], res["text"][:80])
    ck("flow.branch_counts", res["counts"]["ok"] == 2 and res["counts"]["fail"] == 1 and res["counts"]["skip"] == 1, res["counts"])


def test_run_parallel(d):
    cfg = make_cfg(d)
    spec, err = flowgraph.parse({"nodes": [
        {"id": "a", "tool": "sh_run", "args": {"command": "sleep 0.45"}},
        {"id": "b", "tool": "sh_run", "args": {"command": "sleep 0.45"}},
        {"id": "c", "tool": "fs_list", "args": {"path": "."}, "deps": ["a", "b"]},
    ]})
    t0 = time.time()
    res = flowgraph.run(spec, cfg, {"workdir": d})
    cost = time.time() - t0
    ck("flow.parallel_fast", cost < 0.85, round(cost, 2))
    ck("flow.parallel_all", all(v["status"] == "ok" for v in res["results"].values()), [v["status"] for v in res["results"].values()])


def test_run_plan_mode(d):
    cfg = make_cfg(d)
    cfg.set("plan_mode", True)
    spec, _ = flowgraph.parse({"nodes": [
        {"id": "w", "tool": "fs_write", "args": {"path": "x.txt", "content": "y", "mode": "overwrite"}},
        {"id": "r", "tool": "fs_list", "args": {"path": "."}, "deps": ["w"]},
    ]})
    res = flowgraph.run(spec, cfg, {"workdir": d, "plan_mode": True, "blocked": lambda n: n == "fs_write"})
    status = {k: v["status"] for k, v in res["results"].items()}
    ck("flow.plan_block", status["w"] != "ok", status)
    ck("flow.plan_nofile", not os.path.isfile(os.path.join(d, "x.txt")))
    ck("flow.plan_downstream", status["r"] == "skip", status)


def test_run_approve(d):
    cfg = make_cfg(d)
    asked = []

    def approve(name, args):
        asked.append(name)
        return False

    spec, _ = flowgraph.parse({"nodes": [{"id": "w", "tool": "fs_write", "args": {"path": "y.txt", "content": "z", "mode": "overwrite"}}]})
    res = flowgraph.run(spec, cfg, {"workdir": d, "approve": approve})
    ck("flow.approve_asked", asked == ["fs_write"], asked)
    ck("flow.approve_denied", res["results"]["w"]["status"] == "fail" and not os.path.isfile(os.path.join(d, "y.txt")))


def test_run_cancel(d):
    cfg = make_cfg(d)
    spec, _ = flowgraph.parse({"nodes": [
        {"id": "a", "tool": "sh_run", "args": {"command": "sleep 1.2"}},
        {"id": "b", "tool": "fs_list", "args": {"path": "."}, "deps": ["a"]},
    ]})
    stop = threading.Event()

    def emit(ev):
        if ev["id"] == "a":
            stop.set()

    res = flowgraph.run(spec, cfg, {"workdir": d, "emit": emit}, cancel=stop)
    status = {k: v["status"] for k, v in res["results"].items()}
    ck("flow.cancel_stops", status["b"] == "skip", status)
    ck("flow.cancel_text", "停止" in res["text"], res["text"][:60])


def test_example():
    spec, err = flowgraph.parse(json.loads(flowgraph.example())["args"])
    ck("flow.example_ok", not err, err)


def main():
    test_parse_errors()
    test_next_edges()
    test_when_implies_dep()
    test_cond_eval()
    test_run_branch(tempfile.mkdtemp())
    test_run_parallel(tempfile.mkdtemp())
    test_run_plan_mode(tempfile.mkdtemp())
    test_run_approve(tempfile.mkdtemp())
    test_run_cancel(tempfile.mkdtemp())
    test_example()
    print("\n失败 %d 项" % len(FAILS))
    if FAILS:
        print("失败项：" + ", ".join(FAILS))
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
