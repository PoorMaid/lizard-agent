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
    res = gitenv.install(version, on_progress=lambda stage, pct, text: print("progress", stage, pct, text))
    print("install", str(res)[:500].encode("ascii", "replace").decode("ascii"))
    if not res.get("ok"):
        return 3
    rows = gitenv.installed()
    print("installed", [(x.get("version"), x.get("source"), x.get("path")) for x in rows])
    exe = rows[0]["path"] if rows else ""
    print("exe", exe)
    p = subprocess.run([exe, "--version"], capture_output=True, text=True)
    print("version", p.returncode, p.stdout.strip(), p.stderr.strip()[:200])
    return 0 if p.returncode == 0 else 4


if __name__ == "__main__":
    sys.exit(main())
