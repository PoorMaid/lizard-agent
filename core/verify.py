import json
import os
import re
import shutil

MAX_COMMANDS = 4
MAX_FAILURES = 30
MAX_LINES = 1200
SKIP_DIRS = (".git", ".hg", ".svn", "node_modules", "__pycache__", ".venv", "venv", "build", "dist", "target", "bin", "obj", ".idea", ".vs", "AppData", "Library")
EXT = (".py", ".pyw", ".js", ".jsx", ".ts", ".tsx", ".go", ".rs", ".java", ".cs", ".c", ".cc", ".cpp", ".h", ".hpp", ".rb", ".php", ".swift", ".kt", ".kts", ".scala", ".dart", ".vue", ".svelte")
PY_TEST_FILES = ("pytest.ini", "tox.ini", "noxfile.py", "conftest.py")
PY_CONFIG_FILES = ("pyproject.toml", "setup.cfg", "setup.py", "requirements.txt", "Pipfile")
JS_FILES = ("package.json",)
GO_FILES = ("go.mod", "go.sum")
RUST_FILES = ("Cargo.toml",)
JAVA_FILES = ("pom.xml", "build.gradle", "build.gradle.kts", "settings.gradle", "settings.gradle.kts")
NET_FILES = (".sln", ".csproj", ".fsproj", ".vbproj")
PY_RUFF = ("ruff.toml", ".ruff.toml")
PY_MYPY = ("mypy.ini", ".mypy.ini")
PY_PYRIGHT = ("pyrightconfig.json",)
FILE_RE = re.compile(r"^\s*(?P<file>(?:[A-Za-z]:[\\/]|/|\.{0,2}/)?[^\s:][^:\r\n]*?\.(?:%s)):(?P<line>\d+)(?::(?P<col>\d+))?(?::|\s+-|\s+)(?P<msg>.+)$" % "|".join(x.lstrip(".") for x in EXT), re.I)
TSC_RE = re.compile(r"^\s*(?P<file>[^\s(]+\.(?:ts|tsx|js|jsx))\((?P<line>\d+),(?P<col>\d+)\):\s*(?P<msg>.+)$", re.I)
PY_FILE_RE = re.compile(r'^\s*File "(?P<file>[^"]+)", line (?P<line>\d+)(?:, in .*)?$')
FAILED_RE = re.compile(r"^\s*(?:FAILED|ERROR)\s+(?P<file>[^\s:]+)(?:::[^\s]+)?(?:\s+-\s+(?P<msg>.+))?$")
CODE_RE = re.compile(r"\b([A-Z]{1,4}\d{2,5}|[EFW]\d{3})\b")
ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _exists(root, names):
    return any(os.path.exists(os.path.join(root, n)) for n in names)


def _glob(root, suffix, depth=2):
    found = []
    base = root.rstrip("/\\")
    for dirpath, dirnames, filenames in os.walk(root):
        rel = os.path.relpath(dirpath, root)
        if rel != "." and len(rel.split(os.sep)) >= depth:
            dirnames[:] = []
        dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.startswith(".")]
        for name in filenames:
            if name.lower().endswith(suffix):
                found.append(os.path.join(dirpath, name))
                if len(found) >= 40:
                    return found
    return found


def _read(path, limit=200000):
    try:
        with open(path, "r", encoding="utf-8", errors="ignore") as f:
            return f.read(limit)
    except Exception:
        return ""


def _json(path):
    try:
        return json.loads(_read(path))
    except Exception:
        return {}


def _bin(names, available):
    for name in names:
        if name in available:
            return name
    return ""


def _wrapper(root, *names):
    for name in names:
        path = os.path.join(root, name)
        if os.path.isfile(path):
            return path
    return ""


def _cmd(path):
    text = str(path or "").strip()
    if not text:
        return ""
    return '"%s"' % text if any(ch in text for ch in " \t") else text


def _python(root, available):
    cmds = []
    py = _bin(("python", "py", "python3"), available)
    if not py:
        return cmds, []
    signals = []
    if _exists(root, PY_CONFIG_FILES) or _exists(root, PY_TEST_FILES) or os.path.isdir(os.path.join(root, "tests")):
        signals.append("Python 项目")
    if _exists(root, PY_TEST_FILES) or os.path.isdir(os.path.join(root, "tests")) or any(x.startswith("test_") and x.endswith(".py") for x in os.listdir(root) if os.path.isfile(os.path.join(root, x))):
        cmds.append({"cmd": "%s -m pytest -q" % py, "kind": "test", "source": "pytest"})
        signals.append("pytest")
    elif _exists(root, PY_CONFIG_FILES) or _glob(root, ".py", 2):
        cmds.append({"cmd": "%s -m compileall -q ." % py, "kind": "syntax", "source": "compileall"})
        signals.append("Python 语法")
    if _exists(root, PY_RUFF) or "[tool.ruff]" in _read(os.path.join(root, "pyproject.toml")):
        cmds.append({"cmd": "%s -m ruff check ." % py, "kind": "lint", "source": "ruff"})
        signals.append("ruff")
    if _exists(root, PY_MYPY) or "[tool.mypy]" in _read(os.path.join(root, "pyproject.toml")):
        cmds.append({"cmd": "%s -m mypy ." % py, "kind": "type", "source": "mypy"})
        signals.append("mypy")
    if _exists(root, PY_PYRIGHT):
        cmds.append({"cmd": "%s -m pyright" % py, "kind": "type", "source": "pyright"})
        signals.append("pyright")
    return cmds, signals


def _node(root, available):
    pkg_path = os.path.join(root, "package.json")
    if not os.path.isfile(pkg_path):
        return [], []
    npm = _bin(("npm", "npm.cmd"), available)
    if not npm:
        return [], ["Node 项目（没找到 npm）"]
    pkg = _json(pkg_path)
    scripts = pkg.get("scripts") if isinstance(pkg.get("scripts"), dict) else {}
    cmds = []
    signals = ["Node 项目"]
    for name, kind in (("test", "test"), ("lint", "lint"), ("typecheck", "type"), ("build", "build")):
        body = str(scripts.get(name) or "").strip()
        if not body or body.lower().startswith("echo "):
            continue
        cmd = "%s test" % npm if name == "test" else "%s run %s" % (npm, name)
        cmds.append({"cmd": cmd, "kind": kind, "source": "package.json:" + name})
        signals.append(name)
        if len(cmds) >= 3:
            break
    return cmds, signals


def _go(root, available):
    if not _exists(root, GO_FILES):
        return [], []
    go = _bin(("go",), available)
    if not go:
        return [], ["Go 项目（没找到 go）"]
    return [{"cmd": "go test ./...", "kind": "test", "source": "go.mod"}, {"cmd": "go vet ./...", "kind": "lint", "source": "go vet"}], ["Go 项目"]


def _rust(root, available):
    if not _exists(root, RUST_FILES):
        return [], []
    cargo = _bin(("cargo",), available)
    if not cargo:
        return [], ["Rust 项目（没找到 cargo）"]
    return [{"cmd": "cargo test --quiet", "kind": "test", "source": "Cargo.toml"}, {"cmd": "cargo check --quiet", "kind": "type", "source": "cargo check"}], ["Rust 项目"]


def _java(root, available):
    if not _exists(root, JAVA_FILES):
        return [], []
    java = _bin(("java", "java.exe"), available)
    if not java:
        return [], ["Java 项目（没找到 java/JDK，可用 java_install）"]
    if os.path.isfile(os.path.join(root, "pom.xml")):
        wrapper = _wrapper(root, "mvnw.cmd", "mvnw")
        mvn = _cmd(wrapper) if wrapper else _bin(("mvn", "mvn.cmd"), available)
        if mvn:
            return [{"cmd": "%s -q test" % mvn, "kind": "test", "source": "mvnw" if wrapper else "pom.xml"}], ["Maven 项目"]
        return [], ["Maven 项目（没找到 mvn/mvnw，可用 maven_install）"]
    wrapper = _wrapper(root, "gradlew.bat", "gradlew")
    gradle = _cmd(wrapper) if wrapper else _bin(("gradle", "gradle.bat"), available)
    if gradle:
        return [{"cmd": "%s test" % gradle, "kind": "test", "source": "gradlew" if wrapper else "build.gradle"}], ["Gradle 项目"]
    return [], ["Gradle 项目（没找到 gradle/gradlew，可用 gradle_install）"]


def _dotnet(root, available):
    files = []
    try:
        files = [x for x in os.listdir(root) if x.lower().endswith(NET_FILES)]
    except Exception:
        pass
    if not files:
        return [], []
    dotnet = _bin(("dotnet",), available)
    if not dotnet:
        return [], [".NET 项目（没找到 dotnet）"]
    return [{"cmd": "dotnet test --nologo", "kind": "test", "source": "dotnet"}], [".NET 项目"]


def _make(root, available):
    path = os.path.join(root, "Makefile")
    if not os.path.isfile(path) or "make" not in available:
        return [], []
    if re.search(r"(?m)^test\s*:", _read(path)):
        return [{"cmd": "make test", "kind": "test", "source": "Makefile"}], ["Makefile test"]
    return [], []


def detect(root="", available=None):
    root = os.path.abspath(root or os.getcwd())
    if not os.path.isdir(root):
        return {"ok": False, "root": root, "kind": "", "signals": [], "commands": [], "notes": ["工作目录不存在"]}
    avail = set(available) if available is not None else {n for n in ("python", "py", "python3", "npm", "npm.cmd", "go", "cargo", "mvn", "mvn.cmd", "gradle", "gradle.bat", "dotnet", "java", "java.exe", "make") if shutil.which(n)}
    groups = []
    notes = []
    for fn in (_python, _node, _go, _rust, _java, _dotnet, _make):
        try:
            cmds, signals = fn(root, avail)
        except Exception:
            continue
        if cmds:
            groups.append((cmds, signals))
        elif signals:
            notes.extend(signals)
    commands = []
    signals = []
    for cmds, sig in groups:
        signals.extend(sig)
        for item in cmds:
            if item["cmd"] not in [x["cmd"] for x in commands]:
                commands.append(item)
    commands = commands[:MAX_COMMANDS]
    kind = "、".join(dict.fromkeys([x.split()[0] for x in signals if x])) if signals else ""
    if not commands:
        text = "没有识别到可自动运行的校验命令。"
        if notes:
            text += "\n" + "\n".join("- " + x for x in notes[:6])
        text += "\n可在 设置 → 行为 → 校验命令 里写一条，例如 pytest -q 或 npm test。"
        return {"ok": False, "root": root, "kind": kind, "signals": list(dict.fromkeys(signals)), "commands": [], "notes": notes, "text": text}
    lines = ["项目识别：%s" % (kind or "通用"), "根目录：%s" % root]
    if signals:
        lines.append("依据：" + "、".join(dict.fromkeys(signals)))
    if notes:
        lines.append("提示：" + "；".join(dict.fromkeys(notes)))
    lines.append("将运行：")
    for item in commands:
        lines.append("- [%s] %s（%s）" % (item.get("kind"), item.get("cmd"), item.get("source")))
    return {"ok": True, "root": root, "kind": kind, "signals": list(dict.fromkeys(signals)), "commands": commands, "notes": notes, "text": "\n".join(lines)}


def _code(msg):
    hit = CODE_RE.search(msg or "")
    return hit.group(1) if hit else ""


def _add(out, seen, item):
    key = (item.get("file"), item.get("line"), item.get("col"), item.get("message"))
    if key in seen:
        return
    seen.add(key)
    out.append(item)


def parse(text, cmd=""):
    body = ANSI_RE.sub("", str(text or ""))[:200000]
    failures = []
    seen = set()
    for line in body.splitlines()[:MAX_LINES]:
        raw = line.strip()
        if not raw:
            continue
        m = TSC_RE.match(raw)
        if m:
            msg = m.group("msg").strip()
            _add(failures, seen, {"file": m.group("file"), "line": int(m.group("line")), "col": int(m.group("col")), "code": _code(msg), "message": msg[:500], "raw": raw[:800]})
            continue
        m = PY_FILE_RE.match(raw)
        if m:
            _add(failures, seen, {"file": m.group("file"), "line": int(m.group("line")), "col": 0, "code": "", "message": "Python traceback", "raw": raw[:800]})
            continue
        m = FAILED_RE.match(raw)
        if m:
            msg = (m.group("msg") or "").strip()
            _add(failures, seen, {"file": m.group("file"), "line": 0, "col": 0, "code": _code(msg), "message": (msg or raw)[:500], "raw": raw[:800]})
            continue
        m = FILE_RE.match(raw)
        if m:
            msg = m.group("msg").strip()
            _add(failures, seen, {"file": m.group("file"), "line": int(m.group("line")), "col": int(m.group("col") or 0), "code": _code(msg), "message": msg[:500], "raw": raw[:800]})
    passed = 0
    failed = 0
    for pat in (r"(\d+)\s+passed", r"(\d+)\s+ok\b"):
        hit = re.search(pat, body, re.I)
        if hit:
            passed = int(hit.group(1))
            break
    for pat in (r"(\d+)\s+failed", r"(\d+)\s+errors?\b", r"(\d+)\s+problems?\b"):
        hit = re.search(pat, body, re.I)
        if hit:
            failed = max(failed, int(hit.group(1)))
    return {"failures": failures[:MAX_FAILURES], "passed": passed, "failed": failed, "cmd": str(cmd or "")[:400]}


def render(parsed, cmd="", ok=None, text=""):
    rows = []
    rows.append("%s %s" % ("✓" if ok is True else ("✗" if ok is False else "·"), cmd or "校验"))
    if parsed.get("passed") or parsed.get("failed"):
        rows.append("通过 %d，失败 %d" % (parsed.get("passed") or 0, parsed.get("failed") or 0))
    failures = parsed.get("failures") or []
    if failures:
        rows.append("失败位置：")
        for item in failures[:12]:
            loc = item.get("file") or "(未知文件)"
            if item.get("line"):
                loc += ":%d" % item["line"]
            if item.get("col"):
                loc += ":%d" % item["col"]
            code = ("[%s] " % item["code"]) if item.get("code") else ""
            rows.append("- %s %s%s" % (loc, code, item.get("message") or ""))
        if len(failures) > 12:
            rows.append("…还有 %d 条" % (len(failures) - 12))
    if text and not failures:
        tail = str(text).strip().splitlines()
        rows.extend(tail[-6:])
    return "\n".join(rows)


def run(root, commands, timeout=300, runner=None):
    root = os.path.abspath(root or os.getcwd())
    if runner is None:
        from . import tools
        runner = lambda cmd, cwd="", timeout=90: tools.sh_run(cmd, cwd=cwd, timeout=timeout)
    rows = []
    all_ok = True
    parsed_all = []
    for item in (commands or [])[:MAX_COMMANDS]:
        if isinstance(item, str):
            item = {"cmd": item, "kind": "custom", "source": "手动"}
        cmd = str(item.get("cmd") or "").strip()
        if not cmd:
            continue
        try:
            out = runner(cmd, cwd=root, timeout=timeout)
        except Exception as e:
            out = {"ok": False, "text": "启动失败：%s" % e}
        ok = bool(out.get("ok"))
        all_ok = all_ok and ok
        body = str(out.get("text") or "")
        parsed = parse(body, cmd)
        parsed["ok"] = ok
        parsed["kind"] = item.get("kind") or "custom"
        parsed_all.append(parsed)
        rows.append(render(parsed, cmd, ok, body)[:7000])
    all_ok = bool(rows) and all_ok
    head = "验收 %d 条：%s" % (len(rows), "全部通过" if all_ok else "有失败，先修第一个失败再重跑")
    return {"ok": all_ok, "text": head + ("\n\n" + "\n\n".join(rows) if rows else ""), "commands": parsed_all, "failures": [x for p in parsed_all for x in (p.get("failures") or [])][:MAX_FAILURES], "root": root}
