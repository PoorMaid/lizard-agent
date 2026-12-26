import os
import re
import shlex
import shutil
import subprocess
import sys
import time

from .config import ROOT
from .logs import LOG

EXEC_EXT = (".py", ".ps1", ".sh", ".bat", ".cmd")
MAX_BODY = 16000
MAX_DOC = 40

SAMPLE_SKILL = """---
name: 文件体检
description: 统计一个目录里的文件数量、体积和最大的几个文件，给出一句话结论
---

# 文件体检

用户问「这个目录多大 / 什么最占地方」时用。

## 怎么跑

skill_run(name="文件体检", script="check.py", args="<目录>")

不给目录就查当前工作目录。脚本只读，不改任何文件。

## 输出怎么讲

先给总大小和文件数，再点出最大的 5 个文件；超过 1GB 提醒用户清理。
"""

SAMPLE_SCRIPT = """import os
import sys

root = sys.argv[1] if len(sys.argv) > 1 else "."
rows = []
total = 0
for base, dirs, files in os.walk(root):
    for name in files:
        p = os.path.join(base, name)
        try:
            size = os.path.getsize(p)
        except OSError:
            continue
        total += size
        rows.append((size, p))
rows.sort(reverse=True)
print("目录：%s" % os.path.abspath(root))
print("文件数：%d" % len(rows))
print("总大小：%.2f MB" % (total / 1048576.0))
print("最大的 5 个：")
for size, p in rows[:5]:
    print("  %.2f MB  %s" % (size / 1048576.0, p))
"""


def _cfg_dict(cfg, key, default=None):
    if cfg is None:
        return default if default is not None else {}
    try:
        v = cfg.get(key)
    except Exception:
        v = None
    if isinstance(v, dict):
        return v
    return default if default is not None else {}


def root(cfg=None):
    custom = (_cfg_dict(cfg, "skills").get("dir") or "").strip()
    custom = os.path.expandvars(os.path.expanduser(custom)) if custom else ""
    d = custom or os.path.join(ROOT, "skills")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


def _split(text):
    text = (text or "").replace("\r\n", "\n")
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    head = text[3:end].strip("\n")
    body = text[end + 4:].lstrip("\n")
    meta = {}
    for line in head.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        meta[k.strip().lower()] = v.strip().strip('"').strip("'")
    return meta, body


def _script_names(folder):
    out = []
    try:
        for name in sorted(os.listdir(folder)):
            if os.path.splitext(name)[1].lower() in EXEC_EXT and os.path.isfile(os.path.join(folder, name)):
                out.append(name)
    except Exception:
        pass
    return out


def _item(folder, folder_name):
    path = os.path.join(folder, "SKILL.md")
    meta = {}
    body = ""
    err = ""
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            meta, body = _split(f.read())
    except Exception as e:
        err = "读不到 SKILL.md（%s）" % str(e)[:80]
    name = (meta.get("name") or folder_name).strip()
    desc = (meta.get("description") or "").strip().replace("\n", " ")
    if not desc:
        for line in body.splitlines():
            line = line.strip()
            if line and not line.startswith("#"):
                desc = line[:120]
                break
    return {"id": folder_name, "name": name, "desc": desc or "（没写描述）", "path": path, "dir": folder, "meta": meta, "body": body, "scripts": _script_names(folder), "err": err, "mtime": _mtime(path)}


def _mtime(path):
    try:
        return int(os.path.getmtime(path))
    except Exception:
        return 0


def ensure_example(cfg=None, force=False):
    base = root(cfg)
    if not force:
        try:
            if os.listdir(base):
                return ""
        except Exception:
            return ""
    folder = os.path.join(base, "示例-文件体检")
    if os.path.exists(os.path.join(folder, "SKILL.md")) and force:
        return folder
    try:
        os.makedirs(folder, exist_ok=True)
        with open(os.path.join(folder, "SKILL.md"), "w", encoding="utf-8") as f:
            f.write(SAMPLE_SKILL)
        with open(os.path.join(folder, "check.py"), "w", encoding="utf-8") as f:
            f.write(SAMPLE_SCRIPT)
    except Exception as e:
        LOG.warn("skills", "写示例技能失败：%s" % e)
        return ""
    return folder


def list_skills(cfg=None, force=False):
    ensure_example(cfg)
    base = root(cfg)
    out = []
    try:
        names = sorted(os.listdir(base))
    except Exception:
        names = []
    for name in names:
        folder = os.path.join(base, name)
        if not os.path.isdir(folder):
            continue
        path = os.path.join(folder, "SKILL.md")
        if not os.path.isfile(path):
            continue
        out.append(_item(folder, name))
    out.sort(key=lambda x: x["name"].lower())
    return out


def find(name, cfg=None):
    name = (name or "").strip()
    if not name:
        return None
    for it in list_skills(cfg):
        if name in (it["name"], it["id"]):
            return it
    low = name.lower()
    for it in list_skills(cfg):
        if low in (it["name"].lower(), it["id"].lower()):
            return it
    return None


def doc(cfg=None):
    items = list_skills(cfg)
    if not items:
        return ""
    lines = ["本地技能（先 skill_read 名称看全文与脚本用法；skill_run 名称 脚本 参数 执行；skill_new 可以教它新技能）："]
    for it in items[:MAX_DOC]:
        extra = ("　脚本：" + "、".join(it["scripts"])) if it["scripts"] else ""
        lines.append("- %s：%s%s" % (it["name"], it["desc"][:140], extra))
    if len(items) > MAX_DOC:
        lines.append("- …（还有 %d 个，用 skill_list 看全部）" % (len(items) - MAX_DOC))
    return "\n".join(lines)


def read(name, cfg=None):
    it = find(name, cfg)
    if it is None:
        names = "、".join(x["name"] for x in list_skills(cfg)[:20]) or "（还没有技能）"
        return {"ok": False, "text": "没有这个技能：%s。现有：%s" % (name, names)}
    if it["err"]:
        return {"ok": False, "text": it["err"]}
    body = it["body"][:MAX_BODY]
    head = "【技能】%s\n目录：%s\n脚本：%s\n\n" % (it["name"], it["dir"], "、".join(it["scripts"]) or "（无）")
    return {"ok": True, "text": head + (body or "（正文为空）")}


def python_cmd():
    env = (os.environ.get("LIZARD_PYTHON") or "").strip()
    if env:
        return [env]
    if getattr(sys, "frozen", False):
        for name in ("python", "python3"):
            found = shutil.which(name)
            if found:
                return [found]
        found = shutil.which("py")
        if found:
            return [found, "-3"]
        return None
    return [sys.executable]


def _cmd_for(path):
    ext = os.path.splitext(path)[1].lower()
    if ext == ".py":
        py = python_cmd()
        return (py + [path]) if py else None
    if ext == ".ps1":
        return ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", path]
    if ext == ".sh":
        return ["bash", path]
    if ext in (".bat", ".cmd"):
        return ["cmd", "/c", path]
    return None


def run(name, script="", args="", timeout=60, cfg=None):
    it = find(name, cfg)
    if it is None:
        return {"ok": False, "text": "没有这个技能：%s（skill_list 看全部）" % name}
    script = (script or "").strip()
    if not script:
        if len(it["scripts"]) == 1:
            script = it["scripts"][0]
        elif not it["scripts"]:
            return {"ok": False, "text": "技能「%s」没有可执行脚本。用 skill_read 看正文，或按正文里的步骤做。" % it["name"]}
        else:
            return {"ok": False, "text": "技能「%s」有多个脚本，要指定一个：%s" % (it["name"], "、".join(it["scripts"]))}
    if os.path.basename(script) != script:
        return {"ok": False, "text": "脚本名只能是技能目录里的文件名，不能带路径：%s" % script}
    path = os.path.join(it["dir"], script)
    real = os.path.realpath(path)
    base = os.path.realpath(it["dir"])
    try:
        inside = os.path.commonpath([real, base]) == base
    except Exception:
        inside = False
    if not inside:
        return {"ok": False, "text": "脚本不在技能目录里：%s" % script}
    if not os.path.isfile(path):
        return {"ok": False, "text": "没有这个脚本：%s（可用：%s）" % (script, "、".join(it["scripts"]) or "无")}
    cmd = _cmd_for(path)
    if not cmd:
        return {"ok": False, "text": "这个脚本跑不了：%s（系统里找不到 Python，可设环境变量 LIZARD_PYTHON 指向 python.exe）" % script}
    try:
        extra = shlex.split(args or "")
    except Exception:
        extra = (args or "").split()
    try:
        timeout = max(5, min(300, int(timeout or 60)))
    except Exception:
        timeout = 60
    env = dict(os.environ)
    env["PYTHONIOENCODING"] = "utf-8"
    env["LIZARD_SKILL"] = it["name"]
    env["LIZARD_SKILL_DIR"] = it["dir"]
    try:
        p = subprocess.run(cmd + extra, cwd=it["dir"], capture_output=True, timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return {"ok": False, "text": "技能脚本超时（%ds）：%s" % (timeout, script)}
    except Exception as e:
        return {"ok": False, "text": "技能脚本起不来：%s" % str(e)[:300]}
    out = (p.stdout or b"").decode("utf-8", "replace").strip()
    err = (p.stderr or b"").decode("utf-8", "replace").strip()
    text = out
    if err:
        text = (text + "\n[stderr]\n" + err).strip()
    if len(text) > 12000:
        text = text[:12000] + "\n…（后面省略 %d 字）" % (len(text) - 12000)
    return {"ok": p.returncode == 0, "text": "技能 %s / %s 退出码 %d\n%s" % (it["name"], script, p.returncode, text or "（没有输出）")}


def _safe_folder(name):
    name = re.sub(r"[\\/:*?\"<>|\s]+", "-", (name or "").strip())
    name = name.strip(".-")[:40]
    return name or ("技能-" + time.strftime("%H%M%S"))


def save(name, description="", body="", script="", script_body="", cfg=None, overwrite=False):
    name = (name or "").strip()
    if not name:
        return {"ok": False, "text": "要 name 参数（技能名）"}
    base = root(cfg)
    folder_name = _safe_folder(name)
    folder = os.path.join(base, folder_name)
    path = os.path.join(folder, "SKILL.md")
    if os.path.exists(path) and not overwrite:
        return {"ok": False, "text": "技能「%s」已经有了；要重写就带 overwrite=true" % folder_name}
    try:
        os.makedirs(folder, exist_ok=True)
        text = "---\nname: %s\ndescription: %s\n---\n\n%s\n" % (name, description.strip().replace("\n", " "), (body or "").strip())
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        if script and script_body:
            sname = os.path.basename(script)
            if os.path.splitext(sname)[1].lower() not in EXEC_EXT:
                return {"ok": False, "text": "脚本后缀要 .py/.ps1/.sh/.bat/.cmd"}
            with open(os.path.join(folder, sname), "w", encoding="utf-8") as f:
                f.write(script_body)
    except Exception as e:
        return {"ok": False, "text": "写技能失败：%s" % str(e)[:300]}
    LOG.info("skills", "技能已保存：%s" % folder)
    return {"ok": True, "text": "技能已保存：%s\n目录：%s\n用 skill_read 或 skill_run 试一下。" % (name, folder)}


def brief(cfg=None):
    items = list_skills(cfg)
    return {"ok": True, "text": "本地技能 %d 个：\n%s" % (len(items), "\n".join("- %s：%s" % (i["name"], i["desc"][:100]) for i in items) if items else "（还没有技能，skill_new 可以教它一个）")}

