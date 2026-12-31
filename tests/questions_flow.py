import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import questions

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def main():
    raw = {"asks": [
        {"id": "start", "title": "方向", "questions": [{"question": "哪类", "options": [{"label": "清理", "next": "disk"}, {"label": "整理", "next": "project"}]}]},
        {"id": "disk", "title": "范围", "questions": [{"question": "清哪类", "multi": True, "options": [{"label": "缓存"}, {"label": "日志"}]}]},
        {"id": "project", "title": "方式", "questions": [{"question": "怎么归类", "options": [{"label": "按类型"}, {"label": "按日期"}]}]},
    ]}
    sets = questions.normalize_batch(raw)
    ck("flow.sets", len(sets) == 3 and sets[0]["_id"] == "start")
    ck("flow.flag", sets[0]["_flow"] is True and sets[1]["_flow"] is False)
    qid = sets[0]["questions"][0]["id"]
    ck("flow.disk", questions.next_spec(sets, sets[0], {qid: "清理"}, True)["_id"] == "disk")
    ck("flow.project", questions.next_spec(sets, sets[0], {qid: "整理"}, True)["_id"] == "project")
    ck("flow.end", questions.next_spec(sets, sets[1], {sets[1]["questions"][0]["id"]: ["缓存"]}, True) is None)
    ck("flow.sequence", questions.next_spec(sets, sets[0], {}, False)["_id"] == "disk")
    ck("flow.multi", questions.normalize({"questions": [{"question": "多选", "multi": True, "options": [{"label": "A"}, {"label": "B"}]}]})["questions"][0]["multi"] is True)
    bad = questions.normalize_batch({"asks": [
        {"id": "a", "questions": [{"question": "去哪", "options": [{"label": "坏", "next": "missing"}, {"label": "好", "next": "b"}]}]},
        {"id": "b", "questions": [{"question": "多选", "multi": True, "options": [{"label": "X", "next": "a"}, {"label": "Y"}]}]},
    ]})
    ck("flow.invalid_next", bad[0]["questions"][0]["options"][0]["next"] == "" and bad[0]["questions"][0]["options"][1]["next"] == "b")
    ck("flow.multi_next", bad[1]["questions"][0]["options"][0]["next"] == "")
    dup = questions.normalize_batch({"asks": [
        {"id": "same", "questions": [{"question": "一", "options": [{"label": "A"}, {"label": "B"}]}]},
        {"id": "same", "questions": [{"question": "二", "options": [{"label": "C"}, {"label": "D"}]}]},
    ]})
    ck("flow.unique_id", dup[0]["_id"] == "same" and dup[1]["_id"] == "same-2")
    ck("flow.limit", len(questions.normalize_batch({"asks": [{"title": "t", "questions": [{"question": "q", "options": [{"label": "A"}, {"label": "B"}]}]}] * 12})) == 8)
    guide = questions.guide()
    ck("flow.guide", "next" in guide and "multi" in guide and "最多 8" in guide)
    print("全部通过" if not FAILS else "失败 %d 项" % len(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
