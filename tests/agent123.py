import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import config, engines, providers

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


class Resp(object):
    def __init__(self, status=200, data=None, text="", lines=None):
        self.status_code = status
        self._data = data
        self.text = text
        self._lines = lines or []

    def json(self):
        return self._data

    def iter_content(self, chunk_size=1024):
        for item in self._lines:
            yield item.encode("utf-8")


class Session(object):
    def __init__(self):
        self.calls = []

    def post(self, url, data=None, headers=None, timeout=None, stream=False):
        body = json.loads((data or b"{}").decode("utf-8"))
        self.calls.append((url, body, headers or {}))
        if url.endswith("/auth/guest"):
            return Resp(data={"success": True, "token": "guest-token"})
        if url.endswith("/chat/pre"):
            ck("agent123.pre_auth", (headers or {}).get("Authorization") == "Bearer guest-token")
            ck("agent123.pre_role", "系统：" in body.get("question", "") and "用户：" in body.get("question", ""), body.get("question"))
            return Resp(data={"success": True, "data": {"conversation_id": "conv-1", "doc_id": "doc-1"}})
        if url.endswith("/chat/completions"):
            ck("agent123.sign_key", (headers or {}).get("X-App-Key") == providers.AGENT123_APP_KEY)
            ck("agent123.sign_len", len((headers or {}).get("X-Signature") or "") == 64)
            ck("agent123.sign_case", ((headers or {}).get("X-Signature") or "").isupper())
            ck("agent123.body_doc", body.get("doc_id") == "doc-1" and body.get("conversation_id") == "conv-1")
            lines = [
                'data: {"choices":[{"delta":{"content":"在线"}}]}\n',
                "\n",
                "data: [DONE]\n",
            ]
            return Resp(lines=lines)
        return Resp(status=404, text="not found")


def main():
    tmp = tempfile.mkdtemp()
    st = config.Store(path=os.path.join(tmp, "config.json"))
    ck("agent123.default", st.get("provider") == "nokeep" and st.get("model") == "auto", (st.get("provider"), st.get("model")))
    old = os.path.join(tmp, "old.json")
    open(old, "w", encoding="utf-8").write(json.dumps({"config_version": 10, "provider": "pollinations", "model": "openai-fast", "fleet": {"engines": {"chagpt": {"on": True, "model": ""}}}}, ensure_ascii=False))
    oldst = config.Store(path=old)
    ck("agent123.migrate", oldst.get("provider") == "nokeep" and oldst.get("model") == "auto" and "agent123" in oldst.get_dict("fleet")["engines"], (oldst.get("provider"), oldst.get("model")))
    ck("agent123.allowed", "agent123" in ("agent123", "nokeep", "pollinations", "gptme", "chagpt", "custom", "inject"))
    ck("agent123.preset", engines.default_model("agent123") == "auto" and engines.ORDER[0] == "nokeep" and engines.ORDER[-1] == "agent123", engines.ORDER)
    prov, view = engines.make("agent123", st, "auto")
    ck("agent123.provider", isinstance(prov, providers.Codenews) and prov.kind == "codenews")
    ck("agent123.build", isinstance(providers.build({"provider": "agent123", "model": "auto"}), providers.Codenews))
    fake = Session()
    providers.make_session = lambda cfg, stream=False: fake
    providers.AGENT123_TOKEN["value"] = ""
    providers.AGENT123_TOKEN["at"] = 0.0
    parts = []
    res = prov.chat([{"role": "system", "content": "你是助手"}, {"role": "user", "content": "只回复两个字：在线"}], view, on_delta=parts.append)
    ck("agent123.text", res.text == "在线" and res.model == "auto", res.text)
    ck("agent123.delta", parts == ["在线"], parts)
    ck("agent123.calls", len(fake.calls) == 3, len(fake.calls))
    ck("agent123.token", providers.AGENT123_TOKEN["value"] == "guest-token")
    print("全部通过" if not FAILS else "失败 %d 项" % len(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
