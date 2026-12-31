import hashlib
import io
import os
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import javaenv, policy, toolgroups, tools

FAILED = []


def ck(name, ok, detail=""):
    if ok:
        print("PASS " + name)
    else:
        print("FAIL " + name + (" " + str(detail) if detail else ""))
        FAILED.append(name)


def asset():
    return [{
        "version": {"openjdk_version": "21.0.13.1+2-LTS"},
        "binary": {"package": {"name": "OpenJDK21U-jdk_x64_windows_hotspot_21.0.13.1_2.zip", "link": "https://example.test/jdk.zip", "checksum": "abc", "size": 123}},
    }]


def main():
    ck("java.clean", javaenv.clean_version("OpenJDK-21.0.13.1+2-LTS") == "21.0.13.1")
    ck("java.valid", javaenv.valid_version("21") and javaenv.valid_version("21.0.13.1") and not javaenv.valid_version("abc"))
    row = javaenv._parse_asset(asset())
    ck("java.parse", row and row["version"] == "21.0.13.1" and row["sha256"] == "abc" and row["size"] == 123, row)
    ck("java.arch", javaenv.arch_name() in ("x64", "aarch64"))
    fake_rows = [row]
    old_available = javaenv.available
    javaenv.available = lambda limit=12: list(fake_rows)
    try:
        got, err = javaenv.resolve("21")
        ck("java.resolve", got and got["version"] == "21.0.13.1" and not err, (got, err))
        urls, err = javaenv.archive_urls("21")
        ck("java.mirror", not err and len(urls) == 2 and "huaweicloud" in urls[1], urls)
        ck("java.release", javaenv.release("21.0.13.1")["version"] == "21.0.13.1")
    finally:
        javaenv.available = old_available
    tmp = tempfile.mkdtemp()
    old_runtime = javaenv.RUNTIME
    old_win_scan = javaenv.IS_WIN
    javaenv.RUNTIME = os.path.join(tmp, "runtime", "java")
    javaenv.IS_WIN = True
    old_probe = javaenv._probe
    try:
        target = os.path.join(javaenv.RUNTIME, "21.0.13.1", "bin")
        os.makedirs(target, exist_ok=True)
        open(os.path.join(target, "java.exe"), "wb").close()
        javaenv._probe = lambda path: "21.0.13.1" if os.path.isfile(str(path)) else ""
        rows = javaenv.installed()
        ck("java.installed", any(x["source"] == "便携运行时" and x["version"] == "21.0.13.1" for x in rows), rows)
        ck("java.activate", javaenv.activate().endswith(os.path.join("bin")))
        ck("java.brief", "Java 运行时" in javaenv.brief(rows))
    finally:
        javaenv._probe = old_probe
        javaenv.RUNTIME = old_runtime
        javaenv.IS_WIN = old_win_scan
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        zf.writestr("jdk-21.0.13.1/bin/java.exe", b"")
    data = buf.getvalue()
    row["sha256"] = hashlib.sha256(data).hexdigest()
    row["url"] = "fake"
    row["size"] = len(data)
    old_win = javaenv.IS_WIN
    old_runtime = javaenv.RUNTIME
    old_available = javaenv.available
    old_download = javaenv._download
    old_probe = javaenv._probe
    javaenv.IS_WIN = True
    javaenv.RUNTIME = os.path.join(tempfile.mkdtemp(), "runtime", "java")
    javaenv.available = lambda limit=12: [row]
    javaenv._download = lambda url, path, on_progress=None, cancel=None: (open(path, "wb").write(data), (True, ""))[1]
    javaenv._probe = lambda path: "21.0.13.1" if os.path.isfile(str(path)) else ""
    try:
        res = javaenv.install("21")
        ck("java.install", res["ok"] and "安装完成" in res["text"], res)
        ck("java.install_path", os.path.isfile(os.path.join(javaenv.RUNTIME, "21.0.13.1", "bin", "java.exe")))
    finally:
        javaenv.IS_WIN = old_win
        javaenv.RUNTIME = old_runtime
        javaenv.available = old_available
        javaenv._download = old_download
        javaenv._probe = old_probe
    javaenv.IS_WIN = False
    ck("java.windows_only", javaenv.install("21")["ok"] is False)
    javaenv.IS_WIN = old_win
    javaenv.LOCK.acquire()
    try:
        ck("java.lock", javaenv.install("21")["ok"] is False)
    finally:
        javaenv.LOCK.release()
    ck("java.tools", all(x in tools.TOOLS for x in ("java_versions", "java_list", "java_install")))
    ck("java.group", all(x in toolgroups.GROUPS["系统"] for x in ("java_versions", "java_list", "java_install")))
    ck("java.policy", "java_install" in policy.ALWAYS_ASK)
    ck("java.total", len(tools.TOOLS) == 115, len(tools.TOOLS))
    if FAILED:
        print("失败 %d 项" % len(FAILED))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
