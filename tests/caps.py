import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import capabilities, jobs, toolcard, tools
from core.agent import Agent, IO
from core.config import Sessions, Store

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def temp_cfg():
    d = tempfile.mkdtemp(prefix="lizard-cap-")
    cfg = Store(os.path.join(d, "config.json"))
    cfg.set("workdir", d)
    cfg.save()
    return cfg, d


def test_registry():
    def hello(args, ctx):
        return {"ok": True, "text": "hi %s" % (args.get("name") or "")}

    capabilities.add("t_hello", "测试用", "name", hello, group="测试")
    ck("cap.add", capabilities.has("t_hello"))
    ck("cap.get", capabilities.get("t_hello")["desc"] == "测试用")
    ck("cap.run", capabilities.run("t_hello", {"name": "蜥蜴"})["text"] == "hi 蜥蜴")
    ck("cap.doc", "t_hello(name)：测试用" in capabilities.doc())
    ck("cap.listing", "【测试】" in capabilities.listing())
    ck("cap.groups", any(c["name"] == "t_hello" for c in capabilities.groups().get("测试") or []))
    ck("cap.normalize_str", capabilities.normalize("裸文本") == {"ok": True, "text": "裸文本"})
    ck("cap.normalize_dict", capabilities.normalize({"ok": False, "text": "坏了"})["ok"] is False)
    ck("cap.normalize_tuple", capabilities.normalize((True, "行"))["text"] == "行")
    ck("cap.normalize_str_list", capabilities.normalize(["a", "b"])["text"] == "['a', 'b']")

    def ui_only(args, ctx):
        return {"ok": True, "text": "界面"}

    capabilities.add("t_ui", "界面动作", "", ui_only, ui=True, group="测试")
    out = capabilities.run("t_ui", {})
    ck("cap.ui_blocked_in_core", out["ok"] is False and "界面" in out["text"], out)

    ck("cap.alias", True)
    capabilities.add("t_alias", "别名测试", "", hello, group="测试", alias="t_al2")
    ck("cap.alias_hit", capabilities.get("t_al2")["name"] == "t_alias")
    ck("cap.no_dup_order", capabilities.names().count("t_alias") == 1)


def test_tool_layer():
    cfg, d = temp_cfg()
    ck("tools.count", len(tools.TOOLS) == 115, len(tools.TOOLS))
    ck("tools.meta_sleep", tools.meta_of("sleep")["special"] is True)
    ck("tools.meta_cap", tools.meta_of("job_start").get("cap") is True)
    ck("tools.meta_image", not tools.meta_of("image_read").get("special"))
    doc = tools.tool_doc(cfg)
    ck("tools.doc_caps", "sleep(seconds)" in doc and "job_start(tool, args, label)" in doc)
    out = tools.run("sleep", {"seconds": 0.2}, cfg=cfg)
    ck("tools.run_sleep", out["ok"] is True, out)
    out = capabilities.run("sleep", {"seconds": 0.2}, {"cfg": cfg})
    ck("tools.sleep_via_core", out["ok"] is True)

    img = os.path.join(d, "probe.png")
    try:
        from PIL import Image
        Image.new("RGB", (32, 18), (10, 20, 30)).save(img)
        out = tools.run("image_read", {"path": img}, cfg=cfg)
        ck("tools.image_read", out["ok"] and "32x18" in out["text"], out)
    except Exception as e:
        ck("tools.image_read", False, e)
    out = tools.run("image_read", {"path": os.path.join(d, "nope.png")}, cfg=cfg)
    ck("tools.image_missing", out["ok"] is False)


def test_jobs():
    cfg, d = temp_cfg()
    job, err = jobs.start("ask_user", {"question": "x"}, owner="t1", cfg=cfg)
    ck("job.refuse_special", job is None and "对话" in err, err)
    cfg.set("approve_mode", "strict")
    job, err = jobs.start("fs_write", {"path": os.path.join(d, "x.txt"), "text": "x"}, owner="t1", cfg=cfg)
    ck("job.refuse_risky", job is None and "放开" in err, err)

    job, err = jobs.start("sys_info", {}, owner="t1", cfg=cfg, label="系统")
    ck("job.start", job is not None, err)
    res = jobs.result(job.id, wait=15)
    ck("job.result_wait", res["state"] == "done" and res["ok"] is True, res)
    ck("job.result_text", "python" in res["text"])
    ck("job.listing", any(j.id == job.id for j in jobs.listing("t1")))
    ck("job.other_owner_hidden", jobs.listing("t2") == [])
    got = jobs.take("t1")
    ck("job.take", len(got) == 1 and got[0].id == job.id)
    ck("job.take_once", jobs.take("t1") == [])
    ck("job.cancel_done", jobs.cancel(job.id)["ok"] is True)
    ck("job.result_missing", jobs.result("zzzz")["state"] == "missing")
    ck("job.brief", len(jobs.brief({"a": "x" * 200})) <= 93)


def test_agent_layer():
    cfg, d = temp_cfg()
    agent = Agent(cfg, io=IO(), session_id="t-agent")
    started = agent._special("job_start", {"tool": "sys_info", "label": "查系统"})
    ck("agent.job_start", started.startswith("✓") and "#" in started, started)
    time.sleep(0.6)
    messages = []
    agent._drain_jobs(messages)
    ck("agent.drain", len(messages) == 1 and "后台作业回报" in messages[0]["content"], messages)
    ck("agent.drain_once", (agent._drain_jobs(messages), len(messages))[1] == 1)
    out = agent._special("sleep", {"seconds": 0.2})
    ck("agent.sleep", out.startswith("✓"), out)
    out = agent._special("job_list", {})
    ck("agent.job_list", "后台作业" in out, out)
    ck("agent.unknown_special", isinstance(agent._special("no_such_cap", {}), str))
    out = agent._special("panel", {"page": "日志"})
    ck("agent.ui_without_window", out.startswith("（失败）"), out)


def test_sessions_and_cards():
    d = tempfile.mkdtemp(prefix="lizard-sess-")
    s = Sessions(os.path.join(d, "sessions"))
    s.append("s1", {"role": "user", "text": "旧问题", "ts": 1})
    s.append("s1", {"role": "assistant", "text": "旧回答", "ts": 2})
    ck("sess.delete_record", s.delete_record("s1", "assistant", "旧回答") is True)
    ck("sess.deleted", [r["text"] for r in s.load("s1")] == ["旧问题"])
    ck("sess.delete_missing", s.delete_record("s1", "assistant", "没有") is False)
    s.append("s1", {"role": "assistant", "text": "旧回答 再来一次", "ts": 3})
    got = s.search("旧回答", 10)
    ck("sess.search_hits", got and got[0]["hits"] == 1 and got[0]["snippet_role"] == "assistant", got)
    ck("sess.search_title", s.search("旧问题", 10, "title")[0]["snippet_role"] == "title")
    ck("sess.search_role", s.search("旧回答", 10, "user") == [])

    ck("card.brief_clip", toolcard.brief({"p": "x" * 300}).endswith("…"))
    ck("card.head_running", toolcard.head("sh_run", {"cmd": "dir"}, "运行中").startswith("▸ sh_run"))
    ck("card.head_compact", "{" not in toolcard.head("sh_run", {"cmd": "dir"}, "运行中"))
    ck("card.head_ok", "完成 1.2s" in toolcard.head("sh_run", {}, ok=True, sec=1.2))
    ck("card.head_fail", "失败 0.4s" in toolcard.head("sh_run", {}, ok=False, sec=0.4))
    ck("card.body_cmd", "命令" in toolcard.body("sh_run", {"cmd": "dir"}) and "还在跑" in toolcard.body("sh_run", {}))
    body = toolcard.body("x", {}, "y" * 9000, True)
    ck("card.body_clip", "省略" in body)
    ck("card.body_empty", "没有输出" in toolcard.body("x", {}, "", True))


def main():
    test_registry()
    test_tool_layer()
    test_jobs()
    test_agent_layer()
    test_sessions_and_cards()
    print(("全部通过" if not FAILS else "失败 %d 项：%s" % (len(FAILS), ", ".join(FAILS))))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
