import os
import shutil
import subprocess

from . import workspace


def _real(path):
    try:
        return os.path.normcase(os.path.realpath(os.path.abspath(str(path or ""))))
    except Exception:
        return os.path.normcase(os.path.abspath(str(path or "")))


def _rel(target, root):
    target = _real(target)
    root = _real(root)
    if target == root:
        return "."
    rel = os.path.relpath(target, root)
    if rel == ".." or rel.startswith(".." + os.sep):
        return None
    return rel


def _cwd(path=""):
    raw = str(path or "").strip()
    if raw:
        p = os.path.realpath(workspace.resolve(raw))
        return os.path.dirname(p) if os.path.isfile(p) else p
    return os.path.realpath(workspace.workdir() or os.getcwd())


def _git():
    return shutil.which("git")


def _run(args, cwd="", timeout=60, max_chars=16000):
    exe = _git()
    if not exe:
        return {"ok": False, "text": "没有找到 git。右栏「组件」可一键安装便携 Git（MinGit），不需要管理员；也可以装 Git for Windows。"}
    root = _cwd(cwd)
    if not os.path.isdir(root):
        return {"ok": False, "text": "目录不存在：%s" % root}
    try:
        p = subprocess.run([exe] + list(args), cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=max(5, int(timeout or 60)))
    except subprocess.TimeoutExpired:
        return {"ok": False, "text": "git 超时（%ss）：git %s" % (timeout, " ".join(args))}
    except Exception as e:
        return {"ok": False, "text": "git 启动失败：%s" % str(e)[:300]}
    out = (p.stdout or "").strip()
    err = (p.stderr or "").strip()
    text = out
    if err:
        text = (text + "\n" + err).strip() if text else err
    ok = p.returncode == 0
    if not text:
        text = "（没有输出）"
    if len(text) > int(max_chars or 16000):
        text = text[:int(max_chars or 16000)] + "\n…（输出太长，已截断）"
    return {"ok": ok, "text": text, "code": p.returncode, "cwd": root}


def _repo_check(cwd):
    res = _run(["rev-parse", "--show-toplevel"], cwd, timeout=20)
    if not res.get("ok"):
        return None, res
    lines = [x.strip() for x in (res.get("text") or "").splitlines() if x.strip()]
    root = os.path.realpath(lines[0]) if lines else ""
    return root or None, None


def status(path=""):
    root, bad = _repo_check(path)
    if bad:
        return {"ok": False, "text": "这里不是 Git 仓库，或 git 不可用：\n" + (bad.get("text") or "")}
    res = _run(["status", "--short", "--branch", "--untracked-files=all"], root, timeout=30)
    if not res.get("ok"):
        return res
    lines = (res.get("text") or "").splitlines()
    changes = [x for x in lines if not x.startswith("##")]
    head = lines[0] if lines and lines[0].startswith("##") else ""
    body = ["仓库：%s" % root]
    if head:
        body.append(head)
    body.append("改动 %d 个" % len(changes))
    if changes:
        body.extend(changes[:120])
        if len(changes) > 120:
            body.append("…还有 %d 个" % (len(changes) - 120))
    else:
        body.append("工作区干净。")
    return {"ok": True, "text": "\n".join(body), "root": root, "changes": changes}


def diff(path="", staged=False, stat=False, max_chars=12000):
    root, bad = _repo_check(path)
    if bad:
        return {"ok": False, "text": "这里不是 Git 仓库，或 git 不可用：\n" + (bad.get("text") or "")}
    args = ["diff", "--no-color", "--unified=3"]
    if stat:
        args = ["diff", "--no-color", "--stat"]
    if staged:
        args.append("--cached")
    if path:
        rel = _rel(workspace.resolve(str(path)), root)
        if rel is None:
            return {"ok": False, "text": "路径不在仓库里：%s" % workspace.resolve(str(path))}
        if rel != ".":
            args.extend(["--", rel])
    res = _run(args, root, timeout=60, max_chars=max_chars)
    if res.get("ok") and str(res.get("text") or "").strip() in ("", "（没有输出）"):
        res["text"] = "没有差异（工作区或暂存区和 HEAD 一致）。"
    return res


def log(limit=10, path=""):
    n = max(1, min(50, int(limit or 10)))
    root, bad = _repo_check(path)
    if bad:
        return {"ok": False, "text": "这里不是 Git 仓库，或 git 不可用：\n" + (bad.get("text") or "")}
    return _run(["log", "--oneline", "--decorate", "-n", str(n)], root, timeout=30)


def show(rev="HEAD", path="", max_chars=8000):
    root, bad = _repo_check(path)
    if bad:
        return {"ok": False, "text": "这里不是 Git 仓库，或 git 不可用：\n" + (bad.get("text") or "")}
    target = str(rev or "HEAD").strip() or "HEAD"
    args = ["show", "--no-color", "--stat", "--patch", target]
    if path:
        rel = _rel(workspace.resolve(str(path)), root)
        if rel is None:
            return {"ok": False, "text": "路径不在仓库里：%s" % workspace.resolve(str(path))}
        if rel != ".":
            args.extend(["--", rel])
    return _run(args, root, timeout=60, max_chars=max_chars)


def branch(path=""):
    root, bad = _repo_check(path)
    if bad:
        return {"ok": False, "text": "这里不是 Git 仓库，或 git 不可用：\n" + (bad.get("text") or "")}
    return _run(["branch", "-vv"], root, timeout=30)


def add(path="."):
    root, bad = _repo_check(path)
    if bad:
        return {"ok": False, "text": "这里不是 Git 仓库，或 git 不可用：\n" + (bad.get("text") or "")}
    target = str(path or ".").strip() or "."
    target = root if target.lower() in ("all", "-a", "*") else workspace.resolve(target)
    rel = _rel(target, root)
    if rel is None:
        return {"ok": False, "text": "路径不在仓库里：%s" % target}
    return _run(["add", "--", rel], root, timeout=60)


def commit(message="", add_path=""):
    root, bad = _repo_check(add_path)
    if bad:
        return {"ok": False, "text": "这里不是 Git 仓库，或 git 不可用：\n" + (bad.get("text") or "")}
    msg = str(message or "").strip()
    if not msg:
        return {"ok": False, "text": "提交说明不能为空。用法：git_commit(message=\"说明\", add_path=\".\")"}
    if add_path:
        got = add(add_path)
        if not got.get("ok"):
            return got
    res = _run(["commit", "-m", msg], root, timeout=120)
    if res.get("ok") and "nothing to commit" in (res.get("text") or "").lower():
        res["text"] = "没有可提交的改动（暂存区为空）。先 git_add 或用 add_path 参数。"
    return res
