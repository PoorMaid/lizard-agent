from . import policy

NAMES = {
    "help": "看命令清单",
    "tools": "列出工具；/tools 网络 只看一组，/tools fs_read 只按名字找",
    "mode": "切权限：/mode 严格|自动|放开",
    "plan": "计划模式：/plan 开|关",
    "compact": "把早先对话压成摘要，腾出上下文",
    "undo": "撤销最近一次文件改写",
    "new": "开一个新会话",
    "clear": "清空当前对话显示与上下文",
    "retry": "重发上一条",
    "search": "搜索会话：/search 打开全文搜索窗",
    "log": "打开日志页",
    "mem": "刷新记忆页",
    "steps": "打开步骤页",
    "work": "打开工作流页",
    "planboard": "打开计划板",
    "stop": "停止当前任务",
    "mcp": "外接 MCP 服务：/mcp 看状态，/mcp add 名称 命令 参数…，/mcp test 名称，/mcp del 名称",
    "cmd": "自定义命令：/cmd 列表，/cmd add 名称 内容…，/cmd show 名称，/cmd del 名称",
    "task": "定时任务：/task 列表，/task add 时间 | 提示词，/task run id，/task on|off id，/task del id",
    "plugin": "本地插件：/plugin 列表，/plugin reload，/plugin dir，/plugin example",
    "cap": "全局能力：/cap 看清单，/cap 名称 {json} 直接执行（界面动作也能做）",
    "skill": "本地技能：/skill 列表，/skill open 打开目录，/skill reload 刷新",
    "rule": "权限规则：/rule 列表，/rule add allow|ask|deny 工具 \"匹配\" [备注]，/rule del id",
    "hook": "事件钩子：/hook 列表，/hook add 事件 匹配 \"命令\"，/hook on|off|del id",
    "checkpoint": "文件检查点：/checkpoint 列表，/checkpoint diff id [文件] 预览差异，/checkpoint restore id [文件] 回滚，/checkpoint drop id 删单个，/checkpoint clear 清空",
    "update": "检查 GitHub 上的最新版本",
    "about": "版本与线路信息",
}

ALIAS = {"h": "help", "?": "help", "ls": "tools", "cls": "clear", "reset": "new", "compact!": "compact"}

MODE_ALIAS = {
    "严格": "strict", "strict": "strict", "s": "strict",
    "自动": "auto", "auto": "auto", "a": "auto",
    "放开": "yolo", "yolo": "yolo", "y": "yolo", "全放": "yolo",
}

PLAN_ON = ("开", "on", "1", "true", "yes", "打开")
PLAN_OFF = ("关", "off", "0", "false", "no", "关闭")


def parse(text):
    t = (text or "").strip()
    if not t.startswith("/") or len(t) < 2:
        return None
    head, _sep, rest = t.partition(" ")
    name = head[1:].strip().lower()
    if not name:
        return None
    return {"cmd": ALIAS.get(name, name), "arg": rest.strip()}


def known(spec):
    return bool(spec) and spec.get("cmd") in NAMES


def mode_value(arg):
    return MODE_ALIAS.get((arg or "").strip().lower())


def plan_value(arg):
    a = (arg or "").strip().lower()
    if a in PLAN_ON:
        return True
    if a in PLAN_OFF:
        return False
    return None


def help_text(cfg=None):
    lines = ["【命令】输入 / 开头的命令直接执行，不进对话框："]
    for name in ("help", "tools", "mode", "plan", "compact", "undo", "new", "clear", "retry", "stop", "log", "mem", "steps", "work", "planboard", "mcp", "cmd", "about"):
        lines.append("  /%s　%s" % (name, NAMES[name]))
    if cfg is not None:
        lines.append("")
        lines.append("现在：权限 %s　计划模式 %s　编队 %s" % (
            policy.SHORT.get(policy.mode_of(cfg), "严格"),
            "开" if policy.plan_mode(cfg) else "关",
            "开" if (cfg.get("mode") or "solo").lower() == "fleet" else "关",
        ))
    return "\n".join(lines)


def tools_text(tools_module, arg=""):
    groups = tools_module.grouped()
    want = (arg or "").strip()
    if want:
        groups = [(g, names) for g, names in groups if want in g or g in want]
        if not groups:
            names = [n for n in tools_module.TOOLS if want.lower() in n.lower()]
            if names:
                groups = [("匹配 %s" % want, names)]
        if not groups:
            return "没有匹配的工具分组或名字：%s\n可用分组：%s" % (want, "、".join(g for g, _n in tools_module.grouped()))
    total = sum(len(names) for _g, names in groups)
    rows = ["【工具 %d 个%s】" % (total, ("　·　" + want) if want else "")]
    for group, names in groups:
        rows.append("【%s】" % group)
        for name in names:
            meta = tools_module.TOOLS.get(name) or {}
            rows.append("  %s(%s)　%s" % (name, meta.get("args") or "", meta.get("desc") or ""))
    return "\n".join(rows)
