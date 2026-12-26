import fnmatch
import inspect
import json
import os
import re
import subprocess
import sys
import time

import requests

from . import diff, screen
from .config import ROOT
from .logs import LOG
from .memory import MEM
from .providers import UA, short_err

IS_WIN = os.name == "nt"


def _shell_cmd(cmd):
    if IS_WIN:
        return ["powershell", "-NoProfile", "-Command", cmd]
    return ["/bin/sh", "-lc", cmd]


def _clip_get():
    try:
        r = subprocess.run(_shell_cmd("Get-Clipboard -Raw") if IS_WIN else ["xclip", "-selection", "clipboard", "-o"], capture_output=True, timeout=20)
        return (r.stdout or b"").decode("utf-8", errors="ignore").strip()
    except Exception as e:
        return "读取剪贴板失败：" + short_err(e)


def _clip_set(text):
    try:
        if IS_WIN:
            p = subprocess.run(_shell_cmd("$input | Set-Clipboard"), input=(text or "").encode("utf-8"), capture_output=True, timeout=20)
        else:
            p = subprocess.run(["xclip", "-selection", "clipboard"], input=(text or "").encode("utf-8"), capture_output=True, timeout=20)
        return p.returncode == 0
    except Exception:
        return False


def _fmt_size(n):
    for unit in ("B", "KB", "MB", "GB"):
        if n < 1024 or unit == "GB":
            return "%.1f%s" % (n, unit)
        n /= 1024.0


def fs_list(path="."):
    p = os.path.expandvars(os.path.expanduser(path or "."))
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
    p = os.path.expandvars(os.path.expanduser(path or ""))
    if not os.path.isfile(p):
        return {"ok": False, "text": "文件不存在：%s" % p}
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            lines = f.readlines()
    except Exception as e:
        return {"ok": False, "text": "读取失败：" + short_err(e)}
    offset = max(0, int(offset or 0))
    limit = max(1, min(2000, int(limit or 200)))
    chunk = lines[offset:offset + limit]
    body = "".join("%5d| %s" % (i + offset + 1, ln.rstrip("\n")[:400] + "\n") for i, ln in enumerate(chunk))
    if offset + limit < len(lines):
        tail = "\n[cursor %d/%d 行，下一段用 offset=%d]" % (offset + limit, len(lines), offset + limit)
    else:
        tail = "\n[已到末尾，共 %d 行]" % len(lines)
    return {"ok": True, "text": "文件 %s（%d 行）\n%s%s" % (p, len(lines), body, tail)}


def fs_write(path, content, mode="append"):
    p = os.path.expandvars(os.path.expanduser(path or ""))
    d = os.path.dirname(p)
    if d and not os.path.isdir(d):
        try:
            os.makedirs(d, exist_ok=True)
        except Exception as e:
            return {"ok": False, "text": "建目录失败：" + short_err(e)}
    try:
        with open(p, "w" if mode == "overwrite" else "a", encoding="utf-8") as f:
            f.write(content or "")
        return {"ok": True, "text": "%s %s（%d 字符）" % ("已覆盖" if mode == "overwrite" else "已追加", p, len(content or ""))}
    except Exception as e:
        return {"ok": False, "text": "写入失败：" + short_err(e)}


def fs_search(root, pattern, glob="*", max_hits=60):
    r = os.path.expandvars(os.path.expanduser(root or "."))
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
                with open(full, "r", encoding="utf-8", errors="ignore") as f:
                    for i, line in enumerate(f, 1):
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
    cwd = os.path.expandvars(os.path.expanduser(cwd or "")) or None
    t0 = time.time()
    try:
        p = subprocess.run(_shell_cmd(command), cwd=cwd, capture_output=True, timeout=max(5, int(timeout or 90)))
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
    if not url.startswith("http"):
        url = "https://" + url
    try:
        r = requests.get(url, headers={"User-Agent": UA}, timeout=(15, 60))
        body = r.text or ""
        body = re.sub(r"(?is)<script.*?</script>|<style.*?</style>", " ", body)
        body = re.sub(r"(?s)<[^>]+>", " ", body)
        body = re.sub(r"\s+", " ", body).strip()
        return {"ok": r.status_code == 200, "text": "HTTP %s %s\n%s" % (r.status_code, url, body[:max_chars])}
    except Exception as e:
        return {"ok": False, "text": "抓取失败：" + short_err(e)}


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


def sys_info():
    import platform
    info = {"os": platform.platform(), "python": platform.python_version(), "cwd": os.getcwd(), "appdata": ROOT}
    st = screen.ocr_status()
    info["ocr"] = st["note"]
    info["screen"] = "%dx%d" % screen.screen_size()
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
    p = os.path.expandvars(os.path.expanduser(path or ""))
    if not p:
        return {"ok": False, "text": "要给目录路径"}
    try:
        os.makedirs(p, exist_ok=True)
        return {"ok": True, "text": "已创建目录：%s" % p}
    except Exception as e:
        return {"ok": False, "text": "建目录失败：" + short_err(e)}


def doc_read(path, max_chars=20000):
    p = os.path.expandvars(os.path.expanduser(path or ""))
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
    p = os.path.expandvars(os.path.expanduser(path or ""))
    if not os.path.isfile(p):
        return {"ok": False, "text": "文件不存在：%s" % p}
    old = old if old is not None else ""
    new = new if new is not None else ""
    if not old:
        return {"ok": False, "text": "要给出 old（被替换的原文），否则请用 fs_write"}
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as f:
            text = f.read()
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
    try:
        with open(p, "w", encoding="utf-8") as f:
            f.write(replaced)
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


TOOLS = {
    "fs_list": {"desc": "列出目录内容，参数 path", "risky": False, "fn": fs_list, "args": "path"},
    "fs_read": {"desc": "分段读文件，参数 path, offset(0开始), limit(行数)", "risky": False, "fn": fs_read, "args": "path, offset, limit"},
    "fs_write": {"desc": "写文件，参数 path, content, mode(append|overwrite)", "risky": True, "fn": fs_write, "args": "path, content, mode"},
    "fs_edit": {"desc": "精确替换文件里的一段原文（比整篇重写安全），参数 path, old, new, count=1", "risky": True, "fn": fs_edit, "args": "path, old, new, count"},
    "fs_search": {"desc": "按正则搜目录文本，参数 root, pattern, glob", "risky": False, "fn": fs_search, "args": "root, pattern, glob"},
    "fs_mkdir": {"desc": "新建目录（含多级），参数 path", "risky": False, "fn": fs_mkdir, "args": "path"},
    "doc_read": {"desc": "读 Word(.docx) 或 PDF 的正文，参数 path, max_chars", "risky": False, "fn": doc_read, "args": "path, max_chars"},
    "sh_run": {"desc": "执行系统命令，参数 command, cwd, timeout", "risky": True, "fn": sh_run, "args": "command, cwd, timeout"},
    "clip_get": {"desc": "读剪贴板", "risky": False, "fn": lambda: {"ok": True, "text": _clip_get()}, "args": ""},
    "clip_set": {"desc": "写剪贴板，参数 text", "risky": False, "fn": lambda text="": {"ok": _clip_set(text), "text": "已写入剪贴板"}, "args": "text"},
    "screen_read": {"desc": "截屏并 OCR 读屏上文字，参数 mode(text|image), region([x,y,w,h])", "risky": False, "fn": screen_read, "args": "mode, region"},
    "web_get": {"desc": "抓网页正文，参数 url, max_chars", "risky": False, "fn": web_get, "args": "url, max_chars"},
    "app_open": {"desc": "打开文件/程序/网址，参数 target", "risky": True, "fn": app_open, "args": "target"},
    "log_tail": {"desc": "看运行日志，参数 n", "risky": False, "fn": log_tail, "args": "n"},
    "sys_info": {"desc": "看本机与软件环境", "risky": False, "fn": sys_info, "args": ""},
    "memory_add": {"desc": "写一条长期记忆，参数 text, tags", "risky": False, "fn": lambda text="", tags=None: {"ok": True, "text": "已记住：" + (MEM.add(text, tags, "agent") or {}).get("text", "")}, "args": "text, tags"},
    "memory_search": {"desc": "检索长期记忆，参数 query", "risky": False, "fn": lambda query="": {"ok": True, "text": MEM.render(query, 8) or "（没有相关记忆）"}, "args": "query"},
    "voice_say": {"desc": "把文字念出来（本地扬声器），参数 text, voice, rate", "risky": False, "fn": voice_say, "args": "text, voice, rate"},
    "voice_gen": {"desc": "生成语音音频文件 mp3，参数 text, voice, rate, name", "risky": False, "fn": voice_gen, "args": "text, voice, rate, name"},
    "img_gen": {"desc": "按文字描述生成图片并保存，参数 prompt, width, height, name", "risky": False, "fn": img_gen, "args": "prompt, width, height, name"},
    "asr_file": {"desc": "把音频文件转成文字，参数 path（mp3/wav）", "risky": False, "fn": asr_file, "args": "path"},
    "ask_user": {"desc": "弹出选择题问用户（自己写标题和选项文字），参数 title, questions[{question, options[{label, desc}], multi}]", "risky": False, "fn": None, "special": True, "args": "title, questions"},
    "plan_set": {"desc": "写/更新任务清单，参数 items[{text, status: pending|doing|done|blocked}]，整份覆盖", "risky": False, "fn": None, "special": True, "args": "items"},
    "second_opinion": {"desc": "问另一个 AI 引擎要第二意见，参数 question, engine(可选)", "risky": False, "fn": second_opinion, "args": "question, engine"},
}


def tool_doc():
    return "\n".join("- %s(%s)：%s" % (n, m["args"], m["desc"]) for n, m in TOOLS.items())


def run(name, args, allow_shell=True, allow_write=True, cfg=None):
    meta = TOOLS.get(name)
    if not meta:
        return {"ok": False, "text": "没有这个工具：%s" % name}
    if meta.get("special"):
        return {"ok": False, "text": "%s 需要界面配合，不能在工具层直接执行" % name}
    if name == "sh_run" and not allow_shell:
        return {"ok": False, "text": "设置里关掉了命令执行"}
    if name == "fs_write" and not allow_write:
        return {"ok": False, "text": "设置里关掉了文件写入"}
    fn = meta["fn"]
    kwargs = dict(args or {})
    if name == "second_opinion":
        kwargs["cfg"] = cfg
    dropped = []
    try:
        params = inspect.signature(fn).parameters
        if not any(p.kind == p.VAR_KEYWORD for p in params.values()):
            for k in list(kwargs.keys()):
                if k not in params:
                    dropped.append(k)
                    kwargs.pop(k)
    except Exception:
        params = {}
    try:
        note = ("（已忽略多余参数：%s）\n" % ",".join(dropped)) if dropped else ""
        if name in ("fs_list", "fs_read", "fs_write", "fs_edit", "fs_search", "fs_mkdir", "doc_read", "sh_run", "web_get", "app_open", "log_tail", "memory_add", "memory_search", "clip_set", "screen_read", "voice_say", "voice_gen", "asr_file", "img_gen", "second_opinion"):
            out = fn(**kwargs)
            if note and isinstance(out, dict) and out.get("text"):
                out = dict(out)
                out["text"] = note + out["text"]
            return out
        return fn()
    except TypeError as e:
        return {"ok": False, "text": "参数不对（%s）：%s" % (e, json.dumps(kwargs, ensure_ascii=False)[:300])}
    except Exception as e:
        return {"ok": False, "text": "工具异常：" + short_err(e)}
