import os
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core import asr, components


def ck(name, cond, extra=""):
    if cond:
        print("PASS " + name)
    else:
        print("FAIL " + name + (" " + str(extra) if extra else ""))
        raise SystemExit(1)


def main():
    cat = components.catalog()
    ck("catalog.ids", [x["id"] for x in cat] == ["asr", "ocr", "skills", "git"], cat)
    ck("catalog.copy", cat is not components.CATALOG)
    rows = components.status({})
    ids = [r["id"] for r in rows]
    ck("status.ids", ids == ["asr", "ocr", "skills", "git"], ids)
    ck("status.fields", all("installed" in r and "detail" in r and "can_install" in r for r in rows))
    ck("install.unknown", components.install("nope", {})["ok"] is False)
    ck("install.git_linux", components.install("git", {})["ok"] is False if os.name != "nt" else True)
    ck("remove.ocr", components.remove("ocr", {})["ok"] is False)
    ck("asr.verify", asr.model_ready() == asr.verify_model())
    ck("ocr.unsupported", (rows[1]["supported"] is False) if os.name != "nt" else True)
    from core import screen
    ck("ps.utf16", screen._ps_text("中文 OCR".encode("utf-16le")) == "中文 OCR")
    ck("ocr.cap.linux", screen.ocr_capability_name() == "" if os.name != "nt" else True)
    from core.config import Store
    tmp = tempfile.mkdtemp(prefix="lizard-comp-")
    cfg = Store(os.path.join(tmp, "config.json"))
    cfg.set("skills", {"dir": os.path.join(tmp, "skills")})
    r = components.install("skills", cfg)
    ck("install.skills", r.get("ok") and os.path.exists(os.path.join(tmp, "skills", "示例-文件体检", "SKILL.md")), r)
    print("全部通过")


if __name__ == "__main__":
    main()
