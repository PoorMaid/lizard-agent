import re

TRANSIENT = (
    "超时",
    "timed out",
    "timeout",
    "连接失败",
    "connection reset",
    "connection aborted",
    "connection refused",
    "remote end closed",
    "网络错误",
    "network error",
    "temporarily",
    "temporary failure",
    "try again",
    "请稍后",
    "稍后重试",
    "429",
    "502",
    "503",
    "504",
    "被占用",
    "locked",
    "lock failed",
    "winerror 32",
    "resource temporarily unavailable",
    "ssl",
    "tls",
)
BLOCKED = (
    "用户拒绝",
    "权限规则禁止",
    "计划模式",
    "没有这个工具",
    "未知的特殊工具",
    "参数错误",
    "缺少参数",
    "参数为空",
    "格式不对",
    "不支持",
)
MISSING = (
    "不存在",
    "没有找到",
    "找不到",
    "not found",
    "no such file",
    "does not exist",
    "missing",
)
SAFE_TOOLS = frozenset((
    "fs_list",
    "fs_read",
    "fs_search",
    "fs_tree",
    "fs_exists",
    "doc_read",
    "clip_get",
    "screen_read",
    "web_get",
    "log_tail",
    "log_find",
    "sys_info",
    "memory_search",
    "mcp_resources",
    "mcp_read_resource",
    "repo_map",
    "checkpoint_list",
    "checkpoint_diff",
    "skill_list",
    "skill_read",
    "rules_list",
    "hooks_list",
    "schedule_list",
    "mcp_servers",
    "mcp_tools",
    "plugin_list",
    "update_check",
    "image_read",
    "git_status",
    "git_diff",
    "git_log",
    "git_show",
    "git_branch",
    "term_read",
    "term_stop",
))


def _text(value):
    return str(value or "").lower()


def classify(text):
    body = _text(text)
    if not body:
        return "unknown"
    for word in BLOCKED:
        if word in body:
            return "blocked"
    for word in TRANSIENT:
        if word in body:
            return "transient"
    for word in MISSING:
        if word in body:
            return "missing"
    if re.search(r"(permission denied|access is denied|拒绝访问|无权限)", body):
        return "permission"
    return "unknown"


def safe_tool(name):
    return str(name or "") in SAFE_TOOLS


def can_retry(name, error, attempt=0, max_attempts=1):
    if attempt >= max(0, int(max_attempts or 1)):
        return False
    if not safe_tool(name):
        return False
    return classify(error) == "transient"


def delay(attempt=0):
    return min(2.0, 0.6 * (2 ** max(0, int(attempt or 0))))


def hint(name, error):
    kind = classify(error)
    if kind == "transient":
        return "这是临时性故障，可以稍等后重试；已完成的步骤不用重做。"
    if kind == "permission":
        return "这是权限问题，先让用户确认或改权限规则，不要反复硬跑。"
    if kind == "missing":
        return "目标不存在，先确认路径/名称，再换正确目标。"
    if kind == "blocked":
        return "这次调用被规则或参数拦下，换方案或先问用户。"
    return "先看完整错误，判断是环境、参数还是代码问题，再决定下一步。"
