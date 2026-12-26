from . import engines, tools, workspace
from .logs import LOG
from .runner import Cancel, Runner
from .toolparse import parse

READ_TOOLS = ("fs_list", "fs_read", "fs_search", "fs_tree", "fs_exists", "doc_read", "web_get", "log_tail", "log_find", "sys_info", "memory_search")

SYSTEM = (
    "你是一个只读调研子代理。你只能看，不能改本机任何东西。"
    "需要信息时输出一个工具块：\n"
    "```json\n{\"tool\":\"fs_read\",\"args\":{\"path\":\"...\"}}\n```\n"
    "看完就继续下一步。信息够了就用中文给结论：结论先行，列关键事实与路径，400 字内，不要客套，不要重复原始内容。\n"
    "可用工具：\n%s"
)


def _prompt():
    rows = []
    for n in READ_TOOLS:
        meta = tools.TOOLS.get(n) or {}
        rows.append("- %s(%s)：%s" % (n, meta.get("args") or "", meta.get("desc") or ""))
    return SYSTEM % "\n".join(rows)


def _pick(cfg, engine=""):
    chain = engines.chain(cfg, first=(engine or None))
    cur = (cfg.get("provider") or "").lower()
    ordered = [it for it in chain if it.get("id") != cur] + [it for it in chain if it.get("id") == cur]
    return ordered


def run(task, cfg, engine="", max_steps=4):
    q = (task or "").strip()
    if not q:
        return {"ok": False, "text": "要给出子任务内容"}
    if cfg is None:
        return {"ok": False, "text": "缺少配置"}
    tries = _pick(cfg, engine)[:2]
    errs = []
    for it in tries:
        try:
            prov, view = engines.make(it["id"], cfg, it["model"])
        except Exception as e:
            errs.append("%s：%s" % (it["id"], e))
            continue
        view._o["stream"] = False
        view._o["max_tokens"] = 1100
        view._o["timeout_read"] = 120
        runner = Runner(cfg)
        cancel = Cancel()
        messages = [
            {"role": "system", "content": _prompt()},
            {"role": "user", "content": q[:4000]},
        ]
        steps = 0
        for _ in range(max(1, min(6, int(max_steps or 4)))):
            try:
                res = runner.call(prov, messages, on_delta=None, cancel=cancel, on_retry=None)
            except Exception as e:
                errs.append("%s：%s" % (it["id"], str(e)[:120]))
                steps = -1
                break
            raw = (res.text or "").strip()
            call = parse(raw)
            if not call:
                if raw:
                    return {"ok": True, "text": "【%s 子代理，%d 步】\n%s" % (engines.label_of(it["id"]), steps + 1, raw[:2200]), "steps": steps + 1, "engine": it["id"]}
                errs.append("%s：空回复" % it["id"])
                steps = -1
                break
            name = call.get("tool") or ""
            args = call.get("args") or {}
            if name not in READ_TOOLS:
                obs = "子代理只能读，不能执行 %s。换只读工具。" % name
            else:
                with workspace.scope((cfg.get("workdir") or "")):
                    out = tools.run(name, args, cfg=cfg)
                obs = (out.get("text") or "")[:3000]
            steps += 1
            messages.append({"role": "assistant", "content": raw[:1500]})
            messages.append({"role": "user", "content": "【工具观察 %s】\n%s" % (name, obs)})
            LOG.info("subagent", "%s 第 %d 步 %s" % (it["id"], steps, name))
        if steps >= 0:
            try:
                messages.append({"role": "user", "content": "不要再调工具，直接给结论。"})
                res = runner.call(prov, messages, on_delta=None, cancel=cancel, on_retry=None)
                text = (res.text or "").strip()
                if text:
                    return {"ok": True, "text": "【%s 子代理，%d 步】\n%s" % (engines.label_of(it["id"]), steps, text[:2200]), "steps": steps, "engine": it["id"]}
            except Exception as e:
                errs.append("%s：%s" % (it["id"], str(e)[:120]))
    return {"ok": False, "text": "子代理没跑出结果（%s）。可以自己用工具查。" % "；".join(errs[:3])}
