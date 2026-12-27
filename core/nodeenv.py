import json
import os
import platform
import re
import shlex
import hashlib
import shutil
import subprocess
import tempfile
import threading
import time
import zipfile

import requests

from .config import ROOT
from .logs import LOG
from .providers import UA, short_err

IS_WIN = os.name == "nt"
INDEX = "https://nodejs.org/dist/index.json"
FALLBACK = ("22.20.0", "20.19.0", "24.0.0")
RUNTIME = os.path.join(ROOT, "runtime", "node")
VERSION_RE = re.compile(r"^\d+\.\d+\.\d+$")
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOCK = threading.Lock()


def clean_version(value):
    text = str(value or "").strip().lower().replace("node", "").strip()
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
    code, out = _run([path, "--version"], timeout=8)
    if code != 0:
        return ""
    m = re.search(r"v(\d+\.\d+\.\d+)", out)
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
        exe = os.path.join(RUNTIME, name, "node.exe" if IS_WIN else "bin/node")
        if os.path.isfile(exe):
            _add(found, exe, "便携运行时")


def _which(found):
    for name in ("node.exe", "node"):
        p = shutil.which(name)
        if p:
            _add(found, p, "PATH")


def _common(found):
    if not IS_WIN:
        return
    roots = [os.environ.get("ProgramFiles"), os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles(X86)")]
    for root in roots:
        if not root:
            continue
        for folder in (os.path.join(root, "nodejs"), os.path.join(root, "Programs", "nodejs")):
            _add(found, os.path.join(folder, "node.exe"), "常见目录")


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
    bin_dir = (ours[0] if ours else rows[0]).get("bin") or ""
    if not bin_dir or not os.path.isdir(bin_dir):
        return ""
    parts = [p for p in str(os.environ.get("PATH") or "").split(os.pathsep) if p]
    key = os.path.normcase(bin_dir)
    if key not in [os.path.normcase(p) for p in parts]:
        os.environ["PATH"] = bin_dir + os.pathsep + (os.environ.get("PATH") or "")
    return bin_dir


def _parse_index(data):
    rows = []
    if not isinstance(data, list):
        return rows
    arch = arch_name()
    for item in data:
        if not isinstance(item, dict):
            continue
        raw = str(item.get("version") or "")
        v = clean_version(raw)
        if not valid_version(v):
            continue
        lts = item.get("lts")
        if not lts:
            continue
        files = item.get("files") or []
        if ("win-%s-zip" % arch) not in files:
            continue
        rows.append({"version": v, "lts": lts if isinstance(lts, str) else "LTS"})
    rows.sort(key=lambda x: version_key(x["version"]), reverse=True)
    return rows


def latest_versions(limit=12):
    limit = max(1, min(40, int(limit or 12)))
    try:
        r = requests.get(INDEX, timeout=12, headers={"User-Agent": UA})
        if r.status_code == 200:
            rows = _parse_index(r.json())
            if rows:
                return [x["version"] for x in rows[:limit]]
    except Exception as e:
        LOG.warn("nodeenv", "版本列表失败：%s" % short_err(e))
    return list(FALLBACK[:limit])


def resolve(version=""):
    v = clean_version(version)
    if v and not valid_version(v):
        if not re.match(r"^\d+(?:\.\d+)?$", v):
            return None, "版本要写成 22 或 22.20.0"
    if v and FULL_MATCH(v):
        return v, ""
    rows = latest_versions(40)
    if not v:
        return (rows[0], "") if rows else (None, "拿不到 Node 版本列表，请检查网络")
    matched = [x for x in rows if x.startswith(v + ".")]
    if not matched:
        return None, "没有找到 Node %s 的 LTS 版本，先刷新版本列表或手填完整版本" % v
    return matched[0], ""


def FULL_MATCH(value):
    return bool(VERSION_RE.match(str(value or "")))


def arch_name():
    machine = platform.machine().lower()
    if "arm" in machine or "aarch64" in machine:
        return "arm64"
    return "x64"


def archive_urls(version):
    v = clean_version(version)
    if not valid_version(v):
        v, err = resolve(version)
        if err:
            return [], err
    name = "node-v%s-win-%s.zip" % (v, arch_name())
    return [
        "https://nodejs.org/dist/v%s/%s" % (v, name),
        "https://cdn.npmmirror.com/binaries/node/v%s/%s" % (v, name),
    ], ""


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


def _checksum(v):
    url = "https://nodejs.org/dist/v%s/SHASUMS256.txt" % v
    try:
        r = requests.get(url, timeout=15, headers={"User-Agent": UA})
        if r.status_code != 200:
            return "", "校验清单 HTTP %s" % r.status_code
        name = "node-v%s-win-%s.zip" % (v, arch_name())
        for line in (r.text or "").splitlines():
            parts = line.split()
            if len(parts) == 2 and parts[1].lstrip("*") == name:
                return parts[0].lower(), ""
        return "", "校验清单里没有 %s" % name
    except Exception as e:
        return "", short_err(e)


def _download(url, path, on_progress=None, cancel=None):
    r = requests.get(url, stream=True, timeout=(15, 60), headers={"User-Agent": UA})
    if r.status_code != 200:
        return False, "下载失败：HTTP %s" % r.status_code
    try:
        total = int(r.headers.get("Content-Length") or 0)
    except Exception:
        total = 0
    got = 0
    try:
        with open(path, "wb") as f:
            for chunk in r.iter_content(262144):
                if cancel is not None and cancel.is_set():
                    return False, "已取消"
                if not chunk:
                    continue
                f.write(chunk)
                got += len(chunk)
                pct = (got * 90.0 / total) if total else 0
                _report(on_progress, "download", pct, "下载 Node %.1f / %.1f MB" % (got / 1048576.0, (total or 0) / 1048576.0))
    finally:
        try:
            r.close()
        except Exception:
            pass
    if got < 10000000:
        return False, "安装包不完整（%d 字节）" % got
    return True, ""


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
        return {"ok": False, "text": "已有 Node 安装任务在跑，等它结束后再试"}
    try:
        return _install(version, on_progress, cancel)
    finally:
        LOCK.release()


def _install(version="", on_progress=None, cancel=None):
    if not IS_WIN:
        return {"ok": False, "text": "一键安装 Node 运行时只在 Windows 上使用；当前系统请用系统包管理器。"}
    v, err = resolve(version)
    if err:
        return {"ok": False, "text": err}
    target = os.path.join(RUNTIME, v)
    if _probe(os.path.join(target, "node.exe")):
        activate()
        return {"ok": True, "text": "Node %s 已存在：%s" % (v, os.path.join(target, "node.exe")), "version": v, "path": target}
    urls, err = archive_urls(v)
    if err:
        return {"ok": False, "text": err}
    _report(on_progress, "resolve", 2, "准备安装 Node %s" % v)
    tmp = tempfile.mkdtemp(prefix="lizard-node-")
    path = os.path.join(tmp, "node.zip")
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
            return {"ok": False, "text": last_err or "Node 安装包下载失败"}
        want, why = _checksum(v)
        if want:
            got = _sha256(path)
            if got != want:
                return {"ok": False, "text": "Node 安装包校验失败（期望 %s，实际 %s）" % (want[:16], got[:16])}
            _report(on_progress, "verify", 96, "安装包校验通过")
        else:
            LOG.warn("nodeenv", "跳过安装包校验：%s" % why)
        _report(on_progress, "install", 100, "正在解压 Node")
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
        source = ""
        for name in os.listdir(unpack):
            folder = os.path.join(unpack, name)
            if os.path.isdir(folder) and os.path.isfile(os.path.join(folder, "node.exe")):
                source = folder
                break
        if not source:
            return {"ok": False, "text": "压缩包里没有找到 node.exe"}
        os.makedirs(RUNTIME, exist_ok=True)
        if os.path.isdir(target):
            shutil.rmtree(target, ignore_errors=True)
        shutil.move(source, target)
        exe = os.path.join(target, "node.exe")
        if not _probe(exe):
            return {"ok": False, "text": "Node 解压完成但无法启动：%s" % exe}
        activate()
        _report(on_progress, "done", 100, "Node 安装完成")
        text = "Node %s 安装完成：%s\nnpm/npx 已加入当前软件的运行环境；MCP 服务可直接用 npx。" % (v, exe)
        LOG.info("nodeenv", text)
        return {"ok": True, "text": text, "version": v, "path": target}
    except Exception as e:
        return {"ok": False, "text": "安装 Node 失败：%s" % short_err(e)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def find_installed(version="", rows=None):
    rows = installed() if rows is None else rows
    want = clean_version(version)
    if not want:
        return rows[0] if rows else None
    for it in rows:
        if it.get("version") == want or it.get("version", "").startswith(want + "."):
            return it
    return None


def run(code="", file="", args=None, cwd="", timeout=60):
    activate()
    rows = installed()
    if not rows:
        return {"ok": False, "text": "没有可用的 Node 运行时。先在设置 → 环境一键安装 Node，或用 node_install 安装。"}
    ours = [r for r in rows if r.get("source") == "便携运行时"]
    item = ours[0] if ours else rows[0]
    code = str(code or "")
    file = str(file or "").strip()
    if bool(code) == bool(file):
        return {"ok": False, "text": "code 和 file 二选一：要么给一段代码，要么给脚本路径"}
    try:
        timeout = max(1, min(600, int(timeout or 60)))
    except Exception:
        timeout = 60
    workdir = str(cwd or "").strip() or None
    if workdir and not os.path.isdir(workdir):
        return {"ok": False, "text": "工作目录不存在：%s" % workdir}
    if file:
        path = file if os.path.isabs(file) else os.path.join(workdir or os.getcwd(), file)
        if not os.path.isfile(path):
            return {"ok": False, "text": "脚本不存在：%s" % path}
        cmd = [item["path"], path]
    else:
        cmd = [item["path"], "-e", code]
    if isinstance(args, str):
        extra = shlex.split(args, posix=(os.name != "nt"))
    elif isinstance(args, (list, tuple)):
        extra = [str(x) for x in args]
    else:
        extra = []
    cmd.extend(extra)
    start = time.time()
    try:
        p = subprocess.run(cmd, cwd=workdir, capture_output=True, timeout=timeout, creationflags=_flags())
    except subprocess.TimeoutExpired:
        return {"ok": False, "text": "Node 运行超时（%d 秒），已停止" % timeout}
    except Exception as e:
        return {"ok": False, "text": "Node 启动失败：%s" % short_err(e)}
    out = (p.stdout or b"").decode("utf-8", errors="replace")
    err = (p.stderr or b"").decode("utf-8", errors="replace")
    text = (out + (("\n[stderr]\n" + err) if err.strip() else "")).strip()
    if len(text) > 20000:
        text = text[:20000] + "\n…（输出已截断）"
    if not text:
        text = "（没有输出）"
    return {"ok": p.returncode == 0, "text": "Node %s · 返回 %s · %.1fs\n%s" % (item["version"], p.returncode, time.time() - start, text), "returncode": p.returncode}


def brief(rows=None):
    rows = installed() if rows is None else rows
    if not rows:
        return "没有检测到 Node.js。MCP 的 npx 服务、前端项目和部分脚本需要它，可在设置 → 环境一键安装便携版，不需要管理员。"
    lines = ["已检测到 Node.js %d 个：" % len(rows)]
    for it in rows:
        lines.append("- %s  %s  [%s]" % (it.get("version"), it.get("path"), it.get("source")))
    return "\n".join(lines)
