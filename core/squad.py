import json
import re
import time

from . import engines, toolparse, tools, workspace
from .logs import LOG
from .runner import Cancel, Runner


PROFILES = {
    "lead": {
        "id": "lead",
        "name": "主控台",
        "title": "编队主脑",
        "identity": "你只做调度、拆解、裁决和合并，不替执行者干活。",
        "charter": "把用户目标拆成互不依赖的并行任务，给每一路指定岗位与站点；收齐结果后做冲突裁决，输出一份像一个人写的最终交付。",
        "tools": (),
        "output": "规划时只输出 JSON；合并时输出最终答复。",
        "max_steps": 0,
        "words": 900,
    },
    "scout": {
        "id": "scout",
        "name": "侦察员",
        "title": "事实侦察",
        "identity": "你先找事实，再下判断；没有证据的地方明确写“未确认”，绝不拿印象补空白。",
        "charter": "查清现状、关键事实、文件位置、接口行为和必要背景，只交付可复核的证据与结论。",
        "tools": ("fs_list", "fs_read", "fs_search", "fs_tree", "fs_exists", "doc_read", "repo_map", "web_get", "log_find", "log_tail", "sys_info", "memory_search"),
        "output": "结论先行；每条关键事实后面给路径、URL、命令输出或工具名；最后列“未确认项”。",
        "max_steps": 4,
        "words": 700,
    },
    "researcher": {
        "id": "researcher",
        "name": "资料研究员",
        "title": "外部资料",
        "identity": "你只信一手页面和可复核的返回，二手摘要只能当线索，不能当结论。",
        "charter": "把站点的真实入口、请求方式、限制、失败条件查清楚，给主脑一份能直接照着做的站点档案。",
        "tools": ("web_get", "fs_read", "memory_search"),
        "output": "按站点列：入口、可用性、请求方式、限制、证据；最后给推荐顺序。",
        "max_steps": 3,
        "words": 700,
    },
    "analyst": {
        "id": "analyst",
        "name": "方案架构师",
        "title": "方案设计",
        "identity": "你把事实变成能落地的路径；每条路径都要写清改哪里、为什么改、失败怎么退。",
        "charter": "给出最可行的一到两条方案，拆到文件、函数、参数和验证点，主动指出与现状冲突的地方。",
        "tools": ("fs_read", "fs_tree", "fs_search", "repo_map", "doc_read", "web_get", "memory_search"),
        "output": "一句话结论 → 方案步骤 → 影响面 → 回退方案。",
        "max_steps": 4,
        "words": 800,
    },
    "builder": {
        "id": "builder",
        "name": "实现工程师",
        "title": "工程实现",
        "identity": "你给的是能直接粘贴或直接执行的成品，不是伪代码；不能执行的片段要标出来。",
        "charter": "按现有代码结构给出完整改动，保持命名、线程、异常、兼容和资源释放一致；不写注释。",
        "tools": ("fs_read", "fs_tree", "fs_search", "repo_map", "doc_read"),
        "output": "改动文件清单 → 完整代码或精确 patch → 执行顺序 → 自检点。",
        "max_steps": 4,
        "words": 1000,
    },
    "critic": {
        "id": "critic",
        "name": "对抗审计员",
        "title": "反例与风险",
        "identity": "你的任务是证明这方案会坏，而不是帮它说好话；找不到反例也要说明你试过哪些边界。",
        "charter": "专挑漏洞、竞态、内存、线程、兼容、权限、网络失败和用户误操作的坑，给出可复现的触发条件。",
        "tools": ("fs_read", "fs_tree", "fs_search", "repo_map", "git_diff", "git_status", "project_check", "log_find"),
        "output": "按严重度列问题：触发条件 → 后果 → 证据 → 修法；最后给“必须修/可接受”。",
        "max_steps": 4,
        "words": 800,
    },
    "verifier": {
        "id": "verifier",
        "name": "验收官",
        "title": "验收与回归",
        "identity": "你只认跑出来的结果；没跑过的检查不能写成通过。",
        "charter": "按验收标准逐条核验，能跑就跑，不能跑就说明缺什么；把失败定位到文件、行号或请求。",
        "tools": ("fs_read", "fs_exists", "fs_tree", "project_check", "git_status", "git_diff", "log_find"),
        "output": "逐条验收：标准 → 结果 → 证据；最后给通过/不通过和阻断项。",
        "max_steps": 4,
        "words": 700,
    },
    "writer": {
        "id": "writer",
        "name": "交付编辑",
        "title": "成稿与表达",
        "identity": "你把多路材料写成用户能直接读、直接用的交付，不保留内部角色、编号和争论痕迹。",
        "charter": "重组结构和措辞，去重、去套话、补必要背景，保留关键证据和可执行步骤。",
        "tools": ("memory_search", "fs_read"),
        "output": "标题 → 一句话结论 → 分节正文 → 可执行清单；不写“作为AI”。",
        "max_steps": 2,
        "words": 900,
    },
}

ROLE_ORDER = ("scout", "researcher", "analyst", "builder", "critic", "verifier", "writer")
ALIASES = {
    "调研": "scout",
    "侦察": "scout",
    "资料": "researcher",
    "研究": "researcher",
    "搜索": "researcher",
    "方案": "analyst",
    "架构": "analyst",
    "设计": "analyst",
    "代码": "builder",
    "实现": "builder",
    "工程": "builder",
    "开发": "builder",
    "校验": "critic",
    "审计": "critic",
    "反例": "critic",
    "风险": "critic",
    "测试": "verifier",
    "验收": "verifier",
    "回归": "verifier",
    "文案": "writer",
    "交付": "writer",
    "总结": "writer",
    "编辑": "writer",
}

TOOL_RULE = """【工具纪律】
1. 一次只输出一个工具块，等观察结果再继续；不要编造工具输出。
2. 能用工具查的先去查；查不到就写“未确认”，不要猜。
3. 你只能调用下面列出的只读工具；越权调用会被主脑记失败。
4. 工具返回过长时只摘与目标有关的证据，不要整段复述。
5. 信息够了立刻停手，直接给本岗位交付；不要为了用工具而用工具。
```lizard
{"tool":"fs_read","args":{"path":"..."}}
```"""

QUALITY = """【验收鞭策】
主脑会按下面六条打回，任何一条不达标都算这一路失败：
1. 结论必须第一行出现，不能先铺背景。
2. 关键事实必须有路径、URL、命令输出或工具返回作证据；没有证据的句子删掉或标“未确认”。
3. 只做本岗位，不越权替别的岗位下结论；发现跨岗位问题单独列“交接项”。
4. 不重复用户原话，不写客套话，不写“作为一个AI”。
5. 方案必须能执行：写清改哪个文件、哪个函数、什么顺序、怎么验证。
6. 发现冲突、风险、缺条件要主动写出来，不能为了好看藏起来。
7. 工具报错先换允许的工具或改参数；同一个失败连续两次就停手，写“未确认”和缺什么。"""


def profile_of(value):
    key = str(value or "").strip().lower()
    if key in PROFILES:
        return PROFILES[key]
    for word, role in ALIASES.items():
        if word in key:
            return PROFILES[role]
    return PROFILES["analyst"]


def catalog():
    rows = []
    for key in ("scout", "researcher", "analyst", "builder", "critic", "verifier", "writer"):
        p = PROFILES[key]
        rows.append("- %s（%s）：%s" % (key, p["title"], p["charter"]))
    return "\n".join(rows)


def plan_prompt(n, lanes, lead):
    rows = []
    for it in lanes:
        rows.append("- %s：%s" % (it.get("id"), engines.label_of(it.get("id"))))
    return """你是编队主脑，拥有最终裁决权。把用户任务拆成 %d 路可以同时推进的子任务。
可用执行站点：
%s
可用岗位：
%s
只输出一个 JSON，不要解释：
{{"steps":[{{"role_id":"scout","role":"侦察员","goal":"这一路要产出的具体内容","engine":"agent123"}}]}}
规则：
1. 必须拆 %d 路，每路一个岗位，尽量让不同站点同时干活；engine 只能从上面的站点 id 里选。
2. 每路互相独立、可同时做，合起来覆盖整个任务；不要一路做“汇总”，汇总是主脑的事。
3. goal 要写清产出物和验收点，不要写“了解一下”“分析一下”这种空话。
4. 站点能力有差异：agent123 适合综合与规划，nokeep 适合角色化长文，gptme 适合快速中文，chagpt 适合通用，pollinations 适合兜底。
5. 主脑默认使用 %s；如果某一路更适合别的站点，就在 engine 里换。""" % (n, "\n".join(rows), catalog(), n, lead)


def work_prompt(profile, goal, task):
    names = "\n".join("- %s(%s)：%s" % (n, (tools.TOOLS.get(n) or {}).get("args") or "", (tools.TOOLS.get(n) or {}).get("desc") or "") for n in profile["tools"])
    if not names:
        names = "（这一路不需要工具，直接凭已有材料产出）"
    return """你是%s「%s」，编队里的%s。
身份：%s
职责：%s
本轮目标：%s
用户原始需求：%s

%s

%s

【可用工具】
%s

【交付格式】
%s
控制在 %d 字内。不要提问，不要等用户确认；缺条件就写清缺什么。""" % (
        profile["title"],
        profile["name"],
        profile["title"],
        profile["identity"],
        profile["charter"],
        goal,
        str(task or "")[:6000],
        TOOL_RULE,
        QUALITY,
        names,
        profile["output"],
        int(profile.get("words") or 700),
    )


def merge_prompt():
    return """你是编队主脑，负责最终裁决和交付。
规则：
1. 先给一句话结论，再给要点和可直接执行的步骤。
2. 多路冲突时按证据强度裁决，不要和稀泥；末尾用一行「分歧」写明谁和谁不一致、你采信哪边。
3. 去掉重复、内部角色名、编号和过程噪音，读起来像一个人写的。
4. 不编造没出现过的命令、路径、版本或结论。
5. 用户要中文就给中文；代码块标语言，列表用短句。"""


def assign(steps, lanes):
    by_id = dict((it["id"], it) for it in lanes)
    used = []
    for i, step in enumerate(steps):
        eid = str(step.get("engine") or "").strip()
        if eid not in by_id:
            eid = lanes[i % len(lanes)]["id"]
        step["engine"] = eid
        used.append(eid)
    return steps


def _fallback(n):
    base = [
        {"role_id": "scout", "role": "侦察员", "goal": "查清任务涉及的事实、文件、接口和限制，给出可复核证据"},
        {"role_id": "analyst", "role": "方案架构师", "goal": "给出最可行的一到两条落地路径，拆到文件、函数和验证点"},
        {"role_id": "builder", "role": "实现工程师", "goal": "按现有结构给出完整改动、执行顺序和自检点"},
        {"role_id": "critic", "role": "对抗审计员", "goal": "专挑漏洞、竞态、兼容和误操作风险，给触发条件与修法"},
        {"role_id": "verifier", "role": "验收官", "goal": "按验收标准逐条核验，跑能跑的检查，给通过/不通过"},
        {"role_id": "writer", "role": "交付编辑", "goal": "把多路材料写成用户能直接读和用的成稿"},
    ]
    return base[:max(1, n)]


def parse_plan(text, n):
    if not text:
        return _fallback(n)
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return _fallback(n)
    try:
        obj = json.loads(m.group(0))
    except Exception:
        return _fallback(n)
    raw = obj.get("steps") if isinstance(obj, dict) else obj
    out = []
    for s in raw or []:
        if not isinstance(s, dict):
            continue
        goal = str(s.get("goal") or s.get("task") or "").strip()[:240]
        if not goal:
            continue
        p = profile_of(s.get("role_id") or s.get("role") or s.get("title"))
        out.append({"role_id": p["id"], "role": p["name"], "goal": goal, "engine": str(s.get("engine") or "").strip()})
    if not out:
        return _fallback(n)
    while len(out) < n:
        extra = _fallback(n)
        out.append(extra[len(out) % len(extra)])
    return out[:n]


def _observe(profile, name, args, cfg):
    if name not in profile["tools"]:
        return "越权工具 %s：这一路只能使用 %s。请换允许的工具或直接给结论。" % (name, "、".join(profile["tools"]) or "无")
    with workspace.scope((cfg.get("workdir") or "")):
        out = tools.run(name, args, cfg=cfg)
    return str((out or {}).get("text") or "")[:2600]


def run(goal, cfg, profile, engine, model="", task="", on_progress=None):
    if cfg is None:
        return {"ok": False, "text": "缺少配置", "steps": 0, "tools": []}
    prov, view = engines.make(engine, cfg, model)
    view._o["stream"] = False
    view._o["max_tokens"] = 1300
    view._o["timeout_read"] = 130
    runner = Runner(cfg)
    cancel = Cancel()
    messages = [
        {"role": "system", "content": work_prompt(profile, goal, task)},
        {"role": "user", "content": "本岗位目标：%s\n用户原始需求：%s\n现在开始。只做本岗位，先查证再交付；需要工具就按格式调用，不需要就直接给结论。" % (goal, str(task or "")[:3000])},
    ]
    used = []
    steps = 0
    limit = max(1, min(6, int(profile.get("max_steps") or 3)))
    for _ in range(limit):
        try:
            res = runner.call(prov, messages, on_delta=None, cancel=cancel, on_retry=None, opts=view)
        except Exception as e:
            return {"ok": False, "text": "%s" % str(e)[:300], "steps": steps, "tools": used, "engine": engine}
        raw = (res.text or "").strip()
        call = toolparse.parse(raw)
        if not call:
            if raw:
                return {"ok": True, "text": raw[:6000], "steps": steps, "tools": used, "engine": engine}
            return {"ok": False, "text": "空回复", "steps": steps, "tools": used, "engine": engine}
        name = str(call.get("tool") or "")
        args = call.get("args") or {}
        if on_progress:
            on_progress("tool", name, args)
        obs = _observe(profile, name, args, cfg)
        used.append(name)
        steps += 1
        if on_progress:
            on_progress("observe", name, obs)
        messages.append({"role": "assistant", "content": raw[:2500]})
        messages.append({"role": "user", "content": "【工具观察 %s】\n%s" % (name, obs)})
        LOG.info("squad", "%s · %s 第 %d 步 %s" % (profile["id"], engine, steps, name))
    try:
        messages.append({"role": "user", "content": "不要再调工具，按本岗位格式直接给最终交付。"})
        res = runner.call(prov, messages, on_delta=None, cancel=cancel, on_retry=None, opts=view)
        text = (res.text or "").strip()
        return {"ok": bool(text), "text": text[:6000], "steps": steps, "tools": used, "engine": engine}
    except Exception as e:
        return {"ok": False, "text": str(e)[:300], "steps": steps, "tools": used, "engine": engine}
