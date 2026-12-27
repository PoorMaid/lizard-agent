import os
import shutil
import subprocess
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import git, workspace

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def run(args, cwd):
    p = subprocess.run(["git"] + args, cwd=cwd, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if p.returncode != 0:
        raise RuntimeError(p.stderr or p.stdout)
    return p.stdout


def main():
    if not shutil.which("git"):
        print("SKIP git 未安装")
        return
    d = tempfile.mkdtemp()
    run(["init"], d)
    run(["config", "user.email", "test@example.com"], d)
    run(["config", "user.name", "Test"], d)
    with open(os.path.join(d, "a.txt"), "w", encoding="utf-8") as f:
        f.write("hello\n")
    st = git.status(d)
    ck("git.status_untracked", st.get("ok") and any("a.txt" in x for x in st.get("changes") or []), st)
    ck("git.add", git.add(d).get("ok"))
    df = git.diff(d, staged=True)
    ck("git.diff_staged", df.get("ok") and "a.txt" in df.get("text", ""), df)
    ck("git.commit", git.commit("init", d).get("ok"))
    lg = git.log(5, d)
    ck("git.log", lg.get("ok") and "init" in lg.get("text", ""), lg)
    br = git.branch(d)
    ck("git.branch", br.get("ok") and (br.get("text") or "").strip(), br)
    with open(os.path.join(d, "a.txt"), "a", encoding="utf-8") as f:
        f.write("world\n")
    df2 = git.diff(d)
    ck("git.diff_worktree", df2.get("ok") and "world" in df2.get("text", ""), df2)
    sh = git.show("HEAD", d)
    ck("git.show", sh.get("ok") and "init" in sh.get("text", ""), sh)
    with workspace.scope(d):
        ck("git.status_workdir", git.status().get("ok"))
        ck("git.diff_workdir_rel", "world" in git.diff("a.txt").get("text", ""))
        ck("git.log_workdir", "init" in git.log(5).get("text", ""))
    empty = tempfile.mkdtemp()
    bad = git.status(empty)
    ck("git.not_repo", not bad.get("ok"), bad)
    print("\n失败 %d 项" % len(FAILS))
    if FAILS:
        print("失败项：" + ", ".join(FAILS))
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
