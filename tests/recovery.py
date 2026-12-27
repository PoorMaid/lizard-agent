import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import recovery

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def main():
    ck("recovery.transient", recovery.classify("连接超时，请稍后重试") == "transient")
    ck("recovery.429", recovery.classify("HTTP 429 too many requests") == "transient")
    ck("recovery.locked", recovery.classify("文件被占用 WinError 32") == "transient")
    ck("recovery.blocked", recovery.classify("权限规则禁止：fs_write") == "blocked")
    ck("recovery.denied", recovery.classify("用户拒绝执行 sh_run") == "blocked")
    ck("recovery.missing", recovery.classify("No such file or directory") == "missing")
    ck("recovery.permission", recovery.classify("Permission denied") == "permission")
    ck("recovery.unknown", recovery.classify("语法错误") == "unknown")
    ck("recovery.safe", recovery.safe_tool("fs_read") and recovery.safe_tool("web_get") and not recovery.safe_tool("sh_run"))
    ck("recovery.retry_once", recovery.can_retry("fs_read", "连接超时", 0, 1) and not recovery.can_retry("fs_read", "连接超时", 1, 1))
    ck("recovery.no_risky", not recovery.can_retry("sh_run", "连接超时", 0, 1) and not recovery.can_retry("fs_write", "超时", 0, 1))
    ck("recovery.delay", recovery.delay(0) > 0 and recovery.delay(1) > recovery.delay(0) and recovery.delay(9) <= 2.0)
    ck("recovery.hint", "临时" in recovery.hint("fs_read", "超时") and "权限" in recovery.hint("fs_read", "Permission denied"))
    print("\n失败 %d 项" % len(FAILS))
    if FAILS:
        print("失败项：" + ", ".join(FAILS))
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
