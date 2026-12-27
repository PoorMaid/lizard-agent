import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import tools

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def main():
    d = tempfile.mkdtemp()
    a = os.path.join(d, "a.txt")
    open(a, "w", encoding="utf-8").write("AAA")
    b = os.path.join(d, "b.txt")
    r = tools.fs_copy(a, b)
    ck("fs.copy", r.get("ok") and open(b, encoding="utf-8").read() == "AAA", r)
    r = tools.fs_copy(a, b)
    ck("fs.copy_exists", not r.get("ok"), r)
    r = tools.fs_copy(a, b, overwrite=True)
    ck("fs.copy_over", r.get("ok"), r)
    sub = os.path.join(d, "sub")
    os.makedirs(os.path.join(sub, "x"))
    open(os.path.join(sub, "x", "c.txt"), "w", encoding="utf-8").write("CCC")
    out = os.path.join(d, "out")
    r = tools.fs_copy(sub, out)
    ck("fs.copy_dir", r.get("ok") and os.path.isfile(os.path.join(out, "x", "c.txt")), r)
    m = os.path.join(d, "moved.txt")
    r = tools.fs_move(b, m)
    ck("fs.move", r.get("ok") and os.path.isfile(m) and not os.path.exists(b), r)
    r = tools.fs_move(m, out)
    ck("fs.move_into_dir", r.get("ok") and os.path.isfile(os.path.join(out, "moved.txt")), r)
    b2 = os.path.join(d, "b2.txt")
    open(b2, "w", encoding="utf-8").write("BBB")
    r = tools.fs_move(a, b2)
    ck("fs.move_exists", not r.get("ok"), r)
    r = tools.fs_move(a, b2, overwrite=True)
    ck("fs.move_over", r.get("ok") and open(b2, encoding="utf-8").read() == "AAA" and not os.path.exists(a), r)
    r = tools.fs_copy(os.path.join(d, "nope"), os.path.join(d, "z"))
    ck("fs.copy_missing", not r.get("ok"), r)
    r = tools.fs_move(m, m)
    ck("fs.move_same", not r.get("ok"), r)
    r = tools.run("fs_copy", {"path": b2, "dest": os.path.join(d, "tool.txt")}, cfg=None)
    ck("fs.tool_run", r.get("ok"), r)
    print("\n失败 %d 项" % len(FAILS))
    if FAILS:
        print("失败项：" + "、".join(FAILS))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
