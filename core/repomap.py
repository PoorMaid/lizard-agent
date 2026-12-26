import ast
import os
import re
import warnings

SKIP_DIRS = set([".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "env", "dist", "build", ".idea", ".vscode", ".mypy_cache", ".pytest_cache", "site-packages", "target", "bin", "obj", ".tox", "logs", "sessions", "images", "audio", "models"])
PY_EXT = set([".py", ".pyw"])
CODE_EXT = set([".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".go", ".rs", ".java", ".kt", ".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".rb", ".php", ".swift", ".lua", ".sh", ".ps1", ".vue", ".svelte"])
MAX_FILE = 400 * 1024
WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]{2,}")
JS_CLASS = re.compile(r"^\s*(?:export\s+)?(?:default\s+)?class\s+([A-Za-z_$][\w$]*)")
JS_FUNC = re.compile(r"^\s*(?:export\s+)?(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(")
JS_ARROW = re.compile(r"^\s*(?:export\s+)?(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)|[A-Za-z_$][\w$]*)\s*=>")
JS_METHOD = re.compile(r"^\s{2,}(?:public|private|protected|static|async|get|set|\s)*([A-Za-z_$][\w$]*)\s*\([^)]*\)\s*\{")
GO_FUNC = re.compile(r"^\s*func\s+(?:\([^)]*\)\s*)?([A-Za-z_]\w*)\s*\(")
GO_TYPE = re.compile(r"^\s*type\s+([A-Za-z_]\w*)\s+(?:struct|interface)")
RS_FN = re.compile(r"^\s*(?:pub\s+)?(?:async\s+)?fn\s+([A-Za-z_]\w*)")
RS_STRUCT = re.compile(r"^\s*(?:pub\s+)?(?:struct|enum|trait)\s+([A-Za-z_]\w*)")
JAVA_TYPE = re.compile(r"^\s*(?:public|private|protected|abstract|final|static|\s)*(?:class|interface|enum|record)\s+([A-Za-z_]\w*)")
C_FUNC = re.compile(r"^[A-Za-z_][\w\s\*:<>,\[\]]*?\b([A-Za-z_]\w{2,})\s*\([^;]*\)\s*\{?\s*$")


def _walk(root, limit_files):
    out = []
    root = os.path.abspath(root or ".")
    for base, dirs, files in os.walk(root):
        dirs[:] = [d for d in dirs if d not in SKIP_DIRS and not d.startswith(".")]
        for fn in files:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in PY_EXT and ext not in CODE_EXT:
                continue
            path = os.path.join(base, fn)
            try:
                if os.path.getsize(path) > MAX_FILE:
                    continue
            except OSError:
                continue
            out.append(path)
            if len(out) >= limit_files:
                return out, root
    return out, root


def _py_symbols(path, text):
    syms = []
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(text)
    except SyntaxError:
        return _generic_symbols(path, text, ".py")
    lines = text.splitlines()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            pre = "async def " if isinstance(node, ast.AsyncFunctionDef) else "def "
            syms.append((node.name, pre + node.name + _args_text(node), node.lineno))
        elif isinstance(node, ast.ClassDef):
            bases = ""
            if node.bases:
                try:
                    bases = "(" + ", ".join(ast.unparse(b) for b in node.bases) + ")"
                except Exception:
                    bases = ""
            syms.append((node.name, "class " + node.name + bases, node.lineno))
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    pre = "    async def " if isinstance(sub, ast.AsyncFunctionDef) else "    def "
                    syms.append((sub.name, pre + sub.name + _args_text(sub), sub.lineno))
    return syms


def _args_text(node):
    try:
        a = ast.unparse(node.args)
    except Exception:
        return "(...)"
    ret = ""
    try:
        if node.returns is not None:
            ret = " -> " + ast.unparse(node.returns)
    except Exception:
        ret = ""
    return "(" + a + ")" + ret


def _generic_symbols(path, text, ext):
    syms = []
    for i, line in enumerate(text.splitlines(), 1):
        if len(line) > 200:
            continue
        for rx, kind in ((JS_CLASS, "class"), (JS_FUNC, "function"), (JS_ARROW, "const"), (GO_FUNC, "func"), (GO_TYPE, "type"), (RS_FN, "fn"), (RS_STRUCT, "type"), (JAVA_TYPE, "class")):
            m = rx.match(line)
            if m:
                syms.append((m.group(1), line.strip()[:150], i))
                break
        else:
            if ext in (".c", ".h", ".cc", ".cpp", ".hpp", ".cs", ".java"):
                m = C_FUNC.match(line)
                if m and m.group(1) not in ("if", "for", "while", "switch", "return", "catch"):
                    syms.append((m.group(1), line.strip()[:150], i))
    return syms


def _symbols(path, text):
    ext = os.path.splitext(path)[1].lower()
    if ext in PY_EXT:
        return _py_symbols(path, text)
    return _generic_symbols(path, text, ext)


def build(root=".", budget=6000, focus="", limit_files=400):
    files, base = _walk(root, limit_files)
    if not files:
        return {"ok": False, "text": "这个目录里没找到可读的代码文件：%s" % base}
    defs = {}
    words = {}
    for path in files:
        rel = os.path.relpath(path, base).replace("\\", "/")
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                text = f.read()
        except Exception:
            continue
        syms = _symbols(path, text)
        if not syms:
            continue
        defs[rel] = syms
        words[rel] = set(WORD.findall(text))
    if not defs:
        return {"ok": False, "text": "有文件但没提出符号（可能都是配置文件）：%s" % base}
    owner = {}
    for rel, syms in defs.items():
        for name, _sig, _ln in syms:
            owner.setdefault(name, set()).add(rel)
    graph = {rel: {} for rel in defs}
    for rel, ws in words.items():
        for w in ws:
            holders = owner.get(w)
            if not holders:
                continue
            wgt = 1.0 + min(2.0, len(w) / 12.0)
            for other in holders:
                if other == rel:
                    continue
                graph[rel][other] = graph[rel].get(other, 0.0) + wgt
    focus_hits = set()
    if focus:
        for w in WORD.findall(focus) or [focus]:
            focus_hits.update(owner.get(w) or [])
        low = focus.lower()
        for rel in defs:
            if low and low in rel.lower():
                focus_hits.add(rel)
    n = len(defs)
    rank = dict((rel, 1.0 / n) for rel in defs)
    personal = dict((rel, 1.0 / n) for rel in defs)
    if focus_hits:
        share = 0.6 / len(focus_hits)
        for rel in focus_hits:
            personal[rel] = personal[rel] * 0.4 + share
    for _ in range(12):
        nxt = dict((rel, 0.15 * personal[rel]) for rel in defs)
        for rel, edges in graph.items():
            total = sum(edges.values()) or 1.0
            share = 0.85 * rank[rel]
            for other, w in edges.items():
                nxt[other] += share * (w / total)
        rank = nxt
    mentions = {}
    for rel, ws in words.items():
        for w in ws:
            if w in owner:
                mentions[w] = mentions.get(w, 0) + 1
    order = sorted(defs.keys(), key=lambda r: (-rank[r], r))
    lines = []
    used = 0
    files_in = 0
    for rel in order:
        block = [rel + ":"]
        keep = []
        members = 0
        for name, sig, _ln in defs[rel]:
            if sig.startswith("    "):
                if members >= 8:
                    continue
                if members >= 3 and mentions.get(name, 0) < 2:
                    continue
                members += 1
            keep.append((name, sig, _ln))
            if len(keep) >= 18:
                break
        for name, sig, _ln in keep:
            block.append("  " + sig if not sig.startswith("    ") else sig)
        if len(defs[rel]) > len(keep):
            block.append("  …（另有 %d 个定义）" % (len(defs[rel]) - len(keep)))
        chunk = "\n".join(block)
        if used + len(chunk) > budget and files_in >= 6:
            break
        if used + len(chunk) > budget * 1.6:
            break
        lines.append(chunk)
        used += len(chunk) + 1
        files_in += 1
        if used >= budget:
            break
    head = "仓库地图：%s（%d 个代码文件，按引用关系排序，显示 %d 个）" % (base, len(defs), files_in)
    tail = "看某个文件细节就 fs_read；想按关键词换重心，再调 repo_map(focus=\"关键词\")。"
    return {"ok": True, "text": head + "\n\n" + "\n".join(lines) + "\n\n" + tail, "files": files_in, "total": len(defs)}
