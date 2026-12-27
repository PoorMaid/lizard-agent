import json
import threading
import time

from . import capabilities
from .logs import LOG

LOCK = threading.RLock()
JOBS = {}
ORDER = []
SEQ = 0
KEEP = 40
ALIVE_MAX = 6
TEXT_MAX = 20000


class Job(object):
    def __init__(self, tool, args, owner, cfg, label):
        self.id = ""
        self.tool = tool
        self.args = dict(args or {})
        self.owner = owner or ""
        self.label = label or tool
        self.cfg = cfg
        self.cancel = threading.Event()
        self.started = time.time()
        self.ended = None
        self.ok = None
        self.text = ""
        self.delivered = False
        self.thread = None
        self.cp = None

    def alive(self):
        return self.thread is not None and self.thread.is_alive()

    def elapsed(self):
        return round((self.ended or time.time()) - self.started, 1)

    def run(self):
        from . import checkpoints, project, tools, workspace
        try:
            with workspace.scope(project.workdir(self.cfg)):
                if self.tool in ("fs_write", "fs_edit") and self.args.get("path"):
                    try:
                        self.cp = checkpoints.begin(self.cfg, self.owner, "后台：" + (self.label or self.tool))
                        checkpoints.snap(self.cp, workspace.resolve(self.args.get("path")), self.tool)
                    except Exception:
                        self.cp = None
                out = tools.run(self.tool, self.args, allow_shell=bool((self.cfg or {}).get("allow_shell", True) if hasattr(self.cfg, "get") else True), allow_write=bool((self.cfg or {}).get("allow_write", True) if hasattr(self.cfg, "get") else True), cfg=self.cfg)
            self.ok = bool(out.get("ok"))
            self.text = str(out.get("text") or "")[:TEXT_MAX]
        except Exception as e:
            self.ok = False
            self.text = "后台作业异常：%s" % str(e)[:400]
            LOG.warn("jobs", "%s 异常：%s" % (self.tool, e))
        finally:
            if self.cp:
                try:
                    checkpoints.finish(self.cp, self.text[:120])
                except Exception:
                    pass
            self.ended = time.time()


def _next_id():
    global SEQ
    with LOCK:
        SEQ += 1
        return "%04x" % (SEQ & 0xFFFF)


def _trim():
    with LOCK:
        dead = [j for j in JOBS.values() if j.ended is not None]
        if len(dead) <= KEEP:
            return
        dead.sort(key=lambda j: j.ended)
        for j in dead[:len(dead) - KEEP]:
            JOBS.pop(j.id, None)
            try:
                ORDER.remove(j.id)
            except ValueError:
                pass


def start(tool, args=None, owner="", cfg=None, label=""):
    tool = str(tool or "").strip()
    from . import policy, rules, tools
    meta = tools.meta_of(tool, cfg)
    if meta is None:
        return None, "没有这个工具：%s" % tool
    if meta.get("special"):
        return None, "%s 要跟当前对话配合（提问/计划/流程），不能单独丢到后台" % tool
    hit = rules.denied(cfg or {}, tool, args or {})
    if hit:
        return None, "权限规则禁止后台跑 %s（规则 #%s）" % (tool, hit["id"])
    trusted = rules.verdict(cfg or {}, tool, args or {}) == "allow"
    if meta.get("risky") and policy.mode_of(cfg or {}) != "yolo" and not trusted:
        return None, "%s 会改系统或文件，后台不经确认不能跑。切到「放开」权限、加 allow 规则，或在前台对话里做。" % tool
    with LOCK:
        alive = [j for j in JOBS.values() if j.alive()]
    if len(alive) >= ALIVE_MAX:
        return None, "后台已经有 %d 个在跑，先等几个完成（job_list）或取消（job_cancel）再开新的" % len(alive)
    job = Job(tool, args, owner, cfg, label)
    job.id = _next_id()
    job.thread = threading.Thread(target=job.run, daemon=True)
    job.thread.name = "job-" + job.id
    with LOCK:
        JOBS[job.id] = job
        ORDER.append(job.id)
    job.thread.start()
    _trim()
    LOG.info("jobs", "后台作业 #%s %s 开跑" % (job.id, tool))
    return job, ""


def get(job_id):
    with LOCK:
        return JOBS.get(str(job_id or "").strip().lstrip("#"))


def listing(owner=None):
    with LOCK:
        jobs = [JOBS[i] for i in ORDER if i in JOBS]
    if owner:
        jobs = [j for j in jobs if j.owner == owner]
    jobs.sort(key=lambda j: -j.started)
    return jobs


def result(job_id, wait=0, cancel=None):
    job = get(job_id)
    if job is None:
        return {"ok": False, "text": "没有这个后台作业：%s" % job_id, "state": "missing"}
    wait = max(0.0, min(120.0, float(wait or 0)))
    end = time.time() + wait
    while job.alive() and time.time() < end:
        if cancel is not None and cancel.is_set():
            break
        time.sleep(0.2)
    if job.alive():
        return {"ok": True, "text": "还在跑（%s，已 %.1fs）：%s" % (job.id, job.elapsed(), brief(job.args)), "state": "running"}
    return {"ok": bool(job.ok), "text": "【%s %s · %s %.1fs】\n%s" % (job.id, job.label, "完成" if job.ok else "失败", job.elapsed(), job.text or "（没有输出）"), "state": "done"}


def cancel(job_id):
    job = get(job_id)
    if job is None:
        return {"ok": False, "text": "没有这个后台作业：%s" % job_id}
    if not job.alive():
        return {"ok": True, "text": "它已经结束了：%s" % ((job.text or "")[:200])}
    job.cancel.set()
    return {"ok": True, "text": "已请求停止 #%s。工具本身可能没法立刻中断，结果会被丢掉。" % job.id}


def take(owner):
    out = []
    with LOCK:
        for i in list(ORDER):
            j = JOBS.get(i)
            if j is None or j.owner != owner or j.alive() or j.delivered or j.cancel.is_set():
                continue
            j.delivered = True
            out.append(j)
    out.sort(key=lambda j: j.started)
    return out


def cancel_all():
    with LOCK:
        items = list(JOBS.values())
    for j in items:
        if j.alive():
            j.cancel.set()


def brief(args):
    try:
        s = json.dumps(args or {}, ensure_ascii=False)
    except Exception:
        s = str(args)
    s = s.replace("\n", " ")
    return s[:90]


def _fmt_jobs(jobs):
    if not jobs:
        return "没有后台作业。用 job_start(tool, args) 把慢活丢到后台，之后照常聊，结果会自己回来。"
    lines = ["后台作业 %d 个：" % len(jobs)]
    for j in jobs:
        state = "跑着" if j.alive() else ("完成" if j.ok else "失败")
        lines.append("- #%s［%s %.1fs］%s(%s)%s" % (j.id, state, j.elapsed(), j.label, brief(j.args), ("　" + (j.text or "")[:60].replace("\n", " ")) if j.ended is not None else ""))
    return "\n".join(lines)


def cap_start(args, ctx):
    job, err = start(args.get("tool"), args.get("args") or {}, owner=ctx.get("owner") or "", cfg=ctx.get("cfg"), label=args.get("label") or "")
    if err:
        return {"ok": False, "text": err}
    return {"ok": True, "text": "已丢到后台：#%s %s(%s)\n你可以继续问别的，或让它做下一件事；它完成后结果会自动接回对话，也能用 job_result(#%s) 主动查。" % (job.id, job.label, brief(job.args), job.id)}


def cap_list(args, ctx):
    return {"ok": True, "text": _fmt_jobs(listing(ctx.get("owner") or None))}


def cap_result(args, ctx):
    return result(args.get("id"), args.get("wait") or 0, cancel=ctx.get("cancel"))


def cap_cancel(args, ctx):
    return cancel(args.get("id"))


def cap_sleep(args, ctx):
    try:
        sec = float(args.get("seconds") or 0)
    except Exception:
        sec = 0
    sec = max(0.2, min(300.0, sec))
    cancel = ctx.get("cancel")
    end = time.time() + sec
    while time.time() < end:
        if cancel is not None and getattr(cancel, "is_set", lambda: False)():
            return {"ok": False, "text": "等待被停止"}
        time.sleep(min(0.25, max(0.05, end - time.time())))
    return {"ok": True, "text": "已等待 %.1f 秒，继续。" % sec}


capabilities.add("sleep", "先等一会儿再继续（后台计时，0.2~300 秒），用来等命令跑完、下载、外部状态变化", "seconds", cap_sleep, group="运行时")
capabilities.add("job_start", "把慢工具放到后台跑，立刻返回作业号，对话不被占住；完成后结果自动接回，参数 tool, args, label", "tool, args, label", cap_start, group="运行时")
capabilities.add("job_list", "看本会话的后台作业（跑着 / 完成 / 失败、耗时、摘要）", "", cap_list, group="运行时")
capabilities.add("job_result", "查一个后台作业的结果；wait 秒内等它完成（最多 120），参数 id, wait", "id, wait", cap_result, group="运行时")
capabilities.add("job_cancel", "叫停一个还在跑的后台作业，参数 id", "id", cap_cancel, group="运行时")
