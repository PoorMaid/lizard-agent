import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import plugins, tools

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def write(d, name, body):
    p = os.path.join(d, name)
    with open(p, "w", encoding="utf-8") as f:
        f.write(body)
    return p


GOOD = '''NAME = "dice"
DESC = "掷骰子，参数 sides"
ARGS = "sides"
TIMEOUT = 5


def run(sides=6):
    return {"ok": True, "text": "面数 %s" % sides}
'''

CFG_PLUG = '''NAME = "cfg_echo"
DESC = "读配置"
ARGS = ""


def run(cfg=None):
    return "线路 %s" % ((cfg or {}).get("provider") or "?")
'''

BAD_NAME = '''NAME = "Bad-Name"
DESC = "x"
def run():
    return "x"
'''

SYNTAX = '''NAME = "broken"
def run(:
    return 1
'''

DUP = '''NAME = "dice"
DESC = "dup"
def run():
    return "d"
'''

SLOW = '''NAME = "slowpoke"
DESC = "睡很久"
TIMEOUT = 1


def run():
    import time
    time.sleep(4)
    return "done"
'''

RISKY = '''NAME = "risky_tool"
DESC = "会写文件"
RISKY = True
ARGS = "path"


def run(path=""):
    return "would write %s" % path
'''

STR = '''NAME = "plain"
DESC = "直接返回字符串"
TIMEOUT = 3


def run():
    return "普通字符串"
'''


def test_load():
    d = tempfile.mkdtemp()
    cfg = {"provider": "pollinations", "plugins": {"dir": d, "enabled": True}}
    write(d, "dice.py", GOOD)
    write(d, "cfg.py", CFG_PLUG)
    write(d, "bad.py", BAD_NAME)
    write(d, "broken.py", SYNTAX)
    write(d, "dup.py", DUP)
    write(d, "slow.py", SLOW)
    write(d, "risky.py", RISKY)
    write(d, "plain.py", STR)
    write(d, "_skip.py", GOOD)
    items = plugins.load_all(cfg, force=True)
    names = [x["name"] for x in items if x.get("ok")]
    ck("plugins.good", "dice" in names and "cfg_echo" in names and "plain" in names, names)
    ck("plugins.skip_underscore", "_skip" not in [x["name"] for x in items])
    ck("plugins.bad_name", any(not x.get("ok") and "NAME" in (x.get("err") or "") for x in items))
    ck("plugins.syntax", any(not x.get("ok") and "载入失败" in (x.get("err") or "") for x in items))
    ck("plugins.dup", any(not x.get("ok") and "重复" in (x.get("err") or "") for x in items))
    ck("plugins.args_text", plugins.find("plug__dice", cfg)["args"] == "sides")
    ck("plugins.risky", plugins.find("plug__risky_tool", cfg)["risky"] is True)
    ck("plugins.readme", os.path.exists(os.path.join(d, "README.md")))
    ck("plugins.doc", "plug__dice" in plugins.doc(cfg))


def test_call():
    d = tempfile.mkdtemp()
    cfg = {"provider": "pollinations", "plugins": {"dir": d}}
    write(d, "dice.py", GOOD)
    write(d, "cfg.py", CFG_PLUG)
    write(d, "plain.py", STR)
    write(d, "slow.py", SLOW)
    plugins.reload(cfg)
    out = plugins.call("plug__dice", {"sides": 20, "extra": 1}, cfg)
    ck("call.args", out["ok"] and "20" in out["text"], out)
    out = plugins.call("plug__cfg_echo", {}, cfg)
    ck("call.cfg", out["ok"] and "pollinations" in out["text"], out)
    out = plugins.call("plug__plain", {}, cfg)
    ck("call.str", out["ok"] and out["text"] == "普通字符串", out)
    t0 = time.time()
    out = plugins.call("plug__slowpoke", {}, cfg)
    ck("call.timeout", (not out["ok"]) and time.time() - t0 < 3, out)
    out = plugins.call("plug__nope", {}, cfg)
    ck("call.missing", not out["ok"])
    out = tools.run("plug__dice", {"sides": 4}, cfg=cfg)
    ck("tools.plug", out.get("ok") and "4" in out.get("text", ""), out)
    meta = tools.meta_of("plug__dice", cfg)
    ck("tools.meta", meta and meta.get("plugin") and meta.get("desc") == "掷骰子，参数 sides")
    ck("tools.meta_missing", tools.meta_of("plug__zzz", cfg).get("plugin") is True)


def test_list_tool_and_example():
    d = tempfile.mkdtemp()
    cfg = {"provider": "pollinations", "plugins": {"dir": d}}
    out = tools.run("plugin_list", {}, cfg=cfg)
    ck("plugins.list_tool", out.get("ok") and "插件目录" in out.get("text", ""), out)
    path, made = plugins.install_example(cfg)
    ck("plugins.example", made and os.path.exists(path))
    path2, made2 = plugins.install_example(cfg)
    ck("plugins.example_idempotent", not made2)
    out = plugins.reload(cfg)
    ck("plugins.reload", out["ok"] and out["good"] >= 1)


def main():
    test_load()
    test_call()
    test_list_tool_and_example()
    print(("全部通过" if not FAILS else "失败 %d 项：%s" % (len(FAILS), ", ".join(FAILS))))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
