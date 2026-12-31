from . import engines, squad


def run(task, cfg, engine="", max_steps=4):
    q = (task or "").strip()
    if not q:
        return {"ok": False, "text": "要给出子任务内容"}
    if cfg is None:
        return {"ok": False, "text": "缺少配置"}
    prof = dict(squad.PROFILES["scout"])
    prof["max_steps"] = max(1, min(6, int(max_steps or 4)))
    chain = engines.chain(cfg, first=(engine or None))
    cur = (cfg.get("provider") or "").lower()
    ordered = [it for it in chain if it.get("id") != cur] + [it for it in chain if it.get("id") == cur]
    errs = []
    for it in ordered[:2]:
        try:
            res = squad.run(q, cfg, prof, it["id"], it["model"], task=q)
        except Exception as e:
            errs.append("%s：%s" % (it["id"], str(e)[:120]))
            continue
        if res.get("ok") and res.get("text"):
            return {"ok": True, "text": "【%s 只读子代理，%d 步】\n%s" % (engines.label_of(it["id"]), res.get("steps") or 1, res["text"][:2200]), "steps": res.get("steps") or 1, "engine": it["id"], "tools": res.get("tools") or []}
        errs.append("%s：%s" % (it["id"], (res.get("text") or "空回复")[:120]))
    return {"ok": False, "text": "子代理没跑出结果（%s）。可以自己用工具查。" % "；".join(errs[:3])}
