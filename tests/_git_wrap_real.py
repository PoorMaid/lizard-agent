import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import appcontrol, components


def main():
    rows = appcontrol.git_versions(5)
    print("versions_ok", rows.get("ok"))
    print("versions_text", rows.get("text", "")[:200].encode("ascii", "replace").decode("ascii"))
    if not rows.get("ok"):
        return 2
    version = "2.56.1.2"
    res = appcontrol.git_install(version)
    print("install_ok", res.get("ok"), res.get("version"))
    print("install_text", str(res.get("text") or "")[:160].encode("ascii", "replace").decode("ascii"))
    if not res.get("ok"):
        return 3
    listing = appcontrol.git_list()
    print("list_ok", listing.get("ok"))
    comp = components.install("git", version=version)
    print("component_ok", comp.get("ok"), comp.get("version"))
    return 0 if comp.get("ok") else 4


if __name__ == "__main__":
    sys.exit(main())
