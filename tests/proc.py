import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import proc


def ck(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(extra)[:300]) if extra and not ok else ""))
    if not ok:
        raise SystemExit(1)


def main():
    ck("proc.flags_int", isinstance(proc.flags(), int))
    ck("proc.flags_merge", proc.flags(proc.NEW_GROUP) == (proc.NO_WINDOW | proc.NEW_GROUP))
    r = proc.run([sys.executable, "-c", "print('proc-ok')"], capture_output=True, timeout=10)
    ck("proc.run", r.returncode == 0 and b"proc-ok" in (r.stdout or b""), r)
    p = proc.popen([sys.executable, "-c", "print('popen-ok')"], stdout=-1, stderr=-1)
    out, _err = p.communicate(timeout=10)
    ck("proc.popen", p.returncode == 0 and b"popen-ok" in (out or b""), out)
    print("失败 0 项")
    print("全部通过")


if __name__ == "__main__":
    main()
