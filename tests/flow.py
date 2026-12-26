import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core.config import Sessions, Store
from core.tasks import TaskManager
from ui.app import App

FAILS = []


class Rec(object):
    def __init__(self, name):
        self.name = name
        self.calls = []

    def __getattr__(self, item):
        def f(*a, **k):
            self.calls.append((item, a[:2]))
            return None

        return f


class Btn(Rec):
    def __init__(self):
        Rec.__init__(self, "btn")
        self.state = "normal"

    def configure(self, **k):
        if "state" in k:
            self.state = k["state"]


class Steps(object):
    def __init__(self):
        self.data = []
        self.calls = []

    def add(self, item):
        self.data.append(item)
        self.calls.append(item.get("kind"))


class Work(object):
    def __init__(self):
        self.calls = []

    def add(self, item):
        self.calls.append(item)

    def new_turn(self, t):
        self.calls.append(("turn", t))

    def end_turn(self, ok=True):
        self.calls.append(("end", ok))


class Chat(Rec):
    def __init__(self):
        Rec.__init__(self, "chat")
        self.last = ""


class Composer(object):
    def __init__(self):
        self.calls = []
        self.retry_btn = Btn()

    def set_busy(self, v):
        self.calls.append(("busy", v))

    def append_voice(self, t):
        self.calls.append(("voice", t))


class Status(object):
    def __init__(self):
        self.text = ""

    def configure(self, **k):
        self.text = k.get("text", self.text)


class FleetPanel(Rec):
    pass


class VoicePanel(Rec):
    pass


def make_app():
    d = tempfile.mkdtemp()
    a = App.__new__(App)
    a.cfg = Store(path=os.path.join(d, "c.json"))
    a.sessions = Sessions(root=os.path.join(d, "s"), titles=os.path.join(d, "t.json"))
    a.tasks = TaskManager()
    a.chat = Chat()
    a.composer = Composer()
    a.steps = Steps()
    a.work = Work()
    a.status_lbl = Status()
    a.fleet_panel = FleetPanel("fleet")
    a.voice_panel = VoicePanel("voice")
    a.mem = Rec("mem")
    a.plan_panel = Rec("plan")
    a.nb = Rec("nb")
    a.toast_lbl = Status()
    a.sess_items = []
    a.sess_list = Rec("sess_list")
    a.sess_q = Rec("sess_q")
    a.sess_query = ""
    a.busy = True
    a.agent = None
    a.fleet = None
    a.history = []
    a.session_id = "flow-1"
    a.toast_job = None
    a.last_req = {"text": "写个测试", "files": []}
    a.toasts = []
    a.toast = lambda text, ms=2600: a.toasts.append(text)
    a.update_status = lambda: None
    return a


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def test_router():
    a = make_app()
    a.handle("stream", "你好")
    ck("route.stream", ("stream_append", ("你好",)) in a.chat.calls)
    a.handle("reset", None)
    ck("route.reset", any(c[0] == "stream_reset" for c in a.chat.calls))
    a.handle("step", {"kind": "llm", "title": "第 1 步 · 模型思考", "detail": "x", "ok": True})
    ck("route.step", a.steps.data and any(c[0] == "thinking_start" for c in a.chat.calls))
    a.handle("step", {"kind": "tool", "title": "✓ fs_list", "detail": "a", "ok": True})
    ck("route.step_tool", any(c[0] == "thinking_stop" for c in a.chat.calls))
    a.handle("final", "这是最终答案")
    ck("route.final", a.last_answer == "这是最终答案" and any(c[0] == "render_formatted" for c in a.chat.calls))
    ck("route.final_saved", len(a.sessions.load("flow-1")) == 1)
    ck("route.final_meta", any(c[0] == "append_meta" for c in a.chat.calls))
    a.handle("error", "线路要登录或 key 无效：401")
    ck("route.error", any(c[0] == "append_error" for c in a.chat.calls) and a.composer.retry_btn.state == "normal")
    a.handle("retry", (2, "超时", 3))
    ck("route.retry", any(c[0] == "append_warn" for c in a.chat.calls))
    a.handle("mic_text", "帮我读屏幕")
    ck("route.mic_text", ("voice", "帮我读屏幕") in a.composer.calls)
    a.handle("voice_msg", {"ok": True, "engine": "edge"})
    ck("route.voice", any(c[0] == "on_speak" for c in a.voice_panel.calls))
    a.handle("plan_update", [{"text": "第一步", "status": "doing"}])
    ck("route.plan", any(c[0] == "update_items" for c in a.plan_panel.calls))
    a.handle("fleet", {"type": "plan", "steps": []})
    ck("route.fleet", any(c[0] == "on_event" for c in a.fleet_panel.calls))
    a.handle("usage", {})
    ck("route.usage", True)
    a.handle("end", None)
    ck("route.end", a.busy is False and ("busy", False) in a.composer.calls)


def test_task_events():
    a = make_app()
    a.handle("task_ev", {"type": "task_end", "name": "send", "ok": False, "text": "网络连不上"})
    ck("task.err", any(c[0] == "append_error" for c in a.chat.calls))
    a.handle("task_ev", {"type": "task_done", "name": "send"})
    ck("task.done_end", a.busy is False)


def test_sessions_ui():
    a = make_app()
    a.sess_q.get = lambda: "报错"
    a.sessions.append("s2", {"role": "user", "text": "帮我看看报错", "ts": 1})
    a.refresh_sessions()
    ck("ui.search", len(a.sess_items) == 1 and a.sess_items[0]["id"] == "s2")
    a.sessions.rename("s2", "报错排查")
    a.refresh_sessions()
    ck("ui.rename", a.sess_items[0]["title"] == "报错排查")


def main():
    test_router()
    test_task_events()
    test_sessions_ui()
    print("\n%d failed" % len(FAILS))
    if FAILS:
        print("失败项：" + ", ".join(FAILS))
        sys.exit(1)
    print("全部通过")


if __name__ == "__main__":
    main()
