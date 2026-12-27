import json
import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import plan, taskrun
from core.agent import Agent, IO
from core.config import Store

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def make_store(d):
    return taskrun.Store(os.path.join(d, "tasks"))


def test_create(d):
    st = make_store(d)
    task = taskrun.new(st, "s1", "整理下载目录", "把下载目录按类型整理，并给出报告", ["目录分类完成", "报告可打开"])
    ck("task.id", bool(task.get("id")), task)
    ck("task.current", (st.current("s1") or {}).get("id") == task.get("id"))
    ck("task.load", (st.load(task["id"]) or {}).get("title") == "整理下载目录")
    ck("task.acceptance", len(task.get("acceptance") or []) == 2 and task["acceptance"][0]["status"] == "pending")
    ck("task.no_store_in_file", "_store" not in json.load(open(st.path(task["id"]), encoding="utf-8")))
    ck("task.summary", "整理下载目录" in taskrun.summary(task))
    return st, task


def test_plan_and_evidence(d):
    st, task = test_create(d)
    taskrun.sync_plan(task, [{"text": "扫描文件", "status": "doing"}, {"text": "按类型移动", "status": "pending"}, {"text": "生成报告", "status": "pending"}])
    ck("task.plan_count", len(task.get("steps") or []) == 3)
    first = task["steps"][0]["id"]
    ev = taskrun.add_evidence(task, "file", "扫描结果", "共 120 个文件", "C:/Downloads", True, first)
    ck("task.evidence", len(task.get("evidence") or []) == 1 and ev.get("step") == first, ev)
    ck("task.step_evidence", ev.get("id") in (task["steps"][0].get("evidence") or []), task["steps"][0])
    taskrun.sync_plan(task, [{"text": "扫描文件", "status": "done"}, {"text": "按类型移动", "status": "done"}, {"text": "生成报告", "status": "done"}])
    ck("task.plan_done", all(x["status"] == "done" for x in task["steps"]))
    ck("task.keep_evidence", taskrun.stats(task)["evidence"] == 1)
    ck("task.review", task.get("status") == "review", task.get("status"))
    return st, task


def test_gate(d):
    st, task = test_plan_and_evidence(d)
    bad = taskrun.finish(task)
    ck("task.finish_refused", not bad.get("ok") and task.get("status") != "done", bad)
    one = taskrun.check_acceptance(task, "c1", True, "目录已分类")
    ck("task.acceptance_one", one.get("ok") and task["acceptance"][0]["status"] == "passed")
    taskrun.sync_acceptance(task, ["目录分类完成", "报告可打开"])
    ck("task.acceptance_keep", task["acceptance"][0]["status"] == "passed")
    bad2 = taskrun.finish(task)
    ck("task.finish_still_refused", not bad2.get("ok") and task.get("status") != "done", bad2)
    taskrun.check_acceptance(task, "c2", True, "报告已生成")
    good = taskrun.finish(task)
    ck("task.finish_ok", good.get("ok") and task.get("status") == "done", good)
    ck("task.reload_done", (st.load(task["id"]) or {}).get("status") == "done")
    ck("task.render", "✓" in taskrun.render(task) and "验收" in taskrun.render(task))
    return st, task


def test_resume_and_force(d):
    st = make_store(d)
    task = taskrun.new(st, "s2", "修复问题", "复现并修复启动报错", ["测试通过"])
    taskrun.sync_plan(task, [{"text": "复现", "status": "doing"}, {"text": "修复", "status": "pending"}])
    taskrun.pause(task, "等用户确认")
    ck("task.paused", task.get("status") == "paused")
    taskrun.resume(task)
    ck("task.resumed", task.get("status") == "active")
    forced = taskrun.finish(task, force=True, note="用户要求先交")
    ck("task.force", forced.get("ok") and task.get("status") == "done")
    ck("task.force_note", "强制" in (st.load(task["id"]).get("version_note") or ""))


def test_verification_gate(d):
    st = make_store(d)
    task = taskrun.new(st, "s5", "验收门禁", "改完代码并跑通测试", ["测试通过"])
    taskrun.sync_plan(task, [{"text": "改代码", "status": "done"}])
    taskrun.check_acceptance(task, "c1", True, "测试通过")
    ck("verify.no_check_allowed", taskrun.can_finish(task))
    taskrun.record_verification(task, False, "pytest: 1 failed")
    ck("verify.fail_block", not taskrun.can_finish(task))
    taskrun.sync_plan(task, [{"text": "改代码", "status": "done"}])
    ck("verify.fail_no_done", task.get("status") != "done", task.get("status"))
    refused = taskrun.finish(task)
    ck("verify.fail_text", not refused.get("ok") and "校验" in refused.get("text"), refused)
    taskrun.record_verification(task, True, "pytest: 3 passed")
    ck("verify.pass_allowed", taskrun.can_finish(task))
    taskrun.mark_verification_stale(task)
    ck("verify.stale_block", not taskrun.can_finish(task))
    refused = taskrun.finish(task)
    ck("verify.stale_text", not refused.get("ok") and "改过" in refused.get("text"), refused)
    taskrun.record_verification(task, True, "pytest: 3 passed")
    ck("verify.render", "校验" in taskrun.render(task))
    taskrun.add_evidence(task, "test", "项目校验", "pytest: 1 failed", "", False)
    ck("verify.evidence_gate", not taskrun.can_finish(task), task.get("verification"))
    taskrun.record_verification(task, True, "pytest: 3 passed")
    done = taskrun.finish(task)
    ck("verify.finish", done.get("ok") and task.get("status") == "done", done)


def test_recovery_retry(d):
    st = make_store(d)
    task = taskrun.new(st, "s6", "恢复点", "长任务能接着做", steps=[{"text": "第一步", "status": "doing"}])
    step_id = (task.get("steps") or [{}])[0].get("id")
    one = taskrun.add_recovery(task, "cp1", "任务开始", "起点", step_id, ["a.txt"])
    ck("recovery.add", one and one.get("id") == "r1" and one.get("checkpoint") == "cp1", one)
    taskrun.add_recovery(task, "cp1", "任务开始", "起点更新", step_id, ["a.txt"])
    ck("recovery.dedupe", len(task.get("recovery") or []) == 1, task.get("recovery"))
    taskrun.add_recovery(task, "cp2", "完成第一步", "", step_id, [])
    ck("recovery.order", taskrun.recovery_list(task, 2)[0].get("checkpoint") == "cp2", taskrun.recovery_list(task, 2))
    ck("recovery.point", (taskrun.resume_point(task) or {}).get("checkpoint") == "cp2")
    retry = taskrun.note_retry(task, step_id, "", "命令失败")
    ck("recovery.retry", retry and retry.get("attempts") == 1 and "命令失败" in (retry.get("last_error") or ""), retry)
    ck("recovery.stats", taskrun.stats(task)["retries"] == 1 and taskrun.stats(task)["recovery"] == 2, taskrun.stats(task))
    ck("recovery.render", "恢复点" in taskrun.render(task) and "重试" in taskrun.render(task), taskrun.render(task))
    ck("recovery.prompt", "最近恢复点" in taskrun.prompt_block(task) and "已重试" in taskrun.prompt_block(task), taskrun.prompt_block(task))


def test_rollback(d):
    st = make_store(d)
    task = taskrun.new(st, "s7", "回滚", "能回到恢复点", steps=[{"text": "第一步", "status": "doing"}])
    step_id = (task.get("steps") or [{}])[0].get("id")
    item = taskrun.add_recovery(task, "cp1", "任务开始", "起点", step_id, ["a.txt"])
    taskrun.pause(task, "等确认")
    res = taskrun.rollback_recovery(task, item.get("id"), "用户回滚")
    ck("rollback.ok", res.get("ok"), res)
    ck("rollback.status", task.get("status") == "active", task.get("status"))
    ck("rollback.mark", (item or {}).get("restored") and task.get("last_rollback", {}).get("recovery") == item.get("id"), task.get("last_rollback"))
    ck("rollback.evidence", any(x.get("kind") == "recovery" for x in task.get("evidence") or []), task.get("evidence"))
    ck("rollback.render", "最近回滚" in taskrun.render(task), taskrun.render(task))
    ck("rollback.prompt", "最近回滚" in taskrun.prompt_block(task), taskrun.prompt_block(task))
    ck("rollback.missing", not taskrun.rollback_recovery(task, "r999").get("ok"))


def test_select(d):
    st = make_store(d)
    one = taskrun.new(st, "s8", "任务一", "先做一")
    two = taskrun.new(st, "s8", "任务二", "再做二")
    ck("select.current_new", (taskrun.current(st, "s8") or {}).get("id") == two.get("id"))
    taskrun.select(one)
    ck("select.one", (taskrun.current(st, "s8") or {}).get("id") == one.get("id"))
    ck("select.none", taskrun.select(None) is None)


def test_store_list_and_delete(d):
    st = make_store(d)
    a = taskrun.new(st, "s3", "任务 A", "A")
    b = taskrun.new(st, "s3", "任务 B", "B")
    rows = st.list("s3")
    ck("task.list", {a["id"], b["id"]} <= {x["id"] for x in rows}, len(rows))
    ck("task.delete", st.delete(a["id"]) and st.load(a["id"]) is None)
    ck("task.current_kept", (st.current("s3") or {}).get("id") == b["id"])


def test_plan_tool(d):
    st = make_store(d)
    cfg = Store(path=os.path.join(d, "cfg.json"))
    cfg.set("workdir", d)
    io = IO()
    seen = []
    io.plan = seen.append
    a = Agent(cfg, io=io, session_id="s4", task_store=st)
    a._turn_text = "把下载目录整理好并输出报告"
    out = a._special("plan_set", {"items": [{"text": "扫描", "status": "doing"}, {"text": "整理", "status": "pending"}], "acceptance": [{"text": "报告存在", "status": "passed"}]})
    ck("task.plan_tool", "计划板已更新" in out and seen and len(seen[0]) == 2, out[:80])
    ck("task.acceptance_tool", (a.task.get("acceptance") or [{}])[0].get("status") == "passed", a.task.get("acceptance"))
    ck("task.plan_persist", (st.current("s4") or {}).get("title") == "把下载目录整理好并输出报告")
    block = taskrun.prompt_block(a.task)
    ck("task.prompt", "当前任务" in block and "报告存在" not in block and "下一步" in block, block)
    a.task = None
    a._turn_text = "第二个任务"
    a._special("plan_set", {"items": [{"text": "只做一步", "status": "pending"}]})
    ck("task.new_after_none", (st.current("s4") or {}).get("title") == "第二个任务")


def test_plan_normalize():
    rows = plan.normalize({"items": [{"text": "a", "status": "bad"}, {"text": "b", "status": "done"}]})
    ck("task.plan_normalize", rows[0]["status"] == "pending" and rows[1]["status"] == "done", rows)


def main():
    d = tempfile.mkdtemp()
    test_plan_normalize()
    test_create(d)
    test_plan_and_evidence(os.path.join(d, "b"))
    test_gate(os.path.join(d, "c"))
    test_verification_gate(os.path.join(d, "g"))
    test_recovery_retry(os.path.join(d, "h"))
    test_rollback(os.path.join(d, "i"))
    test_select(os.path.join(d, "j"))
    test_resume_and_force(os.path.join(d, "d"))
    test_store_list_and_delete(os.path.join(d, "e"))
    test_plan_tool(os.path.join(d, "f"))
    print("")
    if FAILS:
        print("FAILED %d: %s" % (len(FAILS), ", ".join(FAILS)))
        return 1
    print("ALL PASS")
    return 0


if __name__ == "__main__":
    sys.exit(main())
