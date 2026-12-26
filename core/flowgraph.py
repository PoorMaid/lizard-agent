import re
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

from . import checkpoints, tools, workspace
from .logs import LOG

MAX_NODES = 12
MAX_WORKERS = 3
ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,12}$")
TERM_RE = re.compile(r"^([A-Za-z0-9_-]{1,12})\.(ok|fail|done|skip|skipped)$")
TEXT_RE = re.compile(r"^([A-Za-z0-9_-]{1,12})\.(text|output)\s*~=?\s*(.+)$")
SPECIAL_BAN = ("ask_user", "ask_batch", "plan_set", "flow_run")
APPROVE_LOCK = threading.Lock()


class SpecError(Exception):
    pass


def example():
    return (
        '{"tool":"flow_run","args":{"title":"检查并整理","nodes":['
        '{"id":"a","tool":"fs_list","args":{"path":"."},"next":["b","c"]},'
        '{"id":"b","tool":"fs_read","args":{"path":"README.md"}},'
        '{"id":"c","tool":"sh_run","args":{"command":"echo hi"}},'
        '{"id":"d","tool":"log_tail","args":{"n":20},"when":"c.fail","deps":["c"]},'
        '{"id":"f","tool":"fs_exists","args":{"path":"README.md"},"deps":["b","d"]}'
        "]}}"
    )


def _nodes(raw):
    nodes = raw.get("nodes")
    if not isinstance(nodes, list) or not nodes:
        raise SpecError("nodes 必须是非空数组，每项 {\"id\",\"tool\",\"args\",\"deps\"|\"next\",\"when\"}")
    if len(nodes) > MAX_NODES:
        raise SpecError("节点最多 %d 个，现在 %d 个；可拆成两次 flow_run" % (MAX_NODES, len(nodes)))
    plan = {}
    order = []
    for it in nodes:
        if not isinstance(it, dict):
            raise SpecError("每个节点必须是对象")
        nid = str(it.get("id") or "").strip()
        if not ID_RE.match(nid):
            raise SpecError("节点 id 只能是 1~12 位字母数字下划线，收到 %r" % nid)
        if nid in plan:
            raise SpecError("节点 id 重复：%s" % nid)
        name = str(it.get("tool") or "").strip()
        meta = tools.meta_of(name)
        if not meta:
            raise SpecError("节点 %s 用了不存在的工具 %r，可用工具见系统说明" % (nid, name))
        if name in SPECIAL_BAN:
            raise SpecError("节点 %s 不能用 %s（它需要界面交互，不能进流程）" % (nid, name))
        args = it.get("args") or {}
        if not isinstance(args, dict):
            raise SpecError("节点 %s 的 args 必须是对象" % nid)
        deps = it.get("deps")
        if deps is None:
            deps = []
        if not isinstance(deps, list):
            raise SpecError("节点 %s 的 deps 必须是数组" % nid)
        when = it.get("when")
        if when is not None and not isinstance(when, str):
            raise SpecError("节点 %s 的 when 必须是字符串表达式" % nid)
        plan[nid] = {"id": nid, "tool": name, "args": args, "deps": [str(d) for d in deps], "when": (when or "").strip(), "next": [str(x) for x in (it.get("next") or [])], "risky": bool(meta.get("risky"))}
        order.append(nid)
    for nid in order:
        node = plan[nid]
        for d in node["deps"]:
            if d not in plan:
                raise SpecError("节点 %s 依赖了不存在的 %s" % (nid, d))
            if d == nid:
                raise SpecError("节点 %s 不能依赖自己" % nid)
        for t in node["next"]:
            if t not in plan:
                raise SpecError("节点 %s 的 next 指向不存在的 %s" % (nid, t))
            if t == nid:
                raise SpecError("节点 %s 的 next 不能指向自己" % nid)
    for nid in order:
        for t in plan[nid]["next"]:
            if nid not in plan[t]["deps"]:
                plan[t]["deps"].append(nid)
        plan[nid]["next"] = []
    for nid in order:
        node = plan[nid]
        for d in node["deps"]:
            if d == nid:
                raise SpecError("节点 %s 形成了自依赖" % nid)
        if node["when"]:
            for ref in re.findall(r"([A-Za-z0-9_-]{1,12})\.(?:ok|fail|done|skip|skipped|text|output)", node["when"]):
                if ref not in plan:
                    raise SpecError("节点 %s 的 when 引用了不存在的 %s" % (nid, ref))
                if ref == nid:
                    raise SpecError("节点 %s 的 when 不能判断自己" % nid)
                if ref not in node["deps"]:
                    node["deps"].append(ref)
    _acyclic(plan)
    return plan


def _acyclic(plan):
    indeg = {k: len(v["deps"]) for k, v in plan.items()}
    ready = [k for k, v in indeg.items() if v == 0]
    seen = 0
    while ready:
        cur = ready.pop()
        seen += 1
        for nid, node in plan.items():
            if cur in node["deps"]:
                indeg[nid] -= 1
                if indeg[nid] == 0:
                    ready.append(nid)
    if seen != len(plan):
        raise SpecError("节点之间形成了环，流程必须是单向的 DAG")


def parse(raw):
    if not isinstance(raw, dict):
        return None, "参数必须是对象"
    try:
        plan = _nodes(raw)
    except SpecError as e:
        return None, str(e)
    return {"title": str(raw.get("title") or "流程").strip()[:60], "nodes": plan}, ""


def _term(expr, results):
    expr = expr.strip()
    neg = False
    while expr.startswith("!"):
        neg = not neg
        expr = expr[1:].strip()
    val = _term_pos(expr, results)
    return (not val) if neg else val


def _term_pos(expr, results):
    m = TEXT_RE.match(expr)
    if m:
        nid, _kind, needle = m.groups()
        res = results.get(nid) or {}
        return str(needle).strip().strip('"').strip("'").lower() in str(res.get("text") or "").lower()
    m = TERM_RE.match(expr)
    if not m:
        raise SpecError("看不懂条件片段：%r（只支持 a.ok / a.fail / a.done / a.skip / a.text~=关键词）" % expr)
    nid, kind = m.groups()
    res = results.get(nid) or {}
    st = res.get("status")
    if kind == "ok":
        return st == "ok"
    if kind == "fail":
        return st == "fail"
    if kind == "done":
        return st in ("ok", "fail")
    return st == "skip"


def evaluate(expr, results):
    text = (expr or "").strip()
    if not text:
        return True
    for part in re.split(r"\|\|", text):
        if all(_term(p, results) for p in re.split(r"&&", part)):
            return True
    return False


def _brief(res, limit=500):
    txt = (res.get("text") or "").strip().replace("\n", " ")
    return txt[:limit]


def run(spec, cfg, hooks=None, cancel=None):
    hooks = hooks or {}
    emit = hooks.get("emit") or (lambda ev: None)
    approve = hooks.get("approve")
    plan_mode = bool(hooks.get("plan_mode"))
    blocked = hooks.get("blocked") or (lambda name: False)
    t0 = time.time()
    plan = spec["nodes"]
    results = {}
    stopped = [False]

    def mark(nid, status, text="", ms=0.0):
        results[nid] = {"id": nid, "tool": plan[nid]["tool"], "status": status, "text": text, "ms": ms}
        emit({"id": nid, "tool": plan[nid]["tool"], "status": status, "text": text[:600], "ms": ms})

    def execute(nid):
        node = plan[nid]
        name, args = node["tool"], node["args"]
        try:
            stop = bool(blocked(name, args))
        except TypeError:
            stop = bool(blocked(name))
        if stop:
            return nid, ("skip", "计划模式只读或规则禁止，跳过这个节点", 0.0)
        if node["risky"] and approve is not None:
            with APPROVE_LOCK:
                ok = bool(approve(name, args))
            if not ok:
                return nid, ("fail", "用户拒绝执行 %s，可换个不需要它的方案" % name, 0.0)
        st = time.time()
        cp = hooks.get("checkpoint")
        try:
            with workspace.scope(hooks.get("workdir") or ""):
                if cp and name in ("fs_write", "fs_edit") and (args or {}).get("path"):
                    try:
                        checkpoints.snap(cp, workspace.resolve((args or {}).get("path")), name)
                    except Exception:
                        pass
                out = tools.run(name, args, allow_shell=bool(cfg.get("allow_shell", True)), allow_write=bool(cfg.get("allow_write", True)), cfg=cfg)
        except Exception as e:
            return nid, ("fail", "工具异常：%s" % str(e)[:300], time.time() - st)
        return nid, ("ok" if out.get("ok") else "fail", out.get("text") or "", time.time() - st)

    pending = list(plan.keys())
    running = {}
    pool = ThreadPoolExecutor(max_workers=MAX_WORKERS)
    try:
        while pending or running:
            if cancel is not None and cancel.is_set():
                stopped[0] = True
                for nid in pending:
                    mark(nid, "skip", "已停止，未执行")
                pending = []
                for fut in list(running):
                    fut.cancel()
                break
            progressed = True
            while progressed:
                progressed = False
                for nid in list(pending):
                    node = plan[nid]
                    if not all(d in results for d in node["deps"]):
                        continue
                    deps = node["deps"]
                    if node["when"]:
                        try:
                            ok = evaluate(node["when"], results)
                        except SpecError as e:
                            pending.remove(nid)
                            mark(nid, "skip", "条件写错：%s" % e)
                            progressed = True
                            continue
                        if not ok:
                            pending.remove(nid)
                            mark(nid, "skip", "条件不满足（%s）" % node["when"])
                            progressed = True
                            continue
                    elif any(results[d]["status"] != "ok" for d in deps):
                        bad = [d for d in deps if results[d]["status"] != "ok"]
                        pending.remove(nid)
                        mark(nid, "skip", "上游 %s 没成功" % "、".join(bad))
                        progressed = True
                        continue
                    pending.remove(nid)
                    running[pool.submit(execute, nid)] = nid
                    progressed = True
            if not running:
                for nid in pending:
                    mark(nid, "skip", "前置条件无法满足")
                pending = []
                break
            done, _ = wait(list(running.keys()), return_when=FIRST_COMPLETED, timeout=1.0)
            for fut in done:
                nid = running.pop(fut)
                try:
                    _nid, (status, text, ms) = fut.result()
                except Exception as e:
                    status, text, ms = "fail", "执行异常：%s" % str(e)[:300], 0.0
                mark(nid, status, text, ms)
    finally:
        pool.shutdown(wait=False)

    counts = {"ok": 0, "fail": 0, "skip": 0}
    for r in results.values():
        counts[r["status"]] = counts.get(r["status"], 0) + 1
    order = [nid for nid in plan if nid in results]
    lines = ["流程「%s」%s：%d 成功 / %d 失败 / %d 跳过，用时 %.1fs" % (spec["title"], "被用户停止" if stopped[0] else "结束", counts["ok"], counts["fail"], counts["skip"], time.time() - t0)]
    icon = {"ok": "✓", "fail": "✗", "skip": "-"}
    for nid in order:
        r = results[nid]
        lines.append("%s %s %s（%.1fs）：%s" % (icon.get(r["status"], "?"), nid, r["tool"], r["ms"], _brief(r, 220)))
    outs = []
    for nid in order:
        r = results[nid]
        if r["status"] == "ok" and (r["text"] or "").strip():
            outs.append("【%s｜%s】\n%s" % (nid, r["tool"], r["text"].strip()[:1200]))
    if outs:
        lines.append("")
        lines.append("各节点输出（已截断）：")
        lines.extend(outs)
    text = "\n".join(lines)
    if len(text) > 7000:
        text = text[:7000] + "\n…（总输出过长已截断）"
    ok_all = counts["fail"] == 0 and counts["skip"] == 0
    if stopped[0]:
        tail = "用户按了停止，未跑的节点没执行；要接着做就重新安排剩下的部分。"
    else:
        tail = "全部节点成功，可以据此收尾。" if ok_all else "有失败或跳过：根据上面的状态决定补做、换方案或向用户说明。"
    return {"ok": counts["ok"] > 0, "text": text + "\n" + tail, "results": results, "counts": counts}
