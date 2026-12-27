import json
import os
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import tools

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


class Handler(BaseHTTPRequestHandler):
    def _send(self, code, body, ctype="text/plain"):
        raw = body.encode("utf-8") if isinstance(body, str) else body
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self):
        if self.path == "/hello":
            self._send(200, "HELLO")
        elif self.path == "/json":
            self._send(200, json.dumps({"ok": True, "value": 7}), "application/json")
        elif self.path == "/auth":
            self._send(200, self.headers.get("X-Test") or "")
        elif self.path == "/long":
            self._send(200, "X" * 500)
        elif self.path == "/html":
            self._send(200, "<html><script>bad()</script><body>Hello <b>World</b></body></html>", "text/html")
        else:
            self._send(404, "NOPE")

    def do_POST(self):
        try:
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n).decode("utf-8", errors="replace")
        except Exception:
            body = ""
        self._send(200, body, self.headers.get("Content-Type") or "text/plain")

    def log_message(self, *_a):
        pass


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    srv.daemon_threads = True
    th = threading.Thread(target=srv.serve_forever, daemon=True)
    th.start()
    base = "http://127.0.0.1:%d" % srv.server_address[1]
    try:
        r = tools.http_request(base + "/hello")
        ck("http.get", r.get("ok") and "HELLO" in r.get("text", ""), r)
        r = tools.http_request(base + "/json")
        ck("http.json_resp", r.get("ok") and '"ok": true' in r.get("text", ""), r)
        r = tools.http_request(base + "/auth", headers={"X-Test": "TOKEN-1"})
        ck("http.headers", r.get("ok") and "TOKEN-1" in r.get("text", ""), r)
        r = tools.http_request(base + "/echo", method="POST", body="BODY-1")
        ck("http.post", r.get("ok") and "BODY-1" in r.get("text", ""), r)
        r = tools.http_request(base + "/echo", method="POST", json_body={"a": 1})
        ck("http.json_body", r.get("ok") and '"a"' in r.get("text", ""), r)
        r = tools.http_request(base + "/long", max_chars=200)
        ck("http.truncate", r.get("ok") and "截断" in r.get("text", ""), r)
        r = tools.web_get(base + "/html")
        ck("http.web_get", r.get("ok") and "Hello World" in r.get("text", "") and "script" not in r.get("text", "").lower(), r)
        r = tools.http_request(base + "/hello", method="GET", body="X")
        ck("http.get_body", not r.get("ok"), r)
        r = tools.http_request("")
        ck("http.empty", not r.get("ok"), r)
        r = tools.run("http_request", {"url": base + "/hello"}, cfg=None)
        ck("http.tool_run", r.get("ok") and "HELLO" in r.get("text", ""), r)
    finally:
        srv.shutdown()
        srv.server_close()
    print("\n失败 %d 项" % len(FAILS))
    if FAILS:
        print("失败项：" + ", ".join(FAILS))
        return 1
    print("全部通过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
