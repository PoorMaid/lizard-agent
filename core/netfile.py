import requests

from .providers import UA, short_err


def _report(cb, stage, pct, text):
    if not cb:
        return
    try:
        cb(stage, pct, text)
    except Exception:
        pass


def download(url, path, on_progress=None, cancel=None, label="安装包", min_bytes=1, max_pct=100):
    r = None
    try:
        r = requests.get(url, stream=True, timeout=(15, 60), headers={"User-Agent": UA})
        if r.status_code != 200:
            return False, "下载失败：HTTP %s" % r.status_code
        try:
            total = int(r.headers.get("Content-Length") or 0)
        except Exception:
            total = 0
        got = 0
        with open(path, "wb") as f:
            for chunk in r.iter_content(262144):
                if cancel is not None and cancel.is_set():
                    return False, "已取消"
                if not chunk:
                    continue
                f.write(chunk)
                got += len(chunk)
                pct = (got * 100.0 / total) * (max_pct / 100.0) if total else 0
                _report(on_progress, "download", pct, "下载%s %.1f / %.1f MB" % (label, got / 1048576.0, (total or 0) / 1048576.0))
        if got < min_bytes:
            return False, "%s不完整（%d 字节）" % (label, got)
        return True, ""
    except Exception as e:
        return False, "下载失败：%s" % short_err(e)
    finally:
        if r is not None:
            try:
                r.close()
            except Exception:
                pass
