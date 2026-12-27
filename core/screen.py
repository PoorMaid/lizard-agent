import asyncio
import base64
import importlib
import os
import re
import subprocess
import tempfile
import threading
import time

from . import proc

_OCR_STATE = {"checked": False, "ok": False, "note": "", "langs": [], "backend": ""}
_BACKENDS = ("winsdk", "winrt")


def _run_async(coro):
    box = {}

    def work():
        try:
            box["v"] = asyncio.run(coro)
        except Exception as e:
            box["e"] = e

    t = threading.Thread(target=work, daemon=True)
    t.start()
    t.join(90)
    if "e" in box:
        raise box["e"]
    return box.get("v")


def _load_backend():
    errors = []
    for prefix in _BACKENDS:
        try:
            m_ocr = importlib.import_module(prefix + ".windows.media.ocr")
            m_img = importlib.import_module(prefix + ".windows.graphics.imaging")
            m_st = importlib.import_module(prefix + ".windows.storage")
            return {
                "name": prefix,
                "OcrEngine": getattr(m_ocr, "OcrEngine"),
                "BitmapDecoder": getattr(m_img, "BitmapDecoder"),
                "StorageFile": getattr(m_st, "StorageFile"),
                "FileAccessMode": getattr(m_st, "FileAccessMode"),
            }
        except Exception as e:
            errors.append("%s: %s: %s" % (prefix, type(e).__name__, e))
    raise RuntimeError("；".join(errors) or "没有可用的 WinRT OCR 绑定")


def _langs(engine_cls):
    names = []
    try:
        for l in engine_cls.get_available_recognizer_languages():
            try:
                names.append(l.language_tag)
            except Exception:
                pass
    except Exception:
        pass
    return names


def ocr_status(force=False):
    if _OCR_STATE["checked"] and not force:
        return dict(_OCR_STATE)
    _OCR_STATE.update({"checked": True, "ok": False, "note": "", "langs": [], "backend": ""})
    try:
        b = _load_backend()
        names = _langs(b["OcrEngine"])
        _OCR_STATE["backend"] = b["name"]
        _OCR_STATE["langs"] = names
        eng = b["OcrEngine"].try_create_from_user_profile_languages()
        if eng is None:
            _OCR_STATE["note"] = "系统没装 OCR 语言包（可用语言：%s）" % (", ".join(names) or "无")
        else:
            _OCR_STATE["ok"] = True
            _OCR_STATE["note"] = "可用（%s），语言：%s" % (b["name"], ", ".join(names[:6]) or "系统默认")
    except Exception as e:
        _OCR_STATE["note"] = "OCR 绑定不可用：%s: %s" % (type(e).__name__, str(e)[:240])
    return dict(_OCR_STATE)


def _ps_text(raw):
    if not raw:
        return ""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16").strip()
        except Exception:
            pass
    elif b"\x00" in raw[:400]:
        try:
            return raw.decode("utf-16le").strip()
        except Exception:
            pass
    for enc in ("utf-8", "mbcs", "gb18030"):
        try:
            return raw.decode(enc).strip()
        except Exception:
            continue
    return raw.decode("utf-8", "replace").strip()


def ocr_capability_name(lang="zh-CN"):
    if os.name != "nt":
        return ""
    lang = re.sub(r"[^A-Za-z0-9-]", "", lang or "zh-CN")
    cmd = "(Get-WindowsCapability -Online | Where-Object { $_.Name -like 'Language.OCR*%s*' } | Select-Object -First 1 -ExpandProperty Name)" % lang
    try:
        r = proc.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, timeout=90)
        lines = [x.strip() for x in _ps_text(r.stdout).splitlines() if x.strip()]
        for line in reversed(lines):
            if line.startswith("Language.OCR"):
                return line
    except Exception:
        pass
    return "Language.OCR~~~%s~0.0.1.0" % lang


def install_ocr_language(lang="zh-CN", progress=None, cancel=None):
    if os.name != "nt":
        return {"ok": False, "text": "系统 OCR 语言包只能在 Windows 上安装"}
    if cancel is not None and cancel.is_set():
        return {"ok": False, "cancelled": True, "text": "已取消"}
    lang = re.sub(r"[^A-Za-z0-9-]", "", lang or "zh-CN")
    cap = ocr_capability_name(lang)
    if progress:
        progress({"stage": "detect", "text": "找到语言包：%s" % cap})
    log = os.path.join(tempfile.gettempdir(), "lizard-ocr-install.log")
    try:
        if os.path.exists(log):
            os.remove(log)
    except Exception:
        pass
    safe_log = log.replace("'", "''")
    safe_cap = cap.replace("'", "''")
    script = "$ErrorActionPreference='Stop'; try { Add-WindowsCapability -Online -Name '%s' *> '%s'; exit 0 } catch { $_ | Out-File -FilePath '%s' -Append -Encoding utf8; exit 1 }" % (safe_cap, safe_log, safe_log)
    b64 = base64.b64encode(script.encode("utf-16le")).decode("ascii")
    if progress:
        progress({"stage": "install", "text": "已请求管理员权限，请在系统弹窗点“是”"})
    cmd = "Start-Process -FilePath 'powershell.exe' -Verb RunAs -Wait -WindowStyle Normal -ArgumentList @('-NoProfile','-NonInteractive','-EncodedCommand','%s')" % b64
    try:
        r = proc.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, timeout=900)
    except Exception as e:
        return {"ok": False, "text": "启动安装失败：%s" % (str(e)[:200]), "cap": cap}
    raw = ""
    try:
        with open(log, "rb") as f:
            raw = _ps_text(f.read())
    except Exception:
        pass
    st = ocr_status(force=True)
    if st.get("ok"):
        return {"ok": True, "text": "OCR 语言包已安装并可用：%s" % (st.get("note") or cap), "cap": cap}
    msg = raw[-700:] if raw else _ps_text(r.stderr)[-500:]
    if progress:
        progress({"stage": "check", "text": "安装结束，重新检查中"})
    return {"ok": False, "text": "安装未完成或还未生效：%s" % (msg or "请重启后再试"), "cap": cap}


def _ocr_file(path):
    b = _load_backend()

    async def go():
        f = await b["StorageFile"].get_file_from_path_async(os.path.abspath(path))
        stream = await f.open_async(b["FileAccessMode"].READ)
        decoder = await b["BitmapDecoder"].create_async(stream)
        bmp = await decoder.get_software_bitmap_async()
        eng = b["OcrEngine"].try_create_from_user_profile_languages()
        if eng is None:
            raise RuntimeError("OCR 引擎不可用（没有语言包）")
        res = await eng.recognize_async(bmp)
        return res.text or ""

    return _run_async(go())


def ocr_text(path):
    st = ocr_status()
    if not st["ok"]:
        return None, st["note"]
    try:
        return _ocr_file(path), ""
    except Exception as e:
        return None, "%s: %s" % (type(e).__name__, e)


def grab(full=True, region=None, save_dir=None):
    from PIL import ImageGrab

    save_dir = save_dir or tempfile.gettempdir()
    box = None
    if region and len(region) == 4:
        box = tuple(int(x) for x in region)
    img = ImageGrab.grab(bbox=box, all_screens=True)
    path = os.path.join(save_dir, "lizard_shot_%s.png" % time.strftime("%H%M%S"))
    img.save(path, "PNG")
    return path, img.size


def grab_and_read(region=None):
    path, size = grab(region=region)
    text, note = ocr_text(path)
    return {"path": path, "size": size, "text": text, "note": note}


def screen_size():
    try:
        from PIL import ImageGrab
        return ImageGrab.grab(all_screens=True).size
    except Exception:
        return (0, 0)


def cleanup_old_shots(keep=30):
    d = tempfile.gettempdir()
    try:
        files = [os.path.join(d, n) for n in os.listdir(d) if n.startswith("lizard_shot_")]
    except Exception:
        return
    files.sort(key=lambda p: -os.path.getmtime(p))
    for p in files[keep:]:
        try:
            os.remove(p)
        except Exception:
            pass
