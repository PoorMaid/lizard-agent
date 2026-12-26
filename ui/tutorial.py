import tkinter as tk

from . import theme

CHAPTERS = [
    ("ui", "1. 界面怎么用透", """左栏：会话
· 搜索框输入关键词回车，标题和聊天正文都会搜。
· 改名 / 导出：选中会话就能改标题、导出成 .md。
· 删除只删这一个会话记录，记忆还在。

对话区
· 右键：复制选中 / 复制整段回答 / 朗读这段 / 重试上次 / 清空对话。
· Ctrl+C 没选中文字时，自动复制上一条完整回答。
· 长时间聊天会自动裁掉最早的内容，界面不会越用越卡。

输入区
· Enter 发送，Shift+Enter 换行。
· ＋ 文件会把文本前后片段一起交给模型；读屏幕一键截图提问；🎤 语音边说边转字。

状态栏
· 调用次数、重试、平均耗时、步骤数、记忆条数、后台任务数，一眼看全。"""),
    ("start", "2. 快速开始", """蜥蜴AI Agent 是本地桌面智能体：界面完全自绘，模型跑在后台线路里，你只面对这一个窗口。

第一次用
1) 顶栏线路默认「Pollinations 免登录」，模型 openai-fast，打开就能聊，不用注册。
2) 下方输入框说要做什么，Enter 发送，Shift+Enter 换行。
3) 右栏「步骤」看它每一步在想什么、调了什么工具、结果如何。
4) 「工作流」是整轮任务的树状过程，「日志」是底层运行记录。

三条常用指令
· 看一下我屏幕上的内容，把文字读出来
· 把桌面「临时」文件夹里的 .log 按修改时间列一下
· 这段报错查一下原因：<粘贴报错>

换线路：设置 → 引擎，可填任意 OpenAI 兼容接口（base_url + key + 模型），也可以走网页注入。"""),
    ("tools", "3. 能力与工具", """智能体能用的动作都是工具，模型自己选，每一步在「步骤」里可见。

文件
· fs_list    列目录（含大小）
· fs_read    分段读文件：offset 行偏移、limit 行数，长文件不会一次读爆
· fs_write   写文件：append 追加 / overwrite 覆盖
· fs_search  目录内按正则搜文本，glob 过滤
· fs_mkdir   新建目录（可多级）
· doc_read   直接读 Word(.docx) 段落与表格、PDF 每页文字，不用先转 txt

系统
· sh_run       执行命令（弹确认，可关）
· app_open     打开文件/程序/网址
· clip_get / clip_set  读写剪贴板
· screen_read  截屏 + 系统 OCR 读屏上文字
· sys_info     系统、屏幕、OCR 状态

网络与记忆
· web_get        抓网页正文
· memory_add     记一条长期事实
· memory_search  检索长期记忆
· log_tail       读运行日志

语音与画图
· voice_say   把文字念出来
· voice_gen   生成语音 mp3 文件
· asr_file    把音频文件转成文字
· img_gen     按描述生成图片（免登录出图，存 %APPDATA%\\LizardAgent\\images）

安全阀
默认命令与写文件都要点「允许一次」。设置 → 行为里可开自动批准，风险自负。

防呆
· 同一工具同一组参数连着调会被拦住，逼它换方案；连撞三次直接停。
· 步数用满会自动补一次收尾请求，把已有结论讲完再停。
· 参数多写会被自动忽略，不会因为一个多余键整次失败。"""),
    ("inject", "4. 网页注入怎么做", """目标：把某个网页版 AI 的对话接口接到本软件，页面本身完全不用打开。

步骤
1) 浏览器打开那个站点，按需登录，正常发一句话。
2) F12 → Network → 只看 Fetch/XHR → 再发一句，找到返回回答的那个请求。
3) 抄三样：
   · Request URL → 拆成「站点 base_url」+「对话接口路径」
   · Request Headers → Content-Type / Authorization / Cookie 等
   · Request Payload → body 模板
4) 设置 → 网页注入：
   · 站点 base_url 例：https://站点域名
   · 对话接口路径 例：/api/chat
   · 方法 POST
   · 流式模式：响应是 data: {...} 一行行 → sse；一次返回整段 JSON → json
   · 流式取字路径：如 choices.0.delta.content 或 data.text
   · 整体取字路径：如 choices.0.message.content 或 answer
   · body 模板留空 → 自动发 {"messages":[...],"stream":true}；要还原站点格式用模板，占位：{{model}} {{prompt}} {{messages}}
5) 保存 → 引擎选「网页注入」→「测这条线路」，能回话就通了。

不想手抄
设置 → 网页注入 → 填 base_url →「探测站点接口」，会抓首页和 JS 列出候选接口，再手工补 body。

注意
· 站点改版、Cookie 过期会让注入失效，症状一般 401/403，重抄 Cookie。
· 有些站点要 origin/referer/x-requested-with，一并抄进 headers。
· 探测只读公开页面，不替你登录。"""),
    ("screen", "5. 读屏幕（OCR）", """匿名模型没有视觉能力，所以「看屏幕」是：截屏 → 系统 OCR 出文字 → 把文字交给模型。

· 说「看一下我屏幕」，或点输入框旁「读屏幕」。
· 只要局部时说明范围，例如「只看左上角那块」。
· 结果是文字，不做图像理解；截图存临时目录，路径写在步骤详情。
· 中文识别依赖 Windows OCR 语言包；提示不可用时先装语言包。
· 提高准确率：字号别太小、深色背景配亮字。"""),
    ("memory", "6. 记忆融合", """两套记忆一起用：
· 网页端记忆：注入时站点自带的会话/记忆随请求走，不用管。
· 本地记忆：%APPDATA%\\LizardAgent\\memory.json，跨会话、跨线路都在。

本地记忆
· 说「记住：我的项目都在 D:\\work」，会写一条事实。
· 每次提问前按关键词 + 时间衰减挑最相关几条注入提示词。
· 右栏「记忆」可搜索、新增、删除、导出。
· 每轮结束自动写会话摘要（最近 3 条一起注入），所以它记得你昨天在忙什么。

清空：设置 → 数据 → 清空记忆。"""),
    ("flow", "7. 步骤、工作流与重试", """「步骤」每行一条：
· llm        这轮开始思考（附线路/模型）
· llm_done   这轮用时与产出摘要
· 工具行      ✓/✗ 名称 + 观察结果（点开看全文）
· note       上下文裁剪等系统动作

「工作流」把一轮任务画成树：任务 → 每步 → 结束。

失败与重试
· 超时/5xx/空回复 → 自动退避重试（默认 2 次）。
· 429 频繁 → 等更久再试，日志有记录。
· 每次重试在对话区留提示，不静默失败。
· 全失败 → 原因 + 下一步建议。

长度限制
· 单次输入默认上限 24000 字符，超了截断并提示。
· 历史过长从最早消息开始丢，并插入「已裁剪」说明。
· 输出长度由「最大输出 token」控制。"""),
    ("trouble", "8. 排错", """回不出字
· 看「日志」：401/403 是密钥或 Cookie；429 是频繁；502/503 是线路抖动，重试即可。
· 设置 → 引擎 →「测这条线路」，能直接暴露问题。

界面卡住
· 请求都在后台线程；卡就点「停止」再发。

OCR 不可用
· 系统缺 OCR 语言包，或 winsdk 绑定缺失。装中文语言包后重启。

注入不通
· 「探测站点接口」看候选路径；对照 F12 的 Request URL 逐字核。
· 403 多半缺 header，401 多半 Cookie 过期。

配置坏了
· 删 %APPDATA%\\LizardAgent\\config.json 回到默认（记忆不受影响）。"""),
    ("safe", "9. 安全说明", """· 默认命令执行、写文件都要你确认，确认框显示完整参数。
· 自动批准打开后不再询问，只建议在明确知道在干什么时开。
· 模型可能给出错误命令；确认框是最后一道闸，看不懂就拒绝。
· 软件不上传你的文件，只有你发出的对话内容会到所选线路。
· 日志与记忆都在本地 %APPDATA%\\LizardAgent。"""),
    ("fleet", "10. 多 AI 编队协同", """编队 = 一个主脑拆任务，多路引擎同时干活，最后主脑合并成一份答案。

怎么开
1) 输入栏下方点「编队：关」→ 变成「编队：开」（会记住，下次仍是开的）。
2) 右栏「编队」页可以勾选参与引擎、改每个引擎的模型、点「体检」看谁在线。
3) 发一句话，比如「给我一套 Windows 自动备份方案」。编队页会先出现拆解清单，随后几路同时出字。

内置三个免费免登录引擎（都实测过，2026-12-26）
· chagpt.ai    后端 google/gemini-2.5-flash-lite，POST /api/chat 直接出 SSE，2~4 秒，system 角色有效
· gpt.me       需带 model=gpt-6-1-terra（或 gpt-6-luna），后端 deepseek-v4.1-flash，约 2 秒，每轮 credits 递减
· Pollinations 模型 openai-fast，不限次，长提示词首调可能排队几十秒

调度规则
· 主脑先出 JSON 计划（几路、各自角色和目标），解析失败就退回「调研 / 方案 / 校验」三路。
· 每路分配不同引擎，真的并行发请求，不是排队。
· 某一路报错就自动换下一个引擎重试；429 会让该引擎进冷却（15 秒起，逐次加倍），冷却期间直接跳过，避免死磕。
· 合并用当前最健康的引擎，流式写进对话区。

什么时候用哪个
· 要动手做事（读文件、执行命令、读屏幕）→ 编队关，单脑带工具更靠谱。
· 要出方案、对比、长文、多角度分析 → 编队开，几路并行又快又全。
· 编队只做「想」，不执行本机命令；需要落地动作时，把合并结果贴回来用单脑跑。"""),
    ("voice", "11. 语音：听写与朗读", """两条链路，互相独立。

说话变文字（离线识别）
1) 右栏「语音」页点「下载/修复模型」，约 240MB，走到 SenseVoice 小模型，一次下好以后不用再下。
2) 输入栏点「🎤 语音」开始录音，再点一次结束；每 2.5 秒把这一小段转成文字塞进输入框，边说不边等。
3) 识别不到就调「静音阈值」：说话声小往低调，环境吵往高调。麦克风测试可先测音量与识别效果。
4) 也可以直接把音频文件交给它：对话里说「把这个 mp3 转成文字：C:\\a.mp3」，它调 asr_file。

AI 的话念出来（在线合成，失败自动回退）
1) 输入栏「🔊 朗读上条」念最后一条回答；再点一次变「自动朗读：开」，之后每条回答都会自己念。
2) 音色在「语音」页选：晓晓、云希、云扬等 8 个中文音色 + 东北话/陕西话/台湾腔 + 英文 Aria/Guy，语速可调。
3) 主引擎是 Edge 的在线自然音色（免登录、免 key）；网络不通会自动回退到 Windows 自带 SAPI，音色差一点但离线可用。

让 AI 生成音频文件
对话里说「把这段话生成语音文件：……」，它调 voice_gen 生成 mp3，落在 %APPDATA%\\LizardAgent\\audio，可直接播放或拖走。
「语音」页也有输入框 + 「生成 mp3」，手写更快。

代价与限制
· 合成要联网（Edge 音色）；离线只剩 SAPI 那种机械音。
· 识别是本地模型，不联网、不上传你的声音；首次下模型要 240MB 流量。
· 录音时麦克风占用中，别的软件会拿不到麦。"""),
    ("ask", "12. AI 会主动问你选项", """有些事只有你知道：要哪种方案、先做哪一半、文件放哪、风格偏哪边。这种时候它会自己弹一张选择题给你。

弹出来时
· 标题和每个选项文字都是它当场写的，不是固定模板。
· 每个选项后面有一行小字说明差别，看不懂就直接选。
· 允许多选的题，标题下会标「可多选」。
· 点「跳过」它就不问了，按最合理的默认继续，并在开头说明假设了什么。
· 你的选择会原样回传给模型，它据此继续，而不是靠猜。

你也能主动要
直接说「先给我三个方案让我选」「不确定的先问我」，它就会先出选择题再动手。"""),
    ("plan", "13. 计划板与权限模式", """计划板（右栏「计划」）
多步任务它会用 plan_set 写清单：○ 未开始 / ▶ 进行中 / ✓ 完成 / ! 卡住，做完一项更新一次，进度写在标题上。
你也能说「先列个计划」「按这个计划做」，它就按清单推进。

权限模式（输入栏「权限：…」点一下循环）
· 严格：每个敏感动作都弹确认。
· 自动：写文件、改文件、建目录直接放行；执行命令、打开程序仍然问你。
· 放开：都不问，速度最快，适合你自己盯着的机器。

计划模式（输入栏「计划：关/开」）
开了只允许读和查，任何写与执行都被挡下，让它先把方案说清；方案认可再关掉开干。

改文件会预览
它改文件走 fs_edit（精确替换那几行），确认框里直接把 + / - 的差异画出来，看清再点允许。"""),
    ("rules", "14. 项目规则与工作目录", """设置 → 行为 → 工作目录：填一个项目根目录，它会默认在这下面干活。
同一页点「规则」，会打开 AGENTS.md：
· 写在这里的规则每轮都会带给模型，例如「代码不要写注释」「回答用中文，结论先行」「部署前先跑测试」。
· 项目根目录下也可以放 AGENTS.md / LIZARD.md，会优先带上。
· 有多个时全部拼起来，靠前的优先。
这套是 Claude Code / Codex 那类工具的老传统：规则写在文件里，比每次口头交代靠谱。"""),
    ("cmd", "15. 斜杠命令与撤销改动", """输入框里以 / 开头的文字不进对话，直接当命令执行：

· /help          命令清单（也顺手看当前权限与模式）
· /tools         列出全部工具和参数
· /mode 自动     切权限：严格 / 自动 / 放开
· /plan 开       计划模式开关（只读，先出方案）
· /compact       把更早的对话压成摘要，腾上下文（长会话很好用）
· /undo          撤销最近一次文件改写，/undo 3 连撤三次
· /new /clear    新会话 / 清空当前对话
· /retry /stop   重发上一条 / 停当前任务
· /log /mem /steps /work /planboard   切到对应页签
· /about         版本、线路、工作目录、上下文占用

撤销怎么来的
· AI 每次 fs_write / fs_edit 之前，工具层自动把原文件复制一份快照（最多留 40 份）。
· 新建的文件被撤销时是删掉；改过的文件被撤销是还原成改动前的内容。
· 输入栏也有一键「撤销改动」按钮，不用记命令。
· 超过 8MB 的文件不留备份，撤销会明确告诉你做不到，不会假装成功。"""),
    ("context", "16. 上下文、长会话与自动换线", """上下文预算
· 设置 → 行为 →「上下文预算（字符）」，默认 26000，超了先把更早的对话压成一段中文摘要，再继续干。
· 摘要在 sessions 目录里按会话存，下次开同一个会话自动带上，不用重新讲一遍。
· 压不动（引擎挂了）就退化成丢弃更早消息，并在步骤里写明，不会悄悄丢。
· 状态栏实时显示「上下文 12.3k/26k 字」。

自动换线
· 主线路 429 限流、超时、空回复时，会自动换到备用的免登录引擎接着这一轮，步骤里写明换到了哪家。
· 只换一次，避免几个引擎来回踢皮球；自填的 OpenAI 兼容接口与网页注入不参与自动换线（那是你指定的）。
· 不想要可以在设置里关掉。

子代理
· 需要翻很多文件/网页才出结论的活，它会用 delegate 派一个只读子代理，独立上下文去查，回来只给结论。
· 子代理只能读（列目录、读文件、搜目录、读文档、抓网页、看日志），不能改你电脑上的东西。"""),
]


class Tutorial(tk.Toplevel):
    def __init__(self, master):
        tk.Toplevel.__init__(self, master)
        self.title("蜥蜴AI Agent · 教程")
        self.configure(bg=theme.PANEL)
        self.geometry("%dx%d" % (theme.px(920), theme.px(700)))
        self.minsize(theme.px(720), theme.px(520))
        self.transient(master)
        left = theme.frame(self, bg=theme.PANEL2)
        left.pack(side="left", fill="y")
        self.listbox = tk.Listbox(left, bg=theme.PANEL2, fg=theme.TEXT, selectbackground="#26455c", relief="flat", bd=0, highlightthickness=0, font=theme.FONTS["small"], width=22, activestyle="none")
        self.listbox.pack(fill="both", expand=True, padx=theme.px(6), pady=theme.px(10))
        for _, title, _ in CHAPTERS:
            self.listbox.insert("end", title)
        self.listbox.bind("<<ListboxSelect>>", self.on_pick)
        right = theme.frame(self)
        right.pack(side="left", fill="both", expand=True)
        self.text = theme.text_widget(right, height=20, wrap="word")
        self.text.pack(fill="both", expand=True, padx=theme.px(8), pady=theme.px(8))
        self.text.tag_configure("h", foreground=theme.ACCENT, font=theme.FONTS["h1"], spacing1=theme.px(8), spacing3=theme.px(8))
        self.text.tag_configure("body", foreground=theme.TEXT, font=theme.FONTS["body"], spacing1=theme.px(3), spacing3=theme.px(4))
        self.listbox.selection_set(0)
        self.show(0)

    def on_pick(self, _e=None):
        sel = self.listbox.curselection()
        if sel:
            self.show(sel[0])

    def show(self, idx):
        _, title, body = CHAPTERS[idx]
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.insert("end", title + "\n", "h")
        self.text.insert("end", body, "body")
        self.text.configure(state="disabled")
