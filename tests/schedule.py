import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import schedule as sch
from core import tools

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


BASE = int(time.mktime((2026, 12, 26, 10, 0, 0, 0, 0, -1)))


def test_parse():
    s = sch.parse_when("每30分钟", BASE)
    ck("parse.every", s["kind"] == "every" and s["every"] == 1800)
    ck("parse.every_next", sch.next_at(s, BASE) == BASE + 1800)
    s = sch.parse_when("每 2 小时", BASE)
    ck("parse.hours", s["kind"] == "every" and s["every"] == 7200)
    s = sch.parse_when("每天 09:30", BASE)
    ck("parse.daily", s["kind"] == "daily" and s["h"] == 9 and s["m"] == 30)
    nxt = sch.next_at(s, BASE)
    ck("parse.daily_next", time.strftime("%Y-%m-%d %H:%M", time.localtime(nxt)) == "2026-12-27 09:30", time.strftime("%Y-%m-%d %H:%M", time.localtime(nxt)))
    s = sch.parse_when("工作日 09:30", BASE)
    ck("parse.weekdays", s["kind"] == "weekdays")
    nxt = sch.next_at(s, BASE)
    ck("parse.weekdays_skip_weekend", time.strftime("%Y-%m-%d", time.localtime(nxt)) == "2026-12-28", time.strftime("%Y-%m-%d", time.localtime(nxt)))
    s = sch.parse_when("每周一 09:30", BASE)
    nxt = sch.next_at(s, BASE)
    ck("parse.weekly", s["kind"] == "weekly" and time.strftime("%Y-%m-%d", time.localtime(nxt)) == "2026-12-28")
    s = sch.parse_when("2026-12-27 10:00", BASE)
    ck("parse.once", s["kind"] == "once" and time.strftime("%Y-%m-%d %H:%M", time.localtime(s["at"])) == "2026-12-27 10:00")
    try:
        sch.parse_when("2026-12-25 10:00", BASE)
        ck("parse.once_past", False)
    except sch.SpecError:
        ck("parse.once_past", True)
    for bad in ("", "乱七八糟", "每0分钟", "每天 25:00"):
        try:
            sch.parse_when(bad, BASE)
            ck("parse.bad_%s" % (bad or "empty"), False)
        except sch.SpecError:
            ck("parse.bad_%s" % (bad or "empty"), True)
    ck("describe.every", sch.describe(sch.parse_when("每30分钟", BASE)) == "每 30 分钟")
    ck("describe.weekly", sch.describe(sch.parse_when("每周一 09:30", BASE)) == "每周一 09:30")


def test_store():
    d = tempfile.mkdtemp()
    st = sch.Schedule(path=os.path.join(d, "s.json"))
    item, err = st.add("早报", "每天 09:30", "汇总今天的待办", now=BASE)
    ck("store.add", bool(item) and not err, err)
    ck("store.list", len(st.all()) == 1 and st.all()[0]["title"] == "早报")
    ck("store.next", item["next_run"] > BASE)
    ck("store.due_no", len(st.due(BASE)) == 0)
    item2, err = st.add("", "每1分钟", "看看日志", now=BASE)
    ck("store.add_short", bool(item2) and item2["title"] == "看看日志")
    ck("store.due_yes", len(st.due(BASE + 120)) == 1)
    st.mark(item2["id"], True, "跑完了", now=BASE + 120)
    hit = st.get(item2["id"])
    ck("store.mark", hit["runs"] == 1 and hit["last_note"].startswith("✓") and hit["next_run"] == BASE + 180)
    it3, msg = st.set_enabled(item2["id"], False)
    ck("store.disable", bool(it3) and not it3["enabled"] and len(st.due(BASE + 999)) == 0)
    it4, msg = st.set_enabled(item2["id"], True)
    ck("store.enable_again", bool(it4) and it4["enabled"])
    once, err = st.add("体检", "2026-12-27 10:00", "提醒我体检", now=BASE)
    st.mark(once["id"], True, "ok", now=BASE + 90000)
    ck("store.once_done", not st.get(once["id"])["enabled"])
    ck("store.remove", st.remove(item["id"]) and len(st.all()) == 2)
    _, err = st.add("x", "每天 09:30", "", now=BASE)
    ck("store.prompt_err", "提示词" in (err or ""))


def test_flow():
    d = tempfile.mkdtemp()
    st = sch.Schedule(path=os.path.join(d, "s.json"))
    item, _ = st.add("t", "每1分钟", "p", now=BASE)
    data = st._read()
    data[0]["next_run"] = int(time.time()) - 5
    st._write(data)
    hit = {"n": 0}

    def run_fn(it):
        hit["n"] += 1
        return {"ok": True, "note": "跑了一次"}

    sc = sch.Scheduler(st, run_fn, tick=0.4)
    sc.start()
    deadline = time.time() + 5
    while time.time() < deadline and hit["n"] == 0:
        time.sleep(0.2)
    sc.stop(1.0)
    ck("sched.run_once", hit["n"] == 1, hit["n"])
    after = st.get(item["id"])
    ck("sched.marked", after["runs"] == 1 and after["next_run"] > int(time.time()))


def test_tools():
    d = tempfile.mkdtemp()
    cfg = {"provider": "pollinations"}
    old = os.path.join(os.environ.get("APPDATA") or os.path.expanduser("~"), "LizardAgent", "schedule.json")
    backup = None
    if os.path.exists(old):
        backup = old + ".bak_test"
        try:
            os.replace(old, backup)
        except Exception:
            backup = None
    try:
        out = tools.run("schedule_add", {"title": "测试", "when": "每天 08:00", "prompt": "整理今天的计划"}, cfg=cfg)
        ck("tools.add", out.get("ok") and "下次" in out.get("text", ""), out.get("text"))
        import re
        m = re.search(r"#([0-9a-f]{8})", out.get("text") or "")
        ident = m.group(1) if m else ""
        out = tools.run("schedule_list", {}, cfg=cfg)
        ck("tools.list", out.get("ok") and "测试" in out.get("text", ""), out.get("text"))
        out = tools.run("schedule_del", {"id": ident}, cfg=cfg)
        ck("tools.del", out.get("ok"))
        out = tools.run("schedule_del", {"id": "nope"}, cfg=cfg)
        ck("tools.del_missing", not out.get("ok"))
    finally:
        try:
            if os.path.exists(old):
                os.remove(old)
            if backup:
                os.replace(backup, old)
        except Exception:
            pass


def main():
    test_parse()
    test_store()
    test_flow()
    test_tools()
    print(("全部通过" if not FAILS else "失败 %d 项：%s" % (len(FAILS), ", ".join(FAILS))))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
