import hashlib
import os
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import buildtools, javaenv, policy, toolgroups, tools

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def make_zip(path, root, marker):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr(root + "/" + marker, "@echo off\nexit /b 0\n")
        zf.writestr(root + "/README.txt", "fake\n")


def main():
    ck("build.clean", buildtools._clean("apache-maven-3.10.3") == "3.10.3" and buildtools._clean("gradle-9.9.4") == "9.9.4", (buildtools._clean("apache-maven-3.10.3"), buildtools._clean("gradle-9.9.4")))
    ck("build.vkey", buildtools._vkey("3.10.3") > buildtools._vkey("3.9.16"), buildtools._vkey("3.10.3"))

    old_get = buildtools._get
    buildtools._get = lambda url, timeout=20: '<a href="3.10.3/">3.10.3</a><a href="3.9.16/">3.9.16</a>'
    rows = buildtools.maven_versions(10)
    ck("maven.versions", [x["version"] for x in rows] == ["3.10.3", "3.9.16"], rows)
    row = buildtools.resolve_maven("3.10")[0]
    ck("maven.resolve", row and row["version"] == "3.10.3", row)
    ck("maven.urls", any("mirrors.aliyun.com" in x for x in buildtools._maven_urls(row)) and any("archive.apache.org" in x for x in buildtools._maven_urls(row)), buildtools._maven_urls(row))

    buildtools._get = lambda url, timeout=20: '[{"version":"9.9.4","downloadUrl":"https://services.gradle.org/distributions/gradle-9.9.4-bin.zip","checksum":"b2e9488498a2495d12f499d55c9a16fc48b1961ef051d384e13276e333de9f9b","checksumUrl":"https://services.gradle.org/distributions/gradle-9.9.4-bin.zip.sha256","released":true,"snapshot":false,"broken":false},{"version":"9.10.0-2026","downloadUrl":"https://x/y.zip","released":true}]'
    rows = buildtools.gradle_versions(10)
    ck("gradle.versions", len(rows) == 1 and rows[0]["version"] == "9.9.4", rows)
    grow = buildtools.resolve_gradle("9")[0]
    ck("gradle.resolve", grow and grow["version"] == "9.9.4", grow)
    ck("gradle.urls", any("mirrors.cloud.tencent.com" in x for x in buildtools._gradle_urls(grow)), buildtools._gradle_urls(grow))
    buildtools._get = old_get

    d = tempfile.mkdtemp()
    old_win = buildtools.IS_WIN
    old_mroot = buildtools.MAVEN_RUNTIME
    old_groot = buildtools.GRADLE_RUNTIME
    old_probe = buildtools._probe
    old_which = buildtools._which
    old_java = javaenv.installed
    old_activate = javaenv.activate
    old_download = buildtools._download
    old_msha = buildtools._maven_checksum
    old_gsha = buildtools._gradle_checksum
    old_mvers = buildtools.maven_versions
    old_gvers = buildtools.gradle_versions
    old_lock = buildtools.LOCK
    try:
        buildtools.IS_WIN = True
        buildtools.MAVEN_RUNTIME = os.path.join(d, "runtime", "maven")
        buildtools.GRADLE_RUNTIME = os.path.join(d, "runtime", "gradle")
        buildtools._probe = lambda kind, path: {"maven": "3.10.3", "gradle": "9.9.4"}.get(kind, "")
        buildtools._which = lambda kind, found: None
        javaenv.installed = lambda: [{"version": "21"}]
        javaenv.activate = lambda: None
        buildtools.maven_versions = lambda limit=12: [{"kind": "maven", "version": "3.10.3", "filename": "apache-maven-3.10.3-bin.zip", "url": "https://x/apache-maven-3.10.3-bin.zip", "source": "test"}]
        buildtools.gradle_versions = lambda limit=12: [{"kind": "gradle", "version": "9.9.4", "url": "https://x/gradle-9.9.4-bin.zip", "sha256": "x", "filename": "gradle-9.9.4-bin.zip", "source": "test"}]
        buildtools.MIN_MAVEN = 1
        buildtools.MIN_GRADLE = 1

        src = os.path.join(d, "maven.zip")
        make_zip(src, "apache-maven-3.10.3", "bin/mvn.cmd")
        buildtools._maven_checksum = lambda version: hashlib.sha512(open(src, "rb").read()).hexdigest()
        buildtools._download = lambda url, path, kind, on_progress=None, cancel=None: (shutil.copyfile(src, path), (True, ""))[1]
        res = buildtools.maven_install("3.10.3")
        ck("maven.install", res.get("ok") and os.path.isfile(os.path.join(buildtools.MAVEN_RUNTIME, "3.10.3", "bin", "mvn.cmd")), res)

        gsrc = os.path.join(d, "gradle.zip")
        make_zip(gsrc, "gradle-9.9.4", "bin/gradle.bat")
        buildtools._gradle_checksum = lambda row: hashlib.sha256(open(gsrc, "rb").read()).hexdigest()
        buildtools._download = lambda url, path, kind, on_progress=None, cancel=None: (shutil.copyfile(gsrc, path), (True, ""))[1]
        res = buildtools.gradle_install("9.9.4")
        ck("gradle.install", res.get("ok") and os.path.isfile(os.path.join(buildtools.GRADLE_RUNTIME, "9.9.4", "bin", "gradle.bat")), res)
        ck("build.env", "MAVEN_HOME" in os.environ and "GRADLE_HOME" in os.environ, dict(os.environ))

        buildtools.IS_WIN = False
        ck("build.linux", not buildtools.maven_install("3.10.3").get("ok") and not buildtools.gradle_install("9.9.4").get("ok"))
    finally:
        buildtools.IS_WIN = old_win
        buildtools.MAVEN_RUNTIME = old_mroot
        buildtools.GRADLE_RUNTIME = old_groot
        buildtools._probe = old_probe
        buildtools._which = old_which
        buildtools._download = old_download
        buildtools._maven_checksum = old_msha
        buildtools._gradle_checksum = old_gsha
        buildtools.maven_versions = old_mvers
        buildtools.gradle_versions = old_gvers
        javaenv.installed = old_java
        javaenv.activate = old_activate
        buildtools.LOCK = old_lock
        shutil.rmtree(d, ignore_errors=True)

    ck("build.tools", len(tools.TOOLS) == 111, len(tools.TOOLS))
    ck("build.group", toolgroups.group_of("maven_install") == "系统" and toolgroups.group_of("gradle_list") == "系统")
    ck("build.policy", "maven_install" in policy.ALWAYS_ASK and "gradle_install" in policy.ALWAYS_ASK, policy.ALWAYS_ASK)
    print("全部通过" if not FAILS else "失败 %d 项" % len(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
