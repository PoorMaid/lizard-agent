import importlib
import os
import shutil
import sys

from . import asr, buildtools, git as gitlib, gitenv, goenv, javaenv, mcp, nodeenv, plugins, providers, pythonenv, screen, skills, tools, voice
from .config import ROOT, ensure_dirs


def _row(name, status, detail, hint=""):
    return {"name": name, "status": status, "detail": detail, "hint": hint}


def _importable(name):
    try:
        importlib.import_module(name)
        return True
    except Exception:
        return False


def _free_gb(path):
    try:
        return shutil.disk_usage(path).free / 1073741824.0
    except Exception:
        return -1.0


def run(cfg):
    ensure_dirs()
    rows = []
    try:
        probe = os.path.join(ROOT, ".diag")
        with open(probe, "w", encoding="utf-8") as f:
            f.write("ok")
        os.remove(probe)
        rows.append(_row("数据目录", "ok", ROOT))
    except Exception as e:
        rows.append(_row("数据目录", "fail", "%s：%s" % (ROOT, e), "检查目录权限或被安全软件拦截"))
    free = _free_gb(ROOT)
    if free < 0:
        rows.append(_row("磁盘空间", "warn", "无法读取"))
    elif free < 1.0:
        rows.append(_row("磁盘空间", "fail", "剩余 %.2f GB" % free, "至少留 1GB 给模型、日志和检查点"))
    elif free < 3.0:
        rows.append(_row("磁盘空间", "warn", "剩余 %.2f GB" % free))
    else:
        rows.append(_row("磁盘空间", "ok", "剩余 %.1f GB" % free))
    prov = (cfg.get("provider") or "pollinations").lower()
    try:
        p = providers.build(cfg)
        detail = "%s · %s" % (getattr(p, "name", prov), cfg.get("model") or "-")
        bad = ""
        if prov == "custom" and not ((cfg.get("custom") or {}).get("base_url") or "").strip():
            bad = "自定义线路没填 base_url"
        elif prov == "inject" and not ((cfg.get("inject") or {}).get("base_url") or "").strip():
            bad = "网页注入没填 base_url"
        rows.append(_row("模型线路", "warn" if bad else "ok", detail, bad))
    except Exception as e:
        rows.append(_row("模型线路", "fail", str(e)[:180], "到设置里换一条免登录线路"))
    try:
        st = screen.ocr_status()
        rows.append(_row("屏幕 OCR", "ok" if st.get("ok") else "warn", st.get("note") or "-", "Windows 设置 → 时间和语言 → 语言，安装中文 OCR 语言包"))
    except Exception as e:
        rows.append(_row("屏幕 OCR", "fail", str(e)[:180]))
    mini = getattr(voice, "miniaudio", None) is not None
    edge = _importable("edge_tts")
    sapi = os.name == "nt"
    if mini and (edge or sapi):
        rows.append(_row("语音播放", "ok", "miniaudio + %s" % ("Edge" if edge else "SAPI")))
    elif mini:
        rows.append(_row("语音播放", "warn", "只能播放，合成引擎缺失", "联网安装 edge-tts 或使用 Windows SAPI"))
    else:
        rows.append(_row("语音播放", "fail", "miniaudio 不可用：%s" % (getattr(voice, "MINI_ERR", "") or "未知"), "重新安装完整版或检查音频驱动"))
    model = asr.model_ready()
    sherpa = _importable("sherpa_onnx")
    numpy = _importable("numpy")
    if model and sherpa and numpy:
        rows.append(_row("语音识别", "ok", "模型就绪 %.0f MB" % (asr.model_size() / 1048576.0)))
    elif not model:
        rows.append(_row("语音识别", "warn", "模型未下载", "右栏「语音」→「下载/修复模型」，约 240MB"))
    else:
        miss = []
        if not sherpa:
            miss.append("sherpa-onnx")
        if not numpy:
            miss.append("numpy")
        rows.append(_row("语音识别", "fail", "缺依赖：" + "、".join(miss), "重新安装完整版"))
    try:
        rows.append(_row("内置工具", "ok", "已注册 %d 个" % len(tools.TOOLS)))
    except Exception as e:
        rows.append(_row("内置工具", "fail", str(e)[:180]))
    try:
        pys = pythonenv.installed()
        if pys:
            rows.append(_row("项目 Python", "ok", "已装 %d 个：%s" % (len(pys), "、".join(x["version"] for x in pys[:4])), "设置 → 环境 可管理版本"))
        else:
            rows.append(_row("项目 Python", "warn", "未检测到（软件自身不需要 Python）", "设置 → 环境 可一键安装"))
    except Exception as e:
        rows.append(_row("项目 Python", "warn", str(e)[:180], "设置 → 环境 可重新检测"))
    try:
        nodes = nodeenv.installed()
        if nodes:
            rows.append(_row("Node.js", "ok", "已装 %d 个：%s" % (len(nodes), "、".join(x["version"] for x in nodes[:4])), "MCP 的 npx 可直接用"))
        else:
            rows.append(_row("Node.js", "warn", "未检测到（MCP 的 npx 需要它）", "设置 → 环境 可一键安装便携版，不用管理员"))
    except Exception as e:
        rows.append(_row("Node.js", "warn", str(e)[:180], "设置 → 环境 可重新检测"))
    try:
        gits = gitenv.installed()
    except Exception as e:
        gits = []
        git_err = str(e)[:180]
    else:
        git_err = ""
    if not gits:
        rows.append(_row("Git", "warn", git_err or "未检测到便携 Git 或系统 Git", "设置 → 环境 点「一键补齐缺失」，或到组件页安装便携 Git"))
    else:
        it = gits[0]
        try:
            gs = gitlib.status()
            if gs.get("ok"):
                rows.append(_row("Git", "ok", "%s · %s · 改动 %d 个" % (it.get("version") or "?", it.get("source") or "-", len(gs.get("changes") or []))))
            else:
                rows.append(_row("Git", "ok", "已安装 %s · 当前目录不是 Git 仓库" % (it.get("version") or "?"), "需要仓库目录才能用 Git 工具"))
        except Exception as e:
            rows.append(_row("Git", "warn", str(e)[:180]))
    try:
        gos = goenv.installed()
        if gos:
            rows.append(_row("Go", "ok", "%s · %s" % (gos[0].get("version") or "?", gos[0].get("source") or "-"), "go.mod 项目的 go 命令可直接用"))
        else:
            rows.append(_row("Go", "warn", "未检测到；Go 项目需要它", "设置 → 环境 一键补齐，或 go_install()"))
    except Exception as e:
        rows.append(_row("Go", "warn", str(e)[:180], "设置 → 环境 可重新检测"))
    try:
        javas = javaenv.installed()
        if javas:
            rows.append(_row("Java", "ok", "%s · %s" % (javas[0].get("version") or "?", javas[0].get("source") or "-"), "Maven / Gradle / Java 项目可直接用"))
        else:
            rows.append(_row("Java", "warn", "未检测到；Java / Maven / Gradle 项目需要它", "设置 → 环境 一键补齐，或 java_install()"))
    except Exception as e:
        rows.append(_row("Java", "warn", str(e)[:180], "设置 → 环境 可重新检测"))
    for kind, label, hint in (("maven", "Maven", "需要时用 maven_install()"), ("gradle", "Gradle", "需要时用 gradle_install()")):
        try:
            tools_rows = buildtools.installed(kind)
            if tools_rows:
                rows.append(_row(label, "ok", "%s · %s" % (tools_rows[0].get("version") or "?", tools_rows[0].get("source") or "-"), "Java 项目可直接用"))
            else:
                rows.append(_row(label, "warn", "未检测到（按需，不影响其他项目）", hint))
        except Exception as e:
            rows.append(_row(label, "warn", str(e)[:180], "设置 → 环境 可重新检测"))
    try:
        ps = plugins.stats(cfg)
        status = "ok" if ps.get("bad", 0) == 0 else "warn"
        rows.append(_row("本地插件", status, "共 %d 个，正常 %d，异常 %d" % (ps.get("total", 0), ps.get("good", 0), ps.get("bad", 0)), "异常插件看右栏「扩展」或日志"))
    except Exception as e:
        rows.append(_row("本地插件", "warn", str(e)[:180]))
    try:
        sc = skills.counts(cfg)
        rows.append(_row("本地技能", "ok", "共 %d 个，启用 %d" % (sc.get("all", 0), sc.get("on", 0))))
    except Exception as e:
        rows.append(_row("本地技能", "warn", str(e)[:180]))
    try:
        ms = mcp.status(cfg)
        if not ms:
            rows.append(_row("MCP 服务", "ok", "没有配置（不影响使用）"))
        else:
            bad = [x for x in ms if x.get("state") != "在线"]
            rows.append(_row("MCP 服务", "warn" if bad else "ok", "共 %d 个，异常 %d" % (len(ms), len(bad)), "看右栏「日志」里的 mcp 记录"))
    except Exception as e:
        rows.append(_row("MCP 服务", "warn", str(e)[:180]))
    rows.append(_row("运行环境", "ok", "Python %s · %s" % (sys.version.split()[0], sys.platform)))
    return rows


def summary(rows):
    bad = len([r for r in rows if r["status"] == "fail"])
    warn = len([r for r in rows if r["status"] == "warn"])
    if bad:
        return "发现 %d 项异常、%d 项提醒" % (bad, warn)
    if warn:
        return "没有致命问题，%d 项需要留意" % warn
    return "全部正常"


def render(rows):
    lines = ["蜥蜴AI 体检 · " + summary(rows), ""]
    for r in rows:
        mark = {"ok": "✓", "warn": "!", "fail": "✗"}.get(r["status"], "·")
        lines.append("%s %s：%s" % (mark, r["name"], r["detail"]))
        if r.get("hint") and r["status"] != "ok":
            lines.append("   建议：%s" % r["hint"])
    return "\n".join(lines)
