import os
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import goenv, policy, toolgroups, tools

FAILED = []


def ck(name, ok, detail=""):
    if ok:
        print("PASS " + name)
    else:
        print("FAIL " + name + (" " + str(detail) if detail else ""))
        FAILED.append(name)


SAMPLE = [
    {
        "version": "go1.27.5",
        "stable": True,
        "files": [
            {"filename": "go1.27.5.src.tar.gz", "os": "", "arch": "", "kind": "source", "sha256": "a"},
            {"filename": "go1.27.5.windows-amd64.zip", "os": "windows", "arch": "amd64", "kind": "archive", "sha256": "b", "size": 79},
        ],
    },
    {
        "version": "go1.26.12",
        "stable": True,
        "files": [
            {"filename": "go1.26.12.windows-amd64.zip", "os": "windows", "arch": "amd64", "kind": "archive", "sha256": "c", "size": 75},
        ],
    },
]


def main():
    rows = goenv._parse_index(SAMPLE)
    ck("go.parse", len(rows) == 2 and rows[0]["version"] == "1.27.5" and rows[0]["filename"].endswith(".zip") and rows[0]["sha256"] == "b", rows)
    ck("go.clean", goenv.clean_version("go1.27.5") == "1.27.5" and goenv.valid_version("1.27") and not goenv.valid_version("x"))
    old_release = goenv.release
    goenv.release = lambda v: {"version": v, "filename": "go%s.windows-amd64.zip" % v, "sha256": "", "size": 0}
    try:
        urls, err = goenv.archive_urls("1.27.5")
    finally:
        goenv.release = old_release
    ck("go.urls", not err and len(urls) == 3 and "go.dev" in urls[0] and "aliyun.com" in urls[2], (urls, err))
    ck("go.installed_scan", isinstance(goenv.installed(), list))
    if os.name != "nt":
        ck("go.install_windows_only", goenv.install("1.27.5")["ok"] is False)
    goenv.LOCK.acquire()
    try:
        ck("go.lock", goenv.install("1.27.5")["ok"] is False)
    finally:
        goenv.LOCK.release()
    old = (goenv.IS_WIN, goenv.RUNTIME, goenv.resolve, goenv.archive_urls, goenv.release, goenv._download, goenv._probe, goenv.activate)
    tmp = tempfile.mkdtemp()
    try:
        archive = os.path.join(tmp, "go.zip")
        with zipfile.ZipFile(archive, "w") as zf:
            zf.writestr("go/bin/go.exe", "fake")
        def fake_download(url, path, on_progress=None, cancel=None):
            shutil.copyfile(archive, path)
            return True, ""
        goenv.IS_WIN = True
        goenv.RUNTIME = os.path.join(tmp, "runtime")
        goenv.resolve = lambda v="": ("1.27.5", "")
        goenv.archive_urls = lambda v: (["https://go.dev/dl/go1.27.5.windows-amd64.zip"], "")
        goenv.release = lambda v: {"version": v, "filename": "go1.27.5.windows-amd64.zip", "sha256": "", "size": 0}
        goenv._download = fake_download
        goenv._probe = lambda path: "1.27.5" if os.path.isfile(path) else ""
        goenv.activate = lambda: ""
        res = goenv.install("1.27.5")
        ck("go.install_fake", res["ok"] and os.path.isfile(os.path.join(goenv.RUNTIME, "1.27.5", "bin", "go.exe")), res)
    finally:
        goenv.IS_WIN, goenv.RUNTIME, goenv.resolve, goenv.archive_urls, goenv.release, goenv._download, goenv._probe, goenv.activate = old
        shutil.rmtree(tmp, ignore_errors=True)
    ck("go.tools", all(x in tools.TOOLS for x in ("go_versions", "go_list", "go_install")))
    ck("go.group", all(x in toolgroups.GROUPS["系统"] for x in ("go_versions", "go_list", "go_install")))
    ck("go.policy", "go_install" in policy.ALWAYS_ASK)
    ck("go.total", len(tools.TOOLS) == 111, len(tools.TOOLS))
    if FAILED:
        print("失败 %d 项" % len(FAILED))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
