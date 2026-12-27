import os
import sys
import tempfile
import threading

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import netfile, proc


def ck(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(extra)[:300]) if extra and not ok else ""))
    if not ok:
        raise SystemExit(1)


def main():
    ck("proc.flags_int", isinstance(proc.flags(), int))
    ck("proc.flags_merge", proc.flags(proc.NEW_GROUP) == (proc.NO_WINDOW | proc.NEW_GROUP))
    r = proc.run([sys.executable, "-c", "print('proc-ok')"], capture_output=True, timeout=10)
    ck("proc.run", r.returncode == 0 and b"proc-ok" in (r.stdout or b""), r)
    p = proc.popen([sys.executable, "-c", "print('popen-ok')"], stdout=-1, stderr=-1)
    out, _err = p.communicate(timeout=10)
    ck("proc.popen", p.returncode == 0 and b"popen-ok" in (out or b""), out)
    class Resp:
        def __init__(self, status=200, chunks=None):
            self.status_code = status
            self.headers = {"Content-Length": "4"} if chunks else {}
            self.chunks = chunks or []
            self.closed = False
        def iter_content(self, size):
            for x in self.chunks:
                yield x
        def close(self):
            self.closed = True
    old = netfile.requests.get
    try:
        resp = Resp(200, [b"ab", b"cd"])
        netfile.requests.get = lambda *a, **k: resp
        path = os.path.join(tempfile.mkdtemp(), "x.bin")
        seen = []
        ok, err = netfile.download("http://example/x", path, on_progress=lambda s, p, t: seen.append((s, p, t)), min_bytes=1)
        ck("netfile.download", ok and open(path, "rb").read() == b"abcd" and resp.closed and seen, (ok, err, seen))
        resp = Resp(404)
        netfile.requests.get = lambda *a, **k: resp
        ok, err = netfile.download("http://example/x", path, min_bytes=1)
        ck("netfile.status_close", not ok and "HTTP 404" in err and resp.closed, (ok, err, resp.closed))
        resp = Resp(200, [b"abcdef"])
        netfile.requests.get = lambda *a, **k: resp
        cancel = threading.Event()
        cancel.set()
        ok, err = netfile.download("http://example/x", path, cancel=cancel, min_bytes=1)
        ck("netfile.cancel_close", not ok and "已取消" in err and resp.closed, (ok, err, resp.closed))
    finally:
        netfile.requests.get = old
    print("失败 0 项")
    print("全部通过")


if __name__ == "__main__":
    main()
