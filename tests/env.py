import json
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from unittest.mock import patch

from core import appcontrol, gitenv, goenv, javaenv, nodeenv, policy, pythonenv, toolgroups, tools
from core.config import Store
from core import questions


def ck(name, ok, extra=""):
    print(("PASS " if ok else "FAIL ") + name + (("  " + str(extra)[:300]) if extra and not ok else ""))
    if not ok:
        raise SystemExit(1)


def main():
    ck("python.version_clean", pythonenv.clean_version("Python 3.13.9") == "3.13.9")
    ck("python.version_valid", pythonenv.valid_version("3.13") and pythonenv.valid_version("3.13.9") and not pythonenv.valid_version("2.7"))
    full, err = pythonenv.resolve("3.13.9")
    ck("python.resolve_full", full == "3.13.9" and not err, (full, err))
    url, err = pythonenv.installer_url("3.13.9")
    ck("python.installer_url", url.endswith(".exe") and "python.org" in url and not err, (url, err))
    urls, err = pythonenv.installer_urls("3.13.9")
    ck("python.installer_mirrors", not err and len(urls) == 3 and "huaweicloud.com" in urls[1] and "aliyun.com" in urls[2], (urls, err))
    ck("python.installed_scan", isinstance(pythonenv.installed(), list))
    if os.name != "nt":
        ck("python.install_windows_only", pythonenv.install("3.13")["ok"] is False)
    pythonenv.LOCK.acquire()
    try:
        ck("python.install_lock", pythonenv.install("3.13")["ok"] is False)
    finally:
        pythonenv.LOCK.release()
    ck("python.always_ask", "python_install" in policy.ALWAYS_ASK and "config_set" in policy.ALWAYS_ASK and "python_run" in policy.ALWAYS_ASK)
    if pythonenv.installed():
        code = pythonenv.run(code="print('lizard-py-ok')")
        ck("python.run_code", code["ok"] and "lizard-py-ok" in code["text"], code)
        path = os.path.join(tempfile.mkdtemp(), "hello.py")
        with open(path, "w", encoding="utf-8") as f:
            f.write("import sys\nprint('arg=' + sys.argv[1])\n")
        script = pythonenv.run(file=path, args=["中文参数"])
        ck("python.run_file", script["ok"] and "arg=中文参数" in script["text"], script)
        ck("python.run_bad_version", pythonenv.run(code="print(1)", version="2.7")["ok"] is False)
    ck("tools.total", len(tools.TOOLS) == 105, len(tools.TOOLS))
    env = tools.run("env_status", {}, cfg=Store(path=os.path.join(tempfile.mkdtemp(), "config.json")))
    ck("env.status", env["ok"] and "Python" in env["text"] and "Node.js" in env["text"] and "Git" in env["text"] and "Go" in env["text"] and "Java" in env["text"], env)
    calls = []
    def fake_install(label):
        def run(version="", on_progress=None, cancel=None):
            calls.append(label)
            if on_progress:
                on_progress("download", 50, "测试")
            return {"ok": True, "text": label + " 装好"}
        return run
    with patch.object(pythonenv, "installed", return_value=[]), patch.object(nodeenv, "installed", return_value=[]), patch.object(gitenv, "installed", return_value=[]), patch.object(goenv, "installed", return_value=[]), patch.object(javaenv, "installed", return_value=[]), patch.object(pythonenv, "install", side_effect=fake_install("Python")), patch.object(nodeenv, "install", side_effect=fake_install("Node")), patch.object(gitenv, "install", side_effect=fake_install("Git")), patch.object(goenv, "install", side_effect=fake_install("Go")), patch.object(javaenv, "install", side_effect=fake_install("Java")):
        boot = appcontrol.env_bootstrap()
    ck("env.bootstrap", boot["ok"] and calls == ["Python", "Node", "Git", "Go", "Java"] and "补齐结束" in boot["text"], (boot, calls))
    ck("env.bootstrap_policy", "env_bootstrap" in policy.ALWAYS_ASK and "env_bootstrap" in toolgroups.GROUPS["系统"])
    groups = dict(tools.grouped())
    ck("tools.group_new", "config_set" in groups.get("系统", ()) and "python_install" in groups.get("系统", ()) and "python_run" in groups.get("系统", ()))
    ck("component.group", "component_install" in groups.get("系统", ()))
    ck("component.always_ask", "component_install" in policy.ALWAYS_ASK and "component_remove" in policy.ALWAYS_ASK)
    c = Store(path=os.path.join(tempfile.mkdtemp(), "config.json"))
    ck("component.list", "asr" in tools.run("component_list", {}, cfg=c)["text"] and "ocr" in tools.run("component_list", {}, cfg=c)["text"])
    ck("config.get_all", "keys" in appcontrol.config_get(c)["text"])
    ck("config.set_number", appcontrol.config_set(c, "temperature", "0.3")["ok"])
    ck("config.get_number", "0.3" in appcontrol.config_get(c, "temperature")["text"])
    ck("config.set_nested", appcontrol.config_set(c, "voice.rate", "5")["ok"])
    ck("config.get_nested", "5" in appcontrol.config_get(c, "voice.rate")["text"])
    ck("config.secret_redacted", "***" in appcontrol.config_get(c, "custom.key")["text"])
    ck("config.reset", appcontrol.config_reset(c, "temperature")["ok"] and abs(float(c.get("temperature")) - 0.6) < 0.001)
    ck("tools.cfg_injection", "0.6" in tools.run("config_get", {"key": "temperature"}, cfg=c)["text"])
    ck("tools.config_set", tools.run("config_set", {"key": "temperature", "value": "0.4"}, cfg=c)["ok"])
    ck("tools.config_value", abs(float(c.get("temperature")) - 0.4) < 0.001)
    ck("tools.config_secret_string", tools.run("config_set", {"key": "custom.key", "value": "123456"}, cfg=c)["ok"] and c.get("custom", {}).get("key") == "123456")
    ck("app.info", json.loads(appcontrol.app_info()["text"])["frozen"] is False)
    ck("app.policy_guarded", appcontrol.app_action("policy", "yolo")["ok"] is False)
    ck("app.session_guarded", appcontrol.app_action("new_session")["ok"] is False)
    print("失败 0 项")
    print("全部通过")


if __name__ == "__main__":
    main()
