import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import checkpoints, hooks, policy, rules, skills, tools
from core.config import Store

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def temp_cfg():
    d = tempfile.mkdtemp(prefix="lizard-ext-")
    cfg = Store(os.path.join(d, "config.json"))
    cfg.set("workdir", d)
    cfg.set("skills", {"dir": os.path.join(d, "skills")})
    cfg.save()
    return cfg, d


def test_skills():
    cfg, d = temp_cfg()
    items = skills.list_skills(cfg)
    ck("skills.example", len(items) == 1 and items[0]["name"] == "文件体检", items)
    ck("skills.scripts", items[0]["scripts"] == ["check.py"])
    ck("skills.doc", "文件体检" in skills.doc(cfg))
    got = skills.read("文件体检", cfg)
    ck("skills.read", got["ok"] and "怎么跑" in got["text"])
    got = skills.run("文件体检", "check.py", d, cfg=cfg)
    ck("skills.run", got["ok"] and "文件数" in got["text"], got)
    got = skills.run("文件体检", "../config.json", cfg=cfg)
    ck("skills.traversal", got["ok"] is False)
    got = skills.run("文件体检", "nope.py", cfg=cfg)
    ck("skills.missing_script", got["ok"] is False)
    got = skills.read("不存在的技能", cfg)
    ck("skills.read_missing", got["ok"] is False and "现有" in got["text"])
    saved = skills.save("测试技能", "用来测保存", "# 正文\n\nskill_run(name=\"测试技能\", script=\"hi.py\")", "hi.py", "print('hi')", cfg)
    ck("skills.save", saved["ok"] is True, saved)
    ck("skills.saved_list", any(i["name"] == "测试技能" for i in skills.list_skills(cfg)))
    again = skills.save("测试技能", "x", "y", cfg=cfg)
    ck("skills.save_no_overwrite", again["ok"] is False)
    ran = skills.run("测试技能", "hi.py", cfg=cfg)
    ck("skills.run_new", ran["ok"] and "hi" in ran["text"], ran)
    ck("skills.off", skills.toggle(cfg, "测试技能", False)["ok"] and skills.run("测试技能", "hi.py", cfg=cfg)["ok"] is False)
    ck("skills.off_doc", "测试技能" not in skills.doc(cfg) and "停用" in skills.brief(cfg)["text"])
    ck("skills.on", skills.toggle(cfg, "测试技能", True)["ok"] and skills.run("测试技能", "hi.py", cfg=cfg)["ok"])
    ck("skills.del", skills.remove(cfg, "测试技能")["ok"] and not any(i["name"] == "测试技能" for i in skills.list_skills(cfg)))
    bad = skills.save("坏脚本", "", "", "x.txt", "x", cfg)
    ck("skills.bad_script", bad["ok"] is False and not os.path.exists(os.path.join(d, "skills", "坏脚本")))
    half = skills.save("半个脚本", "", "", "a.py", "", cfg)
    ck("skills.script_pair", half["ok"] is False)
    ck("skills.seed_once", skills.remove(cfg, "文件体检")["ok"] and len(skills.list_skills(cfg)) == 0)
    ck("skills.seed_force", bool(skills.ensure_example(cfg, force=True)) and len(skills.list_skills(cfg)) == 1)


def test_rules():
    cfg, d = temp_cfg()
    ck("rules.empty", "还没有权限规则" in rules.listing(cfg))
    ck("rules.add_deny", rules.add(cfg, "deny", "sh_run", "rm -rf *")["ok"])
    ck("rules.add_allow", rules.add(cfg, "allow", "sh_run", "git *")["ok"])
    ck("rules.add_ask", rules.add(cfg, "ask", "fs_write", "*.env")["ok"])
    ck("rules.dup", rules.add(cfg, "allow", "sh_run", "git *")["ok"] is False)
    ck("rules.bad_action", rules.add(cfg, "nope", "sh_run", "x")["ok"] is False)
    ck("rules.deny", rules.verdict(cfg, "sh_run", {"command": "rm -rf /"}) == "deny")
    ck("rules.allow_glob", rules.verdict(cfg, "sh_run", {"command": "git status"}) == "allow")
    ck("rules.ask_path", rules.verdict(cfg, "fs_write", {"path": "C:/app/.env"}) == "ask")
    ck("rules.no_match", rules.verdict(cfg, "sh_run", {"command": "python x.py"}) == "")
    ck("rules.priority", rules.verdict(cfg, "sh_run", {"command": "rm -rf * && git status"}) == "deny")
    ck("rules.tool_glob", rules.add(cfg, "deny", "mcp__*", "drop")["ok"] and rules.verdict(cfg, "mcp__db__exec", {"command": "drop table"}) == "deny")
    ck("rules.regex", rules.add(cfg, "deny", "sh_run", "re:^curl\\s+http://")["ok"] and rules.verdict(cfg, "sh_run", {"command": "curl http://x"}) == "deny")
    ck("rules.bad_regex", rules.add(cfg, "deny", "sh_run", "re:([")["ok"] is False)
    ck("rules.test_hit", "命中" in rules.test(cfg, "sh_run", {"command": "curl http://x"})["text"])
    ck("rules.test_miss", "没有规则命中" in rules.test(cfg, "sys_info", {})["text"])
    deny = [r for r in rules._cfg_list(cfg) if r["tool"] == "sh_run" and r["action"] == "deny" and r["pattern"].startswith("re:")][0]
    ck("rules.toggle", rules.toggle(cfg, deny["id"], False)["ok"] and rules.verdict(cfg, "sh_run", {"command": "curl http://x"}) == "")
    ck("rules.toggle_on", rules.toggle(cfg, deny["id"], True)["ok"] and rules.verdict(cfg, "sh_run", {"command": "curl http://x"}) == "deny")
    rid = [r for r in rules._cfg_list(cfg) if r["action"] == "ask"][0]["id"]
    ck("rules.remove", rules.remove(cfg, rid)["ok"] and rules.verdict(cfg, "fs_write", {"path": "a/.env"}) == "")
    ck("rules.remove_missing", rules.remove(cfg, "nope")["ok"] is False)
    ck("rules.digest", "禁止" in rules.digest(cfg))
    ck("policy.allow_skips", policy.needs_approval(cfg, "sh_run", {"risky": True}, {"command": "git log"}) is False)
    ck("policy.deny", policy.denied(cfg, "sh_run", {"command": "rm -rf x"}) is not None)
    ck("policy.default_risky", policy.needs_approval(cfg, "sh_run", {"risky": True}, {"command": "python y.py"}) is True)
    ck("policy.read_ask_rule", policy.needs_approval(cfg, "fs_read", {"risky": False}, {}) is False)
    ck("policy.describe", "禁止" in policy.describe(cfg))


def test_hooks():
    cfg, d = temp_cfg()
    ck("hooks.empty", "还没有钩子" in hooks.listing(cfg))
    a = hooks.add(cfg, "before_tool", "sh_run", "echo hi", 10)
    ck("hooks.add", a["ok"] is True, a)
    ck("hooks.bad_event", hooks.add(cfg, "nope", "*", "echo x")["ok"] is False)
    ck("hooks.no_cmd", hooks.add(cfg, "before_tool", "*", "")["ok"] is False)
    res = hooks.fire(cfg, "before_tool", "sh_run", {"command": "dir"})
    ck("hooks.fire", len(res) == 1 and res[0]["ok"] and "hi" in res[0]["out"], res)
    ck("hooks.match_skip", hooks.fire(cfg, "before_tool", "fs_read", {}) == [])
    ck("hooks.no_event", hooks.fire(cfg, "after_tool", "sh_run", {}) == [])
    block = '"%s" -c "import sys;sys.exit(2)"' % sys.executable
    b = hooks.add(cfg, "before_tool", "fs_write", block, 10)
    ck("hooks.add_block", b["ok"] is True, b)
    res = hooks.fire(cfg, "before_tool", "fs_write", {"path": "x"})
    ck("hooks.blocked", hooks.blocked(res) != "", res)
    hid = b["text"].split("#")[-1]
    ck("hooks.off", hooks.toggle(cfg, hid, False)["ok"] and hooks.fire(cfg, "before_tool", "fs_write", {}) == [])
    ck("hooks.on", hooks.toggle(cfg, hid, True)["ok"] and hooks.blocked(hooks.fire(cfg, "before_tool", "fs_write", {})) != "")
    ck("hooks.del", hooks.remove(cfg, hid)["ok"] and hooks.toggle(cfg, hid, True)["ok"] is False)
    t = hooks.add(cfg, "turn_end", "*", "echo done")
    ck("hooks.turn_end", t["ok"] and len(hooks.fire(cfg, "turn_end", session="s")) == 1)
    ck("hooks.brief", "✓" in hooks.brief([{"id": "h1", "ok": True, "out": "", "code": 0}]))
    ck("hooks.recent", len(hooks.recent(5)) >= 1)
    paused = hooks.set_global(cfg, False)
    ck("hooks.paused", paused["ok"] and hooks.counts(cfg)["paused"] and hooks.fire(cfg, "turn_end", session="s") == [])
    ck("hooks.resume", hooks.set_global(cfg, True)["ok"] and hooks.fire(cfg, "turn_end", session="s") != [])
    a2 = hooks.add(cfg, "after_tool", "fs_read", "echo async", 10, "", True)
    ck("hooks.async_add", a2["ok"] and "异步" in a2["text"])
    res = hooks.fire(cfg, "after_tool", "fs_read", {"path": "a"})
    ck("hooks.async_run", len(res) == 1 and res[0]["async"] is True)
    b2 = hooks.add(cfg, "before_tool", "*", "echo x", 10, "", True)
    ck("hooks.async_before_forbidden", b2["ok"] and "异步" not in b2["text"])


def test_jobs_rules():
    cfg, d = temp_cfg()
    from core import jobs
    rules.add(cfg, "deny", "sys_info", "")
    job, err = jobs.start("sys_info", {}, owner="t", cfg=cfg)
    ck("jobs.rule_deny", job is None and "规则" in err, err)


def test_checkpoints():
    cfg, d = temp_cfg()
    cfg.set("checkpoints", {"dir": os.path.join(d, "cp"), "enabled": True})
    cfg.save()
    p = os.path.join(d, "a.txt")
    with open(p, "w", encoding="utf-8") as f:
        f.write("one")
    cp = checkpoints.begin(cfg, "s1", "改 a")
    checkpoints.snap(cp, p, "fs_edit")
    checkpoints.snap(cp, p, "fs_edit")
    ck("checkpoints.dedupe", len(cp["files"]) == 1)
    with open(p, "w", encoding="utf-8") as f:
        f.write("two")
    checkpoints.finish(cp, "改完")
    items = checkpoints.list_checkpoints(cfg, "s1")
    ck("checkpoints.list", len(items) == 1 and items[0]["files"][0]["existed"])
    ck("checkpoints.describe", "改 a" in checkpoints.describe(items[0]))
    res = checkpoints.restore(cfg, cp["id"])
    ck("checkpoints.restore", res["ok"] and open(p, encoding="utf-8").read() == "one", res)
    new = os.path.join(d, "new.txt")
    cp2 = checkpoints.begin(cfg, "s1", "新文件")
    checkpoints.snap(cp2, new, "fs_write")
    with open(new, "w", encoding="utf-8") as f:
        f.write("x")
    checkpoints.finish(cp2)
    checkpoints.restore(cfg, cp2["id"])
    ck("checkpoints.remove_new", not os.path.exists(new))
    ck("checkpoints.missing", checkpoints.restore(cfg, "nope")["ok"] is False)
    cfg.set("checkpoints", {"dir": os.path.join(d, "cp"), "enabled": False})
    cp3 = checkpoints.begin(cfg, "s1", "停用")
    ck("checkpoints.disabled", checkpoints.snap(cp3, p) is None)
    cfg.set("checkpoints", {"dir": os.path.join(d, "cp"), "enabled": True})
    ck("checkpoints.stat", checkpoints.stat(items[0])["files"] == 1 and checkpoints.stat(items[0])["ready"] == 1)
    ck("checkpoints.drop_missing", checkpoints.drop(cfg, "nope")["ok"] is False)
    ck("checkpoints.tool_drop", "已删除" in tools.run("checkpoint_drop", {"id": cp2["id"]}, cfg=cfg)["text"] and checkpoints.get(cfg, cp2["id"]) is None)
    ck("checkpoints.clear", checkpoints.clear(cfg)["ok"] and checkpoints.list_checkpoints(cfg) == [])
    ck("checkpoints.tool_list", "检查点" in tools.run("checkpoint_list", {}, cfg=cfg)["text"])
    a = os.path.join(d, "a.txt")
    b = os.path.join(d, "b.txt")
    with open(a, "w", encoding="utf-8") as f:
        f.write("one")
    with open(b, "w", encoding="utf-8") as f:
        f.write("bee")
    cp4 = checkpoints.begin(cfg, "s2", "两个文件")
    checkpoints.snap(cp4, a)
    checkpoints.snap(cp4, b)
    with open(a, "w", encoding="utf-8") as f:
        f.write("two")
    with open(b, "w", encoding="utf-8") as f:
        f.write("buzz")
    checkpoints.finish(cp4, "改两个")
    dv = checkpoints.diff_checkpoint(cfg, cp4["id"], "a.txt")
    ck("checkpoints.diff", dv["ok"] and "-two" in dv["text"] and "+one" in dv["text"], dv)
    res = checkpoints.restore(cfg, cp4["id"], "a.txt")
    ck("checkpoints.restore_one", res["ok"] and open(a, encoding="utf-8").read() == "one" and open(b, encoding="utf-8").read() == "buzz", res)
    ck("checkpoints.partial_describe", "1/2" in checkpoints.describe(checkpoints.get(cfg, cp4["id"])))
    ck("checkpoints.restore_missing", checkpoints.restore(cfg, cp4["id"], "nope.txt")["ok"] is False)
    res = checkpoints.restore(cfg, cp4["id"])
    ck("checkpoints.restore_rest", res["ok"] and open(b, encoding="utf-8").read() == "bee", res)
    ck("checkpoints.tool_diff", "文件：" in tools.run("checkpoint_diff", {"id": cp4["id"], "path": "a.txt"}, cfg=cfg)["text"])
    items = [{"id": "a", "files": [{"size": 4, "backup": "a"}]}, {"id": "b", "files": [{"size": 4, "backup": "b"}]}]
    checkpoints._prune(os.path.join(d, "cp"), items, 10, 5)
    ck("checkpoints.total_cap", len(items) == 1 and items[0]["id"] == "b")
    checkpoints.clear(cfg)


def test_tools():
    cfg, d = temp_cfg()
    ck("tools.count", len(tools.TOOLS) == 102, len(tools.TOOLS))
    ck("tools.skill_meta", tools.meta_of("skill_run")["risky"] is True)
    ck("tools.skill_list", "文件体检" in tools.run("skill_list", {}, cfg=cfg)["text"])
    ck("tools.rules_add", tools.run("rules_add", {"action": "allow", "tool": "fs_read", "pattern": "*.md"}, cfg=cfg)["ok"])
    ck("tools.rules_list", "fs_read" in tools.run("rules_list", {}, cfg=cfg)["text"])
    ck("tools.hooks_add", tools.run("hooks_add", {"event": "after_tool", "match": "fs_read", "cmd": "echo ok"}, cfg=cfg)["ok"])
    ck("tools.hooks_list", "工具执行后" in tools.run("hooks_list", {}, cfg=cfg)["text"])
    ck("tools.skill_toggle", tools.run("skill_toggle", {"name": "文件体检", "on": False}, cfg=cfg)["ok"] and "文件体检" not in tools.tool_doc(cfg))
    ck("tools.skill_toggle_on", tools.run("skill_toggle", {"name": "文件体检", "on": True}, cfg=cfg)["ok"])
    ck("tools.skill_new_del", tools.run("skill_new", {"name": "临时技能", "description": "d", "body": "b"}, cfg=cfg)["ok"] and tools.run("skill_del", {"name": "临时技能"}, cfg=cfg)["ok"])
    ck("tools.rules_test", "命中" in tools.run("rules_test", {"tool": "fs_read", "args_json": "{\"path\": \"a.md\"}"}, cfg=cfg)["text"])
    rid = rules._cfg_list(cfg)[0]["id"]
    ck("tools.rules_toggle", tools.run("rules_toggle", {"id": rid, "on": False}, cfg=cfg)["ok"])
    doc = tools.tool_doc(cfg)
    ck("tools.doc_skills", "本地技能" in doc and "文件体检" in doc)


def main():
    test_skills()
    test_rules()
    test_hooks()
    test_jobs_rules()
    test_checkpoints()
    test_tools()
    print(("全部通过" if not FAILS else "失败 %d 项：%s" % (len(FAILS), ", ".join(FAILS))))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
