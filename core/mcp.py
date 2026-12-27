import json
import os
import queue
import shutil
import subprocess
import threading
import time

PROTO = "2025-06-18"
PREFIX = "mcp__"
DEFAULT_TIMEOUT = 30
CALL_TIMEOUT = 120
ERR_KEEP = 4000


class MCPError(Exception):
    pass


def _argv(cmd, args):
    if os.name != "nt":
        return [cmd] + list(args)
    path = shutil.which(cmd) or cmd
    low = str(path).lower()
    if low.endswith((".cmd", ".bat")):
        return [os.environ.get("COMSPEC") or "cmd.exe", "/c", path] + list(args)
    return [path] + list(args)


class Server(object):
    def __init__(self, spec):
        self.spec = spec or {}
        self.name = str(self.spec.get("name") or "").strip()
        self.proc = None
        self.tools = []
        self.pending = {}
        self.lock = threading.RLock()
        self.next_id = 0
        self.err = ""
        self.caps = {}
        self.ready = False
        self.started_at = 0.0

    def _read(self):
        stream = self.proc.stdout
        while True:
            try:
                line = stream.readline()
            except Exception:
                break
            if not line:
                break
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
            except Exception:
                continue
            mid = msg.get("id")
            if mid is None:
                continue
            with self.lock:
                slot = self.pending.get(mid)
            if slot is not None:
                slot.put(msg)
        with self.lock:
            self.ready = False

    def _drain_err(self):
        stream = self.proc.stderr
        while True:
            try:
                line = stream.readline()
            except Exception:
                break
            if not line:
                break
            self.err = (self.err + line)[-ERR_KEEP:]

    def _send(self, obj):
        data = json.dumps(obj, ensure_ascii=False) + "\n"
        self.proc.stdin.write(data)
        self.proc.stdin.flush()

    def request(self, method, params=None, timeout=DEFAULT_TIMEOUT):
        with self.lock:
            self.next_id += 1
            mid = self.next_id
            slot = queue.Queue()
            self.pending[mid] = slot
        try:
            self._send({"jsonrpc": "2.0", "id": mid, "method": method, "params": params or {}})
        except Exception as e:
            with self.lock:
                self.pending.pop(mid, None)
            raise MCPError("发不出去：%s" % str(e)[:200])
        try:
            msg = slot.get(timeout=timeout)
        except queue.Empty:
            with self.lock:
                self.pending.pop(mid, None)
            raise MCPError("%s 等了 %ds 没回应%s" % (method, timeout, ("；stderr：" + self.err[-400:]) if self.err else ""))
        if "error" in msg:
            err = msg.get("error") or {}
            raise MCPError("%s 报错 %s：%s" % (method, err.get("code"), err.get("message")))
        return msg.get("result") or {}

    def notify(self, method, params=None):
        try:
            self._send({"jsonrpc": "2.0", "method": method, "params": params or {}})
        except Exception:
            pass

    def start(self):
        cmd = str(self.spec.get("command") or "").strip()
        if not cmd:
            raise MCPError("服务 %s 没写 command" % (self.name or "?"))
        argv = _argv(cmd, [str(a) for a in (self.spec.get("args") or [])])
        env = os.environ.copy()
        for k, v in (self.spec.get("env") or {}).items():
            env[str(k)] = str(v)
        cwd = self.spec.get("cwd") or None
        popen_kw = dict(stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace", bufsize=1, env=env, cwd=cwd)
        if os.name == "nt":
            popen_kw["creationflags"] = 0x08000000
        try:
            self.proc = subprocess.Popen(argv, **popen_kw)
        except FileNotFoundError:
            raise MCPError("找不到命令 %s，装好它或把 command 改成完整路径" % cmd)
        except Exception as e:
            raise MCPError("起不来：%s" % str(e)[:200])
        threading.Thread(target=self._read, daemon=True).start()
        threading.Thread(target=self._drain_err, daemon=True).start()
        res = self.request("initialize", {
            "protocolVersion": PROTO,
            "capabilities": {"roots": {"listChanged": False}, "sampling": {}},
            "clientInfo": {"name": "lizard-agent", "version": "1.7"},
        }, timeout=25)
        self.caps = res.get("capabilities") or {}
        self.notify("notifications/initialized")
        self.ready = True
        self.started_at = time.time()
        self.refresh(res.get("protocolVersion") or PROTO)

    def refresh(self, _proto=None):
        self._cursor = None
        tools = []
        for _ in range(8):
            params = {"cursor": self._cursor} if self._cursor else {}
            res = self.request("tools/list", params, timeout=25)
            tools.extend(res.get("tools") or [])
            self._cursor = res.get("nextCursor")
            if not self._cursor:
                break
        self.tools = tools
        return tools

    def resources(self):
        if "resources" not in (self.caps or {}):
            return []
        res = self.request("resources/list", {}, timeout=20)
        return res.get("resources") or []

    def read_resource(self, uri):
        if "resources" not in (self.caps or {}):
            raise MCPError("%s 没声明 resources 能力" % self.name)
        res = self.request("resources/read", {"uri": uri}, timeout=60)
        chunks = []
        for c in res.get("contents") or []:
            if "text" in c:
                chunks.append(str(c.get("text") or "")[:20000])
            elif c.get("blob"):
                chunks.append("[二进制资源 %s，base64 %d 字符]" % (c.get("uri") or uri, len(c.get("blob") or "")))
        return "\n".join(chunks).strip() or "(这个资源没有文本内容)"

    def call(self, tool, arguments, timeout=CALL_TIMEOUT):
        res = self.request("tools/call", {"name": tool, "arguments": arguments or {}}, timeout=timeout)
        chunks = []
        for c in res.get("content") or []:
            kind = c.get("type")
            if kind == "text":
                chunks.append(c.get("text") or "")
            elif kind == "image":
                chunks.append("[图片 %s，约 %s 字节，未在对话里展开]" % (c.get("mimeType") or "image", len(c.get("data") or "")))
            elif kind == "resource":
                chunks.append("[资源 %s]" % ((c.get("resource") or {}).get("uri") or ""))
            else:
                chunks.append(json.dumps(c, ensure_ascii=False)[:400])
        text = "\n".join(x for x in chunks if str(x).strip()).strip()
        if not text:
            text = json.dumps(res, ensure_ascii=False)[:2000]
        if res.get("isError"):
            return False, text
        return True, text

    def close(self):
        self.ready = False
        try:
            if self.proc and self.proc.stdin:
                self.proc.stdin.close()
        except Exception:
            pass
        try:
            if self.proc and self.proc.poll() is None:
                self.proc.terminate()
        except Exception:
            pass

    def alive(self):
        return bool(self.proc and self.proc.poll() is None and self.ready)


SERVERS = {}
LOCK = threading.RLock()


def specs(cfg):
    raw = (cfg.get("mcp_servers", []) if cfg is not None else []) or []
    out = []
    for it in raw:
        if not isinstance(it, dict):
            continue
        name = str(it.get("name") or "").strip()
        if not name or it.get("enabled") is False:
            continue
        out.append(it)
    return out


def _spec(name, cfg):
    for it in specs(cfg):
        if str(it.get("name")).strip() == name:
            return it
    return None


def get(name, cfg, restart=False):
    with LOCK:
        srv = SERVERS.get(name)
        if srv is not None and srv.alive() and not restart:
            return srv
        spec = _spec(name, cfg)
        if spec is None:
            raise MCPError("没有配置这台服务：%s" % name)
        if srv is not None:
            srv.close()
        srv = Server(spec)
        SERVERS[name] = srv
        srv.start()
        return srv


def discover(name, cfg):
    srv = get(name, cfg)
    return srv.tools


def status(cfg):
    rows = []
    for spec in specs(cfg):
        name = str(spec.get("name")).strip()
        with LOCK:
            srv = SERVERS.get(name)
        if srv is None:
            rows.append({"name": name, "state": "未启动", "tools": 0, "err": ""})
        elif srv.alive():
            rows.append({"name": name, "state": "在线", "tools": len(srv.tools), "err": ""})
        else:
            rows.append({"name": name, "state": "掉线", "tools": len(srv.tools), "err": srv.err[-300:]})
    return rows


def call(full_name, args, cfg):
    body = str(full_name or "")[len(PREFIX):]
    if "__" not in body:
        return False, "MCP 工具名要写成 mcp__服务名__工具名，收到 %s" % full_name
    server, tool = body.split("__", 1)
    try:
        srv = get(server, cfg)
    except MCPError as e:
        return False, str(e)
    try:
        return srv.call(tool, args)
    except MCPError as e:
        return False, "%s/%s 调用失败：%s" % (server, tool, e)


def resources(name, cfg):
    srv = get(name, cfg)
    return srv.resources()


def read_resource(name, uri, cfg):
    srv = get(name, cfg)
    return srv.read_resource(uri)


def doc(cfg):
    rows = []
    for spec in specs(cfg):
        name = str(spec.get("name")).strip()
        with LOCK:
            srv = SERVERS.get(name)
        if srv is None or not srv.tools:
            continue
        for t in srv.tools:
            schema = t.get("inputSchema") or {}
            req = schema.get("required") or []
            props = ",".join(list((schema.get("properties") or {}).keys())[:8])
            rows.append("- %s%s__%s(%s)：%s" % (PREFIX, name, t.get("name"), props + ("；必填 " + "/".join(req) if req else ""), (t.get("description") or "")[:90]))
    return "\n".join(rows)


def close_all():
    with LOCK:
        for srv in list(SERVERS.values()):
            try:
                srv.close()
            except Exception:
                pass
        SERVERS.clear()
