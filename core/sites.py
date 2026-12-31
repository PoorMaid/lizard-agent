from urllib.parse import urlsplit

TIER_LABEL = {
    "direct": "直连可用",
    "browser": "需浏览器登录 / 注入",
    "login": "需登录",
    "blocked": "当前不可直连",
    "vpn": "需梯子",
    "search": "搜索站，不能对话",
}

DIRECT = {
    "a1": "agent123",
    "cg": "chagpt",
    "gm": "gptme",
    "nk": "nokeep",
}


class Site:
    __slots__ = ("sid", "name", "home", "tier", "provider", "note", "feat")

    def __init__(self, sid, name, home, tier, note, feat="", provider=""):
        self.sid = sid
        self.name = name
        self.home = home
        self.tier = tier
        self.note = note
        self.feat = feat
        self.provider = provider or DIRECT.get(sid, "")

    @property
    def badge(self):
        return TIER_LABEL.get(self.tier, self.tier)

    @property
    def direct(self):
        return bool(self.provider)

    def line(self):
        return "%s · %s" % (self.name, self.badge)


def host(url):
    try:
        raw = str(url or "").strip()
        if "://" not in raw:
            raw = "https://" + raw
        return (urlsplit(raw).hostname or "").lower()
    except Exception:
        return ""


SITES = (
    Site("a1", "Agent123 免登录", "https://agent123.codenews.cc/", "direct", "输入 #user-input、发送 button.send-btn、回复 .ai-content；游客 token 直接出 SSE 回答", "普通对话 / 搜索 / 深度调研 / 知识库"),
    Site("cw", "CodeNews 免登录", "https://codenews.cc/chatgpt", "browser", "有对话页，但接口按站点票据与额度走，需浏览器登录或抄请求", "联网 & 深度调研 / 免费模型 / 文件上传"),
    Site("hw", "Homi 免登录", "https://homiwork.com/zh-hans/app/chat", "browser", "表单 POST 后由服务端渲染，桌面直连需带会话 Cookie", "标准 / 高·深度回答 / 附加照片"),
    Site("gm", "GPT.me 免登录", "https://gpt.me/zh/chat", "direct", "POST /api/chat，model=gpt-6-1-terra 或 gpt-6-luna，SSE 真回答", "思考 / 模型切换 / 添加图片 / 提示词库"),
    Site("cg", "ChaGPT 免登录", "https://chagpt.ai/zh/chat", "direct", "POST /api/chat，SSE 真回答，system 角色有效", "停止生成 / 免登录"),
    Site("db", "豆包", "https://www.doubao.com/chat/", "login", "要登录；输入 textarea[data-testid=chat_input_input]", "深度思考 / 联网搜索 / 技能"),
    Site("km", "Kimi", "https://www.kimi.com/", "login", "要登录；编辑器 div.chat-input-editor", "深度思考 / 联网搜索"),
    Site("ty", "千问", "https://www.qianwen.com/", "login", "要登录；data-placeholder=向千问提问", "深度思考 / 联网搜索 / 研究"),
    Site("yb", "腾讯元宝", "https://yuanbao.tencent.com/", "login", "要登录；编辑器 .ql-editor", "深度思考 / 联网 / 快速回答"),
    Site("tg", "天工", "https://www.tiangong.cn/", "login", "要登录；编辑器 div.tiptap", "深度思考 / 联网"),
    Site("qw", "千问国际", "https://chat.qwen.ai/", "login", "要登录；输入 textarea.message-input-textarea", "深度思考 / 联网搜索 / 图片生成"),
    Site("ds", "DeepSeek", "https://chat.deepseek.com/", "login", "要登录（手机验证码）；输入 #chat-input", "深度思考 / 智能搜索"),
    Site("zp", "智谱清言", "https://chatglm.cn/", "login", "要登录；输入 textarea.el-textarea__inner", "深度思考 / 联网搜索 / 插件"),
    Site("wx", "文心一言", "https://wenxin.baidu.com/?enter_type=chat_site", "login", "要登录；输入 textarea#chat-textarea", "深度思考 / 联网 / 知识库"),
    Site("hy", "腾讯混元", "https://hunyuan.tencent.com/", "login", "要登录；编辑器 .ql-editor", "深度思考 / 联网搜索"),
    Site("nm", "纳米AI", "https://work.n.cn/", "login", "要登录；未登录时整页空白，登录后按档案走", "深度思考 / 联网 / 智能体"),
    Site("mx", "MiniMax", "https://agent.minimax.cn/", "login", "要登录；输入 div[data-testid=message-textarea]", "深度思考 / 联网"),
    Site("xh", "讯飞星火", "https://xinghuo.xfyun.cn/", "login", "要登录；首页先点立即对话", "深度思考 / 联网"),
    Site("st", "商量", "https://chat.sensetime.com/", "login", "要登录；按商量对话页档案走", "深度思考 / 联网"),
    Site("zd", "知乎直答", "https://zhida.zhihu.com/", "login", "要登录；会跳知乎登录页", "深度思考 / 联网"),
    Site("nk", "nokeep 免登录", "https://nokeep.ai/chat?lang=zh", "direct", "服务端先回 402 并下发 PBKDF2/SHA-256 工作量证明；解出 nonce+counter 后带 x-freeguard 重试，/api/chat 直接出 SSE", "角色对话 / 记忆 / 搜索 / 图片与视频 / 语音"),
    Site("yw", "阶跃跃问", "https://yuewen.cn/", "blocked", "官网 502，站点自身服务挂了", "深度思考 / 联网"),
    Site("qk", "夸克", "https://quark.sm.cn/", "search", "搜索站，没有对话输入框", "搜索"),
    Site("gpt", "ChatGPT", "https://chatgpt.com/", "vpn", "国内直连不通，要梯子", "深度思考 / 联网搜索"),
    Site("cl", "Claude", "https://claude.com/", "vpn", "国内直连不通，要梯子", "深度思考 / 联网搜索"),
    Site("gmi", "Gemini", "https://gemini.google.com/app", "vpn", "国内直连不通，要梯子", "深度思考 / 联网"),
    Site("gk", "Grok", "https://grok.com/", "vpn", "国内直连不通，要梯子", "深度思考 / 联网"),
    Site("px", "Perplexity", "https://www.perplexity.ai/", "vpn", "国内直连不通，要梯子", "深度研究 / 联网"),
    Site("cp", "Copilot", "https://copilot.microsoft.com/", "vpn", "国内直连不通，要梯子", "深度思考 / 联网"),
    Site("po", "Poe", "https://poe.com/", "vpn", "国内直连不通，要梯子", "多模型"),
    Site("mi", "Mistral", "https://chat.mistral.ai/", "vpn", "国内直连不通，要梯子", "深度思考 / 联网"),
)

BY_ID = {s.sid: s for s in SITES}


def find(value):
    raw = str(value or "").strip()
    if raw in BY_ID:
        return BY_ID[raw]
    h = host(raw)
    if not h:
        return None
    for s in SITES:
        if h == host(s.home):
            return s
    for s in SITES:
        sh = host(s.home)
        if sh and (h.endswith("." + sh) or sh.endswith("." + h)):
            return s
    return None


def direct():
    return [s for s in SITES if s.provider]


def counts():
    out = {}
    for s in SITES:
        out[s.tier] = out.get(s.tier, 0) + 1
    return out


def summary():
    c = counts()
    parts = ["站点 %d 个" % len(SITES)]
    for key in ("direct", "browser", "login", "blocked", "search", "vpn"):
        if c.get(key):
            parts.append("%s %d" % (TIER_LABEL.get(key, key), c[key]))
    return " · ".join(parts)


def render(site):
    if not site:
        return ""
    lines = [site.name, site.home, site.badge]
    if site.note:
        lines.append(site.note)
    if site.feat:
        lines.append("功能：" + site.feat)
    if site.provider:
        lines.append("线路：" + site.provider)
    return "\n".join(lines)


def _cell(text):
    return str(text or "").replace("|", "\\|").replace("\n", " ")


def analysis():
    lines = ["# 蜥蜴AI Agent 站点分析", "", summary(), "", "| id | 站点 | 分级 | 首页 | 直连线路 | 功能 | 说明 |", "| --- | --- | --- | --- | --- | --- | --- |"]
    for s in SITES:
        lines.append("| %s | %s | %s | %s | %s | %s | %s |" % (_cell(s.sid), _cell(s.name), _cell(s.badge), _cell(s.home), _cell(s.provider or "-"), _cell(s.feat or "-"), _cell(s.note)))
    lines.append("")
    lines.append("直连站可直接走内置接口；登录站、需浏览器站先登录或抓请求后填网页注入；需梯子的站不保证可直连。")
    return "\n".join(lines)
