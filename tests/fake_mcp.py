import json
import sys

TOOLS = [
    {"name": "echo", "description": "原样吐回 text 参数，用来验证链路", "inputSchema": {"type": "object", "properties": {"text": {"type": "string"}}, "required": ["text"]}},
    {"name": "boom", "description": "必定报错", "inputSchema": {"type": "object", "properties": {}}},
]


def send(obj):
    sys.stdout.write(json.dumps(obj, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main():
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except Exception:
            continue
        method = msg.get("method")
        mid = msg.get("id")
        if method == "initialize":
            send({"jsonrpc": "2.0", "id": mid, "result": {"protocolVersion": "2025-06-18", "capabilities": {"tools": {"listChanged": False}, "resources": {"listChanged": False}}, "serverInfo": {"name": "fake", "version": "0.1"}}})
        elif method == "notifications/initialized":
            continue
        elif method == "tools/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"tools": TOOLS}})
        elif method == "resources/list":
            send({"jsonrpc": "2.0", "id": mid, "result": {"resources": [{"uri": "fake://readme", "name": "说明", "mimeType": "text/plain", "description": "测试用资源"}]}})
        elif method == "resources/read":
            uri = (msg.get("params") or {}).get("uri")
            if uri != "fake://readme":
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32002, "message": "资源不存在"}})
            else:
                send({"jsonrpc": "2.0", "id": mid, "result": {"contents": [{"uri": uri, "mimeType": "text/plain", "text": "这是 fake 服务的资源正文"}]}})
        elif method == "tools/call":
            params = msg.get("params") or {}
            name = params.get("name")
            args = params.get("arguments") or {}
            if name == "echo":
                send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": "回声：" + str(args.get("text"))}]}})
            elif name == "boom":
                send({"jsonrpc": "2.0", "id": mid, "result": {"content": [{"type": "text", "text": "故意的失败"}], "isError": True}})
            else:
                send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "没有这个工具"}})
        elif mid is not None:
            send({"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": "不支持 " + str(method)}})


if __name__ == "__main__":
    main()
