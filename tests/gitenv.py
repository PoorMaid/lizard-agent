import os
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import components, gitenv, policy, toolgroups, tools

FAILED = []


def ck(name, ok, detail=""):
    if ok:
        print("PASS " + name)
    else:
        print("FAIL " + name + (" " + str(detail) if detail else ""))
        FAILED.append(name)


def main():
    ck("git.clean", gitenv.clean_version("v2.56.1.2") == "2.56.1.2")
    ck("git.valid", gitenv.valid_version("2.56.1.2") and gitenv.valid_version("2.56") and not gitenv.valid_version("2.x"))
    html = '<a href="/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip">x</a><a href="/git-for-windows/git/releases/download/v2.56.1.windows.2/MinGit-2.56.1.2-busybox-64-bit.zip">y</a>'
    rows = gitenv._parse_assets(html, "v2.56.1.windows.2")
    ck("git.parse_assets", len(rows) == 1 and rows[0]["version"] == "2.56.1.2" and rows[0]["url"].endswith("MinGit-2.56.1.2-64-bit.zip"), rows)
    mrows = gitenv._parse_mirror([{"name": "MinGit-2.56.1.2-64-bit.zip", "url": "https://mirror/x.zip"}, {"name": "MinGit-2.56.1.2-busybox-64-bit.zip", "url": "https://mirror/b.zip"}], "v2.56.1.windows.2")
    ck("git.parse_mirror", len(mrows) == 1 and mrows[0]["version"] == "2.56.1.2", mrows)
    ck("git.mirror_url", gitenv.mirror_url({"version": "2.56.1.2", "asset": "MinGit-2.56.1.2-64-bit.zip", "tag": "v2.56.1.windows.2"}).endswith("/v2.56.1.windows.2/MinGit-2.56.1.2-64-bit.zip"))
    ck("git.installed_list", isinstance(gitenv.installed(), list))
    ck("git.brief", "Git" in gitenv.brief([]))
    if os.name != "nt":
        ck("git.install_windows_only", gitenv.install("2.56.1.2")["ok"] is False)
    old = (gitenv.RUNTIME, gitenv.IS_WIN, gitenv._probe, gitenv._download, gitenv.resolve)
    runtime = tempfile.mkdtemp()
    fake = os.path.join(tempfile.mkdtemp(), "mingit.zip")
    with zipfile.ZipFile(fake, "w") as z:
        z.writestr("cmd/git.exe", b"fake")
    try:
        gitenv.RUNTIME = runtime
        gitenv.IS_WIN = True
        gitenv._probe = lambda p: "2.0.0" if str(p).lower().endswith("git.exe") and os.path.exists(p) else ""
        calls = []
        def fake_download(url, path, on_progress=None, cancel=None):
            calls.append(url)
            if len(calls) == 1:
                return False, "模拟 GitHub 失败"
            shutil.copy(fake, path)
            return True, ""
        gitenv._download = fake_download
        gitenv.resolve = lambda version="": ({"version": "2.0.0", "url": "http://example/x.zip", "asset": "MinGit-2.0.0-64-bit.zip", "tag": "v2.0.0.windows.1"}, "")
        res = gitenv.install("2.0.0")
        ck("git.install_fake", res.get("ok") and os.path.isfile(os.path.join(runtime, "2.0.0", "cmd", "git.exe")), res)
        ck("git.install_fallback", len(calls) == 2 and "npmmirror.com" in calls[1], calls)
    finally:
        gitenv.RUNTIME, gitenv.IS_WIN, gitenv._probe, gitenv._download, gitenv.resolve = old
    cat = [x["id"] for x in components.catalog()]
    ck("git.component", "git" in cat)
    ck("git.status", "git" in [x["id"] for x in components.status({})])
    ck("git.tools", all(x in tools.TOOLS for x in ("git_versions", "git_list", "git_install")))
    ck("git.group", all(x in toolgroups.GROUPS["系统"] for x in ("git_versions", "git_list", "git_install")))
    ck("git.policy", "git_install" in policy.ALWAYS_ASK)
    ck("git.count", len(tools.TOOLS) == 111, len(tools.TOOLS))
    gitenv.LOCK.acquire()
    try:
        ck("git.lock", gitenv.install("2.56.1.2").get("ok") is False)
    finally:
        gitenv.LOCK.release()
    if FAILED:
        print("失败 %d 项" % len(FAILED))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
