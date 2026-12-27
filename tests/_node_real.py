import os
import shutil
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import nodeenv

print("before", nodeenv.installed())
r = nodeenv.install("22.20.0")
print("install", r)
print("after", nodeenv.installed())
print("npx", shutil.which("npx"))
out = nodeenv.run(code='console.log(process.version); console.log(require("child_process").execSync("npx --version").toString().trim())')
print("run", out)
if not r.get("ok") or not out.get("ok") or "22.20.0" not in out.get("text", ""):
    raise SystemExit(1)
