import json
import re

FENCE = re.compile(r"```([A-Za-z0-9_+.-]*)[ \t]*\r?\n?", re.I)
RAW_RE = re.compile(r"\{\s*\"tool\"\s*:(?:.|\n)*?\}\s*$", re.I)


def close_json(txt):
    stack = []
    instr = False
    esc = False
    for ch in txt:
        if instr:
            if esc:
                esc = False
            elif ch == "\\":
                esc = True
            elif ch == '"':
                instr = False
            continue
        if ch == '"':
            instr = True
        elif ch in "{[":
            stack.append("}" if ch == "{" else "]")
        elif ch in "}]" and stack:
            stack.pop()
    out = txt
    if instr:
        out += '"'
    out = out.rstrip().rstrip(",")
    while out.endswith(":") or out.endswith(",{"):
        out = out[:-1].rstrip().rstrip(",")
    out += "".join(reversed(stack))
    return out


def salvage(txt):
    cands = [txt]
    cur = txt
    for _ in range(60):
        cut = max(cur.rfind(","), cur.rfind("{"), cur.rfind("["))
        if cut <= 0:
            break
        cur = cur[:cut]
        cands.append(cur)
    for c in cands:
        try:
            return json.loads(close_json(c))
        except Exception:
            continue
    return None


def blocks(text):
    body = str(text or "")
    out = []
    pos = 0
    while pos < len(body):
        m = FENCE.search(body, pos)
        if not m:
            break
        start = m.start()
        body_start = m.end()
        end = body.find("```", body_start)
        if end < 0:
            out.append((m.group(1).lower(), body[body_start:], start, len(body)))
            break
        out.append((m.group(1).lower(), body[body_start:end], start, end + 3))
        pos = end + 3
    return out


def _load(txt):
    for probe in (txt, txt.replace("\n", " "), close_json(txt), close_json(txt.replace("\n", " "))):
        try:
            return json.loads(probe)
        except Exception:
            continue
    return salvage(txt)


def _candidate(text):
    bs = blocks(text)
    if bs:
        return bs[0][1]
    m2 = RAW_RE.search(text.strip())
    if m2:
        return m2.group(0)
    stripped = text.strip()
    if stripped.startswith("{"):
        return stripped
    return None


def signature(name, args):
    return str(name) + "|" + json.dumps(args or {}, ensure_ascii=False, sort_keys=True)[:400]


def has_tool_block(text):
    body = str(text or "")
    if not body:
        return False
    for lang, block, _start, _end in blocks(body):
        if "\"tool\"" in block or lang in ("lizard", "tool"):
            return True
    return bool(re.search(r"\{\s*\"tool\"\s*:", body))


def strip_tool_blocks(text):
    body = str(text or "")
    if not body:
        return ""
    parts = []
    last = 0
    for lang, block, start, end in blocks(body):
        if "\"tool\"" in block or lang in ("lizard", "tool"):
            parts.append(body[last:start])
            last = end
    body = "".join(parts) + body[last:]
    body = re.sub(r"```(?:lizard|tool)\b[\s\S]*$", "", body, flags=re.I)
    body = re.sub(r"\n?\s*\{\s*\"tool\"\s*:[\s\S]*$", "", body, flags=re.I)
    return body.strip()


def parse(text):
    if not text:
        return None
    for _lang, block, _start, _end in blocks(text):
        obj = _load(block)
        if isinstance(obj, dict) and obj.get("tool"):
            return obj
    cand = _candidate(text)
    if not cand:
        return None
    obj = _load(cand)
    return obj if isinstance(obj, dict) and obj.get("tool") else None


def calls(text):
    out = []
    if not text:
        return out
    for _lang, block, _start, _end in blocks(text):
        obj = _load(block)
        if isinstance(obj, dict) and obj.get("tool"):
            out.append(obj)
    if not out:
        one = parse(text)
        if one:
            out.append(one)
    return out
