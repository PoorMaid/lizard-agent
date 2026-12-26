import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import hotkey, update

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def test_version():
    ck("ver.parse", update.parse_version("v1.9.0") == (1, 9, 0))
    ck("ver.short", update.parse_version("2") == (2, 0, 0))
    ck("ver.bad", update.parse_version("") == (0, 0, 0))
    ck("ver.newer", update.is_newer("1.10.0", "1.9.9") and update.is_newer("2.0.0", "1.99.99"))
    ck("ver.same", not update.is_newer("1.9.0", "1.9.0"))
    ck("ver.older", not update.is_newer("1.8.9", "1.9.0"))
    ck("ver.compare", update.compare("1.9.0", "1.9.0") == 0 and update.compare("1.10.0", "1.9.0") == 1)


def test_assets():
    assets = [{"name": "LizardAI-Agent.exe", "size": 10, "url": "u1"}, {"name": "LizardAI-Agent-v1.9.0.zip", "size": 20, "url": "u2"}]
    ck("assets.pick_zip", update.pick(assets)["name"].endswith(".zip"))
    ck("assets.pick_exe", update.pick([{"name": "a.exe", "size": 1, "url": "u"}])["name"] == "a.exe")
    ck("assets.pick_none", update.pick([]) is None)
    ck("assets.line", "LizardAI" in update.asset_line(assets))
    res = {"ok": True, "current": "1.8.0", "latest": "1.9.0", "newer": True}
    ck("update.note_newer", "1.9.0" in update.note_text(res) and "有新版本" in update.note_text(res))
    res["newer"] = False
    ck("update.note_same", "已经是最新" in update.note_text(res))
    ck("update.note_fail", update.note_text({"ok": False, "text": "x"}) == "x")


def test_script():
    d = tempfile.mkdtemp()
    old = update.ROOT
    update.ROOT = d
    try:
        bat = update.script("C:\\new\\a.exe", "C:\\old\\a.exe", 4321)
        body = open(bat, encoding="utf-8").read()
        ck("script.wait_pid", "PID eq 4321" in body and "copy /Y" in body and "start" in body)
        ck("script.dev_mode", update.apply(os.path.join(d, "x.exe"))["ok"] is False)
    finally:
        update.ROOT = old


def test_hotkey():
    ck("hotkey.parse", hotkey.parse("ctrl+alt+l") == (0x0002 | 0x0001, ord("L")))
    ck("hotkey.label", hotkey.label("ctrl+alt+l") == "Ctrl+Alt+L")
    ck("hotkey.fkey", hotkey.label("win+shift+f9") == "Shift+Win+F9")
    for bad in ("", "l", "ctrl+alt", "ctrl+alt+??"):
        try:
            hotkey.parse(bad)
            ck("hotkey.bad_%s" % (bad or "empty"), False)
        except ValueError:
            ck("hotkey.bad_%s" % (bad or "empty"), True)


def main():
    test_version()
    test_assets()
    test_script()
    test_hotkey()
    print(("全部通过" if not FAILS else "失败 %d 项：%s" % (len(FAILS), ", ".join(FAILS))))
    sys.exit(1 if FAILS else 0)


if __name__ == "__main__":
    main()
