import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import nodeenv, tools

FAILED = []


def ck(name, ok, detail=""):
    if ok:
        print("PASS " + name)
    else:
        print("FAIL " + name + (" " + str(detail) if detail else ""))
        FAILED.append(name)


def main():
    ck("node.clean_version", nodeenv.clean_version("v22.20.0") == "22.20.0")
    ck("node.valid", nodeenv.valid_version("22.20.0") and not nodeenv.valid_version("22"))
    ck("node.parse_lts", nodeenv._parse_index([{"version": "v22.20.0", "lts": "Jod", "files": ["win-x64-zip"]}, {"version": "v23.0.0", "lts": False, "files": ["win-x64-zip"]}])[0]["version"] == "22.20.0")
    old = nodeenv.latest_versions
    try:
        nodeenv.latest_versions = lambda limit=12: ["22.20.0", "20.19.0"]
        ck("node.resolve_prefix", nodeenv.resolve("22")[0] == "22.20.0")
        ck("node.resolve_bad", nodeenv.resolve("22.x")[0] is None)
        url, err = nodeenv.archive_url("22.20.0")
        ck("node.archive_url", not err and url.endswith("node-v22.20.0-win-x64.zip"), url)
        urls, err = nodeenv.archive_urls("22.20.0")
        ck("node.archive_mirrors", not err and len(urls) == 2 and "npmmirror.com" in urls[1], (urls, err))
    finally:
        nodeenv.latest_versions = old
    rows = nodeenv.installed()
    ck("node.installed_list", isinstance(rows, list))
    ck("node.brief", isinstance(nodeenv.brief(rows), str) and nodeenv.brief(rows))
    if rows:
        res = nodeenv.run(code="console.log(6*7)")
        ck("node.run_code", res.get("ok") and "42" in res.get("text", ""), res)
    if os.name != "nt":
        ck("node.install_windows_only", not nodeenv.install("22.20.0").get("ok"))
    nodeenv.LOCK.acquire()
    try:
        ck("node.install_lock", not nodeenv.install("22.20.0").get("ok"))
    finally:
        nodeenv.LOCK.release()
    import shutil
    import tempfile
    import zipfile
    old = (nodeenv.RUNTIME, nodeenv.IS_WIN, nodeenv._probe, nodeenv._download, nodeenv._checksum)
    runtime = tempfile.mkdtemp()
    fake = os.path.join(tempfile.mkdtemp(), "node.zip")
    with zipfile.ZipFile(fake, "w") as z:
        z.writestr("node-v1.2.3-win-x64/node.exe", b"fake")
    try:
        nodeenv.RUNTIME = runtime
        nodeenv.IS_WIN = True
        nodeenv._probe = lambda p: "1.2.3" if str(p).lower().endswith("node.exe") and os.path.exists(p) else ""
        calls = []
        def fake_download(url, path, on_progress=None, cancel=None):
            calls.append(url)
            if len(calls) == 1:
                return False, "模拟官方源失败"
            shutil.copy(fake, path)
            return True, ""
        nodeenv._download = fake_download
        nodeenv._checksum = lambda v: ("", "skip")
        res = nodeenv.install("1.2.3")
        ck("node.install_fake", res.get("ok") and os.path.isfile(os.path.join(runtime, "1.2.3", "node.exe")), res)
        ck("node.install_fallback", len(calls) == 2 and "npmmirror.com" in calls[1], calls)
    finally:
        nodeenv.RUNTIME, nodeenv.IS_WIN, nodeenv._probe, nodeenv._download, nodeenv._checksum = old
    ck("node.tools", all(x in tools.TOOLS for x in ("node_versions", "node_list", "node_run", "node_install")))
    groups = dict(tools.grouped())
    ck("node.group", all(x in groups.get("系统", []) for x in ("node_versions", "node_list", "node_run", "node_install")))
    ck("node.policy", all(x in __import__("core.policy", fromlist=["ALWAYS_ASK"]).ALWAYS_ASK for x in ("node_install", "node_run")))
    ck("node.total", len(tools.TOOLS) == 111, len(tools.TOOLS))
    if FAILED:
        print("失败 %d 项" % len(FAILED))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
