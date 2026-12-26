import hashlib
import os
import re
import subprocess
import sys
import time

import requests

from .config import ROOT
from .logs import LOG

API = "https://api.github.com/repos/PoorMaid/lizard-agent/releases/latest"
UA = "LizardAI-Agent-Updater"


def parse_version(text):
    nums = re.findall(r"\d+", str(text or ""))
    out = [int(x) for x in nums[:3]]
    while len(out) < 3:
        out.append(0)
    return tuple(out)


def compare(a, b):
    pa = parse_version(a)
    pb = parse_version(b)
    if pa > pb:
        return 1
    if pa < pb:
        return -1
    return 0


def is_newer(latest, current):
    return compare(latest, current) > 0


def _proxies(cfg):
    proxy = ""
    try:
        proxy = str((cfg.get("proxy") if cfg is not None else "") or "").strip()
    except Exception:
        proxy = ""
    if not proxy:
        return None
    if "://" not in proxy:
        proxy = "http://" + proxy
    return {"http": proxy, "https": proxy}


def _html_latest(current, cfg=None, timeout=12):
    try:
        r = requests.get("https://github.com/PoorMaid/lizard-agent/releases/latest", headers={"User-Agent": "Mozilla/5.0"}, timeout=timeout, proxies=_proxies(cfg), allow_redirects=True)
        m = re.search(r"/releases/tag/([^/?#]+)", r.url or "")
        if not m:
            return None
        latest = m.group(1).lstrip("vV")
        return {"ok": True, "current": str(current), "latest": latest, "newer": is_newer(latest, current), "notes": "（GitHub 接口限流，只取到版本号；完整说明点开发布页看）", "page": r.url, "assets": [], "published": "", "limited": True}
    except Exception:
        return None


def check(current, cfg=None, timeout=12):
    try:
        r = requests.get(API, headers={"Accept": "application/vnd.github+json", "User-Agent": UA}, timeout=timeout, proxies=_proxies(cfg))
        if r.status_code == 404:
            return {"ok": False, "text": "GitHub 上还没有正式发布，源码模式够用"}
        if r.status_code in (403, 429):
            alt = _html_latest(current, cfg, timeout)
            if alt is not None:
                return alt
            return {"ok": False, "text": "GitHub 接口限流了，等几分钟再试"}
        r.raise_for_status()
        data = r.json()
    except Exception as e:
        alt = _html_latest(current, cfg, timeout)
        if alt is not None:
            return alt
        return {"ok": False, "text": "检查更新失败：%s" % str(e)[:200]}
    tag = str(data.get("tag_name") or "")
    latest = tag.lstrip("vV").strip() or "0.0.0"
    assets = []
    for a in data.get("assets") or []:
        assets.append({"name": a.get("name") or "", "size": int(a.get("size") or 0), "url": a.get("browser_download_url") or ""})
    return {"ok": True, "current": str(current), "latest": latest, "newer": is_newer(latest, current), "notes": str(data.get("body") or "")[:4000], "page": data.get("html_url") or "", "assets": assets, "published": data.get("published_at") or ""}


def pick(assets):
    if not assets:
        return None
    zips = [a for a in assets if a.get("name", "").lower().endswith(".zip")]
    if zips:
        for a in zips:
            if "lizard" in a["name"].lower():
                return a
        return zips[0]
    exes = [a for a in assets if a.get("name", "").lower().endswith(".exe")]
    if exes:
        return exes[0]
    return assets[0]


def _sha256(path):
    h = hashlib.sha256()
    try:
        with open(path, "rb") as f:
            for chunk in iter(lambda: f.read(262144), b""):
                h.update(chunk)
    except Exception:
        return ""
    return h.hexdigest()


def download(url, dest, on_progress=None, cancel=None, timeout=30, cfg=None, expect_size=0):
    os.makedirs(os.path.dirname(dest) or ".", exist_ok=True)
    part = dest + ".part"
    got = 0
    last = 0.0
    try:
        with requests.get(url, stream=True, timeout=timeout, headers={"User-Agent": UA}, proxies=_proxies(cfg)) as r:
            r.raise_for_status()
            total = int(r.headers.get("Content-Length") or 0) or int(expect_size or 0)
            with open(part, "wb") as f:
                for chunk in r.iter_content(262144):
                    if cancel is not None and cancel.is_set():
                        raise RuntimeError("已取消")
                    if not chunk:
                        continue
                    f.write(chunk)
                    got += len(chunk)
                    now = time.time()
                    if on_progress and now - last > 0.25:
                        last = now
                        try:
                            on_progress(got, total)
                        except Exception:
                            pass
        if expect_size and got != int(expect_size):
            raise RuntimeError("大小不对：收到 %d，应为 %d" % (got, int(expect_size)))
        os.replace(part, dest)
    except Exception as e:
        try:
            os.remove(part)
        except Exception:
            pass
        return {"ok": False, "text": "下载失败：%s" % str(e)[:300]}
    return {"ok": True, "path": dest, "size": got, "sha256": _sha256(dest)}


def update_dir():
    d = os.path.join(ROOT, "update")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


def frozen():
    return bool(getattr(sys, "frozen", False))


def current_exe():
    return os.path.abspath(sys.executable if frozen() else os.path.join(os.getcwd(), "lizard_agent.py"))


def script(new_exe, target_exe, pid):
    d = update_dir()
    bat = os.path.join(d, "apply_update.bat")
    body = [
        "@echo off",
        "chcp 65001 >nul",
        "setlocal",
        "set N=0",
        ":wait",
        "tasklist /FI \"PID eq %d\" 2>nul | find \"%d\" >nul" % (pid, pid),
        "if not errorlevel 1 goto next",
        "goto run",
        ":next",
        "set /a N+=1",
        "if %N% GEQ 60 goto run",
        "ping -n 2 127.0.0.1 >nul",
        "goto wait",
        ":run",
        "copy /Y \"%s\" \"%s\" >nul" % (new_exe, target_exe),
        "start \"\" \"%s\"" % target_exe,
        "del \"%%~f0\"",
        "",
    ]
    try:
        with open(bat, "w", encoding="utf-8") as f:
            f.write("\n".join(body))
        return bat
    except Exception as e:
        LOG.warn("update", "写更新脚本失败：%s" % e)
        return ""


def apply(new_exe):
    if not frozen():
        return {"ok": False, "text": "现在是源码模式，不能自替换。新文件已经下好，位置见上。用打包版运行时这个按钮会自动换掉 exe 并重启。"}
    target = current_exe()
    if not os.path.exists(new_exe):
        return {"ok": False, "text": "没找到下好的新版本文件"}
    bat = script(new_exe, target, os.getpid())
    if not bat:
        return {"ok": False, "text": "更新脚本没写成，可手动把新 exe 覆盖过去"}
    return {"ok": True, "bat": bat, "target": target, "text": "重启后自动换成 v 新版本"}


def launch(bat):
    try:
        subprocess.Popen(["cmd", "/c", "start", "", bat], creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), close_fds=True)
        return True
    except Exception as e:
        LOG.warn("update", "启动更新脚本失败：%s" % e)
        return False


def note_text(res):
    if not res.get("ok"):
        return res.get("text") or "检查失败"
    head = "当前 v%s，最新 v%s" % (res.get("current"), res.get("latest"))
    if not res.get("newer"):
        return head + "，已经是最新"
    return head + "，有新版本可更新"


def asset_line(assets):
    a = pick(assets)
    if not a:
        return "（这个版本没挂资产）"
    return "%s · %.1f MB" % (a["name"], a["size"] / 1048576.0)
