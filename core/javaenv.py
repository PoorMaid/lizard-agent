import hashlib
import os
import platform
import re
import shutil
import subprocess
import tempfile
import threading
import zipfile

import requests

from . import netfile
from .config import ROOT
from .logs import LOG
from .providers import UA, short_err

IS_WIN = os.name == "nt"
API = "https://api.adoptium.net/v3/assets/latest/%s/hotspot?architecture=%s&image_type=jdk&os=windows&vendor=eclipse&project=jdk"
RELEASES = (21, 17, 25)
FALLBACK_MAJOR = 21
FALLBACK_VERSION = "21.0.2"
FALLBACK_NAME = "openjdk-21.0.2_windows-x64_bin.zip"
FALLBACK_URL = "https://mirrors.huaweicloud.com/openjdk/21.0.2/" + FALLBACK_NAME
FALLBACK_SHA256 = "b6c17e747ae78cdd6de4d7532b3164b277daee97c007d3eaa2b39cca99882664"
FALLBACK_SIZE = 201328186
RUNTIME = os.path.join(ROOT, "runtime", "java")
VERSION_RE = re.compile(r"^\d+(?:\.\d+){0,3}$")
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOCK = threading.Lock()


def clean_version(value):
    text = str(value or "").strip().lower()
    text = text.replace("jdk-", "").replace("openjdk-", "").replace("temurin", "")
    hit = re.search(r"(\d+(?:\.\d+){0,3})", text)
    return hit.group(1) if hit else ""


def valid_version(value):
    return bool(VERSION_RE.match(clean_version(value)))


def version_key(value):
    return tuple(int(x) for x in clean_version(value).split(".") if x.isdigit())


def major(value):
    text = clean_version(value)
    return int(text.split(".")[0]) if text else 0


def _flags():
    return CREATE_NO_WINDOW if IS_WIN else 0


def _run(cmd, timeout=20):
    try:
        p = subprocess.run(cmd, capture_output=True, timeout=timeout, creationflags=_flags())
        raw = (p.stdout or b"") + (p.stderr or b"")
        return p.returncode, raw.decode("utf-8", errors="replace").strip()
    except Exception as e:
        return -1, short_err(e)


def _probe(path):
    path = str(path or "").strip().strip('"')
    if not path or not os.path.isfile(path):
        return ""
    code, out = _run([path, "-version"], timeout=10)
    if code != 0:
        return ""
    hit = re.search(r'version "([^"]+)"', out)
    if not hit:
        hit = re.search(r"openjdk\s+(\d+(?:\.\d+){0,3})", out, re.I)
    return clean_version(hit.group(1)) if hit else ""


def _add(found, path, source):
    p = os.path.abspath(os.path.expandvars(os.path.expanduser(str(path).strip().strip('"'))))
    if not os.path.isfile(p):
        return
    key = os.path.normcase(p)
    if key in found:
        return
    ver = _probe(p)
    if ver:
        found[key] = {"version": ver, "path": p, "source": source, "bin": os.path.dirname(p), "home": os.path.dirname(os.path.dirname(p))}


def _ours(found):
    if not os.path.isdir(RUNTIME):
        return
    try:
        names = sorted(os.listdir(RUNTIME), key=lambda x: version_key(x) if valid_version(x) else (0,), reverse=True)
    except Exception:
        return
    for name in names:
        exe = os.path.join(RUNTIME, name, "bin", "java.exe" if IS_WIN else "java")
        if os.path.isfile(exe):
            _add(found, exe, "便携运行时")


def _which(found):
    for name in ("java.exe", "java"):
        p = shutil.which(name)
        if p:
            _add(found, p, "PATH")


def _common(found):
    if not IS_WIN:
        return
    roots = [os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(X86)"), os.environ.get("LOCALAPPDATA")]
    patterns = ("Eclipse Adoptium", "Java", "Microsoft", "Amazon Corretto", "Zulu")
    for root in roots:
        if not root:
            continue
        for folder in patterns:
            base = os.path.join(root, folder)
            if not os.path.isdir(base):
                continue
            _add(found, os.path.join(base, "bin", "java.exe"), "常见目录")
            try:
                names = os.listdir(base)[:120]
            except Exception:
                continue
            for name in names:
                _add(found, os.path.join(base, name, "bin", "java.exe"), "常见目录")


def installed():
    found = {}
    _ours(found)
    _which(found)
    _common(found)
    if not found:
        return []
    return sorted(found.values(), key=lambda x: (version_key(x["version"]), x["path"]), reverse=True)


def activate():
    rows = installed()
    if not rows:
        return ""
    ours = [r for r in rows if r.get("source") == "便携运行时"]
    item = ours[0] if ours else rows[0]
    bin_dir = item.get("bin") or ""
    home = item.get("home") or ""
    if not bin_dir or not os.path.isdir(bin_dir):
        return ""
    parts = [p for p in str(os.environ.get("PATH") or "").split(os.pathsep) if p]
    key = os.path.normcase(bin_dir)
    if key not in [os.path.normcase(p) for p in parts]:
        os.environ["PATH"] = bin_dir + os.pathsep + (os.environ.get("PATH") or "")
    if home:
        os.environ["JAVA_HOME"] = home
    return bin_dir


def brief(rows):
    rows = rows if rows is not None else installed()
    if not rows:
        return "未发现 Java。可用 java_install() 安装便携 JDK，或先 java_versions() 看可装版本。"
    return "Java 运行时：\n" + "\n".join("- %s  %s  [%s]" % (x.get("version") or "?", x.get("path") or "", x.get("source") or "") for x in rows)


def arch_name():
    machine = platform.machine().lower()
    if "arm" in machine or "aarch64" in machine:
        return "aarch64"
    return "x64"


def _parse_asset(data):
    if not isinstance(data, list) or not data:
        return None
    item = data[0]
    if not isinstance(item, dict):
        return None
    binary = item.get("binary") if isinstance(item.get("binary"), dict) else {}
    package = binary.get("package") if isinstance(binary.get("package"), dict) else {}
    version = item.get("version") if isinstance(item.get("version"), dict) else {}
    raw = str(version.get("openjdk_version") or package.get("name") or "")
    v = clean_version(raw)
    if not valid_version(v):
        return None
    link = str(package.get("link") or "")
    name = str(package.get("name") or "")
    if not link or not name.endswith(".zip"):
        return None
    return {
        "version": v,
        "major": major(v),
        "filename": name,
        "url": link,
        "sha256": str(package.get("checksum") or "").lower(),
        "size": int(package.get("size") or 0),
        "source": "Adoptium",
    }


def _fetch_major(value):
    try:
        url = API % (int(value), arch_name())
        with requests.get(url, timeout=20, headers={"User-Agent": UA}) as r:
            if r.status_code == 200:
                return _parse_asset(r.json())
    except Exception as e:
        LOG.warn("javaenv", "JDK %s 版本列表失败：%s" % (value, short_err(e)))
    return None


def available(limit=12):
    limit = max(1, min(40, int(limit or 12)))
    rows = []
    seen = set()
    for release in RELEASES:
        row = _fetch_major(release)
        if not row or row["version"] in seen:
            continue
        seen.add(row["version"])
        rows.append(row)
    if arch_name() == "x64" and not any(x["major"] == FALLBACK_MAJOR for x in rows):
        rows.append({"version": FALLBACK_VERSION, "major": FALLBACK_MAJOR, "filename": FALLBACK_NAME, "url": FALLBACK_URL, "sha256": FALLBACK_SHA256, "size": FALLBACK_SIZE, "source": "华为云镜像"})
    rows.sort(key=lambda x: (x["major"], version_key(x["version"])), reverse=True)
    return rows[:limit]


def latest_versions(limit=12):
    return [x["version"] for x in available(limit)]


def resolve(version=""):
    v = clean_version(version)
    if not v:
        v = str(FALLBACK_MAJOR)
    if not valid_version(v):
        return None, "版本要写成 21、21.0.13 或 21.0.13.1"
    if v.count(".") >= 2:
        row = release(v)
        if row:
            return row, ""
        return None, "没有找到 JDK %s 的 Windows 版本；先刷新版本列表，或改用 21/17/25" % v
    rows = [x for x in available(40) if x["major"] == int(v)]
    if not rows:
        return None, "没有找到 JDK %s 的 Windows 版本" % v
    return rows[0], ""


def release(version):
    v = clean_version(version)
    if not valid_version(v):
        return None
    for row in available(40):
        if row["version"] == v or (v.count(".") == 0 and row["major"] == int(v)):
            return row
    return None


def archive_urls(version):
    row, err = resolve(version)
    if err:
        return [], err
    urls = [row["url"]]
    if row["major"] == FALLBACK_MAJOR and arch_name() == "x64" and row["version"] != FALLBACK_VERSION:
        urls.append(FALLBACK_URL)
    return urls, ""


def archive_url(version):
    urls, err = archive_urls(version)
    return (urls[0] if urls else ""), err


def _report(cb, stage, pct, text):
    if cb:
        try:
            cb(stage, max(0, min(100, int(pct))), str(text))
        except Exception:
            pass


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(1048576)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _download(url, path, on_progress=None, cancel=None):
    return netfile.download(url, path, on_progress, cancel, label="Java", min_bytes=150000000, max_pct=86)


def _safe_extract(zf, dest):
    root = os.path.abspath(dest)
    for name in zf.namelist():
        p = os.path.abspath(os.path.join(dest, name))
        if p != root and not p.startswith(root + os.sep):
            return False, "压缩包路径异常：%s" % name
        if ".." in name.replace("\\", "/").split("/"):
            return False, "压缩包路径异常：%s" % name
    zf.extractall(dest)
    return True, ""


def install(version="", on_progress=None, cancel=None):
    if not LOCK.acquire(False):
        return {"ok": False, "text": "已有 Java 安装任务在跑，等它结束后再试"}
    try:
        return _install(version, on_progress, cancel)
    finally:
        LOCK.release()


def _install(version="", on_progress=None, cancel=None):
    if not IS_WIN:
        return {"ok": False, "text": "一键安装 Java 运行时只在 Windows 上使用；当前系统请用系统包管理器。"}
    row, err = resolve(version)
    if err:
        return {"ok": False, "text": err}
    candidates = [row]
    if row["major"] == FALLBACK_MAJOR and arch_name() == "x64" and row["version"] != FALLBACK_VERSION:
        candidates.append({"version": FALLBACK_VERSION, "major": FALLBACK_MAJOR, "filename": FALLBACK_NAME, "url": FALLBACK_URL, "sha256": FALLBACK_SHA256, "size": FALLBACK_SIZE, "source": "华为云镜像"})
    _report(on_progress, "resolve", 2, "准备安装 JDK %s" % row["version"])
    last_err = ""
    for idx, item in enumerate(candidates):
        if cancel is not None and cancel.is_set():
            return {"ok": False, "text": "已取消 Java 安装"}
        if idx:
            _report(on_progress, "download", 1, "官方源失败，切换国内镜像：JDK %s" % item["version"])
        target = os.path.join(RUNTIME, item["version"])
        if _probe(os.path.join(target, "bin", "java.exe")):
            activate()
            return {"ok": True, "text": "Java %s 已存在：%s" % (item["version"], os.path.join(target, "bin", "java.exe")), "version": item["version"], "path": target}
        tmp = tempfile.mkdtemp(prefix="lizard-java-")
        path = os.path.join(tmp, "jdk.zip")
        unpack = os.path.join(tmp, "unpack")
        try:
            ok, last_err = _download(item["url"], path, on_progress, cancel)
            if not ok:
                continue
            want = item.get("sha256") or ""
            if want:
                got = _sha256(path)
                if got != want:
                    last_err = "JDK 安装包校验失败（期望 %s，实际 %s）" % (want[:16], got[:16])
                    continue
                _report(on_progress, "verify", 92, "安装包校验通过")
            _report(on_progress, "install", 96, "正在解压 JDK")
            try:
                with zipfile.ZipFile(path) as zf:
                    bad = zf.testzip()
                    if bad:
                        last_err = "压缩包损坏：%s" % bad
                        continue
                    os.makedirs(unpack, exist_ok=True)
                    good, why = _safe_extract(zf, unpack)
                    if not good:
                        last_err = why
                        continue
            except Exception as e:
                last_err = "解压失败：%s" % short_err(e)
                continue
            source = ""
            direct = os.path.join(unpack, "bin", "java.exe")
            if os.path.isfile(direct):
                source = unpack
            else:
                for name in os.listdir(unpack):
                    folder = os.path.join(unpack, name)
                    if os.path.isdir(folder) and os.path.isfile(os.path.join(folder, "bin", "java.exe")):
                        source = folder
                        break
            if not source:
                last_err = "压缩包里没有找到 bin/java.exe"
                continue
            os.makedirs(RUNTIME, exist_ok=True)
            if os.path.isdir(target):
                shutil.rmtree(target, ignore_errors=True)
            shutil.move(source, target)
            exe = os.path.join(target, "bin", "java.exe")
            if not _probe(exe):
                last_err = "JDK 解压完成但无法启动：%s" % exe
                continue
            activate()
            _report(on_progress, "done", 100, "Java 安装完成")
            text = "Java %s 安装完成：%s\nJAVA_HOME 与 PATH 已加入当前软件的运行环境；Gradle/Maven/Java 项目可直接用。" % (item["version"], exe)
            LOG.info("javaenv", text)
            return {"ok": True, "text": text, "version": item["version"], "path": target}
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return {"ok": False, "text": last_err or "JDK 安装包下载失败"}
