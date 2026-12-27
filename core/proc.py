import os
import subprocess

IS_WIN = os.name == "nt"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0) if IS_WIN else 0
NEW_GROUP = getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) if IS_WIN else 0


def flags(extra=0):
    try:
        extra = int(extra or 0)
    except Exception:
        extra = 0
    if IS_WIN:
        return NO_WINDOW | extra
    return extra


def run(cmd, **kwargs):
    kwargs["creationflags"] = flags(kwargs.get("creationflags"))
    return subprocess.run(cmd, **kwargs)


def popen(cmd, **kwargs):
    kwargs["creationflags"] = flags(kwargs.get("creationflags"))
    return subprocess.Popen(cmd, **kwargs)
