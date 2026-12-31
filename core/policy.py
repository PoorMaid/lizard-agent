from . import rules

MODES = ("strict", "auto", "yolo")
LABEL = {"strict": "严格：每次确认", "auto": "自动：只放行常规写入", "yolo": "放开：不再询问"}
SHORT = {"strict": "严格", "auto": "自动", "yolo": "放开"}
AUTO_OK = ("fs_write", "fs_edit", "fs_mkdir", "clip_set", "plan_set")
ALWAYS_ASK = ("sh_run", "term_start", "term_send", "http_request", "fs_move", "fs_zip", "fs_unzip", "app_open", "config_set", "config_reset", "python_install", "python_run", "node_install", "node_run", "git_install", "go_install", "java_install", "maven_install", "gradle_install", "env_bootstrap", "deps_install", "component_install", "component_remove")


def mode_of(cfg):
    m = (cfg.get("approve_mode") or ("auto" if cfg.get("auto_approve") else "strict")).lower()
    return m if m in MODES else "strict"


def plan_mode(cfg):
    return bool(cfg.get("plan_mode"))


def needs_approval(cfg, name, meta, args=None):
    rule = rules.verdict(cfg, name, args)
    if not (meta or {}).get("risky"):
        return rule == "ask"
    if plan_mode(cfg):
        return True
    if rule == "allow":
        return False
    if rule == "ask":
        return True
    m = mode_of(cfg)
    if m == "yolo":
        return False
    if m == "auto":
        return name in ALWAYS_ASK
    return True


def blocked_by_plan(cfg, name, meta):
    return plan_mode(cfg) and bool((meta or {}).get("risky"))


def denied(cfg, name, args=None):
    return rules.denied(cfg, name, args)


def cycle(cfg):
    m = mode_of(cfg)
    nxt = MODES[(MODES.index(m) + 1) % len(MODES)]
    cfg.set("approve_mode", nxt)
    cfg.set("auto_approve", nxt == "yolo")
    cfg.save()
    return nxt


def describe(cfg):
    text = "计划模式：只读" if plan_mode(cfg) else LABEL[mode_of(cfg)]
    extra = rules.digest(cfg)
    return (text + "（" + extra + "）") if extra else text
