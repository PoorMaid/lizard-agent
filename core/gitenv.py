import os
import platform
import re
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
LATEST = "https://github.com/git-for-windows/git/releases/latest"
EXPANDED = "https://github.com/git-for-windows/git/releases/expanded_assets/"
MIRROR_ROOT = "https://registry.npmmirror.com/-/binary/git-for-windows/"
RUNTIME = os.path.join(ROOT, "runtime", "git")
LOCK = threading.Lock()
VERSION_RE = re.compile(r"^\d+(?:\.\d+){1,3}$")
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)


def arch_name():
    machine = platform.machine().lower()
    if "arm" in machine or "aarch64" in machine:
        return "arm64"
    return "64-bit"


def clean_version(value):
    text = str(value or "").strip().lower().replace("git version", "").replace("git", "").strip()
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
    code, out = _run([path, "--version"], timeout=10)
    if code != 0:
        return ""
    m = re.search(r"git version\s+(\d+\.\d+\.\d+(?:\.windows\.\d+|\.\d+)?)", out, re.I)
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


def _find_exe(root):
    for rel in ("cmd/git.exe", "bin/git.exe", "mingw64/bin/git.exe", "git.exe"):
        p = os.path.join(root, *rel.split("/"))
        if os.path.isfile(p):
            return p
    return ""


def _ours(found):
    if not os.path.isdir(RUNTIME):
        return
    try:
        names = sorted(os.listdir(RUNTIME), key=lambda x: version_key(x) if valid_version(x) else (0,), reverse=True)
    except Exception:
        return
    for name in names:
        exe = _find_exe(os.path.join(RUNTIME, name))
        if exe:
            _add(found, exe, "便携运行时")


def _which(found):
    for name in ("git.exe", "git"):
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
        for folder in (os.path.join(root, "Git", "cmd", "git.exe"), os.path.join(root, "Programs", "Git", "cmd", "git.exe")):
            _add(found, folder, "常见目录")


def installed():
    found = {}
    _ours(found)
    _which(found)
    _common(found)
    if not found:
        return []
    return sorted(found.values(), key=lambda x: (version_key(re.sub(r"\.windows", ".", x["version"])), x["path"]), reverse=True)


def portable():
    return [r for r in installed() if r.get("source") == "便携运行时"]


def activate():
    rows = installed()
    ours = [r for r in rows if r.get("source") == "便携运行时"]
    if not ours:
        return ""
    bin_dir = ours[0].get("bin") or ""
    if not bin_dir or not os.path.isdir(bin_dir):
        return ""
    parts = [p for p in str(os.environ.get("PATH") or "").split(os.pathsep) if p]
    key = os.path.normcase(bin_dir)
    if key not in [os.path.normcase(p) for p in parts]:
        os.environ["PATH"] = bin_dir + os.pathsep + (os.environ.get("PATH") or "")
    return bin_dir


def deactivate():
    if not os.path.isdir(RUNTIME):
        return
    keep = []
    for p in str(os.environ.get("PATH") or "").split(os.pathsep):
        if not p:
            continue
        try:
            if os.path.normcase(os.path.abspath(p)).startswith(os.path.normcase(os.path.abspath(RUNTIME)) + os.sep):
                continue
        except Exception:
            pass
        keep.append(p)
    os.environ["PATH"] = os.pathsep.join(keep)


def mirror_tag(version):
    v = clean_version(version)
    parts = v.split(".")
    if len(parts) == 4 and all(x.isdigit() for x in parts):
        return "v%s.windows.%s" % (".".join(parts[:3]), parts[3])
    if len(parts) == 3 and all(x.isdigit() for x in parts):
        return "v%s.windows.1" % v
    return ""


def mirror_url(item):
    asset = str((item or {}).get("asset") or "").strip()
    if not asset:
        asset = os.path.basename(str((item or {}).get("url") or ""))
    tag = str((item or {}).get("tag") or "").strip().strip("/")
    if not tag:
        tag = mirror_tag(str((item or {}).get("version") or ""))
    if not asset or not tag:
        return ""
    return MIRROR_ROOT + tag + "/" + asset


def _parse_assets(html, tag):
    want = arch_name()
    groups = {"arm64": [], "64-bit": []}
    for href in re.findall(r'href="([^"]*MinGit-[^"]+?-(?:64-bit|arm64)\.zip)"', html or ""):
        name = href.rstrip("/").split("/")[-1]
        if "busybox" in name.lower():
            continue
        m = re.match(r"MinGit-(.+?)-(64-bit|arm64)\.zip$", name)
        if not m:
            continue
        url = href if href.startswith("http") else "https://github.com" + href
        groups[m.group(2)].append({"version": m.group(1), "url": url, "asset": name, "tag": tag, "mirror": MIRROR_ROOT + tag + "/" + name})
    rows = groups.get(want) or []
    if not rows and want == "arm64":
        rows = groups.get("64-bit") or []
    seen = {}
    for row in rows:
        seen[row["version"]] = row
    return sorted(seen.values(), key=lambda x: version_key(x["version"]), reverse=True)


def _parse_mirror(files, tag):
    want = arch_name()
    groups = {"arm64": [], "64-bit": []}
    for it in files or []:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "")
        if not name.startswith("MinGit-") or not name.endswith(".zip") or "busybox" in name.lower():
            continue
        m = re.match(r"MinGit-(.+?)-(64-bit|arm64)\.zip$", name)
        if not m:
            continue
        url = str(it.get("url") or (MIRROR_ROOT + tag + "/" + name))
        groups[m.group(2)].append({"version": m.group(1), "url": url, "asset": name, "tag": tag, "mirror": url})
    rows = groups.get(want) or []
    if not rows and want == "arm64":
        rows = groups.get("64-bit") or []
    seen = {}
    for row in rows:
        seen[row["version"]] = row
    return sorted(seen.values(), key=lambda x: version_key(x["version"]), reverse=True)


def _mirror_catalog(limit=12):
    try:
        r = requests.get(MIRROR_ROOT, timeout=15, headers={"User-Agent": UA})
        if r.status_code != 200:
            return []
        data = r.json()
        tags = [x for x in data if isinstance(x, dict) and x.get("type") == "dir" and re.match(r"^v\d+\.\d+\.\d+(?:\.windows\.\d+)?/$", str(x.get("name") or ""))]
        tags.sort(key=lambda x: tuple(int(n) for n in re.findall(r"\d+", str(x.get("name") or ""))), reverse=True)
        rows = []
        seen = set()
        for it in tags[:8]:
            tag = str(it.get("name") or "").strip("/")
            url = str(it.get("url") or (MIRROR_ROOT + tag + "/"))
            h = requests.get(url, timeout=15, headers={"User-Agent": UA})
            if h.status_code != 200:
                continue
            for row in _parse_mirror(h.json(), tag):
                if row["version"] in seen:
                    continue
                seen.add(row["version"])
                rows.append(row)
                if len(rows) >= limit:
                    break
            if len(rows) >= limit:
                break
        return sorted(rows, key=lambda x: version_key(x["version"]), reverse=True)[:limit]
    except Exception as e:
        LOG.warn("gitenv", "镜像版本列表失败：%s" % short_err(e))
        return []


def catalog(limit=12):
    limit = max(1, min(20, int(limit or 12)))
    try:
        r = requests.get(LATEST, timeout=15, headers={"User-Agent": UA}, allow_redirects=True)
        tag = str(r.url or "").rstrip("/").split("/")[-1]
        if r.status_code == 200 and tag.startswith("v"):
            h = requests.get(EXPANDED + tag, timeout=15, headers={"User-Agent": UA})
            if h.status_code == 200:
                rows = _parse_assets(h.text, tag)
                if rows:
                    return rows[:limit]
    except Exception as e:
        LOG.warn("gitenv", "版本列表失败：%s" % short_err(e))
    return _mirror_catalog(limit)


def latest_versions(limit=12):
    return [x["version"] for x in catalog(limit)]


def resolve(version=""):
    v = clean_version(version)
    if v and not valid_version(v):
        if not re.match(r"^\d+(?:\.\d+){1,2}$", v):
            return None, "版本要写成 2.56 或 2.56.1.2"
    rows = catalog(20)
    if not rows:
        return None, "拿不到 Git for Windows 版本列表，请检查网络后重试"
    if not v:
        return rows[0], ""
    for row in rows:
        if row["version"] == v:
            return row, ""
    matched = [x for x in rows if x["version"].startswith(v + ".")]
    if not matched:
        return None, "没有找到 Git %s 的 MinGit 包，先刷新版本列表或手填完整版本" % v
    return matched[0], ""


def _report(cb, stage, pct, text):
    if cb:
        try:
            cb(stage, max(0, min(100, int(pct))), str(text))
        except Exception:
            pass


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
                _report(on_progress, "download", pct, "下载 Git %.1f / %.1f MB" % (got / 1048576.0, (total or 0) / 1048576.0))
    finally:
        try:
            r.close()
        except Exception:
            pass
    if got < 5000000:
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
        return {"ok": False, "text": "已有 Git 安装或删除任务在跑，等它结束后再试"}
    try:
        return _install(version, on_progress, cancel)
    finally:
        LOCK.release()


def _install(version="", on_progress=None, cancel=None):
    if not IS_WIN:
        return {"ok": False, "text": "一键安装 Git 运行时只在 Windows 上使用；当前系统请用系统包管理器。"}
    item, err = resolve(version)
    if err:
        return {"ok": False, "text": err}
    v = item["version"]
    target = os.path.join(RUNTIME, v)
    if _probe(_find_exe(target)):
        activate()
        return {"ok": True, "text": "Git %s 已存在：%s" % (v, _find_exe(target)), "version": v, "path": target}
    _report(on_progress, "resolve", 2, "准备安装 Git %s" % v)
    tmp = tempfile.mkdtemp(prefix="lizard-git-")
    path = os.path.join(tmp, "mingit.zip")
    unpack = os.path.join(tmp, "unpack")
    urls = [str(item.get("url") or "")]
    extra = mirror_url(item)
    if extra and extra not in urls:
        urls.append(extra)
    try:
        ok = False
        last_err = ""
        for idx, url in enumerate([x for x in urls if x]):
            if idx:
                _report(on_progress, "download", 1, "官方源失败，切换 Git 镜像")
            ok, last_err = _download(url, path, on_progress, cancel)
            if ok:
                break
        if not ok:
            return {"ok": False, "text": last_err or "Git 安装包下载失败"}
        _report(on_progress, "install", 96, "正在解压 Git")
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
        source = unpack if _find_exe(unpack) else ""
        if not source:
            for name in os.listdir(unpack):
                folder = os.path.join(unpack, name)
                if os.path.isdir(folder) and _find_exe(folder):
                    source = folder
                    break
        if not source:
            return {"ok": False, "text": "压缩包里没有找到 git.exe"}
        os.makedirs(RUNTIME, exist_ok=True)
        if os.path.isdir(target):
            shutil.rmtree(target, ignore_errors=True)
        shutil.move(source, target)
        exe = _find_exe(target)
        if not _probe(exe):
            return {"ok": False, "text": "Git 解压完成但无法启动：%s" % exe}
        activate()
        _report(on_progress, "done", 100, "Git 安装完成")
        text = "Git %s 安装完成：%s\nGit 工具和 AI 的 Git 操作已经可以直接使用。" % (v, exe)
        LOG.info("gitenv", text)
        return {"ok": True, "text": text, "version": v, "path": target}
    except Exception as e:
        return {"ok": False, "text": "安装 Git 失败：%s" % short_err(e)}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


def remove():
    if not LOCK.acquire(False):
        return {"ok": False, "text": "已有 Git 安装或删除任务在跑，等它结束后再试"}
    try:
        return _remove()
    finally:
        LOCK.release()


def _remove():
    if not os.path.isdir(RUNTIME):
        return {"ok": False, "text": "没有便携 Git 运行时"}
    deactivate()
    try:
        shutil.rmtree(RUNTIME, ignore_errors=True)
    except Exception as e:
        return {"ok": False, "text": "删除失败：%s" % short_err(e)}
    if portable():
        return {"ok": False, "text": "仍有 Git 文件未删除，可能正被占用"}
    return {"ok": True, "text": "便携 Git 运行时已删除；系统 Git 不受影响"}


def brief(rows=None):
    rows = installed() if rows is None else rows
    if not rows:
        return "没有检测到 Git。Git 工具需要它，可在右栏「组件」一键安装便携版，不需要管理员。"
    lines = ["已检测到 Git %d 个：" % len(rows)]
    for it in rows:
        lines.append("- %s  %s  [%s]" % (it.get("version"), it.get("path"), it.get("source")))
    return "\n".join(lines)
