import json
import re

FENCE_RE = re.compile(r"```(?:lizard|json|tool)?\s*(\{(?:.|\n)*?\})\s*```", re.I)
BLOCK_RE = re.compile(r"```(?:lizard|json|tool)?\s*(.*?)```", re.S | re.I)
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


def _candidate(text):
    m = FENCE_RE.search(text)
    if m:
        return m.group(1)
    m2 = RAW_RE.search(text.strip())
    if m2:
        return m2.group(0)
    stripped = text.strip()
    if stripped.startswith("```"):
        body = stripped.split("\n", 1)[1] if "\n" in stripped else stripped[3:]
        if body.rstrip().endswith("```"):
            body = body.rstrip()[:-3]
        return body.strip()
    if stripped.startswith("{"):
        return stripped
    return None


def signature(name, args):
    return str(name) + "|" + json.dumps(args or {}, ensure_ascii=False, sort_keys=True)[:400]


def has_tool_block(text):
    body = str(text or "")
    if not body:
        return False
    for m in BLOCK_RE.finditer(body):
        block = m.group(1) or ""
        if "\"tool\"" in block or re.search(r"```(?:lizard|tool)\b", m.group(0), re.I):
            return True
    return bool(re.search(r"\{\s*\"tool\"\s*:", body))


def strip_tool_blocks(text):
    body = str(text or "")
    if not body:
        return ""
    def keep(m):
        block = m.group(1) or ""
        if "\"tool\"" in block or re.search(r"```(?:lizard|tool)\b", m.group(0), re.I):
            return ""
        return m.group(0)
    body = BLOCK_RE.sub(keep, body)
    body = re.sub(r"```(?:lizard|tool)\b[\s\S]*$", "", body, flags=re.I)
    body = re.sub(r"\n?\s*\{\s*\"tool\"\s*:[\s\S]*$", "", body, flags=re.I)
    return body.strip()


def parse(text):
    if not text:
        return None
    cand = _candidate(text)
    if not cand:
        return None
    obj = None
    for probe in (cand, cand.replace("\n", " "), close_json(cand), close_json(cand.replace("\n", " "))):
        try:
            obj = json.loads(probe)
            break
        except Exception:
            continue
    if obj is None:
        obj = salvage(cand)
    return obj if isinstance(obj, dict) and obj.get("tool") else None


def calls(text):
    out = []
    if not text:
        return out
    for m in FENCE_RE.finditer(text):
        obj = None
        try:
            obj = json.loads(close_json(m.group(1)))
        except Exception:
            obj = salvage(m.group(1))
        if isinstance(obj, dict) and obj.get("tool"):
            out.append(obj)
    if not out:
        one = parse(text)
        if one:
            out.append(one)
    return out
