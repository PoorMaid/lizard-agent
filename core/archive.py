import ctypes
import hashlib
import os
import re
import stat
import tempfile
import zipfile

from .providers import short_err

MAX_ENTRIES = 50000
MAX_TOTAL = 8 * 1024 * 1024 * 1024
ALGOS = ("md5", "sha1", "sha224", "sha256", "sha384", "sha512")


def _fmt_size(n):
    n = float(n or 0)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or unit == "TB":
            return "%.1f%s" % (n, unit)
        n /= 1024.0


def _real(path):
    try:
        return os.path.realpath(os.path.abspath(os.path.expanduser(str(path or ""))))
    except Exception:
        return ""


def _inside(root, path):
    root_n = os.path.normcase(_real(root))
    path_n = os.path.normcase(_real(path))
    if not root_n or not path_n:
        return False
    return path_n == root_n or path_n.startswith(root_n + os.sep)


def _is_hidden(name, path):
    if str(name or "").startswith("."):
        return True
    if os.name != "nt":
        return False
    try:
        attrs = ctypes.windll.kernel32.GetFileAttributesW(str(path))
        return attrs != -1 and bool(attrs & 0x2)
    except Exception:
        return False


def _safe_parts(name):
    raw = str(name or "").replace("\\", "/").strip()
    if not raw:
        return []
    if raw.startswith("/") or raw.startswith("../") or re.match(r"^[A-Za-z]:", raw):
        return None
    raw_parts = raw.split("/")
    if any(part == ".." for part in raw_parts):
        return None
    return [part for part in raw_parts if part and part != "."]


def create(source, dest="", include_hidden=True, overwrite=False):
    src = _real(source)
    if not src or not os.path.exists(src):
        return {"ok": False, "text": "要打包的路径不存在：%s" % (source or "")}
    is_dir = os.path.isdir(src)
    if is_dir:
        default = src.rstrip(os.sep) + ".zip"
        root_name = os.path.basename(src.rstrip(os.sep)) or "archive"
    else:
        default = src + ".zip"
        root_name = ""
    dst = _real(dest or default)
    if not dst:
        return {"ok": False, "text": "目标路径无效"}
    if os.path.normcase(dst) == os.path.normcase(src):
        return {"ok": False, "text": "目标路径不能和源路径相同"}
    if is_dir and _inside(src, dst):
        return {"ok": False, "text": "目标 zip 不能放进要打包的目录里：%s" % dst}
    if os.path.isdir(dst):
        return {"ok": False, "text": "目标路径是目录，请给一个 .zip 文件路径：%s" % dst}
    if os.path.exists(dst) and not overwrite:
        return {"ok": False, "text": "目标已存在（默认不覆盖）：%s\n确实要覆盖请传 overwrite=true" % dst}
    parent = os.path.dirname(dst)
    try:
        if parent:
            os.makedirs(parent, exist_ok=True)
    except Exception as e:
        return {"ok": False, "text": "创建目标目录失败：" + short_err(e)}
    files = 0
    raw = 0
    try:
        with zipfile.ZipFile(dst, "w", zipfile.ZIP_DEFLATED, allowZip64=True) as zf:
            if is_dir:
                for dirpath, dirnames, filenames in os.walk(src):
                    dirnames[:] = sorted(d for d in dirnames if include_hidden or not _is_hidden(d, os.path.join(dirpath, d)))
                    rel_dir = os.path.relpath(dirpath, src)
                    if rel_dir == ".":
                        arc_dir = root_name
                    else:
                        arc_dir = root_name + "/" + rel_dir.replace(os.sep, "/")
                    zf.writestr(arc_dir.rstrip("/") + "/", "")
                    for name in sorted(filenames):
                        path = os.path.join(dirpath, name)
                        if not include_hidden and _is_hidden(name, path):
                            continue
                        if os.path.normcase(os.path.abspath(path)) == os.path.normcase(dst):
                            continue
                        if os.path.islink(path):
                            continue
                        arc = arc_dir.rstrip("/") + "/" + name
                        zf.write(path, arc)
                        files += 1
                        try:
                            raw += os.path.getsize(path)
                        except Exception:
                            pass
                if not files:
                    zf.writestr(root_name.rstrip("/") + "/", "")
            else:
                zf.write(src, os.path.basename(src))
                files = 1
                try:
                    raw = os.path.getsize(src)
                except Exception:
                    raw = 0
    except Exception as e:
        try:
            os.remove(dst)
        except Exception:
            pass
        return {"ok": False, "text": "打包失败：" + short_err(e)}
    try:
        size = os.path.getsize(dst)
    except Exception:
        size = 0
    return {"ok": True, "text": "已打包 %d 个文件到 %s\n原始大小约 %s，zip 大小 %s" % (files, dst, _fmt_size(raw), _fmt_size(size)), "path": dst, "files": files, "size": size}


def listing(path, limit=500):
    src = _real(path)
    if not os.path.isfile(src):
        return {"ok": False, "text": "zip 文件不存在：%s" % (path or "")}
    try:
        with zipfile.ZipFile(src) as zf:
            infos = zf.infolist()
            total = sum(max(0, info.file_size) for info in infos)
            show = infos[:max(1, min(5000, int(limit or 500)))]
            lines = ["%s：%d 项，解压后约 %s" % (src, len(infos), _fmt_size(total))]
            for info in show:
                flag = "  加密" if info.flag_bits & 0x1 else ""
                if info.is_dir():
                    lines.append("[DIR]  %s%s" % (info.filename, flag))
                else:
                    lines.append("[%s / %s]  %s%s" % (_fmt_size(info.file_size), _fmt_size(info.compress_size), info.filename, flag))
            if len(infos) > len(show):
                lines.append("... 还有 %d 项未显示" % (len(infos) - len(show)))
            return {"ok": True, "text": "\n".join(lines), "entries": len(infos)}
    except Exception as e:
        return {"ok": False, "text": "读取 zip 失败：" + short_err(e)}


def extract(path, dest="", overwrite=False):
    src = _real(path)
    if not os.path.isfile(src):
        return {"ok": False, "text": "zip 文件不存在：%s" % (path or "")}
    try:
        zf = zipfile.ZipFile(src)
    except Exception as e:
        return {"ok": False, "text": "不是可读的 zip：" + short_err(e)}
    try:
        infos = zf.infolist()
        if len(infos) > MAX_ENTRIES:
            return {"ok": False, "text": "zip 条目太多（%d），超过上限 %d，已拒绝解压" % (len(infos), MAX_ENTRIES)}
        planned = sum(max(0, info.file_size) for info in infos if not info.is_dir())
        if planned > MAX_TOTAL:
            return {"ok": False, "text": "zip 解压后约 %s，超过上限 %s，已拒绝解压" % (_fmt_size(planned), _fmt_size(MAX_TOTAL))}
        target = _real(dest or os.path.splitext(src)[0])
        if not target:
            return {"ok": False, "text": "目标目录无效"}
        if os.path.exists(target) and not os.path.isdir(target):
            return {"ok": False, "text": "目标路径是文件，不是目录：%s" % target}
        try:
            os.makedirs(target, exist_ok=True)
        except Exception as e:
            return {"ok": False, "text": "创建目标目录失败：" + short_err(e)}
        root = _real(target)
        extracted = 0
        skipped = 0
        blocked = []
        failed = []
        total = 0
        too_big = False
        for info in infos:
            parts = _safe_parts(info.filename)
            if parts is None:
                blocked.append(info.filename)
                continue
            if not parts:
                continue
            if stat.S_ISLNK(info.external_attr >> 16):
                blocked.append(info.filename)
                continue
            out = _real(os.path.join(root, *parts))
            if not _inside(root, out):
                blocked.append(info.filename)
                continue
            if info.is_dir():
                try:
                    os.makedirs(out, exist_ok=True)
                except Exception as e:
                    failed.append("%s: %s" % (info.filename, short_err(e)))
                continue
            parent = os.path.dirname(out)
            try:
                os.makedirs(parent, exist_ok=True)
            except Exception as e:
                failed.append("%s: %s" % (info.filename, short_err(e)))
                continue
            if os.path.exists(out):
                if not overwrite:
                    skipped += 1
                    continue
                if os.path.isdir(out):
                    skipped += 1
                    continue
                try:
                    os.remove(out)
                except Exception as e:
                    failed.append("%s: %s" % (info.filename, short_err(e)))
                    continue
            tmp = ""
            try:
                fd, tmp = tempfile.mkstemp(prefix=".lizard-zip-", dir=parent)
                os.close(fd)
                with zf.open(info) as reader, open(tmp, "wb") as writer:
                    while True:
                        chunk = reader.read(1024 * 1024)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > MAX_TOTAL:
                            too_big = True
                            break
                        writer.write(chunk)
                if too_big:
                    raise ValueError("解压总量超过上限")
                os.replace(tmp, out)
                extracted += 1
            except Exception as e:
                failed.append("%s: %s" % (info.filename, short_err(e)))
                try:
                    if tmp:
                        os.remove(tmp)
                except Exception:
                    pass
            if too_big:
                break
        lines = ["解压到 %s：成功 %d 个，跳过已存在 %d 个" % (root, extracted, skipped)]
        if blocked:
            lines.append("已拦下不安全路径 %d 个：%s" % (len(blocked), "；".join(blocked[:5])))
        if failed:
            lines.append("失败 %d 个：%s" % (len(failed), "；".join(failed[:5])))
        if too_big:
            lines.append("解压总量超过上限 %s，已停止；已解出的文件保留" % _fmt_size(MAX_TOTAL))
        return {"ok": not blocked and not failed and not too_big, "text": "\n".join(lines), "dest": root, "extracted": extracted, "skipped": skipped, "blocked": len(blocked), "failed": len(failed)}
    finally:
        try:
            zf.close()
        except Exception:
            pass


def digest(path, algo="sha256"):
    src = _real(path)
    if not os.path.isfile(src):
        return {"ok": False, "text": "文件不存在：%s" % (path or "")}
    key = str(algo or "sha256").strip().lower().replace("-", "")
    if key not in ALGOS:
        return {"ok": False, "text": "不支持的算法 %s；可用：%s" % (algo, "、".join(ALGOS))}
    h = hashlib.new(key)
    try:
        with open(src, "rb") as f:
            for chunk in iter(lambda: f.read(1024 * 1024), b""):
                h.update(chunk)
        size = os.path.getsize(src)
    except Exception as e:
        return {"ok": False, "text": "计算哈希失败：" + short_err(e)}
    return {"ok": True, "text": "%s  %s  %s" % (key.upper(), h.hexdigest(), src), "algo": key, "hash": h.hexdigest(), "size": size}
