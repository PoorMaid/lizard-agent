import hashlib
import json
import os
import re
import shutil
import tempfile
import threading
import time
import zipfile

import requests

from . import javaenv, netfile, proc
from .config import ROOT
from .providers import UA, short_err

IS_WIN = os.name == "nt"
MAVEN_INDEX = "https://dlcdn.apache.org/maven/maven-3/"
MAVEN_ARCHIVE = "https://archive.apache.org/dist/maven/maven-3/%s/binaries/apache-maven-%s-bin.zip"
MAVEN_MIRRORS = ("https://mirrors.aliyun.com/apache/maven/maven-3/%s/binaries/%s", "https://mirrors.huaweicloud.com/apache/maven/maven-3/%s/binaries/%s")
MAVEN_FALLBACK = ("3.10.3", "3.9.16")
GRADLE_ALL = "https://services.gradle.org/versions/all"
GRADLE_MIRRORS = ("https://mirrors.cloud.tencent.com/gradle/%s", "https://mirrors.huaweicloud.com/gradle/%s")
GRADLE_FALLBACK = ({"version": "9.9.4", "url": "https://services.gradle.org/distributions/gradle-9.9.4-bin.zip", "sha256": "b2e9488498a2495d12f499d55c9a16fc48b1961ef051d384e13276e333de9f9b"},)
MAVEN_RUNTIME = os.path.join(ROOT, "runtime", "maven")
GRADLE_RUNTIME = os.path.join(ROOT, "runtime", "gradle")
MIN_MAVEN = 5000000
MIN_GRADLE = 80000000
LOCK = threading.Lock()
CACHE = {}
CACHE_TTL = 600


def _clean(value):
    text = str(value or "").strip().lower()
    text = text.replace("apache-maven-", "").replace("gradle-", "").replace("v", "", 1)
    hit = re.match(r"(\d+(?:\.\d+){0,3})", text)
    return hit.group(1) if hit else ""


def _vkey(version):
    parts = [int(x) for x in re.findall(r"\d+", str(version or ""))[:4]]
    while len(parts) < 4:
        parts.append(0)
    return tuple(parts)


def _report(cb, stage, pct, text):
    if not cb:
        return
    try:
        cb(stage, max(0, min(100, int(pct))), str(text))
    except Exception:
        pass


def _get(url, timeout=20):
    try:
        r = requests.get(url, timeout=timeout, headers={"User-Agent": UA})
        if r.status_code != 200:
            return ""
        return r.text
    except Exception:
        return ""


def _cached(name, loader, force=False):
    now = time.time()
    item = CACHE.get(name)
    if item and not force and now - item[0] < CACHE_TTL:
        return item[1]
    rows = loader()
    CACHE[name] = (now, rows)
    return rows


def _maven_rows():
    text = _get(MAVEN_INDEX)
    found = []
    for version in re.findall(r'href="(\d+\.\d+(?:\.\d+)?)/"', text or ""):
        version = _clean(version)
        if not version or version in found:
            continue
        found.append(version)
    if not found:
        found = list(MAVEN_FALLBACK)
    found.sort(key=_vkey, reverse=True)
    return [{"kind": "maven", "version": v, "filename": "apache-maven-%s-bin.zip" % v, "url": "https://dlcdn.apache.org/maven/maven-3/%s/binaries/apache-maven-%s-bin.zip" % (v, v), "source": "Apache"} for v in found]


def maven_versions(limit=12):
    rows = _cached("maven", _maven_rows)
    return rows[:max(1, min(40, int(limit or 12)))]


def _gradle_rows():
    text = _get(GRADLE_ALL, timeout=30)
    found = []
    try:
        data = json.loads(text or "[]")
    except Exception:
        data = []
    if isinstance(data, list):
        for item in data:
            try:
                version = _clean(item.get("version"))
                url = str(item.get("downloadUrl") or "").strip()
                if not version or not url or "-" in str(item.get("version") or "") or item.get("snapshot") or item.get("broken") or not item.get("released"):
                    continue
                if any(x["version"] == version for x in found):
                    continue
                found.append({"kind": "gradle", "version": version, "url": url, "sha256": str(item.get("checksum") or "").lower(), "checksum_url": str(item.get("checksumUrl") or url + ".sha256"), "filename": os.path.basename(url.split("?")[0]), "source": "Gradle"})
            except Exception:
                continue
    if not found:
        found = [dict(x, kind="gradle", filename=os.path.basename(x["url"]), checksum_url=x["url"] + ".sha256", source="Gradle") for x in GRADLE_FALLBACK]
    found.sort(key=lambda x: _vkey(x["version"]), reverse=True)
    return found


def gradle_versions(limit=12):
    rows = _cached("gradle", _gradle_rows)
    return rows[:max(1, min(40, int(limit or 12)))]


def _resolve(rows, version, fallback):
    value = _clean(version)
    if not value:
        value = fallback
    exact = [x for x in rows if x["version"] == value]
    if exact:
        return exact[0]
    if value.count(".") < 2:
        matches = [x for x in rows if x["version"].startswith(value + ".")]
        if matches:
            return sorted(matches, key=lambda x: _vkey(x["version"]), reverse=True)[0]
    return None


def resolve_maven(version=""):
    row = _resolve(maven_versions(40), version, MAVEN_FALLBACK[0])
    if row:
        return row, ""
    return None, "没有找到 Maven %s；先刷新版本列表，或改用 %s" % (_clean(version) or MAVEN_FALLBACK[0], MAVEN_FALLBACK[0])


def resolve_gradle(version=""):
    row = _resolve(gradle_versions(40), version, GRADLE_FALLBACK[0]["version"])
    if row:
        return row, ""
    return None, "没有找到 Gradle %s；先刷新版本列表，或改用 %s" % (_clean(version) or GRADLE_FALLBACK[0]["version"], GRADLE_FALLBACK[0]["version"])


def _maven_urls(row):
    version = row["version"]
    name = row["filename"]
    urls = [row["url"], MAVEN_ARCHIVE % (version, version)]
    urls.extend(pattern % (version, name) for pattern in MAVEN_MIRRORS)
    out = []
    for url in urls:
        if url not in out:
            out.append(url)
    return out


def _gradle_urls(row):
    urls = [row["url"]]
    name = row.get("filename") or os.path.basename(row["url"].split("?")[0])
    urls.extend(pattern % name for pattern in GRADLE_MIRRORS)
    out = []
    for url in urls:
        if url not in out:
            out.append(url)
    return out


def _maven_checksum(version):
    for base in (MAVEN_ARCHIVE % (version, version), "https://dlcdn.apache.org/maven/maven-3/%s/binaries/apache-maven-%s-bin.zip" % (version, version)):
        text = _get(base + ".sha512")
        hit = re.search(r"[0-9a-fA-F]{128}", text or "")
        if hit:
            return hit.group(0).lower()
    return ""


def _gradle_checksum(row):
    if row.get("sha256"):
        return row["sha256"].lower()
    text = _get(row.get("checksum_url") or row["url"] + ".sha256")
    hit = re.search(r"[0-9a-fA-F]{64}", text or "")
    return hit.group(0).lower() if hit else ""


def _sha(path, algo):
    h = hashlib.new(algo)
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(exe, args):
    cmd = [exe] + list(args)
    if IS_WIN and exe.lower().endswith((".cmd", ".bat")):
        cmd = ["cmd", "/c", exe] + list(args)
    try:
        p = proc.run(cmd, capture_output=True, timeout=20)
        raw = (p.stdout or b"") + (p.stderr or b"")
        return p.returncode, raw.decode("utf-8", errors="replace").strip()
    except Exception as e:
        return -1, short_err(e)


def _probe(kind, path):
    path = str(path or "").strip().strip('"')
    if not path or not os.path.isfile(path):
        return ""
    args = ["-version"] if kind == "maven" else ["--version"]
    code, out = _run(path, args)
    if code != 0:
        return ""
    if kind == "maven":
        hit = re.search(r"Apache Maven\s+([0-9][0-9.]*)", out)
    else:
        hit = re.search(r"Gradle\s+([0-9][0-9.]*)", out)
    return _clean(hit.group(1)) if hit else ""


def _add(found, kind, path, source):
    p = os.path.abspath(os.path.expandvars(os.path.expanduser(str(path or "").strip().strip('"'))))
    if not os.path.isfile(p):
        return
    key = os.path.normcase(p)
    if key in found:
        return
    version = _probe(kind, p)
    if version:
        found[key] = {"kind": kind, "version": version, "path": p, "source": source, "bin": os.path.dirname(p), "home": os.path.dirname(os.path.dirname(p))}


def _ours(kind, found):
    base = MAVEN_RUNTIME if kind == "maven" else GRADLE_RUNTIME
    marker = "mvn.cmd" if kind == "maven" and IS_WIN else ("mvn" if kind == "maven" else ("gradle.bat" if IS_WIN else "gradle"))
    if not os.path.isdir(base):
        return
    try:
        names = sorted(os.listdir(base), key=lambda x: _vkey(x), reverse=True)
    except Exception:
        return
    for name in names:
        _add(found, kind, os.path.join(base, name, "bin", marker), "便携运行时")


def _which(kind, found):
    names = ("mvn.cmd", "mvn") if kind == "maven" else ("gradle.bat", "gradle")
    for name in names:
        path = shutil.which(name)
        if path:
            _add(found, kind, path, "PATH")


def installed(kind):
    found = {}
    _ours(kind, found)
    env_key = "MAVEN_HOME" if kind == "maven" else "GRADLE_HOME"
    home = os.environ.get(env_key)
    if home:
        _add(found, kind, os.path.join(home, "bin", "mvn.cmd" if kind == "maven" and IS_WIN else ("mvn" if kind == "maven" else ("gradle.bat" if IS_WIN else "gradle"))), env_key)
    _which(kind, found)
    return sorted(found.values(), key=lambda x: _vkey(x["version"]), reverse=True)


def _prepend(path):
    path = os.path.abspath(path or "")
    if not path or not os.path.isdir(path):
        return
    parts = [x for x in str(os.environ.get("PATH") or "").split(os.pathsep) if x and os.path.normcase(os.path.abspath(x)) != os.path.normcase(path)]
    os.environ["PATH"] = path + os.pathsep + os.pathsep.join(parts)


def activate():
    for kind in ("maven", "gradle"):
        try:
            base = MAVEN_RUNTIME if kind == "maven" else GRADLE_RUNTIME
            if not os.path.isdir(base):
                continue
            marker = _marker(kind).split("/")[-1]
            for name in sorted(os.listdir(base), key=lambda x: _vkey(x), reverse=True):
                home = os.path.join(base, name)
                if os.path.isfile(os.path.join(home, "bin", marker)):
                    _set_env(kind, home)
                    break
        except Exception:
            pass


def brief(rows, label):
    rows = rows or []
    if not rows:
        return "%s：未检测到；可让 AI 用 %s_install，或在设置 → 环境点安装。" % (label, label.lower())
    lines = ["%s：%d 个" % (label, len(rows))]
    for item in rows[:5]:
        lines.append("- %s  %s  [%s]" % (item.get("version") or "?", item.get("path") or "", item.get("source") or ""))
    return "\n".join(lines)


def _safe_extract(zf, target):
    root = os.path.abspath(target)
    for info in zf.infolist():
        name = info.filename.replace("\\", "/")
        if not name or name.startswith("/") or ".." in name.split("/"):
            continue
        out = os.path.abspath(os.path.join(root, name))
        if not (out == root or out.startswith(root + os.sep)):
            continue
        if info.is_dir():
            os.makedirs(out, exist_ok=True)
            continue
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with zf.open(info) as src, open(out, "wb") as dst:
            shutil.copyfileobj(src, dst)


def _extract(zip_path, target, marker):
    tmp = tempfile.mkdtemp(prefix="lizard-build-")
    try:
        with zipfile.ZipFile(zip_path) as zf:
            bad = zf.testzip()
            if bad:
                return False, "压缩包损坏：%s" % bad
            _safe_extract(zf, tmp)
        inner = tmp
        for name in os.listdir(tmp):
            candidate = os.path.join(tmp, name)
            if os.path.isdir(candidate) and os.path.isfile(os.path.join(candidate, marker)):
                inner = candidate
                break
        if not os.path.isfile(os.path.join(inner, marker)):
            return False, "压缩包里没有找到 %s" % marker
        if os.path.exists(target):
            shutil.rmtree(target, ignore_errors=True)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        if inner == tmp:
            os.makedirs(target, exist_ok=True)
            for name in os.listdir(tmp):
                shutil.move(os.path.join(tmp, name), os.path.join(target, name))
        else:
            shutil.move(inner, target)
        return True, ""
    except Exception as e:
        return False, "解压失败：%s" % short_err(e)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def _marker(kind):
    return "bin/mvn.cmd" if kind == "maven" and IS_WIN else ("bin/mvn" if kind == "maven" else ("bin/gradle.bat" if IS_WIN else "bin/gradle"))


def _target(kind, version):
    return os.path.join(MAVEN_RUNTIME if kind == "maven" else GRADLE_RUNTIME, version)


def _set_env(kind, home):
    os.environ["MAVEN_HOME" if kind == "maven" else "GRADLE_HOME"] = home
    _prepend(os.path.join(home, "bin"))


def _download(url, path, kind, on_progress=None, cancel=None):
    minimum = MIN_MAVEN if kind == "maven" else MIN_GRADLE
    label = "Maven" if kind == "maven" else "Gradle"
    return netfile.download(url, path, on_progress, cancel, label=label, min_bytes=minimum, max_pct=86)


def _install(kind, version="", on_progress=None, cancel=None):
    if not IS_WIN:
        return {"ok": False, "text": "一键安装 %s 只在 Windows 上使用；当前系统请用系统包管理器。" % ("Maven" if kind == "maven" else "Gradle")}
    javaenv.activate()
    if not javaenv.installed():
        return {"ok": False, "text": "先装 JDK：Maven/Gradle 依赖 Java，请用 java_install(version=\"21\") 或 env_bootstrap，再装构建工具。"}
    with LOCK:
        if kind == "maven":
            row, err = resolve_maven(version)
        else:
            row, err = resolve_gradle(version)
        if err:
            return {"ok": False, "text": err}
        label = "Maven" if kind == "maven" else "Gradle"
        target = _target(kind, row["version"])
        marker = os.path.join(target, _marker(kind))
        if os.path.isfile(marker):
            _set_env(kind, target)
            return {"ok": True, "text": "%s %s 已安装：%s" % (label, row["version"], marker), "version": row["version"], "path": marker}
        checksum = _maven_checksum(row["version"]) if kind == "maven" else _gradle_checksum(row)
        if not checksum:
            return {"ok": False, "text": "拿不到 %s %s 的官方校验值；请检查网络后重试。" % (label, row["version"])}
        _report(on_progress, "resolve", 2, "准备安装 %s %s" % (label, row["version"]))
        urls = _maven_urls(row) if kind == "maven" else _gradle_urls(row)
        last = ""
        for idx, url in enumerate(urls):
            if cancel is not None and cancel.is_set():
                return {"ok": False, "text": "已取消 %s 安装" % label}
            if idx:
                _report(on_progress, "download", 1, "官方源失败，切换镜像：%s %s" % (label, row["version"]))
            path = os.path.join(tempfile.gettempdir(), "lizard-%s-%s.zip" % (kind, row["version"]))
            ok, error = _download(url, path, kind, on_progress, cancel)
            if not ok:
                last = error
                continue
            algo = "sha512" if kind == "maven" else "sha256"
            _report(on_progress, "verify", 90, "校验 %s 安装包" % label)
            if _sha(path, algo) != checksum:
                last = "校验值不匹配"
                continue
            _report(on_progress, "install", 94, "解压 %s %s" % (label, row["version"]))
            ok, error = _extract(path, target, _marker(kind))
            try:
                os.remove(path)
            except Exception:
                pass
            if not ok:
                last = error
                continue
            _set_env(kind, target)
            marker = os.path.join(target, _marker(kind))
            _report(on_progress, "done", 100, "%s %s 安装完成" % (label, row["version"]))
            return {"ok": True, "text": "%s %s 安装完成：%s\n%s 与 PATH 已加入当前软件的运行环境；重启软件后仍然有效。" % (label, row["version"], marker, "MAVEN_HOME" if kind == "maven" else "GRADLE_HOME"), "version": row["version"], "path": marker}
        return {"ok": False, "text": "%s %s 安装失败：%s" % (label, row["version"], last or "下载失败")}


def install(kind, version="", on_progress=None, cancel=None):
    return _install(kind, version, on_progress, cancel)


def maven_install(version="", on_progress=None, cancel=None):
    return _install("maven", version, on_progress, cancel)


def gradle_install(version="", on_progress=None, cancel=None):
    return _install("gradle", version, on_progress, cancel)


def maven_list():
    return installed("maven")


def gradle_list():
    return installed("gradle")


def latest_versions(kind="maven", limit=12):
    return [x["version"] for x in (maven_versions(limit) if kind == "maven" else gradle_versions(limit))]
