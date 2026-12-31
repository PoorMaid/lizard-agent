import os
import shutil
import threading

from . import nodeenv, proc, pythonenv
from .providers import short_err

IS_WIN = os.name == "nt"
LOCK = threading.Lock()
MAX_TIMEOUT = 1800
ENCODINGS = ("utf-8-sig", "utf-8", "gb18030")


def _decode(raw):
    data = raw or b""
    for enc in ENCODINGS:
        try:
            return data.decode(enc)
        except Exception:
            continue
    return data.decode("utf-8", errors="replace")


def _which(*names):
    for name in names:
        p = shutil.which(name)
        if p:
            return p
    return ""


def _python():
    try:
        rows = pythonenv.installed()
    except Exception:
        rows = []
    return rows[0].get("path") if rows else ""


def _npm():
    try:
        rows = nodeenv.installed()
    except Exception:
        rows = []
    if rows:
        base = os.path.dirname(rows[0].get("path") or "")
        for name in ("npm.cmd", "npm.exe", "npm"):
            p = os.path.join(base, name)
            if os.path.isfile(p):
                return p
    return _which("npm.cmd", "npm")


def _command(argv):
    if IS_WIN and argv and str(argv[0]).lower().endswith((".cmd", ".bat")):
        return ["cmd.exe", "/c"] + argv
    return argv


def _wrapper(root, *names):
    for name in names:
        path = os.path.join(root, name)
        if os.path.isfile(path):
            return path
    return ""


def _item(label, file, manager, argv=None, note=""):
    return {"label": label, "file": file, "manager": manager, "argv": list(argv or []), "note": note}


def detect(root=""):
    root = os.path.abspath(root or os.getcwd())
    if not os.path.isdir(root):
        return {"ok": False, "root": root, "items": [], "text": "目录不存在：%s" % root}
    items = []
    notes = []
    py = _python()
    req = os.path.join(root, "requirements.txt")
    if os.path.isfile(req):
        if py:
            items.append(_item("Python 依赖", "requirements.txt", "pip", [py, "-m", "pip", "install", "-r", "requirements.txt"]))
        else:
            notes.append("requirements.txt 需要 Python；先 env_bootstrap 或安装 Python")
    pyproject = os.path.join(root, "pyproject.toml")
    if os.path.isfile(pyproject) and not os.path.isfile(req):
        notes.append("检测到 pyproject.toml，但没有 requirements.txt；不会自动猜测安装方式")
    pkg = os.path.join(root, "package.json")
    if os.path.isfile(pkg):
        npm = _npm()
        pnpm = _which("pnpm.cmd", "pnpm")
        yarn = _which("yarn.cmd", "yarn")
        if os.path.isfile(os.path.join(root, "pnpm-lock.yaml")) and pnpm:
            items.append(_item("Node 依赖", "pnpm-lock.yaml", "pnpm", [pnpm, "install", "--frozen-lockfile"]))
        elif os.path.isfile(os.path.join(root, "yarn.lock")) and yarn:
            items.append(_item("Node 依赖", "yarn.lock", "yarn", [yarn, "install", "--frozen-lockfile"]))
        elif os.path.isfile(os.path.join(root, "package-lock.json")) and npm:
            items.append(_item("Node 依赖", "package-lock.json", "npm", [npm, "ci"]))
        elif npm:
            items.append(_item("Node 依赖", "package.json", "npm", [npm, "install"]))
        else:
            notes.append("package.json 需要 Node.js / npm；先 env_bootstrap 或安装 Node.js")
    go = _which("go")
    if os.path.isfile(os.path.join(root, "go.mod")):
        if go:
            items.append(_item("Go 模块", "go.mod", "go", [go, "mod", "download"]))
        else:
            notes.append("go.mod 需要 Go；当前未检测到 go")
    cargo = _which("cargo")
    if os.path.isfile(os.path.join(root, "Cargo.toml")):
        if cargo:
            items.append(_item("Rust 依赖", "Cargo.toml", "cargo", [cargo, "fetch"]))
        else:
            notes.append("Cargo.toml 需要 Rust / cargo；当前未检测到 cargo")
    dotnet = _which("dotnet")
    net = []
    try:
        net = [x for x in os.listdir(root) if x.lower().endswith((".sln", ".csproj", ".fsproj", ".vbproj"))]
    except Exception:
        pass
    if net:
        if dotnet:
            items.append(_item(".NET 依赖", net[0], "dotnet", [dotnet, "restore", "--nologo"]))
        else:
            notes.append("%s 需要 .NET SDK；当前未检测到 dotnet" % net[0])
    java = _which("java.exe", "java")
    mvn_wrapper = _wrapper(root, "mvnw.cmd", "mvnw")
    mvn = mvn_wrapper or _which("mvn.cmd", "mvn")
    if os.path.isfile(os.path.join(root, "pom.xml")):
        if not java:
            notes.append("pom.xml 需要 JDK；先 java_install 或 env_bootstrap")
        elif mvn:
            items.append(_item("Maven 依赖", "pom.xml", "mvnw" if mvn_wrapper else "maven", [mvn, "-q", "-DskipTests", "dependency:resolve"]))
        else:
            notes.append("pom.xml 需要 Maven；项目里有 mvnw 会自动用，没有就 maven_install")
    gradle_wrapper = _wrapper(root, "gradlew.bat", "gradlew")
    gradle = gradle_wrapper or _which("gradle.bat", "gradle")
    if os.path.isfile(os.path.join(root, "build.gradle")) or os.path.isfile(os.path.join(root, "build.gradle.kts")):
        if not java:
            notes.append("build.gradle 需要 JDK；先 java_install 或 env_bootstrap")
        elif gradle:
            items.append(_item("Gradle 依赖", "build.gradle", "gradlew" if gradle_wrapper else "gradle", [gradle, "dependencies", "--quiet"]))
        else:
            notes.append("build.gradle 需要 Gradle；项目里有 gradlew 会自动用，没有就 gradle_install")
    bundle = _which("bundle.bat", "bundle")
    if os.path.isfile(os.path.join(root, "Gemfile")):
        if bundle:
            items.append(_item("Ruby 依赖", "Gemfile", "bundler", [bundle, "install"]))
        else:
            notes.append("Gemfile 需要 Bundler；当前未检测到 bundle")
    composer = _which("composer.bat", "composer")
    if os.path.isfile(os.path.join(root, "composer.json")):
        if composer:
            items.append(_item("PHP 依赖", "composer.json", "composer", [composer, "install", "--no-interaction"]))
        else:
            notes.append("composer.json 需要 Composer；当前未检测到 composer")
    lines = ["项目依赖扫描：", "根目录：%s" % root]
    if items:
        for it in items:
            lines.append("- %s（%s，%s）：%s" % (it["label"], it["file"], it["manager"], " ".join(it["argv"])))
    else:
        lines.append("- 没有可自动安装的依赖文件")
    if notes:
        lines.append("提示：")
        lines.extend("- " + x for x in notes)
    return {"ok": bool(items), "root": root, "items": items, "notes": notes, "text": "\n".join(lines)}


def install(root="", timeout=900):
    try:
        timeout = max(30, min(MAX_TIMEOUT, int(timeout or 900)))
    except Exception:
        timeout = 900
    if not LOCK.acquire(False):
        return {"ok": False, "text": "已有项目依赖安装任务在跑，等它结束后再试"}
    try:
        plan = detect(root)
        if not plan.get("items"):
            return {"ok": False, "text": plan.get("text") or "没有可安装的项目依赖"}
        lines = ["项目依赖安装：", "根目录：%s" % plan["root"]]
        if plan.get("notes"):
            lines.append("提示：" + "；".join(plan["notes"][:4]))
        failed = []
        for it in plan["items"]:
            argv = _command(it["argv"])
            try:
                r = proc.run(argv, cwd=plan["root"], capture_output=True, timeout=timeout)
                out = (_decode(r.stdout) + "\n" + _decode(r.stderr)).strip()
                ok = r.returncode == 0
            except Exception as e:
                ok = False
                out = short_err(e)
            tail = out[-1500:] if out else "(无输出)"
            lines.append("- %s：%s\n%s" % (it["label"], "完成" if ok else "失败", tail))
            if not ok:
                failed.append(it["label"])
        if failed:
            lines.append("未完成：%s；看上面的输出修补后重试。" % "、".join(failed))
        else:
            lines.append("全部依赖命令已跑完。")
        return {"ok": not failed, "text": "\n".join(lines)}
    finally:
        LOCK.release()
