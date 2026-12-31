import copy
import json
import os
import platform
import sys

from . import buildtools, components, gitenv, goenv, javaenv, nodeenv, pythonenv
from .config import CFG_PATH, DEFAULTS, LOG_DIR, ROOT
from .logs import LOG

SECRET_WORDS = ("key", "cookie", "token", "secret", "password", "authorization", "auth")
UI_HOOK = None


def bind_ui(fn):
    global UI_HOOK
    UI_HOOK = fn


def _notify(action, arg=""):
    if not UI_HOOK:
        return False
    try:
        UI_HOOK(action, arg)
        return True
    except Exception as e:
        LOG.warn("appcontrol", "界面动作失败：%s" % e)
        return False


def _secret_path(key):
    parts = [p for p in str(key or "").lower().replace("-", "_").split(".") if p]
    return any(any(w in p for w in SECRET_WORDS) for p in parts)


def _redact(value, key=""):
    if _secret_path(key):
        return "***"
    if isinstance(value, dict):
        return {k: _redact(v, key + "." + str(k) if key else str(k)) for k, v in value.items()}
    if isinstance(value, list):
        return [_redact(v, key) for v in value]
    return value


def _split(key):
    return [p for p in str(key or "").strip().replace("/", ".").split(".") if p]


def _get_value(data, key):
    cur = data
    for part in _split(key):
        if not isinstance(cur, dict) or part not in cur:
            return None, False
        cur = cur[part]
    return cur, True


def _get(cfg, key):
    return _get_value(cfg.data, key)


def _set(cfg, key, value):
    parts = _split(key)
    if not parts:
        return False, "配置键不能为空"
    if parts[0] == "config_version":
        return False, "config_version 是内部版本号，不能改"
    if parts[0] not in DEFAULTS and parts[0] not in cfg.data:
        return False, "没有这个配置项：%s" % parts[0]
    if len(parts) == 1:
        cfg.set(parts[0], value)
        return True, ""
    cur = cfg.data.get(parts[0])
    if not isinstance(cur, dict):
        cur = {}
        cfg.set(parts[0], cur)
    for part in parts[1:-1]:
        nxt = cur.get(part)
        if not isinstance(nxt, dict):
            nxt = {}
            cur[part] = nxt
        cur = nxt
    cur[parts[-1]] = value
    return True, ""


def _parse_value(value, key=""):
    if not isinstance(value, str):
        return value
    if _secret_path(key):
        return value
    text = value.strip()
    if text == "":
        return ""
    low = text.lower()
    if low in ("true", "false"):
        return low == "true"
    if low in ("null", "none"):
        return None
    if text[0] in "[{":
        try:
            return json.loads(text)
        except Exception:
            return value
    try:
        if "." in text:
            return float(text)
        return int(text)
    except Exception:
        return value


def _public_keys(cfg):
    keys = []
    for key, value in cfg.data.items():
        if key == "config_version":
            continue
        if isinstance(value, dict):
            for k2 in value.keys():
                keys.append("%s.%s" % (key, k2))
        else:
            keys.append(key)
    return sorted(keys)


def config_get(cfg=None, key=""):
    if cfg is None:
        return {"ok": False, "text": "当前没有可用的配置对象"}
    key = str(key or "").strip()
    if not key:
        data = _redact(copy.deepcopy(cfg.data))
        return {"ok": True, "text": json.dumps({"path": cfg.path, "keys": _public_keys(cfg), "values": data}, ensure_ascii=False, indent=1)}
    value, found = _get(cfg, key)
    if not found:
        return {"ok": False, "text": "没有这个配置项：%s\n可用项：%s" % (key, "、".join(_public_keys(cfg)[:80]))}
    return {"ok": True, "text": json.dumps({key: _redact(value, key)}, ensure_ascii=False, indent=1)}


def config_set(cfg=None, key="", value=""):
    if cfg is None:
        return {"ok": False, "text": "当前没有可用的配置对象"}
    key = str(key or "").strip()
    parsed = _parse_value(value, key)
    ok, err = _set(cfg, key, parsed)
    if not ok:
        return {"ok": False, "text": err}
    issues = []
    try:
        issues = cfg.validate()
    except Exception as e:
        issues = [str(e)]
    cfg.save()
    _notify("config_saved", key)
    disp = _redact(parsed, key)
    text = "已保存 %s = %s" % (key, json.dumps(disp, ensure_ascii=False))
    if issues:
        text += "\n自动修正：" + "；".join(issues[:6])
    return {"ok": True, "text": text}


def config_reset(cfg=None, key=""):
    if cfg is None:
        return {"ok": False, "text": "当前没有可用的配置对象"}
    key = str(key or "").strip()
    if not key:
        return {"ok": False, "text": "要重置哪个配置项？传 key；全部重置请手动处理配置目录，避免误删。"}
    parts = _split(key)
    default, found = _get_value(DEFAULTS, key)
    if not found:
        return {"ok": False, "text": "没有这个默认项：%s" % key}
    if len(parts) == 1:
        cfg.set(parts[0], copy.deepcopy(default))
    else:
        cur = cfg.data.get(parts[0])
        if not isinstance(cur, dict):
            cur = {}
            cfg.set(parts[0], cur)
        for part in parts[1:-1]:
            nxt = cur.get(part)
            if not isinstance(nxt, dict):
                nxt = {}
                cur[part] = nxt
            cur = nxt
        cur[parts[-1]] = copy.deepcopy(default)
    cfg.validate()
    cfg.save()
    _notify("config_saved", key)
    return {"ok": True, "text": "已恢复默认：%s = %s" % (key, json.dumps(_redact(default, key), ensure_ascii=False))}


def app_action(action="", arg=""):
    act = str(action or "").strip().lower()
    if act in ("open_settings", "settings"):
        ok = _notify("open_settings", str(arg or ""))
        return {"ok": ok, "text": "已打开设置" + ((" · %s" % arg) if arg else "") if ok else "当前没有界面可以打开设置"}
    if act in ("open_env", "python"):
        ok = _notify("open_settings", "环境")
        return {"ok": ok, "text": "已打开环境设置" if ok else "当前没有界面可以打开环境设置"}
    if act in ("panel", "open_panel"):
        ok = _notify("panel", str(arg or ""))
        return {"ok": ok, "text": ("已切到「%s」" % arg) if ok else "当前没有界面可切换页签"}
    if act in ("policy", "set_policy"):
        return {"ok": False, "text": "权限档位请用 policy_set(mode=...)，它会先弹确认；app_action 不直接改权限。"}
    if act in ("plan_mode", "plan"):
        ok = _notify("plan_mode", str(arg or "on"))
        return {"ok": ok, "text": "已切换计划模式" if ok else "当前没有界面可切换计划模式"}
    if act in ("mode", "set_mode"):
        ok = _notify("mode", str(arg or ""))
        return {"ok": ok, "text": ("已切换模式：%s" % arg) if ok else "当前没有界面可切换模式"}
    if act in ("new_session", "session_new"):
        return {"ok": False, "text": "新建会话请用 session_new，它会先弹确认；app_action 不直接清空当前界面。"}
    if act == "open_search":
        ok = _notify("open_search", str(arg or ""))
        return {"ok": ok, "text": "已打开搜索" if ok else "当前没有界面可搜索"}
    if act == "open_tutorial":
        ok = _notify("open_tutorial", "")
        return {"ok": ok, "text": "已打开教程" if ok else "当前没有界面可打开教程"}
    if act == "open_components":
        ok = _notify("open_components", "")
        return {"ok": ok, "text": "已打开组件中心" if ok else "当前没有界面可打开组件"}
    if act == "open_web_test":
        ok = _notify("open_web_test", "")
        return {"ok": ok, "text": "已打开网页测试" if ok else "当前没有界面可打开网页测试"}
    if act in ("open_data_dir", "open_root"):
        try:
            os.startfile(ROOT) if os.name == "nt" else _open_linux(ROOT)
            return {"ok": True, "text": "已打开数据目录：" + ROOT}
        except Exception as e:
            return {"ok": False, "text": "打开失败：%s" % e}
    if act in ("open_logs", "logs"):
        try:
            os.startfile(LOG_DIR) if os.name == "nt" else _open_linux(LOG_DIR)
            return {"ok": True, "text": "已打开日志目录：" + LOG_DIR}
        except Exception as e:
            return {"ok": False, "text": "打开失败：%s" % e}
    if act in ("refresh", "reload"):
        ok = _notify("refresh", str(arg or ""))
        return {"ok": ok, "text": "已刷新界面" if ok else "当前没有界面可刷新"}
    if act in ("toast", "notify"):
        ok = _notify("toast", str(arg or ""))
        return {"ok": ok, "text": "已提示用户" if ok else "当前没有界面可提示"}
    if act in ("check_update", "update"):
        from . import update
        try:
            from lizard_agent import VERSION
        except Exception:
            VERSION = "?"
        res = update.check(VERSION, None)
        return {"ok": bool(res.get("ok")), "text": json.dumps(res, ensure_ascii=False)[:2000]}
    return {"ok": False, "text": "未知界面动作：%s\n可用：open_settings, open_env, open_data_dir, open_logs, refresh, toast, check_update" % act}


def _open_linux(path):
    import subprocess
    subprocess.Popen(["xdg-open", path], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


def app_info():
    frozen = bool(getattr(sys, "frozen", False))
    data = {
        "version": _app_version(),
        "python": platform.python_version(),
        "executable": sys.executable,
        "frozen": frozen,
        "platform": platform.platform(),
        "config": CFG_PATH,
        "data_dir": ROOT,
        "log_dir": LOG_DIR,
    }
    try:
        nodes = nodeenv.installed()
        data["node"] = (nodes[0]["version"] + " " + nodes[0]["path"]) if nodes else "未检测到"
    except Exception as e:
        data["node"] = "检查失败：%s" % str(e)[:80]
    try:
        gits = gitenv.installed()
        data["git"] = (gits[0]["version"] + " " + gits[0]["path"]) if gits else "未检测到"
    except Exception as e:
        data["git"] = "检查失败：%s" % str(e)[:80]
    try:
        gos = goenv.installed()
        data["go"] = (gos[0]["version"] + " " + gos[0]["path"]) if gos else "未检测到"
    except Exception as e:
        data["go"] = "检查失败：%s" % str(e)[:80]
    try:
        javas = javaenv.installed()
        data["java"] = (javas[0]["version"] + " " + javas[0]["path"]) if javas else "未检测到"
    except Exception as e:
        data["java"] = "检查失败：%s" % str(e)[:80]
    for kind, key in (("maven", "maven"), ("gradle", "gradle")):
        try:
            rows = buildtools.installed(kind)
            data[key] = (rows[0]["version"] + " " + rows[0]["path"]) if rows else "未检测到"
        except Exception as e:
            data[key] = "检查失败：%s" % str(e)[:80]
    return {"ok": True, "text": json.dumps(data, ensure_ascii=False, indent=1)}


def _app_version():
    try:
        from lizard_agent import VERSION
        return VERSION
    except Exception:
        return "?"


def python_versions(limit=12):
    rows = pythonenv.latest_versions(limit)
    return {"ok": True, "text": "可用 Python 版本：\n" + "\n".join("- " + v for v in rows) + "\n安装用 python_install(version=\"3.13\")，不填则装最新的稳定版。"}


def python_run(code="", file="", args=None, version="", cwd="", timeout=60):
    return pythonenv.run(code, file, args, version, cwd, timeout)


def python_list():
    rows = pythonenv.installed()
    return {"ok": True, "text": pythonenv.brief(rows)}


def python_install(version="", cfg=None):
    res = pythonenv.install(version)
    return res


def node_versions(limit=12):
    rows = nodeenv.latest_versions(limit)
    return {"ok": True, "text": "可用 Node.js LTS 版本：\n" + "\n".join("- " + v for v in rows) + "\n安装用 node_install(version=\"22\")，不填则装最新 LTS。"}


def node_list():
    rows = nodeenv.installed()
    return {"ok": True, "text": nodeenv.brief(rows)}


def node_install(version="", cfg=None):
    return nodeenv.install(version)


def node_run(code="", file="", args=None, cwd="", timeout=60):
    return nodeenv.run(code, file, args, cwd, timeout)


def git_versions(limit=12):
    rows = gitenv.latest_versions(limit)
    if not rows:
        return {"ok": False, "text": "没有取到 Git for Windows 版本列表；检查网络，或直接用 component_install(\"git\") 装最新版。"}
    return {"ok": True, "text": "可用 Git for Windows MinGit 版本：\n" + "\n".join("- " + v for v in rows) + "\n安装用 git_install(version=\"2.56.1.2\")，不填则装最新版。"}


def git_list():
    rows = gitenv.installed()
    return {"ok": True, "text": gitenv.brief(rows)}


def git_install(version="", cfg=None):
    return gitenv.install(version)


def go_versions(limit=12):
    rows = goenv.latest_versions(limit)
    if not rows:
        return {"ok": False, "text": "没有取到 Go 版本列表；检查网络，或直接用 go_install(\"1.27.5\") 指定版本。"}
    return {"ok": True, "text": "可用 Go Windows 版本：\n" + "\n".join("- " + v for v in rows) + "\n安装用 go_install(version=\"1.27.5\")，不填则装最新版。"}


def go_list():
    rows = goenv.installed()
    return {"ok": True, "text": goenv.brief(rows)}


def go_install(version="", cfg=None):
    return goenv.install(version)


def java_versions(limit=12):
    rows = javaenv.available(limit)
    if not rows:
        return {"ok": False, "text": "没有取到 JDK 版本列表；检查网络，或直接用 java_install(\"21\") 指定大版本。"}
    return {"ok": True, "text": "可用 JDK 版本：\n" + "\n".join("- %s  %s  %s" % (x.get("version"), x.get("source"), ("%d MB" % (int(x.get("size") or 0) / 1048576)) if x.get("size") else "") for x in rows) + "\n安装用 java_install(version=\"21\")，不填默认 21。"}


def java_list():
    rows = javaenv.installed()
    return {"ok": True, "text": javaenv.brief(rows)}


def java_install(version="", cfg=None):
    return javaenv.install(version)


def maven_versions(limit=12):
    rows = buildtools.maven_versions(limit)
    if not rows:
        return {"ok": False, "text": "没有取到 Maven 版本列表；检查网络，或直接用 maven_install(\"3.10.3\") 指定版本。"}
    return {"ok": True, "text": "可用 Maven 版本：\n" + "\n".join("- " + x["version"] for x in rows) + "\n安装用 maven_install(version=\"3.10.3\")，不填装最新版。"}


def maven_list():
    rows = buildtools.installed("maven")
    return {"ok": True, "text": buildtools.brief(rows, "Maven")}


def maven_install(version="", cfg=None):
    return buildtools.maven_install(version)


def gradle_versions(limit=12):
    rows = buildtools.gradle_versions(limit)
    if not rows:
        return {"ok": False, "text": "没有取到 Gradle 版本列表；检查网络，或直接用 gradle_install(\"9.9.4\") 指定版本。"}
    return {"ok": True, "text": "可用 Gradle 版本：\n" + "\n".join("- " + x["version"] for x in rows) + "\n安装用 gradle_install(version=\"9.9.4\")，不填装最新版。"}


def gradle_list():
    rows = buildtools.installed("gradle")
    return {"ok": True, "text": buildtools.brief(rows, "Gradle")}


def gradle_install(version="", cfg=None):
    return buildtools.gradle_install(version)


def env_status():
    groups = (
        ("Python", pythonenv.installed(), 'python_install(version="3.13")'),
        ("Node.js", nodeenv.installed(), 'node_install(version="22")'),
        ("Git", gitenv.installed(), 'git_install(version="2.56.1.2")'),
        ("Go", goenv.installed(), 'go_install(version="1.27.5")'),
        ("Java", javaenv.installed(), 'java_install(version="21")'),
    )
    lines = ["运行环境："]
    missing = []
    for label, rows, hint in groups:
        if rows:
            it = rows[0]
            lines.append("- %s：%s  %s  [%s]" % (label, it.get("version") or "?", it.get("path") or "", it.get("source") or ""))
        else:
            lines.append("- %s：未安装" % label)
            missing.append("%s（%s）" % (label, hint))
    if missing:
        lines.append("缺少：" + "；".join(missing) + "。安装后会加入当前软件 PATH。")
    else:
        lines.append("五种核心外部运行时都已就绪；软件本身仍可独立运行。")
    try:
        lines.append("Java 构建工具（按需，不在一键补齐里）：")
        for kind, label, hint in (("maven", "Maven", "maven_install(version=\"3.10.3\")"), ("gradle", "Gradle", "gradle_install(version=\"9.9.4\")")):
            rows = buildtools.installed(kind)
            if rows:
                lines.append("- %s：%s  %s  [%s]" % (label, rows[0].get("version") or "?", rows[0].get("path") or "", rows[0].get("source") or ""))
            else:
                lines.append("- %s：未安装；需要时用 %s" % (label, hint))
    except Exception as e:
        lines.append("Java 构建工具检查失败：%s" % str(e)[:80])
    return {"ok": True, "text": "\n".join(lines)}


def env_bootstrap(on_progress=None, cancel=None):
    specs = (
        ("Python", "3.13", pythonenv.installed, pythonenv.install),
        ("Node.js", "22", nodeenv.installed, nodeenv.install),
        ("Git", "", gitenv.installed, gitenv.install),
        ("Go", "", goenv.installed, goenv.install),
        ("Java", "21", javaenv.installed, javaenv.install),
    )
    targets = []
    skipped = []
    for label, version, probe, installer in specs:
        try:
            rows = probe()
        except Exception as e:
            LOG.warn("appcontrol", "检测 %s 失败：%s" % (label, e))
            rows = []
        if rows:
            skipped.append(label)
        else:
            targets.append((label, version, installer))
    if not targets:
        if on_progress:
            on_progress("done", 100, "运行环境已齐全")
        return {"ok": True, "text": "运行环境已齐全，不需要补齐：%s" % "、".join(skipped)}
    total = len(targets)
    lines = ["运行环境补齐："]
    failed = []
    cancelled = False
    for idx, (label, version, installer) in enumerate(targets):
        if cancel is not None and cancel.is_set():
            lines.append("- 已取消，剩余运行时未安装")
            cancelled = True
            break
        base = 100.0 * idx / total
        span = 100.0 / total
        def progress(stage, pct, text, label=label, base=base, span=span):
            if on_progress:
                on_progress(stage, base + span * max(0, min(100, int(pct or 0))) / 100.0, "%s：%s" % (label, text))
        if on_progress:
            progress("prepare", 0, "准备安装")
        try:
            res = installer(version, on_progress=progress, cancel=cancel)
        except Exception as e:
            res = {"ok": False, "text": "%s 安装异常：%s" % (label, e)}
        ok = bool((res or {}).get("ok"))
        text = str((res or {}).get("text") or "").strip()
        lines.append("- %s：%s%s" % (label, "完成" if ok else "失败", ("  " + text[:180]) if text else ""))
        if not ok:
            failed.append(label)
            if "已取消" in text:
                lines.append("- 已取消，剩余运行时未安装")
                cancelled = True
                break
    if skipped:
        lines.append("原本已就绪：%s" % "、".join(skipped))
    if failed:
        lines.append("未完成：%s；检查网络或组件页日志后重试。" % "、".join(failed))
    elif cancelled:
        lines.append("补齐已停止，新装的运行时会加入当前软件 PATH。")
    else:
        lines.append("补齐结束；新装的运行时会加入当前软件 PATH。")
    return {"ok": not failed and not cancelled, "text": "\n".join(lines)}


def component_list(cfg=None):
    lines = []
    for it in components.status(cfg):
        lines.append("%s  %s  %s  %s" % (it.get("id"), it.get("name") or "", "已装" if it.get("installed") else "未装", it.get("detail") or ""))
    return {"ok": True, "text": "组件状态：\n" + "\n".join(lines) + "\n安装用 component_install(id)，删除用 component_remove(id)。"}


def component_install(cid, version="", cfg=None):
    r = components.install(cid, cfg, version=version)
    return r if isinstance(r, dict) else {"ok": False, "text": "组件安装没有返回结果"}


def component_remove(cid, cfg=None):
    return components.remove(cid, cfg)
