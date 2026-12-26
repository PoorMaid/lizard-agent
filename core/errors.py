import json
import os

from .providers import ProviderError, short_err


class Kind(object):
    AUTH = "auth"
    RATE = "rate"
    NET = "net"
    SERVER = "server"
    CONFIG = "config"
    PERM = "perm"
    MISSING = "missing"
    DATA = "data"
    CANCEL = "cancel"
    UNKNOWN = "unknown"


RULES = {
    Kind.AUTH: ("线路要登录或 key 无效", "去设置检查 key / Cookie，或换一条线路"),
    Kind.RATE: ("请求太频繁被限流", "等几秒会自动重试；编队会自动换到别的引擎"),
    Kind.NET: ("网络连不上", "检查网络或代理设置，再点重试"),
    Kind.SERVER: ("对方服务器出错", "稍等重试；反复失败就换线路"),
    Kind.CONFIG: ("配置不对", "打开设置按提示补齐必填项"),
    Kind.PERM: ("没有权限", "换一个路径，或用管理员方式启动"),
    Kind.MISSING: ("找不到文件或程序", "确认路径存在，注意盘符和中文目录"),
    Kind.DATA: ("返回内容不是预期格式", "多是站点改版，去设置重新抓一次接口"),
    Kind.CANCEL: ("已取消", ""),
    Kind.UNKNOWN: ("出错了", "把这段发我，我按日志定位"),
}


def classify(exc):
    text0 = str(exc or "")
    if "已取消" in text0 or "已停止" in text0:
        return Kind.CANCEL
    if isinstance(exc, ProviderError):
        s = getattr(exc, "status", 0)
        msg = str(exc)
        if s in (401, 403):
            return Kind.AUTH
        if s == 429 or "频繁" in msg:
            return Kind.RATE
        if s == 402:
            return Kind.CONFIG
        if s >= 500:
            return Kind.SERVER
        if s == 0 and exc.retryable:
            return Kind.NET
        if s == 0 and not exc.retryable:
            return Kind.CONFIG
        return Kind.UNKNOWN
    if isinstance(exc, (PermissionError,)):
        return Kind.PERM
    if isinstance(exc, (FileNotFoundError, NotADirectoryError)):
        return Kind.MISSING
    if isinstance(exc, (json.JSONDecodeError,)):
        return Kind.DATA
    if isinstance(exc, (TimeoutError, ConnectionError, OSError)) and not isinstance(exc, FileNotFoundError):
        name = type(exc).__name__
        if "Timeout" in name or "Connection" in name:
            return Kind.NET
        return Kind.UNKNOWN
    text = str(exc or "")
    if "已取消" in text or "已停止" in text:
        return Kind.CANCEL
    if "429" in text or "频繁" in text:
        return Kind.RATE
    if "401" in text or "403" in text:
        return Kind.AUTH
    if "超时" in text:
        return Kind.NET
    return Kind.UNKNOWN


def humanize(exc, extra=""):
    kind = classify(exc)
    title, hint = RULES.get(kind, RULES[Kind.UNKNOWN])
    if isinstance(exc, ProviderError):
        detail = str(exc)
    else:
        detail = short_err(exc) if not isinstance(exc, str) else exc[:300]
    if extra:
        detail = (detail + " | " + extra)[:400]
    return {"kind": kind, "title": title, "detail": detail, "hint": hint, "retryable": kind in (Kind.RATE, Kind.NET, Kind.SERVER)}


def line(exc, extra=""):
    r = humanize(exc, extra)
    tail = ("　" + r["hint"]) if r["hint"] else ""
    return "%s：%s%s" % (r["title"], r["detail"], tail)


def check_dirs(paths):
    bad = []
    for p in paths:
        try:
            if not os.path.isdir(p):
                bad.append(p)
        except Exception:
            bad.append(p)
    return bad
