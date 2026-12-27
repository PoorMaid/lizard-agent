import os
import shutil

from . import asr, gitenv, screen, skills
from .logs import LOG

CATALOG = [
    {
        "id": "asr",
        "name": "离线语音识别",
        "size": "约 240MB",
        "desc": "本机听写：麦克风边说边出字、音频文件转文字。不装不影响聊天、读屏和文件操作。",
        "can_remove": True,
    },
    {
        "id": "ocr",
        "name": "Windows 中文 OCR",
        "size": "系统组件",
        "desc": "让「读屏幕」能识别中文。安装需要管理员确认，装完建议重启一次。",
        "can_remove": False,
    },
    {
        "id": "skills",
        "name": "本地技能示例",
        "size": "几 KB",
        "desc": "在技能目录放一个可运行的示例（文件体检），用来学格式，也方便让 AI 照样子扩展。",
        "can_remove": False,
    },
    {
        "id": "git",
        "name": "Git 运行时（MinGit）",
        "size": "约 50MB",
        "desc": "让 Git 状态、差异、提交和 AI 的 Git 操作可用；便携版解压到数据目录，不需要管理员，不覆盖系统 Git。",
        "can_remove": True,
    },
]


def catalog():
    return [dict(x) for x in CATALOG]


def _asr_status(cfg=None):
    ok = asr.model_ready()
    size = asr.model_size()
    partial = 0
    try:
        for name, expect in asr.FILES:
            part = os.path.join(asr.MODEL_DIR, name + ".part")
            if os.path.exists(part):
                partial += os.path.getsize(part)
    except Exception:
        pass
    if ok:
        detail = "已安装 %.0f MB · 可直接使用" % (size / 1048576.0)
    elif partial:
        detail = "未完成，已下载 %.0f MB，可继续" % (partial / 1048576.0)
    elif size:
        detail = "文件不完整，建议重新安装"
    else:
        detail = "未安装"
    return {"id": "asr", "installed": ok, "detail": detail, "supported": True, "can_install": True, "can_remove": bool(ok or partial or size)}


def _ocr_status(cfg=None):
    if os.name != "nt":
        return {"id": "ocr", "installed": False, "detail": "仅 Windows 支持", "supported": False, "can_install": False, "can_remove": False}
    st = screen.ocr_status()
    return {"id": "ocr", "installed": bool(st.get("ok")), "detail": st.get("note") or "未检查", "supported": True, "can_install": True, "can_remove": False}


def _skills_status(cfg=None):
    try:
        n = skills.counts(cfg)
        ok = n.get("all", 0) > 0
        detail = "已安装 %d 个，启用 %d 个" % (n.get("all", 0), n.get("on", 0)) if ok else "未安装示例"
    except Exception as e:
        ok = False
        detail = "检查失败：%s" % str(e)[:120]
    return {"id": "skills", "installed": ok, "detail": detail, "supported": True, "can_install": True, "can_remove": False}


def _git_status(cfg=None):
    rows = gitenv.installed()
    portable_rows = [x for x in rows if x.get("source") == "便携运行时"]
    if rows:
        detail = "已安装 %d 个：%s" % (len(rows), "、".join(x.get("version") or "?" for x in rows[:4]))
    else:
        detail = "未安装"
    return {"id": "git", "installed": bool(rows), "detail": detail, "supported": os.name == "nt", "can_install": os.name == "nt", "can_remove": bool(portable_rows)}


def status(cfg=None):
    return [_asr_status(cfg), _ocr_status(cfg), _skills_status(cfg), _git_status(cfg)]


def _emit(progress, cid, **ev):
    if not progress:
        return
    ev["id"] = cid
    try:
        progress(ev)
    except Exception:
        pass


def install(cid, cfg=None, progress=None, cancel=None, version=""):
    _emit(progress, cid, stage="start", text="准备安装")
    if cid == "asr":
        def prog(name, done, total):
            pct = int(done * 100 / total) if total else 0
            _emit(progress, cid, stage="download", name=name, done=done, total=total, pct=pct, text="下载 %s · %.0f%%" % (name, pct))

        r = asr.download_model(on_progress=prog, cancel=cancel)
        if r.get("cancelled"):
            return {"ok": False, "cancelled": True, "text": "已取消"}
        if not r.get("ok"):
            return {"ok": False, "text": r.get("err") or "下载失败"}
        if not asr.model_ready():
            return {"ok": False, "text": "文件校验未通过，请重新安装"}
        if cfg is not None:
            data = dict(cfg.get("asr") or {})
            data["enabled"] = True
            cfg.set("asr", data)
            cfg.save()
        _emit(progress, cid, stage="done", pct=100, text="安装完成，语音识别已就绪")
        return {"ok": True, "text": "离线语音识别已安装并启用"}
    if cid == "ocr":
        r = screen.install_ocr_language("zh-CN", progress=lambda ev: _emit(progress, cid, **ev), cancel=cancel)
        if r.get("cancelled"):
            return {"ok": False, "cancelled": True, "text": "已取消"}
        if r.get("ok"):
            _emit(progress, cid, stage="done", pct=100, text="OCR 语言包安装完成")
        return r
    if cid == "git":
        def prog(stage, pct, text):
            _emit(progress, cid, stage=stage, pct=pct, text=text)
        r = gitenv.install(version, on_progress=prog, cancel=cancel)
        if r.get("cancelled"):
            return {"ok": False, "cancelled": True, "text": "已取消"}
        if r.get("ok"):
            _emit(progress, cid, stage="done", pct=100, text="Git 运行时安装完成")
        return r
    if cid == "skills":
        folder = skills.ensure_example(cfg, force=True)
        if not folder:
            return {"ok": False, "text": "写示例技能失败，检查技能目录权限"}
        _emit(progress, cid, stage="done", pct=100, text="示例技能已就绪")
        return {"ok": True, "text": "示例技能已安装：%s" % folder}
    return {"ok": False, "text": "未知组件：%s" % cid}


def remove(cid, cfg=None):
    if cid == "git":
        return gitenv.remove()
    if cid == "asr":
        asr.unload()
        try:
            shutil.rmtree(asr.MODEL_DIR, ignore_errors=True)
        except Exception as e:
            return {"ok": False, "text": "删除失败：%s" % str(e)[:160]}
        if cfg is not None:
            data = dict(cfg.get("asr") or {})
            data["enabled"] = False
            cfg.set("asr", data)
            cfg.save()
        if asr.model_ready():
            return {"ok": False, "text": "仍有模型文件未删除，可能正被占用"}
        return {"ok": True, "text": "离线语音识别模型已删除，聊天不受影响"}
    return {"ok": False, "text": "这个组件不能在应用内删除"}


def install_all(cfg=None, progress=None, cancel=None):
    results = []
    current = {x["id"]: x for x in status(cfg)}
    for item in CATALOG:
        cid = item["id"]
        if cancel is not None and cancel.is_set():
            results.append({"id": "all", "ok": False, "cancelled": True, "text": "已取消"})
            break
        st = current.get(cid) or {}
        if st.get("installed"):
            results.append({"id": cid, "ok": True, "text": "%s 已存在，跳过" % item["name"]})
            continue
        if not st.get("supported", True):
            results.append({"id": cid, "ok": False, "text": "%s 在当前系统不支持" % item["name"]})
            continue
        try:
            r = install(cid, cfg, progress=progress, cancel=cancel)
        except Exception as e:
            r = {"ok": False, "text": "%s：%s" % (type(e).__name__, str(e)[:180])}
        r["name"] = item["name"]
        results.append(r)
        LOG.info("components", "%s 安装结果：%s" % (item["name"], r.get("text") or r.get("ok")))
    return results
