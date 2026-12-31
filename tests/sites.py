import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import sites

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def main():
    ck("sites.count", len(sites.SITES) == 31, len(sites.SITES))
    ck("sites.unique", len({s.sid for s in sites.SITES}) == 31)
    ck("sites.first", sites.SITES[0].sid == "a1" and sites.SITES[0].provider == "agent123")
    ck("sites.direct", len(sites.direct()) == 4 and {s.provider for s in sites.direct()} == {"agent123", "nokeep", "chagpt", "gptme"})
    ck("sites.https", all(s.home.startswith("https://") for s in sites.SITES))
    ck("sites.badge", sites.SITES[0].badge == "直连可用")
    ck("sites.find_id", sites.find("a1").sid == "a1")
    ck("sites.find_url", sites.find("https://gpt.me/zh/chat").sid == "gm")
    ck("sites.find_sub", sites.find("https://www.doubao.com/chat/abc").sid == "db")
    ck("sites.find_none", sites.find("https://example.com/") is None)
    ck("sites.summary", "31" in sites.summary() and "直连可用 4" in sites.summary(), sites.summary())
    text = sites.render(sites.BY_ID["a1"])
    ck("sites.render", "Agent123" in text and "agent123" in text and "直连可用" in text, text)
    ck("sites.tiers", sites.counts().get("direct") == 4 and sites.counts().get("vpn") == 8 and sites.counts().get("login") == 15, sites.counts())
    doc = sites.analysis()
    ck("sites.analysis", doc.startswith("# 蜥蜴AI Agent 站点分析") and "| nk |" in doc and len(doc.splitlines()) >= 35, len(doc.splitlines()))
    print("全部通过" if not FAILS else "失败 %d 项" % len(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
