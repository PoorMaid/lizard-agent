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
INDEX = "https://go.dev/dl/?mode=json"
MIRROR_INDEX = "https://golang.google.cn/dl/?mode=json"
BASES = ("https://go.dev/dl/", "https://golang.google.cn/dl/", "https://mirrors.aliyun.com/golang/")
FALLBACK = ("1.27.5", "1.26.12")
RUNTIME = os.path.join(ROOT, "runtime", "go")
VERSION_RE = re.compile(r"^\d+\.\d+(?:\.\d+)?$")
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOCK = threading.Lock()


def clean_version(value):
    text = str(value or "").strip().lower().replace("go", "").strip()
    if text.startswith("v"):
        text = text[1:]
    return text


def valid_version(value):
    return bool(VERSION_RE.match(clean_version(value)))


def version_key(value):
    return tuple(int(x) for x in clean_version(value).split(".") if x.isdigit())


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
    code, out = _run([path, "version"], timeout=10)
    if code != 0:
        return ""
    m = re.search(r"go(\d+\.\d+(?:\.\d+)?)", out)
    return m.group(1) if m else ""


def _add(found, path, source):
    p = os.path.abspath(os.path.expandvars(os.path.expanduser(str(path).strip().strip('"'))))
    if not os.path.isfile(p):
        return
    key = os.path.normcase(p)
    if key in found:
        return
    ver = _probe(p)
    if ver:
        found[key] = {"version": ver, "path": p, "source": source, "bin": os.path.dirname(p)}


def _ours(found):
    if not os.path.isdir(RUNTIME):
        return
    try:
        names = sorted(os.listdir(RUNTIME), key=lambda x: version_key(x) if valid_version(x) else (0,), reverse=True)
    except Exception:
        return
    for name in names:
        exe = os.path.join(RUNTIME, name, "bin", "go.exe" if IS_WIN else "go")
        if os.path.isfile(exe):
            _add(found, exe, "便携运行时")


def _which(found):
    for name in ("go.exe", "go"):
        p = shutil.which(name)
        if p:
            _add(found, p, "PATH")


def _common(found):
    if not IS_WIN:
        return
    roots = [os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA")]
    for root in roots:
        if not root:
            continue
        for folder in (os.path.join(root, "Go", "bin"), os.path.join(root, "Programs", "Go", "bin")):
            _add(found, os.path.join(folder, "go.exe"), "常见目录")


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
    if not bin_dir or not os.path.isdir(bin_dir):
        return ""
    parts = [p for p in str(os.environ.get("PATH") or "").split(os.pathsep) if p]
    key = os.path.normcase(bin_dir)
    if key not in [os.path.normcase(p) for p in parts]:
        os.environ["PATH"] = bin_dir + os.pathsep + (os.environ.get("PATH") or "")
    if item.get("source") == "便携运行时":
        os.environ["GOROOT"] = os.path.dirname(bin_dir)
    return bin_dir


def brief(rows):
    rows = rows if rows is not None else installed()
    if not rows:
        return "未发现 Go。可用 go_install() 安装便携 Go，或先 go_versions() 看可装版本。"
    return "Go 运行时：\n" + "\n".join("- %s  %s  [%s]" % (x.get("version") or "?", x.get("path") or "", x.get("source") or "") for x in rows)


def arch_name():
    machine = platform.machine().lower()
    if "arm" in machine or "aarch64" in machine:
        return "arm64"
    return "amd64"


def _parse_index(data):
    rows = []
    if not isinstance(data, list):
        return rows
    arch = arch_name()
    for item in data:
        if not isinstance(item, dict) or not item.get("stable"):
            continue
        v = clean_version(item.get("version"))
        if not valid_version(v):
            continue
        for f in item.get("files") or []:
            if not isinstance(f, dict):
                continue
            if f.get("os") != "windows" or f.get("arch") != arch or f.get("kind") != "archive":
                continue
            name = str(f.get("filename") or "")
            if not name.endswith(".zip"):
                continue
            rows.append({
                "version": v,
                "filename": name,
                "sha256": str(f.get("sha256") or "").lower(),
                "size": int(f.get("size") or 0),
            })
            break
    rows.sort(key=lambda x: version_key(x["version"]), reverse=True)
    return rows


def _fetch_index():
    for url in (INDEX, MIRROR_INDEX):
        try:
            with requests.get(url, timeout=15, headers={"User-Agent": UA}) as r:
                if r.status_code == 200:
                    rows = _parse_index(r.json())
                    if rows:
                        return rows
        except Exception as e:
            LOG.warn("goenv", "版本列表失败：%s" % short_err(e))
    return []


def releases(limit=12):
    limit = max(1, min(40, int(limit or 12)))
    return _fetch_index()[:limit]


def latest_versions(limit=12):
    rows = releases(limit)
    if rows:
        return [x["version"] for x in rows]
    return list(FALLBACK[:max(1, min(40, int(limit or 12)))])


def resolve(version=""):
    v = clean_version(version)
    if v and not valid_version(v):
        return None, "版本要写成 1.27 或 1.27.5"
    if v and v.count(".") == 2:
        return v, ""
    rows = latest_versions(40)
    if not v:
        return (rows[0], "") if rows else (None, "拿不到 Go 版本列表，请检查网络")
    matched = [x for x in rows if x.startswith(v + ".")]
    if not matched:
        return None, "没有找到 Go %s 的 Windows 版本，先刷新版本列表或手填完整版本" % v
    return matched[0], ""


def release(version):
    v = clean_version(version)
    for row in _fetch_index():
        if row["version"] == v:
            return row
    return {"version": v, "filename": "go%s.windows-%s.zip" % (v, arch_name()), "sha256": "", "size": 0}


def archive_urls(version):
    v = clean_version(version)
    if not valid_version(v):
        v, err = resolve(version)
        if err:
            return [], err
    info = release(v)
    return [base + info["filename"] for base in BASES], ""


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
    return netfile.download(url, path, on_progress, cancel, label="Go", min_bytes=50000000, max_pct=86)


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
        return {"ok": False, "text": "已有 Go 安装任务在跑，等它结束后再试"}
    try:
        return _install(version, on_progress, cancel)
    finally:
        LOCK.release()


def _install(version="", on_progress=None, cancel=None):
    if not IS_WIN:
        return {"ok": False, "text": "一键安装 Go 运行时只在 Windows 上使用；当前系统请用系统包管理器。"}
    v, err = resolve(version)
    if err:
        return {"ok": False, "text": err}
    target = os.path.join(RUNTIME, v)
    if _probe(os.path.join(target, "bin", "go.exe")):
        activate()
        return {"ok": True, "text": "Go %s 已存在：%s" % (v, os.path.join(target, "bin", "go.exe")), "version": v, "path": target}
    info = release(v)
    urls, err = archive_urls(v)
    if err:
        return {"ok": False, "text": err}
    _report(on_progress, "resolve", 2, "准备安装 Go %s" % v)
    tmp = tempfile.mkdtemp(prefix="lizard-go-")
    path = os.path.join(tmp, "go.zip")
    unpack = os.path.join(tmp, "unpack")
    try:
        ok = False
        last_err = ""
        for idx, url in enumerate(urls):
            if idx:
                _report(on_progress, "download", 1, "官方源失败，切换备用镜像 %d/%d" % (idx + 1, len(urls)))
            ok, last_err = _download(url, path, on_progress, cancel)
            if ok:
                break
        if not ok:
            return {"ok": False, "text": last_err or "Go 安装包下载失败"}
        want = info.get("sha256") or ""
        if want:
            got = _sha256(path)
            if got != want:
                return {"ok": False, "text": "Go 安装包校验失败（期望 %s，实际 %s）" % (want[:16], got[:16])}
            _report(on_progress, "verify", 92, "安装包校验通过")
        else:
            LOG.warn("goenv", "版本清单没有 SHA256，跳过校验：%s" % v)
        _report(on_progress, "install", 96, "正在解压 Go")
        try:
            with zipfile.ZipFile(path) as zf:
                bad = zf.testzip()
                if bad:
                    return {"ok": False, "text": "压缩包损坏：%s" % bad}
                os.makedirs(unpack, exist_ok=True)
                ok, err = _safe_extract(zf, unpack)
                if not ok:
                    return {"ok": False, "text": err}
        except Exception as e:
            return {"ok": False, "text": "解压失败：%s" % short_err(e)}
        source = os.path.join(unpack, "go")
        if not os.path.isfile(os.path.join(source, "bin", "go.exe")):
            source = ""
            for name in os.listdir(unpack):
                folder = os.path.join(unpack, name)
                if os.path.isdir(folder) and os.path.isfile(os.path.join(folder, "bin", "go.exe")):
                    source = folder
                    break
        if not source:
            return {"ok": False, "text": "压缩包里没有找到 bin/go.exe"}
        os.makedirs(RUNTIME, exist_ok=True)
        if os.path.isdir(target):
            shutil.rmtree(target, ignore_errors=True)
        shutil.move(source, target)
        exe = os.path.join(target, "bin", "go.exe")
        if not _probe(exe):
            return {"ok": False, "text": "Go 解压完成但无法启动：%s" % exe}
        activate()
        _report(on_progress, "done", 100, "Go 安装完成")
        text = "Go %s 安装完成：%s\nGOROOT 与 PATH 已加入当前软件的运行环境；项目里的 go mod download 可直接用。" % (v, exe)
        LOG.info("goenv", text)
        return {"ok": True, "text": text, "version": v, "path": target}
    except Exception as e:
        return {"ok": False, "text": "安装 Go 失败：%s" % short_err(e)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
