import difflib


def make(old, new, limit=240):
    a = (old or "").splitlines()
    b = (new or "").splitlines()
    lines = list(difflib.unified_diff(a, b, fromfile="改前", tofile="改后", lineterm="", n=2))
    if not lines:
        return ""
    out = []
    for ln in lines[:limit]:
        if ln.startswith("+++") or ln.startswith("---"):
            continue
        out.append(ln)
    if len(lines) > limit:
        out.append("…（差异过长，已截断）")
    return "\n".join(out)


def summary(old, new):
    a = (old or "").splitlines()
    b = (new or "").splitlines()
    add = 0
    rm = 0
    for ln in difflib.unified_diff(a, b, lineterm="", n=0):
        if ln.startswith("+") and not ln.startswith("+++"):
            add += 1
        elif ln.startswith("-") and not ln.startswith("---"):
            rm += 1
    return add, rm


def preview_file(path, old, new):
    return "文件：%s\n\n%s" % (path, make(old, new) or "（内容没有变化）")
