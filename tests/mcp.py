import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import mcp, tools
from core.config import Store

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def make_cfg():
    cfg = Store(path=os.path.join(ROOT, "tests", "_mcp_cfg.json"))
    cfg.set("mcp_servers", [{"name": "fake", "command": sys.executable, "args": [os.path.join(ROOT, "tests", "fake_mcp.py")], "env": {}, "enabled": True}])
    return cfg


def test_status_before(cfg):
    rows = mcp.status(cfg)
    ck("mcp.listed", len(rows) == 1 and rows[0]["name"] == "fake", rows)
    ck("mcp.not_started", rows[0]["state"] == "未启动", rows)


def test_discover(cfg):
    out = tools.run("mcp_tools", {"server": "fake"}, cfg=cfg)
    ck("mcp.discover_ok", out["ok"] and "echo" in out["text"] and "boom" in out["text"], out["text"][:200])
    names = [t["name"] for t in mcp.SERVERS["fake"].tools]
    ck("mcp.tools_listed", names == ["echo", "boom"], names)
    ck("mcp.alive", mcp.SERVERS["fake"].alive())


def test_call(cfg):
    out = tools.run("mcp__fake__echo", {"text": "你好"}, cfg=cfg)
    ck("mcp.call_ok", out["ok"] and "回声：你好" in out["text"], out)
    bad = tools.run("mcp__fake__boom", {}, cfg=cfg)
    ck("mcp.call_error_flag", bad["ok"] is False and "故意的失败" in bad["text"], bad)
    missing = tools.run("mcp__fake__nope", {}, cfg=cfg)
    ck("mcp.call_missing", missing["ok"] is False and "没有这个工具" in missing["text"], missing)
    noserver = tools.run("mcp__ghost__x", {}, cfg=cfg)
    ck("mcp.no_server", noserver["ok"] is False and "没有配置" in noserver["text"], noserver)


def test_resources(cfg):
    out = tools.run("mcp_resources", {"server": "fake"}, cfg=cfg)
    ck("mcp.res_list", out["ok"] and "fake://readme" in out["text"], out["text"][:200])
    got = tools.run("mcp_read_resource", {"server": "fake", "uri": "fake://readme"}, cfg=cfg)
    ck("mcp.res_read", got["ok"] and "正文" in got["text"], got)
    bad = tools.run("mcp_read_resource", {"server": "fake", "uri": "fake://ghost"}, cfg=cfg)
    ck("mcp.res_missing", bad["ok"] is False and "资源不存在" in bad["text"], bad)


def test_doc_and_meta(cfg):
    doc = tools.tool_doc(cfg)
    ck("mcp.doc_has_tool", "mcp__fake__echo" in doc, doc[-300:])
    ck("mcp.meta_dynamic", tools.meta_of("mcp__fake__echo", cfg) is not None)
    ck("mcp.meta_unknown", tools.meta_of("nope_not_a_tool", cfg) is None)


def test_flow_node(cfg):
    import tempfile
    from core import flowgraph
    d = tempfile.mkdtemp()
    cfg.set("workdir", d)
    cfg.set("approve_mode", "yolo")
    spec, err = flowgraph.parse({"nodes": [{"id": "a", "tool": "mcp__fake__echo", "args": {"text": "流程里"}}]})
    ck("mcp.flow_parse", not err, err)
    res = flowgraph.run(spec, cfg, {"workdir": d})
    node = res["results"]["a"]
    ck("mcp.flow_run", node["status"] == "ok" and "流程里" in node["text"], node)


def test_bad_command():
    cfg = Store(path=os.path.join(ROOT, "tests", "_mcp_cfg2.json"))
    cfg.set("mcp_servers", [{"name": "nope", "command": "definitely-not-a-real-binary-xyz", "args": []}])
    out = tools.run("mcp_tools", {"server": "nope"}, cfg=cfg)
    ck("mcp.bad_command", out["ok"] is False and "找不到命令" in out["text"], out)


def test_argv():
    if os.name != "nt":
        ck("mcp.argv_linux", mcp._argv("sh", ["-c", "echo hi"])[0] == "sh")
    else:
        import tempfile
        path = os.path.join(tempfile.mkdtemp(), "x.cmd")
        with open(path, "w", encoding="utf-8") as f:
            f.write("@echo off\n")
        argv = mcp._argv(path, ["a"])
        ck("mcp.argv_cmd", argv[0].lower().endswith(("cmd.exe", "cmd")) and argv[1] == "/c" and argv[2] == path, argv)


def main():
    cfg = make_cfg()
    test_argv()
    test_status_before(cfg)
    test_discover(cfg)
    test_call(cfg)
    test_resources(cfg)
    test_doc_and_meta(cfg)
    test_flow_node(cfg)
    test_bad_command()
    mcp.close_all()
    ck("mcp.closed", not mcp.SERVERS)
    for p in ("tests/_mcp_cfg.json", "tests/_mcp_cfg2.json"):
        try:
            os.remove(os.path.join(ROOT, p))
        except OSError:
            pass
    print("\n失败 %d 项" % len(FAILS))
    if FAILS:
        print("失败项：" + ", ".join(FAILS))
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
