import importlib.util
import inspect
import os
import re
import threading
import time

from .config import ROOT
from .logs import LOG

NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,30}$")
PREFIX = "plug__"
MAX_TEXT = 20000
LOCK = threading.RLock()
CACHE = {"sig": None, "items": [], "errors": []}

README = """# 蜥蜴AI Agent 插件目录

每个 .py 文件就是一个工具，保存后在软件「扩展」页点「重新加载」即可生效，也可让 AI 调 plugin_list 看当前状态。

文件最小写法：

```python
NAME = "dice"
DESC = "掷一个骰子，参数 sides=6"
ARGS = "sides"
TIMEOUT = 15

def run(sides=6):
    import random
    n = random.randint(1, max(2, int(sides)))
    return "掷到 %d" % n
```

约定：

- NAME：小写字母开头，只能小写字母/数字/下划线，2~31 位，不能和内置工具重名；调用的名字是 plug__NAME
- DESC：一句话说明，会出现在 AI 的工具清单里
- ARGS：参数字符串（"path, n"），或 dict：{"path": {"desc": "文件路径", "required": True}}
- RISKY：True 表示会改系统/文件，需要用户确认
- TIMEOUT：秒，默认 20，最大 300
- run(...)：返回字符串，或 {"ok": True, "text": "..."}；参数名和 ARGS 对应；需要读配置就加 cfg=None 形参

插件是你自己的本地代码，和软件同权限运行，只放可信的脚本。
"""

EXAMPLE = '''NAME = "dice"
DESC = "掷骰子，参数 sides（面数，默认 6）"
ARGS = "sides"
TIMEOUT = 10


def run(sides=6):
    import random
    try:
        n = max(2, min(1000, int(sides)))
    except Exception:
        n = 6
    return {"ok": True, "text": "掷到 %d 点（%d 面）" % (random.randint(1, n), n)}
'''


def dir_path(cfg=None):
    custom = ""
    if cfg is not None:
        try:
            custom = str((cfg.get("plugins") or {}).get("dir") or "").strip()
        except Exception:
            custom = ""
    p = os.path.expanduser(custom) if custom else os.path.join(ROOT, "plugins")
    try:
        os.makedirs(p, exist_ok=True)
        rp = os.path.join(p, "README.md")
        if not os.path.exists(rp):
            with open(rp, "w", encoding="utf-8") as f:
                f.write(README)
    except Exception:
        pass
    return p


def install_example(cfg=None):
    p = os.path.join(dir_path(cfg), "example_dice.py")
    if os.path.exists(p):
        return p, False
    try:
        with open(p, "w", encoding="utf-8") as f:
            f.write(EXAMPLE)
        return p, True
    except Exception as e:
        return str(e), False


def _signature(d):
    sig = [os.path.abspath(d)]
    try:
        for name in sorted(os.listdir(d)):
            if not name.endswith(".py") or name.startswith("_"):
                continue
            p = os.path.join(d, name)
            try:
                st = os.stat(p)
            except Exception:
                continue
            sig.append((name, int(st.st_mtime), st.st_size))
    except Exception:
        pass
    return tuple(sig)


def _args_text(args):
    if isinstance(args, str):
        return args.strip()
    if isinstance(args, dict):
        parts = []
        for k, v in args.items():
            if isinstance(v, dict):
                tag = "" if v.get("required", True) else "?"
                parts.append("%s%s" % (k, tag))
            else:
                parts.append(str(k))
        return ", ".join(parts)
    if isinstance(args, (list, tuple)):
        return ", ".join(str(x) for x in args)
    return ""


def _import(path, stem):
    mod_name = "lizard_plugin_" + re.sub(r"\W", "_", stem)
    spec = importlib.util.spec_from_file_location(mod_name, path)
    if spec is None or spec.loader is None:
        raise RuntimeError("没法载入")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def load_all(cfg=None, force=False):
    d = dir_path(cfg)
    sig = _signature(d)
    with LOCK:
        if not force and CACHE["sig"] == sig:
            return list(CACHE["items"])
        items = []
        errors = []
        seen = set()
        for name in sorted(os.listdir(d)):
            if not name.endswith(".py") or name.startswith("_"):
                continue
            path = os.path.join(d, name)
            stem = name[:-3]
            try:
                mod = _import(path, stem)
            except Exception as e:
                errors.append({"path": path, "name": stem, "err": "载入失败：%s" % str(e)[:200]})
                continue
            pname = str(getattr(mod, "NAME", "") or stem).strip()
            if not NAME_RE.match(pname):
                errors.append({"path": path, "name": stem, "err": "NAME 不合法（小写字母开头，字母数字下划线 2~31 位）"})
                continue
            if pname in seen:
                errors.append({"path": path, "name": pname, "err": "NAME 重复"})
                continue
            fn = getattr(mod, "run", None)
            if not callable(fn):
                errors.append({"path": path, "name": pname, "err": "没有可调用的 run(...)"})
                continue
            try:
                tmo = float(getattr(mod, "TIMEOUT", 20) or 20)
            except Exception:
                tmo = 20.0
            tmo = max(1.0, min(300.0, tmo))
            desc = str(getattr(mod, "DESC", "") or "（没写说明）").strip()[:200]
            seen.add(pname)
            items.append({"name": pname, "key": PREFIX + pname, "desc": desc, "args": _args_text(getattr(mod, "ARGS", "")), "risky": bool(getattr(mod, "RISKY", False)), "timeout": tmo, "path": path, "fn": fn, "ok": True, "err": ""})
        for e in errors:
            items.append({"name": e["name"], "key": "", "desc": "（载入失败）", "args": "", "risky": False, "timeout": 0, "path": e["path"], "fn": None, "ok": False, "err": e["err"]})
        CACHE["sig"] = sig
        CACHE["items"] = items
        CACHE["errors"] = errors
        return list(items)


def reload(cfg=None):
    with LOCK:
        CACHE["sig"] = None
    items = load_all(cfg, force=True)
    good = [x for x in items if x.get("ok")]
    bad = [x for x in items if not x.get("ok")]
    LOG.info("plugins", "插件重载：可用 %d，失败 %d" % (len(good), len(bad)))
    return {"ok": True, "items": items, "good": len(good), "bad": len(bad), "text": "插件：可用 %d 个%s" % (len(good), ("，%d 个有问题" % len(bad)) if bad else "")}


def registry(cfg=None):
    out = {}
    for it in load_all(cfg):
        if it.get("ok"):
            out[it["key"]] = it
    return out


def find(name, cfg=None):
    return registry(cfg).get(name)


def call(key, args, cfg=None):
    item = find(key, cfg)
    if item is None:
        return {"ok": False, "text": "没有这个插件工具：%s（先在「扩展」页重新加载）" % key}
    fn = item["fn"]
    kwargs = dict(args or {})
    try:
        params = inspect.signature(fn).parameters
        has_kw = any(p.kind == p.VAR_KEYWORD for p in params.values())
        if "cfg" in params:
            kwargs["cfg"] = cfg
        else:
            kwargs.pop("cfg", None)
        if not has_kw:
            for k in list(kwargs.keys()):
                if k not in params:
                    kwargs.pop(k, None)
    except Exception:
        params = {}
    box = {"out": None, "err": None}
    done = threading.Event()

    def go():
        try:
            box["out"] = fn(**kwargs)
        except Exception as e:
            box["err"] = e
        finally:
            done.set()

    th = threading.Thread(target=go, daemon=True)
    th.name = "plugin-" + item["name"]
    th.start()
    if not done.wait(item["timeout"]):
        LOG.warn("plugins", "插件 %s 超时 %.0fs" % (item["name"], item["timeout"]))
        return {"ok": False, "text": "插件 %s 跑了 %.0f 秒还没结束，已放弃（可在插件里调 TIMEOUT）" % (item["name"], item["timeout"])}
    if box["err"] is not None:
        return {"ok": False, "text": "插件 %s 出错：%s" % (item["name"], str(box["err"])[:600])}
    out = box["out"]
    if isinstance(out, dict):
        text = str(out.get("text") if out.get("text") is not None else out)
        return {"ok": bool(out.get("ok", True)), "text": text[:MAX_TEXT]}
    if out is None:
        return {"ok": True, "text": "（插件没有返回内容）"}
    return {"ok": True, "text": str(out)[:MAX_TEXT]}


def doc(cfg=None):
    rows = []
    for it in load_all(cfg):
        if it.get("ok"):
            rows.append("- %s(%s)：%s" % (it["key"], it.get("args") or "", it["desc"]))
    return "\n".join(rows)


def listing(cfg=None):
    items = load_all(cfg)
    if not items:
        return "插件目录：%s\n还没有插件。放一个 .py 进去（格式见插件目录里的 README.md），点重新加载即可给 AI 用。" % dir_path(cfg)
    lines = ["插件目录：%s" % dir_path(cfg)]
    for it in items:
        if it.get("ok"):
            lines.append("- %s　%s　参数：%s　超时 %ss" % (it["key"], it["desc"], it.get("args") or "无", int(it.get("timeout") or 0)))
        else:
            lines.append("- %s（失败）　%s" % (it.get("name"), it.get("err")))
    return "\n".join(lines)


def stats(cfg=None):
    items = load_all(cfg)
    return {"total": len(items), "good": len([x for x in items if x.get("ok")]), "bad": len([x for x in items if not x.get("ok")]), "dir": dir_path(cfg)}
