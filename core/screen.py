import asyncio
import importlib
import os
import tempfile
import threading
import time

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
