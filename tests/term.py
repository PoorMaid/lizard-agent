import os
import sys
import tempfile
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import term, tools, workspace

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def main():
    raw_cn = "中文".encode("utf-8")
    fake = object.__new__(term.Session)
    fake.hold = b""
    fake.data = bytearray(raw_cn[:2])
    first = fake.take()
    ck("term.utf8_hold", first == "" and len(fake.hold) > 0, (first, fake.hold))
    fake.data.extend(raw_cn[2:])
    second = fake.take()
    ck("term.utf8_join", second == "中文", second)
    d = tempfile.mkdtemp()
    with workspace.scope(d):
        r = term.start("t", d)
        ck("term.start", r.get("ok"), r)
        cmd = 'Write-Output "TERM_OK"; Get-Location' if os.name == "nt" else "echo TERM_OK; pwd"
        r = term.send(cmd, "t", wait=1.0)
        ck("term.send", r.get("ok") and "TERM_OK" in r.get("text", ""), r)
        ck("term.cwd", os.path.basename(d).lower() in r.get("text", "").lower(), r)
        cd = 'Set-Location $env:TEMP; Get-Location' if os.name == "nt" else "cd /tmp; pwd"
        r = term.send(cd, "t", wait=1.0)
        ck("term.persist", r.get("ok") and ("temp" in r.get("text", "").lower() or "/tmp" in r.get("text", "")), r)
        r = term.read("t", wait=0.2)
        ck("term.read", r.get("ok") and "终端" in r.get("text", ""), r)
        r = term.stop("t")
        ck("term.stop", r.get("ok"), r)
        r = term.send("echo LATE", "t")
        ck("term.closed", not r.get("ok"), r)
        r = tools.run("term_start", {"id": "g", "cwd": d}, allow_shell=True)
        ck("term.tool_start", r.get("ok"), r)
        cmd = 'Write-Output "TERM_TOOL"; Get-Location' if os.name == "nt" else "echo TERM_TOOL; pwd"
        r = tools.run("term_send", {"id": "g", "command": cmd, "wait": 1}, allow_shell=True)
        ck("term.tool_send", r.get("ok") and "TERM_TOOL" in r.get("text", ""), r)
        r = tools.run("term_stop", {"id": "g"}, allow_shell=True)
        ck("term.tool_stop", r.get("ok"), r)
        r = tools.run("term_start", {"id": "g"}, allow_shell=False)
        ck("term.shell_off", not r.get("ok"), r)
    print("\n失败 %d 项" % len(FAILS))
    if FAILS:
        print("失败项：" + "、".join(FAILS))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
