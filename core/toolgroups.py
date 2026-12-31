ORDER = ("文件", "代码", "版本", "系统", "网络", "记忆与思考", "媒体", "扩展", "其他")

GROUPS = {
    "文件": ("fs_list", "fs_read", "fs_write", "fs_edit", "fs_search", "fs_tree", "fs_exists", "fs_mkdir", "fs_copy", "fs_move", "fs_zip", "fs_unzip", "fs_zip_list", "fs_hash", "doc_read", "image_read"),
    "代码": ("repo_map", "project_check", "delegate", "deps_scan", "deps_install"),
    "版本": ("git_status", "git_diff", "git_log", "git_show", "git_branch", "git_add", "git_commit", "checkpoint_list", "checkpoint_diff", "checkpoint_restore", "checkpoint_drop"),
    "系统": ("sh_run", "term_start", "term_send", "term_read", "term_stop", "app_open", "app_info", "app_action", "config_get", "config_set", "config_reset", "python_versions", "python_list", "python_run", "python_install", "node_versions", "node_list", "node_run", "node_install", "git_versions", "git_list", "git_install", "go_versions", "go_list", "go_install", "java_versions", "java_list", "java_install", "maven_versions", "maven_list", "maven_install", "gradle_versions", "gradle_list", "gradle_install", "env_status", "env_bootstrap", "component_list", "component_install", "component_remove", "clip_get", "clip_set", "screen_read", "sys_info", "log_tail", "log_find"),
    "网络": ("web_get", "http_request", "mcp_servers", "mcp_tools", "mcp_resources", "mcp_read_resource", "update_check"),
    "记忆与思考": ("memory_add", "memory_search", "core_memory", "ask_user", "ask_batch", "flow_run", "plan_set", "second_opinion"),
    "媒体": ("voice_say", "voice_gen", "asr_file", "img_gen"),
    "扩展": ("schedule_add", "schedule_list", "schedule_del", "plugin_list", "skill_list", "skill_read", "skill_run", "skill_new", "skill_toggle", "skill_del", "rules_list", "rules_add", "rules_del", "rules_toggle", "rules_test", "hooks_list", "hooks_add", "hooks_del", "hooks_toggle"),
}


def group_of(name):
    name = str(name or "")
    for group, names in GROUPS.items():
        if name in names:
            return group
    return "其他"


def grouped(names=None):
    wanted = list(names or [])
    out = []
    seen = set()
    for group in ORDER:
        items = [n for n in GROUPS.get(group, ()) if n in wanted and n not in seen]
        if items:
            out.append((group, items))
            seen.update(items)
    rest = [n for n in wanted if n not in seen]
    if rest:
        out.append(("其他", rest))
    return out
