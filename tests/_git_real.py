import os
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import gitenv


def main():
    print("arch", gitenv.arch_name())
    rows = gitenv.catalog(8)
    print("catalog", [(x["version"], os.path.basename(x["url"])) for x in rows])
    if not rows:
        print("NO_CATALOG")
        return 2
    version = rows[0]["version"]
    res = gitenv.install(version)
    print("install_ok", res.get("ok"), res.get("version"), res.get("path"))
    if not res.get("ok"):
        with open("git_real_error.txt", "w", encoding="utf-8") as f:
            f.write(str(res))
        return 3
    rows = gitenv.installed()
    print("installed_count", len(rows))
    for x in rows:
        print("row", x.get("version"), x.get("path"), "portable", str(x.get("path") or "").startswith(gitenv.RUNTIME))
    portable = [x for x in rows if str(x.get("path") or "").startswith(gitenv.RUNTIME)]
    print("portable_count", len(portable))
    exe = portable[0]["path"] if portable else (rows[0]["path"] if rows else "")
    print("exe", exe)
    p = subprocess.run([exe, "--version"], capture_output=True, text=True)
    print("version", p.returncode, p.stdout.strip(), p.stderr.strip()[:200])
    return 0 if p.returncode == 0 and portable else 4


if __name__ == "__main__":
    sys.exit(main())
