import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import squad

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def main():
    ck("squad.roles", len(squad.PROFILES) == 8 and squad.PROFILES["lead"]["tools"] == ())
    ck("squad.alias", squad.profile_of("反例审计")["id"] == "critic")
    ck("squad.default", squad.profile_of("")["id"] == "analyst")
    text = squad.plan_prompt(3, [{"id": "agent123"}, {"id": "nokeep"}, {"id": "chagpt"}], "Agent123")
    ck("squad.plan", "agent123" in text and "nokeep" in text and "builder" in text and '"steps"' in text)
    steps = squad.parse_plan('{"steps":[{"role_id":"critic","goal":"查竞态","engine":"nokeep"},{"role_id":"writer","goal":"成稿","engine":"bad"}]}', 3)
    ck("squad.parse", len(steps) == 3 and steps[0]["role_id"] == "critic" and steps[1]["role_id"] == "writer")
    ck("squad.assign", squad.assign(steps, [{"id": "agent123"}, {"id": "nokeep"}])[0]["engine"] == "nokeep")
    ck("squad.assign.bad", squad.assign(steps, [{"id": "agent123"}])[1]["engine"] == "agent123")
    p = squad.PROFILES["builder"]
    body = squad.work_prompt(p, "改一个模块", "把功能做完")
    ck("squad.prompt", "实现工程师" in body and "验收鞭策" in body and "fs_read" in body and "改一个模块" in body)
    ck("squad.merge", "分歧" in squad.merge_prompt() and "主脑" in squad.merge_prompt())
    print("全部通过" if not FAILS else "失败 %d 项" % len(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
