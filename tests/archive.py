import hashlib
import os
import shutil
import sys
import tempfile
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from core import archive, policy, toolgroups, tools

FAILS = []


def ck(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + (("  " + str(extra)) if extra and not cond else ""))
    if not cond:
        FAILS.append(name)


def main():
    d = tempfile.mkdtemp()
    try:
        src = os.path.join(d, "proj")
        os.makedirs(os.path.join(src, "sub"))
        os.makedirs(os.path.join(src, "empty"))
        open(os.path.join(src, "a.txt"), "w", encoding="utf-8").write("hello")
        open(os.path.join(src, "sub", "b.txt"), "w", encoding="utf-8").write("world")
        open(os.path.join(src, ".secret"), "w", encoding="utf-8").write("hidden")
        r = archive.create(src, os.path.join(d, "hidden.zip"), include_hidden=False)
        ck("zip.create_hidden", r.get("ok") and ".secret" not in archive.listing(os.path.join(d, "hidden.zip")).get("text", ""), r)
        r = archive.create(src)
        ck("zip.create", r.get("ok") and os.path.isfile(r.get("path") or ""), r)
        pack = r.get("path") or ""
        r = archive.listing(pack, 20)
        ck("zip.list", r.get("ok") and "proj/a.txt" in r.get("text", "") and "proj/sub/b.txt" in r.get("text", ""), r)
        out = os.path.join(d, "out")
        r = archive.extract(pack, out)
        ck("zip.unzip", r.get("ok") and open(os.path.join(out, "proj", "a.txt"), encoding="utf-8").read() == "hello", r)
        ck("zip.unzip_empty", os.path.isdir(os.path.join(out, "proj", "empty")), os.listdir(os.path.join(out, "proj")))
        r = archive.extract(pack, out)
        ck("zip.unzip_skip", r.get("ok") and r.get("skipped") == 3 and r.get("extracted") == 0, r)
        r = archive.extract(pack, out, overwrite=True)
        ck("zip.unzip_over", r.get("ok") and r.get("extracted") == 3, r)
        r = archive.create(src, os.path.join(src, "inside.zip"))
        ck("zip.create_inside", not r.get("ok"), r)
        r = archive.create(src, os.path.join(d, "again.zip"))
        ck("zip.create_once", r.get("ok"), r)
        r = archive.create(src, os.path.join(d, "again.zip"))
        ck("zip.create_overwrite", not r.get("ok"), r)
        r = archive.create(src, os.path.join(d, "again.zip"), overwrite=True)
        ck("zip.create_overwrite2", r.get("ok"), r)

        bad = os.path.join(d, "bad.zip")
        with zipfile.ZipFile(bad, "w") as zf:
            zf.writestr("../evil.txt", "bad")
            zf.writestr("C:/evil.txt", "bad")
            zf.writestr("good.txt", "good")
        out2 = os.path.join(d, "out2")
        r = archive.extract(bad, out2)
        ck("zip.block", not r.get("ok") and r.get("blocked") == 2 and os.path.isfile(os.path.join(out2, "good.txt")) and not os.path.exists(os.path.join(d, "evil.txt")), r)
        r = archive.listing(os.path.join(d, "missing.zip"))
        ck("zip.list_missing", not r.get("ok"), r)
        r = archive.extract(os.path.join(d, "missing.zip"))
        ck("zip.unzip_missing", not r.get("ok"), r)

        digest = hashlib.sha256(b"hello").hexdigest()
        r = archive.digest(os.path.join(src, "a.txt"))
        ck("hash.sha256", r.get("ok") and r.get("hash") == digest and r.get("size") == 5, r)
        r = archive.digest(os.path.join(src, "a.txt"), "md5")
        ck("hash.md5", r.get("ok") and r.get("algo") == "md5" and r.get("hash") == hashlib.md5(b"hello").hexdigest(), r)
        r = archive.digest(os.path.join(src, "a.txt"), "no-such")
        ck("hash.bad_algo", not r.get("ok"), r)
        r = archive.digest(os.path.join(d, "nope"))
        ck("hash.missing", not r.get("ok"), r)

        r = tools.fs_zip(src, os.path.join(d, "tool.zip"))
        ck("tool.zip", r.get("ok"), r)
        r = tools.fs_zip_list(os.path.join(d, "tool.zip"))
        ck("tool.zip_list", r.get("ok") and "proj/a.txt" in r.get("text", ""), r)
        r = tools.fs_unzip(os.path.join(d, "tool.zip"), os.path.join(d, "tool-out"))
        ck("tool.unzip", r.get("ok") and os.path.isfile(os.path.join(d, "tool-out", "proj", "a.txt")), r)
        r = tools.fs_hash(os.path.join(src, "a.txt"))
        ck("tool.hash", r.get("ok") and r.get("hash") == digest, r)
    finally:
        shutil.rmtree(d, ignore_errors=True)

    ck("zip.tools", len(tools.TOOLS) == 115, len(tools.TOOLS))
    ck("zip.group", toolgroups.group_of("fs_zip") == "文件" and toolgroups.group_of("fs_hash") == "文件")
    ck("zip.policy", "fs_zip" in policy.ALWAYS_ASK and "fs_unzip" in policy.ALWAYS_ASK and "fs_hash" not in policy.ALWAYS_ASK)
    print("全部通过" if not FAILS else "失败 %d 项" % len(FAILS))
    return 0 if not FAILS else 1


if __name__ == "__main__":
    sys.exit(main())
