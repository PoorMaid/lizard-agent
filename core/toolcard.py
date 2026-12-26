import json

MAX_OUT = 6000


def clean(args):
    try:
        return json.dumps(args or {}, ensure_ascii=False)
    except Exception:
        return str(args)


def brief(args, limit=80):
    s = clean(args).replace("\n", " ")
    if len(s) > limit:
        s = s[:limit] + "…"
    return s


def head(name, args=None, state="运行中", sec=0.0, ok=None):
    mark = "▸"
    tail = state
    if ok is True:
        mark = "✓"
        tail = "完成 %.1fs" % sec
    elif ok is False:
        mark = "✕"
        tail = "失败 %.1fs" % sec
    elif sec:
        tail = "%s %.1fs" % (state, sec)
    return "%s %s  · %s" % (mark, name or "工具", tail)


def body(name, args=None, out=None, ok=None):
    lines = ["命令", clean(args), ""]
    if out is None:
        lines.append("输出")
        lines.append("（还在跑…）")
    else:
        lines.append("结果" if ok else "失败输出")
        text = str(out or "")
        if len(text) > MAX_OUT:
            text = text[:MAX_OUT] + "\n…（后面省略 %d 字）" % (len(text) - MAX_OUT)
        lines.append(text or "（没有输出）")
    return "\n".join(lines)


def clip(text, limit=MAX_OUT):
    text = str(text or "")
    if len(text) <= limit:
        return text
    return text[:limit] + "\n…（后面省略 %d 字）" % (len(text) - limit)
