import fnmatch
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import time

import requests

from . import appcontrol, archive, capabilities, checkpoints, deps, diff, git as gitlib, goenv, hooks, javaenv, jobs, proc, pythonenv, rules, screen, skills, term, toolgroups, undo, workspace
from .config import ROOT
from .logs import LOG
from .memory import MEM
from .providers import UA, short_err

IS_WIN = os.name == "nt"


def _abs(path, default=""):
    return workspace.resolve(path, default)


ENCODINGS = ("utf-8-sig", "utf-8", "gb18030")


def _read_text(path, limit_bytes=0):
    with open(path, "rb") as f:
        raw = f.read(limit_bytes) if limit_bytes else f.read()
    for enc in ENCODINGS:
        try:
            return raw.decode(enc), enc
        except Exception:
            continue
    return raw.decode("utf-8", errors="replace"), "utf-8"


def _write_text(path, text, enc="utf-8"):
    enc = enc if enc in ENCODINGS else "utf-8"
    with open(path, "w", encoding=enc, newline="") as f:
        f.write(text)


def _sniff(path):
    try:
        _txt, enc = _read_text(path, 262144)
        return enc
    except Exception:
        return "utf-8"


def _shell_cmd(cmd):
    if IS_WIN:
        return ["powershell", "-NoProfile", "-Command", cmd]
    return ["/bin/sh", "-lc", cmd]


def _clip_get():
    try:
        r = proc.run(_shell_cmd("Get-Clipboard -Raw") if IS_WIN else ["xclip", "-selection", "clipboard", "-o"], capture_output=True, timeout=20)
        return (r.stdout or b"").decode("utf-8", errors="ignore").strip()
    except Exception as e:
        return "读取剪贴板失败：" + short_err(e)


def _clip_set(text):
    try:
        if IS_WIN:
            p = proc.run(_shell_cmd("$input | Set-Clipboard"), input=(text or "").encode("utf-8"), capture_output=True, timeout=20)
        else:
            p = proc.run(["xclip", "-selection", "clipboard"], input=(text or "").encode("utf-8"), capture_output=True, timeout=20)
        return p.returncode == 0
    except Exception:
        return False


def _fmt_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return "%.1f%s" % (n, unit)
        n /= 1024.0


def fs_list(path="."):
    p = _abs(path, ".")
    if not os.path.exists(p):
        return {"ok": False, "text": "路径不存在：%s" % p}
    if os.path.isfile(p):
        st = os.stat(p)
        return {"ok": True, "text": "%s  文件  %s  %s" % (p, _fmt_size(st.st_size), time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)))}
    rows = []
    try:
        with os.scandir(p) as it:
            for i, e in enumerate(it):
                if i >= 300:
                    rows.append("... 超过 300 项，已截断")
                    break
                try:
                    if e.is_dir():
                        rows.append("[DIR]  " + e.name)
                    else:
                        rows.append("[%6s] %s" % (_fmt_size(e.stat().st_size), e.name))
                except Exception:
                    rows.append("[????] " + e.name)
    except Exception as e:
        return {"ok": False, "text": "列目录失败：" + short_err(e)}
    return {"ok": True, "text": "目录 %s 共 %d 项\n%s" % (p, len(rows), "\n".join(rows))}


def fs_read(path, offset=0, limit=200):
    p = _abs(path)
    if not os.path.isfile(p):
        return {"ok": False, "text": "文件不存在：%s" % p}
    try:
        body, enc = _read_text(p)
        lines = body.splitlines(True)
    except Exception as e:
        return {"ok": False, "text": "读取失败：" + short_err(e)}
    offset = max(0, int(offset or 0))
    limit = max(1, min(2000, int(limit or 200)))
    chunk = lines[offset:offset + limit]
    body = "".join("%5d| %s" % (i + offset + 1, ln.rstrip("\r\n")[:400] + "\n") for i, ln in enumerate(chunk))
    if offset + limit < len(lines):
        tail = "\n[cursor %d/%d 行，下一段用 offset=%d]" % (offset + limit, len(lines), offset + limit)
    else:
        tail = "\n[已到末尾，共 %d 行]" % len(lines)
    note_enc = "" if enc == "utf-8" else "，编码 %s" % enc
    return {"ok": True, "text": "文件 %s（%d 行%s）\n%s%s" % (p, len(lines), note_enc, body, tail)}


def fs_write(path, content, mode="append"):
    p = _abs(path)
    if os.path.isdir(p):
        return {"ok": False, "text": "这是个目录，不能写：%s" % p}
    d = os.path.dirname(p)
    if d and not os.path.isdir(d):
        try:
            os.makedirs(d, exist_ok=True)
        except Exception as e:
            return {"ok": False, "text": "建目录失败：" + short_err(e)}
    undo.snap(p, "fs_write")
    try:
        if mode == "overwrite" or not os.path.isfile(p):
            _write_text(p, content or "", "utf-8")
        else:
            enc = _sniff(p)
            with open(p, "a", encoding=enc, newline="") as f:
                f.write(content or "")
        return {"ok": True, "text": "%s %s（%d 字符，可 /undo 撤销）" % ("已覆盖" if mode == "overwrite" else "已追加", p, len(content or ""))}
    except Exception as e:
        return {"ok": False, "text": "写入失败：" + short_err(e)}


def fs_search(root, pattern, glob="*", max_hits=60):
    r = _abs(root, ".")
    if not os.path.isdir(r):
        return {"ok": False, "text": "目录不存在：%s" % r}
    try:
        rx = re.compile(pattern)
    except Exception as e:
        return {"ok": False, "text": "正则无效：" + str(e)}
    hits = []
    scanned = 0
    skip = {".git", "node_modules", "__pycache__", ".venv", "venv", "build", "dist", "AppData"}
    for base, dirs, files in os.walk(r):
        dirs[:] = [d for d in dirs if d not in skip]
        for name in files:
            if not fnmatch.fnmatch(name, glob):
                continue
            full = os.path.join(base, name)
            try:
                if os.path.getsize(full) > 4 * 1024 * 1024:
                    continue
            except Exception:
                continue
            scanned += 1
            if scanned > 4000:
                break
            try:
                body, _enc = _read_text(full)
                for i, line in enumerate(body.splitlines(), 1):
                    if rx.search(line):
                        hits.append("%s:%d: %s" % (full, i, line.strip()[:200]))
                        if len(hits) >= max_hits:
                            break
            except Exception:
                continue
            if len(hits) >= max_hits:
                break
        if len(hits) >= max_hits or scanned > 4000:
            break
    return {"ok": True, "text": "扫描 %d 个文件，命中 %d 条\n%s" % (scanned, len(hits), "\n".join(hits) if hits else "（无命中）")}


def sh_run(command, cwd="", timeout=90):
    cwd = _abs(cwd) if (cwd or "").strip() else (workspace.workdir() or None)
    cwd = cwd if cwd and os.path.isdir(cwd) else None
    t0 = time.time()
    try:
        p = proc.run(_shell_cmd(command), cwd=cwd, capture_output=True, timeout=max(5, int(timeout or 90)))
    except subprocess.TimeoutExpired:
        return {"ok": False, "text": "命令超时（%ss）：%s" % (timeout, command)}
    except Exception as e:
        return {"ok": False, "text": "启动失败：" + short_err(e)}
    out = (p.stdout or b"").decode("utf-8", errors="ignore")
    err = (p.stderr or b"").decode("utf-8", errors="ignore")
    text = "退出码 %d，用时 %.1fs\n--- stdout ---\n%s\n--- stderr ---\n%s" % (p.returncode, time.time() - t0, out.strip()[:6000], err.strip()[:2000])
    return {"ok": p.returncode == 0, "text": text}


def screen_read(mode="text", region=None):
    if mode == "image":
        path, size = screen.grab(region=region)
        return {"ok": True, "text": "截图已保存 %s  尺寸 %dx%d" % (path, size[0], size[1]), "path": path}
    res = screen.grab_and_read(region=region)
    if res["text"] is None:
        return {"ok": False, "text": "截屏成功但 OCR 不可用（%s），图在 %s" % (res["note"], res["path"]), "path": res["path"]}
    txt = res["text"].strip()
    return {"ok": True, "text": "屏幕文字（%dx%d，图 %s）：\n%s" % (res["size"][0], res["size"][1], res["path"], txt[:6000] if txt else "（没有识别到文字）"), "path": res["path"]}


def web_get(url, max_chars=6000):
    url = str(url or "").strip()
    if not url:
        return {"ok": False, "text": "URL 不能为空"}
    if not re.match(r"^https?://", url, re.I):
        url = "https://" + url
    try:
        limit = min(50000, max(500, int(max_chars or 6000)))
    except Exception:
        limit = 6000
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=(15, 60), stream=True)
        cap = max(8192, limit * 4)
        chunks = []
        total = 0
        try:
            for chunk in r.iter_content(8192):
                if not chunk:
                    continue
                chunks.append(chunk)
                total += len(chunk)
                if total >= cap:
                    break
        finally:
            try:
                r.close()
            except Exception:
                pass
        body_bytes = b"".join(chunks)[:cap]
        enc = r.encoding or "utf-8"
        body = body_bytes.decode(enc, errors="replace")
        body = re.sub(r"(?is)<script.*?</script>|<style.*?</style>", " ", body)
        body = re.sub(r"(?s)<[^>]+>", " ", body)
        body = re.sub(r"\s+", " ", body).strip()
        if len(body) > limit:
            body = body[:limit] + "…（已截断）"
        return {"ok": r.status_code == 200, "text": "HTTP %s %s\n%s" % (r.status_code, url, body)}
    except Exception as e:
        return {"ok": False, "text": "抓取失败：" + short_err(e)}


def http_request(url="", method="GET", headers=None, body="", json_body=None, timeout=30, max_chars=8000):
    raw = str(url or "").strip()
    if not raw:
        return {"ok": False, "text": "URL 不能为空"}
    if not re.match(r"^https?://", raw, re.I):
        raw = "https://" + raw
    method = str(method or "GET").strip().upper()
    if method not in ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"):
        return {"ok": False, "text": "不支持的 HTTP 方法：%s（GET / HEAD / POST / PUT / PATCH / DELETE / OPTIONS）" % method}
    try:
        timeout = min(120.0, max(3.0, float(timeout or 30)))
    except Exception:
        timeout = 30.0
    try:
        limit = min(50000, max(200, int(max_chars or 8000)))
    except Exception:
        limit = 8000
    hdrs = {}
    if isinstance(headers, dict):
        hdrs = dict((str(k), str(v)) for k, v in headers.items())
    elif headers:
        try:
            parsed = json.loads(str(headers))
            if isinstance(parsed, dict):
                hdrs = dict((str(k), str(v)) for k, v in parsed.items())
            else:
                return {"ok": False, "text": "headers 要写成 JSON 对象"}
        except Exception as e:
            return {"ok": False, "text": "headers 不是合法 JSON：%s" % e}
    if "User-Agent" not in hdrs and "user-agent" not in hdrs:
        hdrs["User-Agent"] = UA
    data = None
    payload = None
    if json_body is not None and not (isinstance(json_body, str) and not json_body.strip()):
        if isinstance(json_body, str):
            try:
                payload = json.loads(json_body)
            except Exception as e:
                return {"ok": False, "text": "json_body 不是合法 JSON：%s" % e}
        else:
            payload = json_body
    elif str(body or "").strip():
        data = str(body)
    if method in ("GET", "HEAD") and (payload is not None or data is not None):
        return {"ok": False, "text": "%s 不接受 body；要发数据用 POST / PUT / PATCH / DELETE" % method}
    try:
        r = requests.request(method, raw, headers=hdrs, data=data, json=payload, timeout=(10, timeout), allow_redirects=True, stream=True)
        cap = max(4096, limit * 4 + 4)
        chunks = []
        total = 0
        try:
            for chunk in r.iter_content(8192):
                if not chunk:
                    continue
                chunks.append(chunk)
                total += len(chunk)
                if total >= cap:
                    break
        finally:
            try:
                r.close()
            except Exception:
                pass
        body_bytes = b"".join(chunks)[:cap]
        enc = r.encoding or "utf-8"
        try:
            text = body_bytes.decode(enc, errors="replace")
        except Exception:
            text = body_bytes.decode("utf-8", errors="replace")
        ctype = r.headers.get("Content-Type") or "-"
        head = "HTTP %s %s\n内容类型：%s　长度：%d 字符\n\n" % (r.status_code, r.url or raw, ctype, len(text))
        cut = len(text) > limit or total >= cap
        if len(text) > limit:
            text = text[:limit]
        if cut:
            text += "\n…（响应过长，已截断到 %d 字符）" % limit
        if not text.strip():
            text = "（空响应）"
        return {"ok": 200 <= r.status_code < 400, "text": head + text, "status": r.status_code}
    except Exception as e:
        return {"ok": False, "text": "请求失败：" + short_err(e)}


def app_open(target):
    try:
        if IS_WIN:
            os.startfile(target)
        else:
            subprocess.Popen(["xdg-open", target])
        return {"ok": True, "text": "已打开：" + target}
    except Exception as e:
        return {"ok": False, "text": "打开失败：" + short_err(e)}


def log_tail(n=120):
    lines = LOG.tail(int(n or 120))
    return {"ok": True, "text": "最近 %d 条日志：\n%s" % (len(lines), "\n".join(lines))}


def project_check(command="", timeout=300, cfg=None):
    from . import project as _project
    from . import verify as _verify
    conf = (cfg.get("verify") or {}) if cfg is not None else {}
    root = workspace.workdir() or _project.workdir(cfg or {}) or os.getcwd()
    given = str(command or "").strip()
    listed = [str(x).strip() for x in (conf.get("commands") or []) if str(x).strip()]
    if given:
        cmds = [{"cmd": given, "kind": "custom", "source": "参数"}]
    elif listed:
        cmds = [{"cmd": x, "kind": "configured", "source": "设置"} for x in listed]
    elif conf.get("detect", True):
        plan = _verify.detect(root)
        if not plan.get("commands"):
            return {"ok": False, "skipped": True, "text": "【跳过】" + (plan.get("text") or "没有识别到可运行的校验命令。"), "detected": plan}
        cmds = plan["commands"]
    else:
        return {"ok": False, "skipped": True, "text": "【跳过】还没配校验命令，且自动识别已关闭。可在 设置 → 行为 → 校验命令 里写（例如 pytest -q），也可以直接传 command 参数跑一条。"}
    res = _verify.run(root, cmds, timeout=timeout)
    return {"ok": bool(res.get("ok")), "text": res.get("text") or "", "failures": res.get("failures") or [], "commands": res.get("commands") or []}


def mcp_resources(server="", cfg=None):
    from . import mcp as _mcp
    name = str(server or "").strip()
    if not name:
        rows = _mcp.status(cfg)
        return {"ok": bool(rows), "text": ("已配置：" + "、".join(r["name"] for r in rows)) if rows else "还没配置 MCP 服务"}
    try:
        items = _mcp.resources(name, cfg)
    except _mcp.MCPError as e:
        return {"ok": False, "text": "取资源失败：%s" % e}
    if not items:
        return {"ok": True, "text": "%s 没暴露资源（只有工具）。用 mcp_tools 看工具。" % name}
    lines = ["%s 的资源 %d 个，用 mcp_read_resource(server=\"%s\", uri=…) 读：" % (name, len(items), name)]
    for it in items[:40]:
        lines.append("- %s（%s）：%s" % (it.get("uri"), it.get("name") or it.get("mimeType") or "", (it.get("description") or "")[:100]))
    return {"ok": True, "text": "\n".join(lines)}


def mcp_read_resource(uri="", server="", cfg=None):
    from . import mcp as _mcp
    name = str(server or "").strip()
    target = str(uri or "").strip()
    if not name:
        return {"ok": False, "text": "要指定 server 参数"}
    if not target:
        return {"ok": False, "text": "要指定 uri 参数（先用 mcp_resources 看有哪些）"}
    try:
        text = _mcp.read_resource(name, target, cfg)
    except _mcp.MCPError as e:
        return {"ok": False, "text": "读资源失败：%s" % e}
    return {"ok": True, "text": "资源 %s：\n%s" % (target, text)}


def core_memory(action="get", text=""):
    action = str(action or "get").strip().lower()
    if action in ("get", "show", "list"):
        cur = MEM.core()
        return {"ok": True, "text": (cur if cur else "固定记忆还是空的。用 action=append 写第一句。") + "\n（当前 %d/%d 字）" % (len(cur), 1500)}
    if action in ("set", "replace", "overwrite"):
        n = MEM.core_set(text)
        return {"ok": True, "text": "固定记忆已整份替换（%d 字）：\n%s" % (n, MEM.core())}
    if action in ("append", "add"):
        MEM.core_append(text)
        cur = MEM.core()
        return {"ok": True, "text": "已追加（现 %d 字）：\n%s" % (len(cur), cur)}
    if action in ("clear", "reset", "del"):
        MEM.core_set("")
        return {"ok": True, "text": "固定记忆已清空。"}
    return {"ok": False, "text": "action 只能是 get / set / append / clear"}


def repo_map(path=".", budget=6000, focus=""):
    from . import repomap as _rm
    try:
        budget = int(budget or 6000)
    except Exception:
        budget = 6000
    budget = max(1200, min(20000, budget))
    out = _rm.build(path or ".", budget=budget, focus=focus or "")
    return out


def mcp_servers(cfg=None):
    from . import mcp as _mcp
    rows = _mcp.status(cfg)
    if not rows:
        return {"ok": True, "text": "还没配置 MCP 服务。在 设置 → 高级 → MCP 服务 里加一行，或用 /mcp add 名称 命令 参数…"}
    lines = ["MCP 服务 %d 台：" % len(rows)]
    for r in rows:
        lines.append("- %s：%s，工具 %d 个%s" % (r["name"], r["state"], r["tools"], ("；错误：" + r["err"][-160:]) if r["err"] else ""))
    return {"ok": True, "text": "\n".join(lines)}


def mcp_tools(server="", restart=False, cfg=None):
    from . import mcp as _mcp
    name = str(server or "").strip()
    if not name:
        rows = _mcp.status(cfg)
        return {"ok": bool(rows), "text": ("已配置：" + "、".join(r["name"] for r in rows)) if rows else "还没配置 MCP 服务"}
    try:
        tools_list = _mcp.discover(name, cfg) if not restart else _mcp.get(name, cfg, restart=True).tools
    except _mcp.MCPError as e:
        return {"ok": False, "text": "连不上 %s：%s" % (name, e)}
    if not tools_list:
        return {"ok": True, "text": "%s 连上了，但它没暴露工具" % name}
    lines = ["%s 提供 %d 个工具。调用时名字加前缀 mcp__%s__：" % (name, len(tools_list), name)]
    for t in tools_list:
        schema = t.get("inputSchema") or {}
        props = schema.get("properties") or {}
        req = schema.get("required") or []
        arg_desc = "，".join("%s%s" % (k, "（必填）" if k in req else "") for k in list(props.keys())[:10])
        lines.append("- %s(%s)：%s" % (t.get("name"), arg_desc, (t.get("description") or "")[:120]))
    return {"ok": True, "text": "\n".join(lines)}


def sys_info():
    import platform
    info = {"os": platform.platform(), "python": platform.python_version(), "cwd": os.getcwd(), "appdata": ROOT}
    st = screen.ocr_status()
    info["ocr"] = st["note"]
    info["screen"] = "%dx%d" % screen.screen_size()
    try:
        from . import nodeenv
        nodes = nodeenv.installed()
        info["node"] = (nodes[0]["version"] + " " + nodes[0]["path"]) if nodes else "未检测到"
    except Exception as e:
        info["node"] = "检查失败：%s" % str(e)[:80]
    return {"ok": True, "text": json.dumps(info, ensure_ascii=False, indent=2)}


def voice_say(text="", voice=None, rate=None):
    from . import voice as _v
    svc = _v.service()
    try:
        r = svc.synth(text, voice=voice, rate=rate)
    except Exception as e:
        return {"ok": False, "text": "合成失败：" + str(e)[:200]}
    play_note = "已播放"
    try:
        if not svc.player.play(r["path"]):
            play_note = "播放被中断"
    except Exception as e:
        play_note = "音频已生成但放不出来（%s），文件在下面" % str(e)[:80]
    return {"ok": True, "text": "%s（%s，%d 字）\n%s" % (play_note, r["engine"], r["chars"], r["path"]), "path": r["path"]}


def voice_gen(text="", voice=None, rate=None, name=""):
    from . import voice as _v
    svc = _v.service()
    import time as _t
    fn = (name or "voice-%s.mp3" % _t.strftime("%Y%m%d-%H%M%S"))
    if not fn.lower().endswith((".mp3", ".wav")):
        fn += ".mp3"
    path = os.path.join(_v.AUDIO_DIR, fn)
    try:
        r = svc.save(text, path, voice=voice, rate=rate)
    except Exception as e:
        return {"ok": False, "text": "生成失败：" + str(e)[:200]}
    return {"ok": True, "text": "音频已生成：%s（%d 字，%s）" % (r["path"], r["chars"], r["engine"]), "path": r["path"]}


def asr_file(path=""):
    from . import asr
    if not path or not os.path.exists(path):
        return {"ok": False, "text": "文件不存在：" + str(path)}
    r = asr.transcribe_file(path)
    return {"ok": r.get("ok", False), "text": r.get("text") or ""}


IMG_DIR = os.path.join(ROOT, "images")


def img_gen(prompt="", width=1024, height=1024, name=""):
    from urllib.parse import quote
    import random
    p = (prompt or "").strip()
    if not p:
        return {"ok": False, "text": "prompt 为空"}
    try:
        width = max(256, min(1536, int(width or 1024)))
        height = max(256, min(1536, int(height or 1024)))
    except Exception:
        width = height = 1024
    os.makedirs(IMG_DIR, exist_ok=True)
    fn = name or ("img-%s-%d.png" % (__import__("time").strftime("%Y%m%d-%H%M%S"), random.randint(100, 999)))
    if "." not in fn:
        fn += ".png"
    out = os.path.join(IMG_DIR, fn)
    url = "https://image.pollinations.ai/prompt/%s?width=%d&height=%d&nologo=true&seed=%d" % (quote(p), width, height, random.randint(1, 999999))
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=(15, 180))
    except Exception as e:
        return {"ok": False, "text": "出图失败：" + short_err(e)}
    if r.status_code != 200 or not r.content or len(r.content) < 2000:
        return {"ok": False, "text": "出图失败：HTTP %s，返回 %s 字节" % (r.status_code, len(r.content or b""))}
    with open(out, "wb") as f:
        f.write(r.content)
    return {"ok": True, "text": "图片已生成：%s（%dx%d，%.0f KB）" % (out, width, height, len(r.content) / 1024.0), "path": out}


def fs_mkdir(path):
    p = _abs(path)
    if not p:
        return {"ok": False, "text": "要给目录路径"}
    try:
        os.makedirs(p, exist_ok=True)
        return {"ok": True, "text": "已创建目录：%s" % p}
    except Exception as e:
        return {"ok": False, "text": "建目录失败：" + short_err(e)}


def _flag(value):
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "yes", "on", "是")
    return bool(value)


def _dest_path(src, dest):
    dst = _abs(dest)
    if not dst:
        return ""
    if os.path.isdir(dst):
        dst = os.path.join(dst, os.path.basename(src.rstrip("/\\")))
    return dst


def fs_copy(path, dest, overwrite=False):
    src = _abs(path)
    if not src or not os.path.exists(src):
        return {"ok": False, "text": "源不存在：%s" % (src or path)}
    dst = _dest_path(src, dest)
    if not dst:
        return {"ok": False, "text": "要给目标路径"}
    if os.path.abspath(src) == os.path.abspath(dst):
        return {"ok": False, "text": "源和目标相同，不用复制"}
    over = _flag(overwrite)
    if os.path.exists(dst) and not over:
        return {"ok": False, "text": "目标已存在：%s（要覆盖就把 overwrite 设为 true）" % dst}
    try:
        if os.path.isdir(src):
            if os.path.exists(dst):
                shutil.copytree(src, dst, dirs_exist_ok=True)
            else:
                parent = os.path.dirname(dst)
                if parent:
                    os.makedirs(parent, exist_ok=True)
                shutil.copytree(src, dst)
            size = sum(os.path.getsize(os.path.join(r, f)) for r, _d, fs in os.walk(dst) for f in fs if os.path.isfile(os.path.join(r, f)))
        else:
            parent = os.path.dirname(dst)
            if parent:
                os.makedirs(parent, exist_ok=True)
            shutil.copy2(src, dst)
            size = os.path.getsize(dst)
        return {"ok": True, "text": "已复制：%s → %s（%s）" % (src, dst, _fmt_size(size)), "path": dst}
    except Exception as e:
        return {"ok": False, "text": "复制失败：" + short_err(e)}


def fs_move(path, dest, overwrite=False):
    src = _abs(path)
    if not src or not os.path.exists(src):
        return {"ok": False, "text": "源不存在：%s" % (src or path)}
    dst = _dest_path(src, dest)
    if not dst:
        return {"ok": False, "text": "要给目标路径"}
    if os.path.abspath(src) == os.path.abspath(dst):
        return {"ok": False, "text": "源和目标相同，不用移动"}
    over = _flag(overwrite)
    if os.path.exists(dst):
        if not over:
            return {"ok": False, "text": "目标已存在：%s（要覆盖就把 overwrite 设为 true）" % dst}
        if os.path.isdir(dst):
            return {"ok": False, "text": "目标已经是目录：%s；请换一个目标名，或先处理这个目录" % dst}
        try:
            os.remove(dst)
        except Exception as e:
            return {"ok": False, "text": "覆盖前删除目标失败：" + short_err(e)}
    try:
        parent = os.path.dirname(dst)
        if parent:
            os.makedirs(parent, exist_ok=True)
        shutil.move(src, dst)
        return {"ok": True, "text": "已移动：%s → %s" % (src, dst), "path": dst}
    except Exception as e:
        return {"ok": False, "text": "移动失败：" + short_err(e)}


def fs_zip(path, dest="", include_hidden=True, overwrite=False):
    src = _abs(path)
    dst = _abs(dest) if str(dest or "").strip() else ""
    return archive.create(src, dst, _flag(include_hidden), _flag(overwrite))


def fs_unzip(path, dest="", overwrite=False):
    src = _abs(path)
    dst = _abs(dest) if str(dest or "").strip() else ""
    return archive.extract(src, dst, _flag(overwrite))


def fs_zip_list(path, limit=500):
    return archive.listing(_abs(path), limit)


def fs_hash(path, algo="sha256"):
    return archive.digest(_abs(path), algo)


def doc_read(path, max_chars=20000):
    p = _abs(path)
    if not os.path.isfile(p):
        return {"ok": False, "text": "文件不存在：%s" % p}
    low = p.lower()
    try:
        n = int(max_chars)
    except Exception:
        n = 20000
    if low.endswith(".docx"):
        try:
            import docx
        except Exception:
            return {"ok": False, "text": "缺 python-docx，无法读 .docx；可先用 fs_read 读 .txt/.md"}
        try:
            d = docx.Document(p)
            parts = [x.text for x in d.paragraphs if x.text.strip()]
            for tb in d.tables:
                for row in tb.rows:
                    parts.append(" | ".join(c.text.strip() for c in row.cells))
            text = "\n".join(parts)[:n]
            return {"ok": True, "text": "【Word %d 段】\n%s" % (len(parts), text)}
        except Exception as e:
            return {"ok": False, "text": "读 Word 失败：" + short_err(e)}
    if low.endswith(".pdf"):
        try:
            from pypdf import PdfReader
        except Exception:
            return {"ok": False, "text": "缺 pypdf，无法读 .pdf"}
        try:
            rd = PdfReader(p)
            out = []
            used = 0
            for i, page in enumerate(rd.pages):
                t = page.extract_text() or ""
                out.append("--- 第 %d 页 ---\n%s" % (i + 1, t))
                used += len(t)
                if used >= n:
                    break
            return {"ok": True, "text": "【PDF %d 页】\n%s" % (len(rd.pages), "\n".join(out)[:n])}
        except Exception as e:
            return {"ok": False, "text": "读 PDF 失败：" + short_err(e)}
    return {"ok": False, "text": "只支持 .docx / .pdf；其它文本用 fs_read"}


def fs_edit(path, old, new, count=1):
    p = _abs(path)
    if not os.path.isfile(p):
        return {"ok": False, "text": "文件不存在：%s" % p}
    old = old if old is not None else ""
    new = new if new is not None else ""
    if not old:
        return {"ok": False, "text": "要给出 old（被替换的原文），否则请用 fs_write"}
    try:
        text, enc = _read_text(p)
    except Exception as e:
        return {"ok": False, "text": "读文件失败：" + short_err(e)}
    hits = text.count(old)
    if hits == 0:
        return {"ok": False, "text": "没找到这段原文，一个字都不能差。可以先用 fs_read 看准确内容再改。"}
    try:
        n = max(1, int(count))
    except Exception:
        n = 1
    replaced = text.replace(old, new, n if count else -1)
    undo.snap(p, "fs_edit")
    try:
        _write_text(p, replaced, enc)
    except Exception as e:
        return {"ok": False, "text": "写回失败：" + short_err(e)}
    add, rm = diff.summary(text, replaced)
    return {"ok": True, "text": "已改 %s（命中 %d 处，替换 %d 处，+%d -%d 行）\n%s" % (p, hits, min(n, hits), add, rm, diff.make(text, replaced, 40))}


def second_opinion(question, engine="", cfg=None):
    from . import engines
    q = (question or "").strip()[:4000]
    if not q:
        return {"ok": False, "text": "要给出要问的问题"}
    if cfg is None:
        return {"ok": False, "text": "缺少配置，无法调别的引擎"}
    order = engines.chain(cfg, first=(engine or None))
    errs = []
    for it in order[:2]:
        try:
            prov, view = engines.make(it["id"], cfg, it["model"])
            view._o["stream"] = False
            view._o["max_tokens"] = 900
            view._o["timeout_read"] = 90
            res = prov.chat([
                {"role": "system", "content": "你是另一个独立模型，只负责给出你自己的判断。中文，结论先行，400 字内，不要客套。"},
                {"role": "user", "content": q},
            ], view)
            text = (res.text or "").strip()
            if text:
                return {"ok": True, "text": "【%s 的看法】\n%s" % (engines.label_of(it["id"]), text[:1800])}
            errs.append("%s：空回复" % it["id"])
        except Exception as e:
            errs.append("%s：%s" % (it["id"], short_err(e)))
    return {"ok": False, "text": "别的引擎都没答上来（%s）。可以稍后再试，或直接用你自己的判断。" % "；".join(errs)}


def fs_exists(path=""):
    p = _abs(path)
    if not os.path.exists(p):
        parent = os.path.dirname(p)
        hint = ""
        if parent and os.path.isdir(parent):
            try:
                near = [n for n in os.listdir(parent) if os.path.splitext(n)[0].lower().startswith(os.path.splitext(os.path.basename(p))[0].lower()[:4])][:6]
            except Exception:
                near = []
            if near:
                hint = "\n同目录相近的名字：" + "、".join(near)
        return {"ok": False, "text": "不存在：%s%s" % (p, hint)}
    if os.path.isdir(p):
        try:
            n = len(os.listdir(p))
        except Exception:
            n = -1
        return {"ok": True, "text": "是目录：%s（%s 项）" % (p, n if n >= 0 else "?")}
    st = os.stat(p)
    return {"ok": True, "text": "是文件：%s（%s，改于 %s）" % (p, _fmt_size(st.st_size), time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)))}


def fs_tree(path=".", depth=2, max_items=400):
    p = _abs(path, ".")
    if not os.path.isdir(p):
        return {"ok": False, "text": "目录不存在：%s" % p}
    depth = max(1, min(6, int(depth or 2)))
    max_items = max(20, min(2000, int(max_items or 400)))
    skip = {".git", "node_modules", "__pycache__", ".venv", "venv", "build", "dist", ".idea", ".vs"}
    rows = [p]
    count = 0
    truncated = False

    def walk(base, level):
        nonlocal count, truncated
        if level > depth or truncated:
            return
        try:
            entries = sorted(os.scandir(base), key=lambda e: (not e.is_dir(), e.name.lower()))
        except Exception:
            return
        total = len(entries)
        shown = 0
        for e in entries:
            if count >= max_items:
                truncated = True
                return
            try:
                isdir = e.is_dir()
            except Exception:
                continue
            if isdir and e.name in skip:
                rows.append("%s[跳过] %s/" % ("  " * level, e.name))
                continue
            if isdir:
                rows.append("%s%s/" % ("  " * level, e.name))
            else:
                try:
                    size = _fmt_size(e.stat().st_size)
                except Exception:
                    size = "?"
                rows.append("%s%s  %s" % ("  " * level, e.name, size))
            count += 1
            shown += 1
            if isdir and level < depth:
                walk(e.path, level + 1)
        if shown < total:
            rows.append("%s…还有 %d 项没列出" % ("  " * level, total - shown))

    walk(p, 1)
    if truncated:
        rows.append("…超过 %d 项已截断，用 fs_list 看具体子目录" % max_items)
    return {"ok": True, "text": "目录树 %s（深度 %d）\n%s" % (p, depth, "\n".join(rows[:max_items + 40]))}


def log_find(pattern="", n=80):
    import re as _re
    lines = LOG.read_file(4000)
    if not (pattern or "").strip():
        body = lines[-int(n or 80):]
        return {"ok": True, "text": "最近 %d 行日志：\n%s" % (len(body), "\n".join(body))}
    try:
        rx = _re.compile(pattern, _re.I)
    except Exception as e:
        return {"ok": False, "text": "正则无效：%s" % e}
    hits = [ln for ln in lines if rx.search(ln)]
    body = hits[-int(n or 80):]
    return {"ok": True, "text": "日志命中 %d 行（显示最后 %d 行）：\n%s" % (len(hits), len(body), "\n".join(body) if body else "（没有命中）")}


def delegate(task, engine="", cfg=None):
    from . import subagent
    res = subagent.run(task, cfg, engine=engine)
    return {"ok": bool(res.get("ok")), "text": res.get("text") or ""}



def image_read(path="", mode="ocr", cfg=None):
    p = _abs(path)
    if not os.path.isfile(p):
        return {"ok": False, "text": "没有这个图片文件：%s" % (p or path)}
    info = ""
    try:
        from PIL import Image
        with Image.open(p) as im:
            info = "%dx%d %s" % (im.width, im.height, im.mode)
    except Exception as e:
        info = "尺寸读不出（%s）" % short_err(e)
    text = ""
    note = ""
    try:
        text, note = screen.ocr_text(p)
    except Exception as e:
        note = short_err(e)
    return {"ok": True, "text": "图片：%s\n尺寸：%s\nOCR 文字：\n%s\n%s" % (p, info or "?", (text or "").strip() or "（没识别到文字）", ("说明：" + note) if note else "")}


def checkpoint_list(limit=20, session="", cfg=None):
    items = checkpoints.list_checkpoints(cfg, session or None, limit)
    if not items:
        return {"ok": True, "text": "还没有检查点。改文件（fs_write/fs_edit）时每轮会自动记一次，可用 checkpoint_list 看。"}
    lines = ["检查点 %d 个（新的在前）：" % len(items)]
    for it in items:
        files = it.get("files") or []
        lines.append("- #%s %s" % (it["id"], checkpoints.describe(it)))
        for f in files[:8]:
            lines.append("    %s%s" % (f.get("path"), "（太大未备份）" if f.get("too_big") else ""))
        if len(files) > 8:
            lines.append("    …还有 %d 个" % (len(files) - 8))
    return {"ok": True, "text": "\n".join(lines)}


def checkpoint_diff(id="", path="", cfg=None):
    paths = path if isinstance(path, list) else ([path] if (path or "").strip() else None)
    return checkpoints.diff_checkpoint(cfg, id, paths)


def checkpoint_restore(id="", path="", cfg=None):
    paths = path if isinstance(path, list) else ([path] if (path or "").strip() else None)
    return checkpoints.restore(cfg, id, paths)


def checkpoint_drop(id="", cfg=None):
    return checkpoints.drop(cfg, id)


def skill_list(cfg=None):
    return skills.brief(cfg)


def skill_read(name="", cfg=None):
    return skills.read(name, cfg)


def skill_run(name="", script="", args="", timeout=60, cfg=None):
    return skills.run(name, script, args, timeout, cfg)


def skill_new(name="", description="", body="", script="", script_body="", overwrite=False, cfg=None):
    return skills.save(name, description, body, script, script_body, cfg, overwrite)


def _as_bool(v, default=False):
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        return bool(v)
    if isinstance(v, str):
        t = v.strip().lower()
        if t in ("1", "true", "yes", "on", "开", "是"):
            return True
        if t in ("0", "false", "no", "off", "关", "否", ""):
            return False
    return default


def skill_toggle(name="", on=True, cfg=None):
    return skills.toggle(cfg, name, _as_bool(on, True))


def skill_del(name="", cfg=None):
    return skills.remove(cfg, name)


def rules_toggle(id="", on=True, cfg=None):
    return rules.toggle(cfg, id, _as_bool(on, True))


def rules_test(tool="", args_json="", cfg=None):
    import json as _json
    args = {}
    if (args_json or "").strip():
        try:
            args = _json.loads(args_json)
        except Exception:
            return {"ok": False, "text": "args_json 要是一个 JSON 对象，例如 {\"command\": \"git status\"}"}
        if not isinstance(args, dict):
            return {"ok": False, "text": "args_json 要是一个 JSON 对象"}
    return rules.test(cfg, tool, args)


def rules_list(cfg=None):
    return {"ok": True, "text": rules.listing(cfg)}


def rules_add(action="", tool="*", pattern="", note="", cfg=None):
    return rules.add(cfg, action, tool, pattern, note)


def rules_del(id="", cfg=None):
    return rules.remove(cfg, id)


def hooks_list(cfg=None):
    return {"ok": True, "text": hooks.listing(cfg)}


def hooks_add(event="", match="*", cmd="", timeout=20, note="", async_=False, cfg=None):
    return hooks.add(cfg, event, match, cmd, timeout, note, _as_bool(async_, False))


def hooks_del(id="", cfg=None):
    return hooks.remove(cfg, id)


def hooks_toggle(id="", on=True, cfg=None):
    return hooks.toggle(cfg, id, on)


def schedule_add(title="", when="", prompt="", mode="solo", cfg=None):
    from . import schedule as sched
    item, err = sched.Schedule().add(title, when, prompt, mode)
    if err:
        return {"ok": False, "text": "没加上：" + err}
    return {"ok": True, "text": "已加定时任务 #%s「%s」：%s，下次 %s。到点会在后台自己跑一轮，结果存进单独会话，在「定时」页能看。" % (item["id"], item["title"], sched.describe(item["spec"]), sched.fmt_ts(item["next_run"]))}


def schedule_list(cfg=None):
    from . import schedule as sched
    items = sched.Schedule().all()
    if not items:
        return {"ok": True, "text": "还没有定时任务。加一个：schedule_add(title=\"早报\", when=\"每天 09:00\", prompt=\"查今天要处理的事并汇总\")"}
    lines = []
    for it in items:
        state = "开" if it.get("enabled", True) else "停"
        lines.append("- #%s［%s］%s｜%s｜下次 %s｜跑过 %d 次%s" % (it["id"], state, it["title"], sched.describe(it.get("spec") or {}), sched.fmt_ts(it.get("next_run")), int(it.get("runs") or 0), ("｜" + it["last_note"]) if it.get("last_note") else ""))
    return {"ok": True, "text": "定时任务 %d 个：\n%s" % (len(items), "\n".join(lines))}


def schedule_del(id="", cfg=None):
    from . import schedule as sched
    ident = str(id or "").strip().lstrip("#")
    if not ident:
        return {"ok": False, "text": "要删哪个？传 id（schedule_list 能看到）"}
    st = sched.Schedule()
    if st.remove(ident):
        return {"ok": True, "text": "已删除定时任务 #%s" % ident}
    return {"ok": False, "text": "没有 #%s 这个定时任务" % ident}


def plugin_list(cfg=None):
    from . import plugins
    return {"ok": True, "text": plugins.listing(cfg)}


def config_get(key="", cfg=None):
    return appcontrol.config_get(cfg, key)


def config_set(key="", value="", cfg=None):
    return appcontrol.config_set(cfg, key, value)


def config_reset(key="", cfg=None):
    return appcontrol.config_reset(cfg, key)


def app_info():
    return appcontrol.app_info()


def app_action(action="", arg="", cfg=None):
    return appcontrol.app_action(action, arg)


def python_versions(limit=12):
    return appcontrol.python_versions(limit)


def python_list():
    return appcontrol.python_list()


def python_run(code="", file="", args=None, version="", cwd="", timeout=60):
    return appcontrol.python_run(code, file, args, version, cwd, timeout)


def python_install(version=""):
    return appcontrol.python_install(version)


def node_versions(limit=12):
    return appcontrol.node_versions(limit)


def node_list():
    return appcontrol.node_list()


def node_run(code="", file="", args=None, cwd="", timeout=60):
    return appcontrol.node_run(code, file, args, cwd, timeout)


def node_install(version=""):
    return appcontrol.node_install(version)


def git_versions(limit=12):
    return appcontrol.git_versions(limit)


def git_list():
    return appcontrol.git_list()


def git_install(version=""):
    return appcontrol.git_install(version)


def go_versions(limit=12):
    return appcontrol.go_versions(limit)


def go_list():
    return appcontrol.go_list()


def go_install(version="", cfg=None):
    return goenv.install(version)


def java_versions(limit=12):
    return appcontrol.java_versions(limit)


def java_list():
    return appcontrol.java_list()


def java_install(version="", cfg=None):
    return javaenv.install(version)


def maven_versions(limit=12):
    return appcontrol.maven_versions(limit)


def maven_list():
    return appcontrol.maven_list()


def maven_install(version="", cfg=None):
    return appcontrol.maven_install(version)


def gradle_versions(limit=12):
    return appcontrol.gradle_versions(limit)


def gradle_list():
    return appcontrol.gradle_list()


def gradle_install(version="", cfg=None):
    return appcontrol.gradle_install(version)


def env_status():
    return appcontrol.env_status()


def env_bootstrap():
    return appcontrol.env_bootstrap()


def deps_scan(path="."):
    return deps.detect(path)


def deps_install(path=".", timeout=900):
    return deps.install(path, timeout)


def component_list(cfg=None):
    return appcontrol.component_list(cfg)


def component_install(id="", version="", cfg=None):
    return appcontrol.component_install(id, version, cfg)


def component_remove(id="", cfg=None):
    return appcontrol.component_remove(id, cfg)


def update_check(cfg=None):
    from . import update
    try:
        from lizard_agent import VERSION
    except Exception:
        VERSION = "?"
    res = update.check(VERSION, cfg)
    if not res.get("ok"):
        return {"ok": False, "text": res.get("text") or "检查更新失败"}
    text = update.note_text(res) + "\n资产：" + update.asset_line(res.get("assets") or [])
    if res.get("newer") and res.get("notes"):
        text += "\n\n更新说明：\n" + str(res["notes"])[:1500]
    return {"ok": True, "text": text}


TOOLS = {
    "fs_list": {"desc": "列出目录内容，参数 path", "risky": False, "fn": fs_list, "args": "path"},
    "fs_read": {"desc": "分段读文件，参数 path, offset(0开始), limit(行数)", "risky": False, "fn": fs_read, "args": "path, offset, limit"},
    "fs_write": {"desc": "写文件，参数 path, content, mode(append|overwrite)", "risky": True, "fn": fs_write, "args": "path, content, mode"},
    "fs_edit": {"desc": "精确替换文件里的一段原文（比整篇重写安全），参数 path, old, new, count=1", "risky": True, "fn": fs_edit, "args": "path, old, new, count"},
    "fs_search": {"desc": "按正则搜目录文本，参数 root, pattern, glob", "risky": False, "fn": fs_search, "args": "root, pattern, glob"},
    "fs_tree": {"desc": "一次看完整目录树（比逐个 fs_list 省步骤），参数 path, depth=2, max_items", "risky": False, "fn": fs_tree, "args": "path, depth, max_items"},
    "fs_exists": {"desc": "查一个路径在不在、是文件还是目录，参数 path", "risky": False, "fn": fs_exists, "args": "path"},
    "fs_mkdir": {"desc": "新建目录（含多级），参数 path", "risky": False, "fn": fs_mkdir, "args": "path"},
    "fs_copy": {"desc": "复制文件或整个目录到目标（目标可写目录或完整路径），参数 path, dest, overwrite=false；目标存在时默认不覆盖", "risky": True, "fn": fs_copy, "args": "path, dest, overwrite"},
    "fs_move": {"desc": "移动/重命名文件或整个目录，参数 path, dest, overwrite=false；目标存在时默认不覆盖，跨盘也可用", "risky": True, "fn": fs_move, "args": "path, dest, overwrite"},
    "fs_zip": {"desc": "把文件或目录打包成 zip，参数 path, dest(默认同名 .zip), include_hidden=true, overwrite=false；目录会保留顶层文件夹名，默认不覆盖", "risky": True, "fn": fs_zip, "args": "path, dest, include_hidden, overwrite"},
    "fs_unzip": {"desc": "解压 zip 到目标目录，参数 path, dest(默认去掉 .zip), overwrite=false；默认不覆盖，会拦下绝对路径、..、符号链接和加密条目", "risky": True, "fn": fs_unzip, "args": "path, dest, overwrite"},
    "fs_zip_list": {"desc": "列出 zip 条目、原始/压缩大小与加密标记，参数 path, limit=500；只读，不改文件", "risky": False, "fn": fs_zip_list, "args": "path, limit"},
    "fs_hash": {"desc": "计算文件哈希，参数 path, algo(sha256/md5/sha1/sha512 等)；只读，返回算法、哈希与字节数", "risky": False, "fn": fs_hash, "args": "path, algo"},
    "git_status": {"desc": "看 Git 仓库当前分支、已暂存/未暂存/未跟踪改动，参数 path（可选仓库目录）", "risky": False, "fn": gitlib.status, "args": "path"},
    "git_diff": {"desc": "看 Git 差异，参数 path（可选文件/目录）, staged(看暂存区), stat(只看统计), max_chars", "risky": False, "fn": gitlib.diff, "args": "path, staged, stat, max_chars"},
    "git_log": {"desc": "看最近提交，参数 limit=10, path（可选仓库目录）", "risky": False, "fn": gitlib.log, "args": "limit, path"},
    "git_show": {"desc": "看某次提交的内容与统计，参数 rev=HEAD, path（可选文件）", "risky": False, "fn": gitlib.show, "args": "rev, path, max_chars"},
    "git_branch": {"desc": "列出本地分支和跟踪状态，参数 path（可选仓库目录）", "risky": False, "fn": gitlib.branch, "args": "path"},
    "git_add": {"desc": "把文件加入暂存区，参数 path（默认整个仓库）", "risky": True, "fn": gitlib.add, "args": "path"},
    "git_commit": {"desc": "提交暂存区改动（会写 Git 历史），参数 message, add_path（可选，先 add 这个路径再提交）", "risky": True, "fn": gitlib.commit, "args": "message, add_path"},
    "doc_read": {"desc": "读 Word(.docx) 或 PDF 的正文，参数 path, max_chars", "risky": False, "fn": doc_read, "args": "path, max_chars"},
    "sh_run": {"desc": "执行一次系统命令，参数 command, cwd, timeout", "risky": True, "fn": sh_run, "args": "command, cwd, timeout"},
    "term_start": {"desc": "开一个持久终端（Windows PowerShell / Linux bash），目录和环境保持，适合连续执行、看实时输出、先 cd 再继续；参数 id, cwd", "risky": True, "fn": term.start, "args": "id, cwd"},
    "term_send": {"desc": "向持久终端发一条命令并带回一段输出；每次发送都会弹确认；参数 command, id, wait", "risky": True, "fn": term.send, "args": "command, id, wait"},
    "term_read": {"desc": "读持久终端自上次之后的新输出，参数 id, wait, max_chars", "risky": False, "fn": term.read, "args": "id, wait, max_chars"},
    "term_stop": {"desc": "关闭持久终端，参数 id", "risky": False, "fn": term.stop, "args": "id"},
    "clip_get": {"desc": "读剪贴板", "risky": False, "fn": lambda: {"ok": True, "text": _clip_get()}, "args": ""},
    "clip_set": {"desc": "写剪贴板，参数 text", "risky": False, "fn": lambda text="": {"ok": _clip_set(text), "text": "已写入剪贴板"}, "args": "text"},
    "screen_read": {"desc": "截屏并 OCR 读屏上文字，参数 mode(text|image), region([x,y,w,h])", "risky": False, "fn": screen_read, "args": "mode, region"},
    "web_get": {"desc": "抓网页正文，参数 url, max_chars", "risky": False, "fn": web_get, "args": "url, max_chars"},
    "http_request": {"desc": "调 HTTP 接口：GET/HEAD/POST/PUT/PATCH/DELETE/OPTIONS，参数 url, method, headers(JSON对象或字符串), body, json_body, timeout, max_chars；返回状态码与响应正文，适合调试 API / 提交 JSON", "risky": True, "fn": http_request, "args": "url, method, headers, body, json_body, timeout, max_chars"},
    "app_open": {"desc": "打开文件/程序/网址，参数 target", "risky": True, "fn": app_open, "args": "target"},
    "log_tail": {"desc": "看运行日志，参数 n", "risky": False, "fn": log_tail, "args": "n"},
    "log_find": {"desc": "按关键词/正则查日志，参数 pattern, n", "risky": False, "fn": log_find, "args": "pattern, n"},
    "sys_info": {"desc": "看本机与软件环境", "risky": False, "fn": sys_info, "args": ""},
    "memory_add": {"desc": "写一条长期记忆，参数 text, tags", "risky": False, "fn": lambda text="", tags=None: {"ok": True, "text": "已记住：" + (MEM.add(text, tags, "agent") or {}).get("text", "")}, "args": "text, tags"},
    "memory_search": {"desc": "检索长期记忆，参数 query", "risky": False, "fn": lambda query="": {"ok": True, "text": MEM.render(query, 8) or "（没有相关记忆）"}, "args": "query"},
    "voice_say": {"desc": "把文字念出来（本地扬声器），参数 text, voice, rate", "risky": False, "fn": voice_say, "args": "text, voice, rate"},
    "voice_gen": {"desc": "生成语音音频文件 mp3，参数 text, voice, rate, name", "risky": False, "fn": voice_gen, "args": "text, voice, rate, name"},
    "img_gen": {"desc": "按文字描述生成图片并保存，参数 prompt, width, height, name", "risky": False, "fn": img_gen, "args": "prompt, width, height, name"},
    "asr_file": {"desc": "把音频文件转成文字，参数 path（mp3/wav）", "risky": False, "fn": asr_file, "args": "path"},
    "ask_user": {"desc": "需要用户做选择时主动弹窗，不要先长篇解释或把选项写正文；清理/删除/覆盖/范围不明/两种做法差别大且用户没选时，必须先调用。参数 title, questions[{question, options[{label, desc}], multi}]", "risky": False, "fn": None, "special": True, "args": "title, questions"},
    "ask_batch": {"desc": "一次发多张选择题，按顺序弹；支持多选（multi:true）和剧情式分支（每步 id + 选项 next 指向下一步），最多 8 步；参数 asks[{id,title,questions[...]}]", "risky": False, "fn": None, "special": True, "args": "asks"},
    "mcp_resources": {"desc": "列出某台 MCP 服务暴露的资源（文档、数据），先看它再读", "risky": False, "fn": mcp_resources, "args": "server"},
    "mcp_read_resource": {"desc": "按 uri 读 MCP 服务的一个资源，返回内容", "risky": False, "fn": mcp_read_resource, "args": "uri, server"},
    "project_check": {"desc": "跑项目校验（测试/静态检查）。设置里有命令就优先用，没有就自动识别 Python/Node/Go/Rust/Java/.NET 并选命令；会解析失败文件和行号，按结果改到全绿", "risky": False, "fn": project_check, "args": "command, timeout"},
    "core_memory": {"desc": "固定记忆：每轮都会带进上下文的短记忆，放长期稳定的事实。action=get/set/append/clear，text 是要写的内容", "risky": False, "fn": core_memory, "args": "action, text"},
    "repo_map": {"desc": "给整个代码库画一张结构地图（文件+类/函数签名，按引用关系排序），大仓库先看它再决定读哪个文件", "risky": False, "fn": repo_map, "args": "path, budget, focus"},
    "mcp_servers": {"desc": "看已配置的 MCP 外接服务状态（在线/未启动/掉线、工具数）", "risky": False, "fn": mcp_servers, "args": ""},
    "mcp_tools": {"desc": "连上并列出某台 MCP 服务提供的工具与参数", "risky": False, "fn": mcp_tools, "args": "server, restart"},
    "flow_run": {"desc": "把多个工具动作连成一张流程图一次跑完：可并行、可加依赖、可按成败走不同分支，参数 title, nodes[{id, tool, args, deps, next, when}]", "risky": False, "fn": None, "special": True, "args": "title, nodes"},
    "plan_set": {"desc": "写/更新任务清单，参数 items[{text, status: pending|doing|done|blocked}]，可选 acceptance[验收标准：{text, required, status: pending|passed|failed, detail}]，整份覆盖", "risky": False, "fn": None, "special": True, "args": "items, acceptance"},
    "second_opinion": {"desc": "问另一个 AI 引擎要第二意见，参数 question, engine(可选)", "risky": False, "fn": second_opinion, "args": "question, engine"},
    "delegate": {"desc": "派一个只读子代理去独立查资料/读文件（不占主对话上下文），参数 task, engine(可选)", "risky": False, "fn": delegate, "args": "task, engine"},
    "schedule_add": {"desc": "加一个定时任务：到点自动在后台跑一轮对话，参数 title, when(如 每天 09:30 / 每30分钟 / 工作日 09:30 / 每周一 09:30 / 2026-12-27 10:00), prompt, mode(solo|fleet)", "risky": False, "fn": schedule_add, "args": "title, when, prompt, mode"},
    "schedule_list": {"desc": "列出所有定时任务（开关、下次时间、跑过几次、上次结果）", "risky": False, "fn": schedule_list, "args": ""},
    "schedule_del": {"desc": "删掉一个定时任务，参数 id（schedule_list 里的那个）", "risky": False, "fn": schedule_del, "args": "id"},
    "plugin_list": {"desc": "列出本地插件目录里加载到的自定义工具（plug__名字）和失败原因", "risky": False, "fn": plugin_list, "args": ""},
    "update_check": {"desc": "检查 GitHub 上有没有新版本，返回当前版本/最新版本/更新说明", "risky": False, "fn": update_check, "args": ""},
    "config_get": {"desc": "读软件配置：不传 key 返回全部公开配置与可用键；传 key（支持 a.b 嵌套）只读一项，密钥类字段自动打码", "risky": False, "fn": config_get, "args": "key"},
    "config_set": {"desc": "改软件配置并保存：key 支持 a.b 嵌套，value 会自动识别数字/布尔/JSON；改完会重载界面，校验失败会自动修正", "risky": True, "fn": config_set, "args": "key, value"},
    "config_reset": {"desc": "把一项软件配置恢复默认值，key 支持 a.b 嵌套", "risky": True, "fn": config_reset, "args": "key"},
    "app_info": {"desc": "看软件版本、是否打包运行、Python、系统、配置目录和数据目录", "risky": False, "fn": app_info, "args": ""},
    "app_action": {"desc": "操作软件界面：open_settings 打开设置（arg 可传 引擎/网页注入/行为/数据/环境）、open_env 打开环境、panel 切右栏页签（arg 步骤/计划/日志/记忆等）、plan_mode 开关计划模式、mode 切 solo/fleet、open_search/open_tutorial/open_components/open_web_test、open_data_dir/open_logs、refresh、toast、check_update", "risky": False, "fn": app_action, "args": "action, arg"},
    "python_versions": {"desc": "列出 python.org 当前可安装的 Python 正式版，参数 limit", "risky": False, "fn": python_versions, "args": "limit"},
    "python_list": {"desc": "检测本机已安装的 Python（版本、路径、来源），不需要软件自带 Python", "risky": False, "fn": python_list, "args": ""},
    "python_run": {"desc": "用指定 Python 版本运行一段代码或脚本：code 和 file 二选一，可带 args、cwd、timeout；不选版本用最新已装版本", "risky": True, "fn": python_run, "args": "code, file, args, version, cwd, timeout"},
    "python_install": {"desc": "一键静默安装指定 Python 正式版（Windows 用户级安装，不要求管理员）；version 可写 3.13 或 3.13.9，不填按最新稳定版", "risky": True, "fn": python_install, "args": "version"},
    "node_versions": {"desc": "列出 Node.js 当前可安装的 LTS 版本（含 win-x64/arm64 zip），参数 limit", "risky": False, "fn": node_versions, "args": "limit"},
    "node_list": {"desc": "检测本机已安装的 Node.js（版本、路径、来源），便携运行时不需要管理员", "risky": False, "fn": node_list, "args": ""},
    "node_run": {"desc": "用 Node.js 运行一段 JS 或脚本：code 和 file 二选一，可带 args、cwd、timeout；装好便携 Node 后 npm/npx 也可在命令里直接用", "risky": True, "fn": node_run, "args": "code, file, args, cwd, timeout"},
    "node_install": {"desc": "一键安装 Node.js LTS 便携运行时到数据目录（Windows，不要求管理员）；装好后自动加入当前软件 PATH，MCP 的 npx 可直接用；version 可写 22 或 22.20.0", "risky": True, "fn": node_install, "args": "version"},
    "git_versions": {"desc": "列出 Git for Windows 最新 MinGit 版本（装到数据目录的便携版），参数 limit", "risky": False, "fn": git_versions, "args": "limit"},
    "git_list": {"desc": "检测本机 Git 版本、路径与来源（便携版/系统/PATH）", "risky": False, "fn": git_list, "args": ""},
    "git_install": {"desc": "安装 Git for Windows MinGit 便携版到数据目录；version 可写 2.56.1.2，不填装最新；不需要管理员", "risky": True, "fn": git_install, "args": "version"},
    "go_versions": {"desc": "列出 Go 官方当前可安装的 Windows 版本（按本机架构选 zip），参数 limit", "risky": False, "fn": go_versions, "args": "limit"},
    "go_list": {"desc": "检测本机 Go 版本、路径与来源（便携版/系统/PATH）", "risky": False, "fn": go_list, "args": ""},
    "go_install": {"desc": "安装 Go 便携运行时到数据目录，不需要管理员；version 可写 1.27 或 1.27.5，不填装最新", "risky": True, "fn": go_install, "args": "version"},
    "java_versions": {"desc": "列出 Adoptium Temurin JDK 可安装的 Windows 版本（默认 21/17/25，含镜像回退），参数 limit", "risky": False, "fn": java_versions, "args": "limit"},
    "java_list": {"desc": "检测本机 Java/JDK 版本、路径与来源（便携版/系统/PATH）", "risky": False, "fn": java_list, "args": ""},
    "java_install": {"desc": "安装 Temurin JDK 便携运行时到数据目录，不需要管理员；version 可写 21、17、25 或完整版本，不填装 21", "risky": True, "fn": java_install, "args": "version"},
    "maven_versions": {"desc": "列出 Apache Maven 可安装的 Windows 版本，参数 limit", "risky": False, "fn": maven_versions, "args": "limit"},
    "maven_list": {"desc": "检测本机 Maven 版本、路径与来源（便携版/系统/PATH）", "risky": False, "fn": maven_list, "args": ""},
    "maven_install": {"desc": "安装 Maven 便携运行时到数据目录；需要 JDK，version 可写 3.10 或 3.10.3，不填装最新", "risky": True, "fn": maven_install, "args": "version"},
    "gradle_versions": {"desc": "列出 Gradle 稳定版可安装的 Windows 版本，参数 limit", "risky": False, "fn": gradle_versions, "args": "limit"},
    "gradle_list": {"desc": "检测本机 Gradle 版本、路径与来源（便携版/系统/PATH）", "risky": False, "fn": gradle_list, "args": ""},
    "gradle_install": {"desc": "安装 Gradle 便携运行时到数据目录；需要 JDK，version 可写 9 或 9.9.4，不填装最新", "risky": True, "fn": gradle_install, "args": "version"},
    "env_status": {"desc": "一次性汇总 Python / Node.js / Git / Go / Java 五项核心运行时，并单独列出 Maven / Gradle 构建工具的版本、路径和来源", "risky": False, "fn": env_status, "args": ""},
    "env_bootstrap": {"desc": "一键补齐缺失的 Python / Node.js / Git / Go / Java 运行时（只装缺的，已就绪的不动）；需要联网，安装包都走官方源与国内镜像回退", "risky": True, "fn": env_bootstrap, "args": ""},
    "deps_scan": {"desc": "扫描项目依赖文件（requirements.txt、package.json、go.mod、Cargo.toml、.sln、pom.xml、build.gradle、Gemfile、composer.json）并列出将执行的安装命令，不安装", "risky": False, "fn": deps_scan, "args": "path"},
    "deps_install": {"desc": "按 deps_scan 的计划安装项目依赖，逐条执行固定命令并汇总输出；缺失运行时会提示先装运行时；高风险，执行前确认", "risky": True, "fn": deps_install, "args": "path, timeout"},
    "component_list": {"desc": "查看按需组件状态（离线语音识别、Windows 中文 OCR、本地技能示例、便携 Git）", "risky": False, "fn": component_list, "args": ""},
    "component_install": {"desc": "安装按需组件，id 为 asr / ocr / skills / git；version 仅 Git 用，可指定 2.56.1.2；asr 约 240MB，git 约 50MB，ocr 会触发 Windows 管理员确认", "risky": True, "fn": component_install, "args": "id, version"},
    "component_remove": {"desc": "删除可在应用内删除的组件，id 为 asr（语音模型）或 git（便携运行时）", "risky": True, "fn": component_remove, "args": "id"},
    "image_read": {"desc": "读一张图片：尺寸 + 系统 OCR 文字（截图、照片里的字都能读），参数 path", "risky": False, "fn": image_read, "args": "path"},
    "checkpoint_list": {"desc": "列出自动文件检查点（只含 fs_write / fs_edit 改的文件与备份，shell 改的不含），参数 limit, session", "risky": False, "fn": checkpoint_list, "args": "limit, session"},
    "checkpoint_diff": {"desc": "预览某个检查点回滚后的差异（+ 是恢复后的内容，- 是会被移除的行），参数 id, path（可选，只预览一个文件）", "risky": False, "fn": checkpoint_diff, "args": "id, path"},
    "checkpoint_restore": {"desc": "把检查点里的文件回滚到改动前（会覆盖当前内容），参数 id, path（可选，只回滚这个文件，给相对/绝对路径或文件名）", "risky": True, "fn": checkpoint_restore, "args": "id, path"},
    "checkpoint_drop": {"desc": "删除一个检查点及其备份（不改动被记录的文件），参数 id", "risky": True, "fn": checkpoint_drop, "args": "id"},
    "skill_list": {"desc": "列出本地技能（名字、描述、脚本）", "risky": False, "fn": skill_list, "args": ""},
    "skill_read": {"desc": "读一个技能的全文（用法、步骤、脚本说明），参数 name", "risky": False, "fn": skill_read, "args": "name"},
    "skill_run": {"desc": "跑技能目录里的脚本，参数 name, script, args, timeout", "risky": True, "fn": skill_run, "args": "name, script, args"},
    "skill_new": {"desc": "新建/覆盖一个技能（写 SKILL.md，可带脚本），参数 name, description, body, script, script_body, overwrite", "risky": True, "fn": skill_new, "args": "name, description, body"},
    "skill_toggle": {"desc": "启用/停用一个技能（停用后不进提示词、不能跑），参数 name, on", "risky": False, "fn": skill_toggle, "args": "name, on"},
    "skill_del": {"desc": "删除一个技能及其目录，参数 name（不可恢复）", "risky": True, "fn": skill_del, "args": "name"},
    "rules_list": {"desc": "列权限规则（allow 免确认 / ask 每次问 / deny 禁止）", "risky": False, "fn": rules_list, "args": ""},
    "rules_add": {"desc": "加权限规则，参数 action, tool, pattern, note（pattern 支持通配与 re: 正则）", "risky": True, "fn": rules_add, "args": "action, tool, pattern"},
    "rules_del": {"desc": "删权限规则，参数 id", "risky": True, "fn": rules_del, "args": "id"},
    "rules_toggle": {"desc": "启用/停用一条权限规则，参数 id, on", "risky": True, "fn": rules_toggle, "args": "id, on"},
    "rules_test": {"desc": "试一条工具调用会命中哪条规则（不真的执行），参数 tool, args_json", "risky": False, "fn": rules_test, "args": "tool, args_json"},
    "hooks_list": {"desc": "列事件钩子（before_tool / after_tool / turn_end）", "risky": False, "fn": hooks_list, "args": ""},
    "hooks_add": {"desc": "加事件钩子，参数 event, match, cmd, timeout, async_；before_tool 退出码 2 可拦下调用，异步只支持 after_tool/turn_end", "risky": True, "fn": hooks_add, "args": "event, match, cmd, timeout, async_"},
    "hooks_del": {"desc": "删事件钩子，参数 id", "risky": True, "fn": hooks_del, "args": "id"},
    "hooks_toggle": {"desc": "启停事件钩子，参数 id, on", "risky": True, "fn": hooks_toggle, "args": "id, on"},
}


def grouped():
    return toolgroups.grouped(TOOLS.keys())


def tool_doc(cfg=None):
    rows = ["工具按用途分组，直接调用："]
    for group, names in grouped():
        rows.append("【%s】" % group)
        for n in names:
            m = TOOLS.get(n) or {}
            if m.get("special"):
                continue
            rows.append("- %s(%s)：%s" % (n, m.get("args"), m.get("desc")))
    rows.append("需要用户定方向时，直接调用（界面会弹窗）：")
    for n in ("ask_user", "ask_batch", "plan_set", "flow_run"):
        m = TOOLS.get(n) or {}
        rows.append("- %s(%s)：%s" % (n, m.get("args"), m.get("desc")))
    try:
        from . import questions as _questions
        rows.append(_questions.guide())
    except Exception:
        pass
    doc = capabilities.doc()
    if doc:
        rows.append("全局能力（直接调用，界面类会真去操作窗口）：")
        rows.append(doc)
    try:
        sk = skills.doc(cfg)
    except Exception:
        sk = ""
    if sk:
        rows.append(sk)
    if cfg is not None:
        try:
            from . import mcp as _mcp
            extra = _mcp.doc(cfg)
        except Exception:
            extra = ""
        try:
            from . import plugins as _plugins
            plug = _plugins.doc(cfg)
        except Exception:
            plug = ""
        if plug:
            rows.append("本地插件工具（直接调用，plug__ 开头）：")
            rows.append(plug)
        if extra:
            rows.append("外接 MCP 工具（已连上，直接调用）：")
            rows.append(extra)
        elif _mcp_names(cfg):
            rows.append("外接 MCP 服务：%s（先 mcp_tools(server) 看工具，再按 mcp__服务__工具 调用）" % "、".join(_mcp_names(cfg)))
    return "\n".join(rows)


def _mcp_names(cfg):
    try:
        from . import mcp as _mcp
        return [str(x.get("name")) for x in _mcp.specs(cfg)]
    except Exception:
        return []


def meta_of(name, cfg=None):
    meta = TOOLS.get(name)
    if meta:
        return meta
    if str(name).startswith("mcp__"):
        return {"desc": "MCP 外部工具", "risky": False, "fn": None, "args": "", "mcp": True}
    if capabilities.has(name):
        c = capabilities.get(name)
        return {"desc": c.get("desc") or "全局能力", "risky": bool(c.get("risky")), "fn": None, "args": c.get("args") or "", "special": True, "cap": True}
    if str(name).startswith("plug__"):
        try:
            from . import plugins as _plugins
            it = _plugins.find(name, cfg)
        except Exception:
            it = None
        if it is not None:
            return {"desc": it.get("desc") or "本地插件", "risky": bool(it.get("risky")), "fn": None, "args": it.get("args") or "", "plugin": True}
        return {"desc": "本地插件（还没加载，先 plugin_list 或重新加载）", "risky": False, "fn": None, "args": "", "plugin": True}
    return None


def run(name, args, allow_shell=True, allow_write=True, cfg=None):
    if str(name).startswith("mcp__"):
        from . import mcp as _mcp
        ok, text = _mcp.call(name, args, cfg)
        return {"ok": ok, "text": text}
    if str(name).startswith("plug__"):
        from . import plugins as _plugins
        return _plugins.call(name, args, cfg)
    if capabilities.has(name):
        return capabilities.run(name, args, {"cfg": cfg, "owner": "tool"})
    meta = TOOLS.get(name)
    if not meta:
        return {"ok": False, "text": "没有这个工具：%s" % name}
    if meta.get("special"):
        return {"ok": False, "text": "%s 需要界面配合，不能在工具层直接执行" % name}
    if name in ("sh_run", "term_start", "term_send") and not allow_shell:
        return {"ok": False, "text": "设置里关掉了命令执行"}
    if name == "fs_write" and not allow_write:
        return {"ok": False, "text": "设置里关掉了文件写入"}
    fn = meta["fn"]
    kwargs = dict(args or {})
    dropped = []
    try:
        params = inspect.signature(fn).parameters
        if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
            for k in list(kwargs.keys()):
                if k not in params:
                    dropped.append(k)
                    kwargs.pop(k)
        if cfg is not None and "cfg" in params:
            kwargs["cfg"] = cfg
    except Exception:
        params = {}
    try:
        note = ("（已忽略多余参数：%s）\n" % ",".join(dropped)) if dropped else ""
        out = fn(**kwargs)
        if note and isinstance(out, dict) and out.get("text"):
            out = dict(out)
            out["text"] = note + out["text"]
        return out
    except TypeError as e:
        return {"ok": False, "text": "参数不对（%s）：%s" % (e, json.dumps(kwargs, ensure_ascii=False)[:300])}
    except Exception as e:
        return {"ok": False, "text": "工具异常：" + short_err(e)}
