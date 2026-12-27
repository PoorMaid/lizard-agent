import os
import platform
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import threading
import time

import requests

from .logs import LOG
from .providers import UA, short_err

IS_WIN = os.name == "nt"
FTP_INDEX = "https://www.python.org/ftp/python/"
VERSION_RE = re.compile(r"^3\.\d+(?:\.\d+)?$")
FULL_RE = re.compile(r"^3\.\d+\.\d+$")
FALLBACK = ("3.14.11", "3.13.18", "3.12.16", "3.11.18", "3.10.22", "3.9.25")
CREATE_NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)
LOCK = threading.Lock()
SKIP_NAMES = ("lizardagent.exe", "lizardai-agent.exe", "pythonw.exe")


def clean_version(value):
    text = str(value or "").strip().lower().replace("python", "").strip()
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
    if os.path.basename(path).lower() in SKIP_NAMES:
        return ""
    code, out = _run([path, "--version"], timeout=8)
    if code != 0:
        return ""
    m = re.search(r"Python\s+(3\.\d+\.\d+)", out, re.I)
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
        found[key] = {"version": ver, "path": p, "source": source}


def _py_launcher(found):
    if not IS_WIN:
        return
    code, out = _run(["py", "-0p"], timeout=10) if shutil.which("py") else (-1, "")
    if code != 0 or not out:
        return
    for line in out.splitlines():
        m = re.search(r"(?:-V:)?(3\.\d+(?:\.\d+)?)\s+.*?([A-Za-z]:\\[^\r\n]+?pythonw?\.exe)", line, re.I)
        if m:
            _add(found, m.group(2), "py")
            continue
        for p in re.findall(r"[A-Za-z]:\\[^\r\n]+?pythonw?\.exe", line, re.I):
            _add(found, p, "py")


def _which(found):
    names = ("python.exe", "python3.exe") if IS_WIN else ("python3", "python")
    for name in names:
        p = shutil.which(name)
        if p:
            _add(found, p, "PATH")


def _common(found):
    if not IS_WIN:
        return
    roots = [os.environ.get("LOCALAPPDATA"), os.environ.get("PROGRAMFILES"), os.environ.get("PROGRAMFILES(X86)"), os.environ.get("USERPROFILE")]
    for root in roots:
        if not root:
            continue
        base = root
        candidates = [
            os.path.join(base, "Programs", "Python"),
            os.path.join(base, "Python"),
        ]
        for folder in candidates:
            if not os.path.isdir(folder):
                continue
            try:
                for name in os.listdir(folder):
                    if not name.lower().startswith("python3"):
                        continue
                    for exe in ("python.exe", "pythonw.exe"):
                        _add(found, os.path.join(folder, name, exe), "常见目录")
            except Exception:
                pass


def installed():
    found = {}
    _py_launcher(found)
    _which(found)
    _common(found)
    if not found:
        return []
    rows = sorted(found.values(), key=lambda x: (version_key(x["version"]), x["path"]), reverse=True)
    return rows


def activate():
    rows = installed()
    if not rows:
        return ""
    bin_dir = os.path.dirname(rows[0].get("path") or "")
    if not bin_dir or not os.path.isdir(bin_dir):
        return ""
    parts = [p for p in str(os.environ.get("PATH") or "").split(os.pathsep) if p]
    key = os.path.normcase(bin_dir)
    if key not in [os.path.normcase(p) for p in parts]:
        os.environ["PATH"] = bin_dir + os.pathsep + (os.environ.get("PATH") or "")
    return bin_dir


def latest_versions(limit=12):
    limit = max(1, min(40, int(limit or 12)))
    try:
        r = requests.get(FTP_INDEX, timeout=12, headers={"User-Agent": UA})
        if r.status_code == 200:
            versions = re.findall(r'href="(3\.\d+\.\d+)/"', r.text or "")
            groups = {}
            for v in versions:
                if not FULL_RE.match(v):
                    continue
                groups.setdefault(v.rsplit(".", 1)[0], []).append(v)
            rows = []
            for items in groups.values():
                rows.append(sorted(items, key=version_key)[-1])
            rows = sorted(set(rows), key=version_key, reverse=True)
            if rows:
                return rows[:limit]
    except Exception as e:
        LOG.warn("pythonenv", "版本列表失败：%s" % short_err(e))
    return list(FALLBACK[:limit])


def resolve(version=""):
    v = clean_version(version)
    if not v:
        v = "3.14"
    if not valid_version(v):
        return None, "版本要写成 3.13 或 3.13.9"
    if not FULL_RE.match(v):
        rows = latest_versions(40)
        matched = [x for x in rows if x.startswith(v + ".")]
        if not matched:
            return None, "没有找到 %s 的正式版，先刷新版本列表或手填完整版本" % v
        v = matched[0]
    return v, ""


def arch_name():
    machine = platform.machine().lower()
    if "arm" in machine or "aarch64" in machine:
        return "arm64"
    bits = platform.architecture()[0]
    return "amd64" if bits == "64bit" else ""


def installer_urls(version):
    v, err = resolve(version)
    if err:
        return [], err
    arch = arch_name()
    name = "python-%s%s.exe" % (v, ("-" + arch) if arch else "")
    return [
        "https://www.python.org/ftp/python/%s/%s" % (v, name),
        "https://mirrors.huaweicloud.com/python/%s/%s" % (v, name),
        "https://mirrors.aliyun.com/python-release/windows/%s" % name,
    ], ""


def installer_url(version):
    urls, err = installer_urls(version)
    return (urls[0] if urls else ""), err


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
    total = 0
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
                pct = (got * 100.0 / total) if total else 0
                _report(on_progress, "download", pct, "下载安装包 %.1f / %.1f MB" % (got / 1048576.0, (total or 0) / 1048576.0))
    finally:
        try:
            r.close()
        except Exception:
            pass
    if got < 1000000:
        return False, "安装包不完整（%d 字节）" % got
    return True, ""


def _install_args(path):
    return [path, "/quiet", "InstallAllUsers=0", "PrependPath=0", "Include_test=0", "Include_launcher=0", "Include_doc=0", "Include_pip=1", "Include_tcltk=1", "Shortcuts=0", "AssociateFiles=0", "SimpleInstall=1"]


def _run_installer(path, on_progress=None, cancel=None, timeout=900):
    handle = tempfile.TemporaryFile()
    try:
        p = subprocess.Popen(_install_args(path), stdout=handle, stderr=subprocess.STDOUT, creationflags=_flags())
    except Exception as e:
        handle.close()
        return False, "启动安装程序失败：%s" % short_err(e)
    start = time.time()
    while p.poll() is None:
        if cancel is not None and cancel.is_set():
            try:
                p.terminate()
            except Exception:
                pass
            handle.close()
            return False, "已取消安装"
        if time.time() - start > timeout:
            try:
                p.terminate()
            except Exception:
                pass
            handle.close()
            return False, "安装超时，请打开日志查看安装程序状态"
        _report(on_progress, "install", 100, "安装程序运行中，请稍等")
        time.sleep(0.8)
    try:
        handle.seek(0)
        log = handle.read().decode("utf-8", errors="replace").strip()
    except Exception:
        log = ""
    finally:
        handle.close()
    if p.returncode in (0, 3010):
        _report(on_progress, "install", 100, "安装完成")
        return True, log
    return False, "安装程序返回 %s\n%s" % (p.returncode, log[-1200:])


def install(version="", on_progress=None, cancel=None):
    if not LOCK.acquire(False):
        return {"ok": False, "text": "已有 Python 安装任务在跑，等它结束后再试"}
    try:
        return _install(version, on_progress, cancel)
    finally:
        LOCK.release()


def _install(version="", on_progress=None, cancel=None):
    if not IS_WIN:
        return {"ok": False, "text": "一键安装 Python 只在 Windows 上使用；当前系统请用系统包管理器。"}
    v, err = resolve(version)
    if err:
        return {"ok": False, "text": err}
    urls, err = installer_urls(v)
    if err:
        return {"ok": False, "text": err}
    _report(on_progress, "resolve", 2, "准备安装 Python %s" % v)
    tmp = tempfile.mkdtemp(prefix="lizard-python-")
    path = os.path.join(tmp, os.path.basename(urls[0]))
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
            return {"ok": False, "text": last_err or "安装包下载失败"}
        _report(on_progress, "install", 100, "开始静默安装")
        ok, log = _run_installer(path, on_progress, cancel)
        if not ok:
            return {"ok": False, "text": log}
        _report(on_progress, "done", 100, "安装完成，正在查找路径")
        activate()
        rows = installed()
        hit = None
        for it in rows:
            if it.get("version", "").startswith(v + ".") or it.get("version") == v:
                hit = it
                break
        if hit:
            text = "Python %s 安装完成：%s" % (v, hit["path"])
        else:
            text = "Python %s 安装程序已成功返回。如果没有出现在已安装列表，刷新一次；必要时打开日志查看安装路径。" % v
        LOG.info("pythonenv", text)
        return {"ok": True, "text": text, "version": v, "path": (hit or {}).get("path", "")}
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


def run(code="", file="", args=None, version="", cwd="", timeout=60):
    activate()
    if version and not valid_version(version):
        return {"ok": False, "text": "版本要写成 3.13 或 3.13.9"}
    rows = installed()
    if not rows:
        return {"ok": False, "text": "没有可用的 Python。先在设置 → 环境一键安装，或 python_install(version=\"3.13\")。"}
    item = find_installed(version, rows)
    if item is None:
        return {"ok": False, "text": "没有找到 Python %s。已装：%s" % (version, "、".join(x["version"] for x in rows[:8]))}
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
        cmd = [item["path"], "-X", "utf8", path]
    else:
        cmd = [item["path"], "-X", "utf8", "-c", code]
    if isinstance(args, str):
        extra = shlex.split(args, posix=(os.name != "nt"))
    elif isinstance(args, (list, tuple)):
        extra = [str(x) for x in args]
    else:
        extra = []
    cmd.extend(extra)
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONUTF8"] = "1"
    start = time.time()
    try:
        p = subprocess.run(cmd, cwd=workdir, env=env, capture_output=True, timeout=timeout, creationflags=_flags())
    except subprocess.TimeoutExpired:
        return {"ok": False, "text": "Python 运行超时（%d 秒），已停止" % timeout}
    except Exception as e:
        return {"ok": False, "text": "Python 启动失败：%s" % short_err(e)}
    out = (p.stdout or b"").decode("utf-8", errors="replace")
    err = (p.stderr or b"").decode("utf-8", errors="replace")
    text = (out + (("\n[stderr]\n" + err) if err.strip() else "")).strip()
    if len(text) > 20000:
        text = text[:20000] + "\n…（输出已截断）"
    if not text:
        text = "（没有输出）"
    return {"ok": p.returncode == 0, "text": "Python %s · 返回 %s · %.1fs\n%s" % (item["version"], p.returncode, time.time() - start, text), "returncode": p.returncode}


def brief(rows=None):
    rows = installed() if rows is None else rows
    if not rows:
        return "没有检测到 Python。可以在这里选版本一键安装，装好后用于项目脚本，不影响软件自身运行。"
    lines = ["已检测到 Python %d 个：" % len(rows)]
    for it in rows:
        lines.append("- %s  %s  [%s]" % (it.get("version"), it.get("path"), it.get("source")))
    return "\n".join(lines)
