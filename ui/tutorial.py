import tkinter as tk

from . import theme, icons

CHAPTERS = [
    ("ui", "1. 界面怎么用透", """左栏：会话
· 搜索框输入关键词回车，只筛左侧标题；点「搜索」或按 Ctrl+F 打开全文搜索窗，可按标题/我的提问/AI 回复过滤，看命中次数和摘要，双击结果直接打开那个会话。
· 改名 / 导出：选中会话就能改标题、导出成 .md。
· 删除只删这一个会话记录，记忆还在。

对话区
· 右键：复制选中 / 复制整段回答 / 朗读这段 / 重试上次 / 清空对话。
· Ctrl+C 没选中文字时，自动复制上一条完整回答。
· 长时间聊天会自动裁掉最早的内容，界面不会越用越卡。

输入区
· Enter 发送，Shift+Enter 换行。
· ＋ 文件会把文本前后片段一起交给模型；读屏幕一键截图提问；🎤 语音边说边转字，录音时按钮显示秒数。
· 语音模型没下载时会先问你是否下载；右栏「语音」还能把现成音频文件转成文字。

右栏
· 页签分三行排布；Ctrl+B 收起/展开，窄屏先把右栏让出来。
· 「诊断」一键体检：线路、OCR、语音播放、语音识别、工具、插件、技能、MCP、磁盘一次看完，可复制报告。
· 「组件」按需安装：离线语音模型、Windows 中文 OCR、本地技能示例、便携 Git；不装也能聊天，装完自动配好。

状态栏
· 调用次数、重试、平均耗时、步骤数、记忆条数、后台任务数，一眼看全。"""),
    ("start", "2. 快速开始", """蜥蜴AI Agent 是本地桌面智能体：界面完全自绘，模型跑在后台线路里，你只面对这一个窗口。

第一次用
1) 顶栏线路默认「Agent123 免登录」，模型 auto，打开就能聊，不用注册；不行会自动换到 chagpt / gpt.me / Pollinations。
2) 下方输入框说要做什么，Enter 发送，Shift+Enter 换行。
3) 右栏「步骤」看它每一步在想什么、调了什么工具、结果如何。
4) 「工作流」是整轮任务的树状过程，「日志」是底层运行记录。

三条常用指令
· 看一下我屏幕上的内容，把文字读出来
· 把桌面「临时」文件夹里的 .log 按修改时间列一下
· 这段报错查一下原因：<粘贴报错>

换线路：设置 → 引擎，可选 Agent123 / nokeep / chagpt.ai / gpt.me / Pollinations，也能填任意 OpenAI 兼容接口或走网页注入；设置 → 站点库可看安卓同源 31 个站点。 """),
    ("tools", "3. 能力与工具", """智能体能用的动作都是工具，模型自己选，每一步在「步骤」里可见。

文件
· fs_list    列目录（含大小）
· fs_read    分段读文件：offset 行偏移、limit 行数，长文件不会一次读爆
· fs_write   写文件：append 追加 / overwrite 覆盖
· fs_search  目录内按正则搜文本，glob 过滤
· fs_mkdir   新建目录（可多级）
· fs_copy / fs_move  复制或移动文件/整个目录；目标存在默认不覆盖，覆盖要明确 overwrite=true
· doc_read   直接读 Word(.docx) 段落与表格、PDF 每页文字，不用先转 txt

系统
· sh_run       执行一次命令（弹确认，可关）
· term_start / term_send / term_read / term_stop  持久终端：目录和环境保持，适合连续命令、看实时输出、先 cd 再继续；每次 term_send 单独确认
· app_open     打开文件/程序/网址
· clip_get / clip_set  读写剪贴板
· screen_read  截屏 + 系统 OCR 读屏上文字
· sys_info     系统、屏幕、OCR 状态

网络与记忆
· web_get        抓网页正文
· http_request   调 API：GET/POST/PUT/PATCH/DELETE，带请求头、JSON 体，返回状态码与正文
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
    ("files", "4. 文件面板", """右栏「文件」按工作目录列文件，不用先让 AI 敲 fs_tree。
· 双击目录展开/收起，双击文件附到输入栏；Ctrl/Shift 多选后右键「附到输入栏」可一次加多个。
· 顶部搜索框递归搜文件名，跳过 .git/node_modules，最多 300 条或 8 秒；双击结果目录会切过去，双击文件仍附到输入栏。
· 「上一级」「刷新」「打开」直接在当前目录操作；设置里改了工作目录，保存后文件页会跟着切。
· 展开是懒加载，大目录只读当前一层，不会一开页就扫全盘。
· 附到输入栏后，AI 会按普通附件读取；图片仍走图片附件和 OCR。

"""),
    ("inject", "5. 网页注入怎么做", """目标：把某个网页版 AI 的对话接口接到本软件，页面本身完全不用打开。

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
    ("screen", "6. 读屏幕（OCR）", """匿名模型没有视觉能力，所以「看屏幕」是：截屏 → 系统 OCR 出文字 → 把文字交给模型。

· 说「看一下我屏幕」，或点输入框旁「读屏幕」。
· 只要局部时说明范围，例如「只看左上角那块」。
· 结果是文字，不做图像理解；截图存临时目录，路径写在步骤详情。
· 中文识别依赖 Windows OCR 语言包；提示不可用时先装语言包。
· 提高准确率：字号别太小、深色背景配亮字。"""),
    ("memory", "7. 记忆融合", """两套记忆一起用：
· 网页端记忆：注入时站点自带的会话/记忆随请求走，不用管。
· 本地记忆：%APPDATA%\\LizardAgent\\memory.json，跨会话、跨线路都在。

本地记忆
· 说「记住：我的项目都在 D:\\work」，会写一条事实。
· 每次提问前按关键词 + 时间衰减挑最相关几条注入提示词。
· 右栏「记忆」可搜索、新增、编辑、删除、导入、导出；列表右侧有拖动条，长列表也能翻到底。
· 导入支持合并（重复自动跳过）和覆盖两种方式；导出会把固定记忆、检索记忆和会话摘要一起写成 JSON。
· 每轮结束自动写会话摘要（最近 3 条一起注入），所以它记得你昨天在忙什么。

清空：设置 → 数据 → 清空记忆。"""),
    ("flow", "8. 步骤、工作流与重试", """「步骤」每行一条：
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
    ("trouble", "9. 排错", """回不出字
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
    ("safe", "10. 安全说明", """· 默认命令执行、写文件都要你确认，确认框显示完整参数。
· 自动批准打开后不再询问，只建议在明确知道在干什么时开。
· 模型可能给出错误命令；确认框是最后一道闸，看不懂就拒绝。
· 软件不上传你的文件，只有你发出的对话内容会到所选线路。
· 日志与记忆都在本地 %APPDATA%\\LizardAgent。"""),
    ("fleet", "11. 多 AI 编队协同", """编队 = 一个主脑拆任务，多路引擎同时干活，最后主脑合并成一份答案。

怎么开
1) 输入栏下方点「编队：关」→ 变成「编队：开」（会记住，下次仍是开的）。
2) 右栏「编队」页可以勾选参与引擎、改每个引擎的模型、点「体检」看谁在线。
3) 发一句话，比如「给我一套 Windows 自动备份方案」。编队页会先出现拆解清单，随后几路同时出字。

内置四个免费免登录引擎（都实测过，2026-12-31）
· Agent123    游客 token + HMAC 签名直连 /chat/completions，auto 自动分配，约 0.4~1 秒；额度或改版时自动换线
· nokeep      402 工作量证明 → x-freeguard → SSE，约 3~4 秒，免登录
· chagpt.ai   POST /api/chat 直接出 SSE，约 2 秒，system 角色有效
· gpt.me      需带 model=gpt-6-1-terra（或 gpt-6-luna），约 2 秒，每轮 credits 递减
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
    ("voice", "12. 语音：听写与朗读", """两条链路，互相独立。

说话变文字（离线识别）
1) 右栏「语音」页点「安装模型」，或「组件」页安装离线语音识别；约 240MB，装完自动写配置，一次就好。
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
    ("ask", "13. AI 会主动问你选项", """该它问的时候它会先弹窗，不会先写一大段解释再让你自己选。

这些情况必须先问
· 清理、删除、覆盖、重置、卸载，但目标或范围不唯一。
· 你只说「清理一下 / 整理 / 优化 / 处理下」，没指定文件、目录、软件或要保留什么。
· 两种做法会明显影响结果、风险或耗时，而你还没选。
· 缺少必要路径、账号或范围，猜错会返工。

弹出来时
· 标题和每个选项文字都是它当场写的，不是固定模板。
· 选项是能直接执行的具体动作，不会拿「是 / 否」这种空选项凑数。
· 每个选项后面有一行小字说明差别；点整行任意位置都能选中，也可以按数字键 1-9；圆点变实心，底部会显示「已选：…」。
· 单选点完就自动关闭并继续，不会留一个窗口等你点叉。
· 允许多选的题，标题下会标「可多选」；勾完点「选好了，继续」关闭，勾选不会丢。
· 连续分支题会按你选的 next 自动弹下一步，标题上写第几步，顶部显示「已选：…」路径；走到终点自动结束。
· 点「跳过」它就不问了，按最合理的默认继续，并在开头说明假设了什么。
· 你的选择会原样回传给模型，它据此继续，而不是靠猜。

你也能主动要
直接说「先给我三个方案让我选」「不确定的先问我」，它就会先出选择题再动手。
它该问却没问、想直接扫盘或动手时，系统会拦下第一步，并把「先让用户选」这条观察回给它，逼它改成弹窗；你不用自己提醒。"""),
    ("plan", "14. 计划板与权限模式", """计划板（右栏「计划」）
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
    ("env", "15. 环境管理与软件配置", """软件是打包运行的，本机没有 Python 也能直接用。
设置 → 环境 装的是给你项目、脚本和 AI 任务用的 Python：
· 顶部「一键补齐缺失」会按检测结果只装缺的 Python / Node.js / Git / Go / Java，已就绪的不动；可点「停止补齐」。
· 「重新检测」列出已装版本、路径和来源；「刷新可用版本」从 python.org 取正式版。
· 选 3.13 / 3.14 或直接输入 3.13.9，点「安装选中版本」；默认用户级静默安装，不要求管理员；官方源下载失败会自动切华为云 / 阿里云镜像。
· 安装期间可以继续用软件，有下载/安装进度；装完点重新检测就能看到路径。

AI 也能直接操作：
· config_get 看公开配置或单项，key/Cookie/token 自动打码；config_set 改一项并保存；config_reset 恢复默认。
· app_action 打开设置、环境、数据目录、日志，刷新界面或弹提示。
· python_list 看已装 Python，python_versions 看可安装版本，python_install(version="3.13") 安装；node_list / node_versions / node_install 管 Node；git_list / git_versions / git_install 管 Git；go_list / go_versions / go_install 管 Go；java_list / java_versions / java_install 管 Java；env_status 一次看五项核心运行时，并单独看 Maven / Gradle 构建工具状态；要一次装齐五项核心运行时就用 env_bootstrap。
· 装好后 python_run 能直接运行代码或脚本：code/file 二选一，可带 args、cwd、timeout；不传 version 用最新已装版。
· 项目依赖：deps_scan 先看 requirements.txt / package.json / go.mod / Cargo.toml / pom.xml / build.gradle / Gemfile / composer.json 会执行什么，deps_install 逐条装；缺运行时先装运行时，不猜包管理器。
· 改配置和装 Python 会弹确认；拒绝就说明影响，不要绕开。"""),
    ("rules", "16. 项目规则与工作目录", """设置 → 行为 → 工作目录：填一个项目根目录，它会默认在这下面干活。
同一页点「规则」，会打开 AGENTS.md：
· 写在这里的规则每轮都会带给模型，例如「代码不要写注释」「回答用中文，结论先行」「部署前先跑测试」。
· 项目根目录下也可以放 AGENTS.md / LIZARD.md，会优先带上。
· 有多个时全部拼起来，靠前的优先。
这套是 Claude Code / Codex 那类工具的老传统：规则写在文件里，比每次口头交代靠谱。"""),
    ("cmd", "17. 斜杠命令与撤销改动", """输入框里以 / 开头的文字不进对话，直接当命令执行：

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
    ("context", "18. 上下文、长会话与自动换线", """上下文预算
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
    ("flow", "19. 一次下整条链路：流程与批量提问", """过去是一问一回：它做一个动作，回来看结果，再做下一个。现在可以一次把整条链路交给它。

流程（flow_run）
· 你说「把这些文件检查一遍，坏的修好，修完再跑测试」，它会先画一张图：节点是有 id 的动作，deps 写"这个跑完才轮到我"。
· 相互不依赖的节点会并行执行（最多 3 个同时跑），有依赖的严格排队，节点在后台一条条推进，步骤里实时显示「流程 b ✓ fs_read」。
· 分叉靠 when：a.ok / a.fail / a.done / a.skip / a.text~=关键词，可用 && 、|| 组合，前面加 ! 取反。不写 when 就要求上游全部成功，否则这个节点直接跳过并写明原因。
· 父节点写 "next":["b","c"] 等于给 b、c 加依赖，写起来比逐条填 deps 省事。
· 上限 12 个节点、4 层依赖都够日常用；流程里不能塞 ask_user / ask_batch / plan_set / flow_run（要界面交互的不能进图）。
· 危险动作照样弹确认：你拒了那个节点记失败，下游按 when 走另一条分支，不会整张图崩掉。
· 计划模式（/plan 开）下写操作节点会被跳过，只做读和查。
· 结束给一张状态表：✓/✗/‑ 加每个节点的输出（截断），你一眼能看出哪一步掉链子；中途按停止，没跑的节点标记「已停止」。

例子（AI 会自己按这个格式写）
  a 列目录 → 同时 b 读 README、c 跑命令
  c 失败才走 d（when: c.fail）写一份说明
  b 和 d 都完事才走 f 确认结果

批量提问与剧情分支（ask_batch）
· 它一次能发最多 8 步选择题，弹窗答完第一步自动弹下一步，标题上写「第几步」，最后一次拿到整条路径的选择。
· 多选：问题里写 multi:true，选项可以勾多个，点「选好了，继续」才关闭。
· 分支：每一步给 id，选项里写 next 指向下一步 id，就是剧情游戏式选择；没选的支线不会弹。
· 写法示例（AI 会照这个格式输出，你也可以直接让它按这个结构问）：
  start：先处理哪类？清理磁盘→next=disk；整理项目→next=project
  disk：清哪类？multi 勾缓存 / 日志 / 安装包
  project：怎么归类？按类型 / 按日期
· 规则：next 只能指向已有 id，multi 的题不要写 next，最多 8 步、每步 4 问、每问 4 个选项；单选自动关，多选点按钮关。
· 一轮仍然只问一次（单张 ask_user 和批量 ask_batch 共用这个额度），避免问个没完。

一条消息多个动作
· 同一条消息里可以并排写多个工具块（最多 4 个），互不依赖的会一口气执行完，省轮次；有先后的还是用流程或分步。"""),
    ("extend", "20. 接社区工具、看仓库地图、记住你", """三类新能力，都是把成熟开源做法直接搬进来。

仓库地图 repo_map（借 aider 的思路）
· 大仓库里翻文件很烧上下文。让 AI 先调 repo_map，它会把整库代码文件按「谁被谁引用得多」排序，给出每个文件的类/函数签名，塞进预算内。
· 带 focus 可以换重心：repo_map(focus="登录") 会把和登录相关、结构上更靠近的文件排前面。
· Python 走 AST，JS/TS/Go/Rust/Java/C 走模式匹配；node_modules、.venv、dist 这些自动跳过。

固定记忆 core_memory（借 Letta 的记忆块）
· 和「检索记忆」分开放：这里放的每轮都在上下文里，适合称呼、机器环境、长期约定这类不能忘的事；最多 1500 字，超了从旧的开头截。
· AI 自己会往里写（core_memory append）；你也可以直接让它「把这条记到固定记忆里」。

MCP 外接服务（社区通用协议）
· 命令：/mcp 看状态；/mcp add 名称 命令 参数… 登记并试连；/mcp test 名称 重连；/mcp del 名称 移除。
· 也可以 设置 → 行为 → MCP 外接服务「编辑」，直接贴 JSON 数组，每台写 name / command / args / env。
· 连上后它暴露的工具会以 mcp__服务名__工具名 出现在 AI 的工具清单里，也会进流程图节点，能并行、能分叉。
· 例：/mcp add fs npx -y @modelcontextprotocol/server-filesystem D:\\work，之后 AI 就能用 fs 那套读写工具。
· 服务是本地子进程，随软件启动、随关窗退出；掉线会在 /mcp 里写明 stderr 尾巴。

MCP 资源
· 有些服务除工具外还暴露资源（文档、数据表）。让它 mcp_resources 列出、mcp_read_resource 读正文即可。
· 只有工具的服务完全不受影响，不会多出步骤。"""),
    ("custom", "21. 自定义命令与自动校验", """常做的活不必每次重讲一遍。

自定义命令（/cmd）
· /cmd 列表；/cmd add 名称 内容…；/cmd show 名称；/cmd del 名称。
· 内容里写 {args} 表示接参数：/cmd add review 按 bug、风格、重复三点审一遍：{args}
  之后输入「/review 重点看异常」就会带着这句要求去干活。
· 名字限字母数字下划线短横；正文上限 8000 字；没写占位符时，补充要求接在末尾。
· 自定义命令走正常对话流程，一样弹权限、一样能调工具，不是简单文本替换。

自动校验（project_check + 自动跑）
· 设置 → 行为 →「校验命令」写多条，用 ; 分隔，例如：pytest -q; ruff check .
· 勾上「改完文件自动跑」：每次写文件/改文件成功后自动跑一遍，结果回灌给 AI，它得改到全绿才算完。
· 也可以让它主动调 project_check；临时想跑别的就带 command 参数，比如 python -m pytest tests/test_x.py。
· 输出会压到 3500 字内，只留报错和尾部，不把整屏测试日志灌进上下文。"""),
    ("auto", "22. 定时任务、插件与自动更新", """让软件自己到点干活、自己长新工具、自己换新版本。

定时任务（右栏「定时」页 / 直接用嘴说）
· 新建：填标题、时间、让 AI 做什么。时间写法：
  每30分钟　每2小时　每天 09:30　工作日 09:30　每周一 09:30　2026-12-27 10:00
· 到点后它在后台单独跑一轮完整对话（该调的工具有），结果写进一个以「定时-时间」命名的会话，左侧搜得到。
· 跑完会弹提示，任务那一行也会留下 ✓/✗ 和一句结果摘要。
· 页头「启用调度」是总开关；单个任务可停用、立即跑、删除，双击任务等于立即跑。
· 定时任务在无人值守下运行：严格权限里需要确认的动作会被跳过，提示词尽量写只读或已放开的动作。

本地插件（右栏「扩展」页）
· 插件目录：%APPDATA%\\LizardAgent\\plugins，每个 .py 一个工具，格式见目录里的 README.md。
· 最小写法：NAME / DESC / ARGS / TIMEOUT，加一个 run(...) 返回字符串或 {"ok":true,"text":"..."}。
· 调用的工具名是 plug__NAME，AI 的工具清单里会直接出现。
· 点「重新加载」即时生效，不用重启；坏插件会列出原因，不影响其它插件。
· 插件就是你自己的代码，和软件同权限，别放来路不明的脚本。

自动更新（扩展页 / /update）
· 「检查更新」比对 GitHub 上 PoorMaid/lizard-agent 的最新 Release，显示版本和更新说明。
· 「下载并更新」会下载资产（优先 zip）、校验大小、给出 SHA256；打包版会生成替换脚本，确认后自动换 exe 并重启。
· 启动后每 24 小时最多自动查一次，发现新版只提示，不打扰你。

全局热键
· 默认 Ctrl+Alt+L：任何时候按下，窗口隐藏/唤回；被别的软件占用会提示失败，可在扩展页改成别的组合。
· 写热键要带修饰键，例如 ctrl+shift+f8。"""),
    ("auto", "23. 全局能力、后台作业与对话卡片", """这一版把「AI 能做的事」收成了一张表，界面上能点的动作也在里面。

全局能力
· 内置功能和界面动作都注册在 core/capabilities.py，AI 的工具清单末尾自动带上，能直接调。
· 自己试：/cap 看全部；/cap panel {"page":"日志"} 切页；/cap voice_read {"text":"好了"} 念一句；
  /cap session_list 列会话；/cap policy_set {"mode":"auto"} 改权限；/cap update_now 查新版。
· 以后加了新功能，注册一次就全链路生效，不用再改提示词和 UI 分发。

后台作业
· 慢活（下载、批量命令、长构建）用 job_start 丢后台，对话立刻能继续；结果以「【后台作业回报】」自动接回。
· job_list 看作业；job_result(id, wait) 等它；job_cancel(id) 叫停。
· 危险工具只在「放开」权限下允许后台跑；需要用户配合的工具不能丢后台。
· sleep(seconds) 让 AI 自己等 0.2~300 秒再继续，等下载、等程序启动都靠它；停止按钮能打断。

对话卡片与消息操作
· 工具调用显示成 ▸ 卡片，点标题展开完整命令与输出，再点收起；右键卡片复制命令或输出。
· 右键消息：复制、引用这条（＞ 前缀进输入框）、删除这条、朗读这段。
· Ctrl+点击消息多选，右键「删除选中的 N 条」批量删；删除同步删会话文件里的记录。

图片
· 输入栏「＋ 图片」或 Ctrl+V 粘贴截图；附件带文件名、路径、尺寸和 OCR 文字。
· 图里的字没认全时，可以让 AI 用 image_read(path) 再读一遍。"""),
    ("node", "24. Node.js 运行时", """MCP 里的 npx 服务、前端项目和部分 JS 脚本需要 Node.js；干净 Windows 电脑常常没有。
· 设置 → 环境 → Node.js：选 LTS 版本（如 22 / 22.20.0），点「安装选中版本」；下载的是便携 zip，官方源失败自动切 npmmirror，解压到数据目录，不需要管理员，不动系统 PATH。
· 装好后会自动把 Node 目录加到当前软件的 PATH，MCP 的 npx、npm 和 sh_run 里的 node 直接可用；已经在系统装过 Node 的电脑不会重复装。
· 想让 AI 自己处理：说「检查 Node，没有就装 22」，它会走 node_list / node_versions / node_install；跑 JS 用 node_run，不用手写 node.exe 路径。
· 运行体检和「诊断」会显示 Node 是否可用；卸载直接删数据目录下的 runtime/node 对应版本目录即可。

"""),
    ("git", "25. Git 运行时", """Git 状态、差异、提交、历史和 AI 的 Git 操作都需要 Git；干净 Windows 电脑常常没有。
· 右栏「组件」找到「Git 运行时（MinGit）」，点「安装」；约 50MB，解压到 %APPDATA%\\LizardAgent\\runtime\\git，不需要管理员，不覆盖系统 Git。
· 安装时优先取 Git for Windows 最新正式版的 MinGit；GitHub 不可用时自动切 npmmirror 的 MinGit 镜像；ARM64 没有专用包时自动用 64 位包兼容运行。
· 装好后自动把 git 目录加到当前软件 PATH，Git 工具、sh_run 里的 git、AI 的提交/差异操作直接可用；已经在系统装过 Git 的电脑不会重复装。
· 想让 AI 自己处理：说「检查 Git，没有就装」，它会走 git_list / git_versions / git_install；也可以 component_list / component_install("git") 走组件入口；组件页也能删除便携 Git，系统 Git 不受影响。
· 运行体检和「诊断」会显示 Git 版本、路径和来源；如果当前目录不是仓库，Git 工具会明确提示，不会假装成功。

"""),
    ("java", "26. Java / JDK 运行时", """Maven、Gradle 和 Java 项目需要 JDK；干净 Windows 电脑常常只有运行环境，没有 javac。
· 设置 → 环境 → Java：选 21 / 17 / 25，点「安装 JDK」；默认装 Temurin JDK 21，便携 zip 解压到 %APPDATA%\\LizardAgent\\runtime\\java，不需要管理员，不改系统 PATH。
· 安装包约 140~205MB；优先 Adoptium 官方 API，GitHub 下载失败会自动切华为云 OpenJDK 21.0.2 镜像，两边都校验大小，官方包校验 SHA256。
· 装好后自动设置 JAVA_HOME 并把 bin 加到当前软件 PATH；Maven、Gradle、javac、java 直接可用。
· 项目里有 mvnw / gradlew 时，deps_scan 和 project_check 会优先用项目自带包装器，不再要求全局装 Maven / Gradle。
· AI 也能直接处理：java_list / java_versions / java_install；卸载删数据目录 runtime/java 对应版本目录即可。

"""),
    ("auto", "27. 技能、规则与钩子", """这三样是把「经验」和「纪律」交给软件记住，不用每次重复交代。

本地技能（右栏「技能」页 / /skill）
· 目录：%APPDATA%\\LizardAgent\\skills，一个文件夹一个技能，核心是 SKILL.md。
· SKILL.md 开头用 --- 包住 name 和 description，正文写：什么时候用、步骤、命令、注意点、例子。
· 目录里的 .py / .ps1 / .sh / .bat 可以执行：AI 用 skill_run(名称, 脚本, 参数) 跑，cwd 就是技能目录。
· AI 遇到新套路可以用 skill_new 自己写一个技能，下次直接复用；坏技能只会报错，不影响别的。
· 首启且目录为空时会放一个「文件体检」示例，只放一次；删了不会再冒出来。
· 「技能」页可启停、删除：停用后不进提示词、不能跑，但还能看全文。

权限规则（/rule）
· 比「严格/自动/放开」更细，精确到工具和参数：allow 免确认、ask 每次问、deny 直接禁止。
· 例：/rule add allow sh_run "git *"；/rule add deny sh_run "rm -rf *"；/rule add ask fs_write "*.env"
· pattern 对 command、path、url 等参数做通配，写 re: 开头按正则；判定 禁止 > 每次问 > 放行。
· 规则少而准，别一上来全放开；删掉用 /rule del id，临时不用用 /rule off id。
· /rule test 工具 {"参数":"值"} 可以先试命中，不真的执行。
· 右栏「规则」页能点选增删、启停、测试；状态栏显示「禁止 N；免确认 N」。

事件钩子（/hook）
· 在 before_tool / after_tool / turn_end 跑一条命令，能记日志、发通知、做额外检查。
· 例：/hook add after_tool sh_run "echo %LIZARD_TOOL% >> D:\\agent.log"
· before_tool 退出码 2 表示拦截，本次工具不会执行；输出会作为原因给 AI。
· 环境变量带上了事件、工具名、参数、结果、会话，写脚本直接读。
· after_tool / turn_end 可改异步（/hook async 钩子id on），不拖慢对话；/hook all off 全局暂停。
· 「规则」页能看钩子列表和最近 12 次运行结果，排错不用翻日志。

文件检查点（右栏「检查点」页 / /checkpoint）
· 每轮里 AI 改文件（fs_write / fs_edit）前自动留快照，按轮分组，最多 30 个。
· 右栏「检查点」页能看这一轮改了哪些文件；文件列表可多选，只回滚其中几个，或点「回滚整个检查点」。
· 回滚前先点「预览差异」：+ 是恢复后会出现的行，- 是会被移除的行；命令 /checkpoint diff 检查点id [文件]。
· 回滚会覆盖当前内容，之后的手工修改会丢；命令 /checkpoint restore 检查点id [文件]。
· 单文件超过 16MB 或单检查点超过 64MB 会标「太大未备份」，这部分回滚不了；全部检查点默认最多占 512MB，超了先淘汰最旧的。
· 检查点页会显示「可回滚 n/m」和备份占用；顶部「删这个」只删这条记录与备份，不动文件，命令是 /checkpoint drop 检查点id。"""),
    ("buildtools", "28. Maven / Gradle 构建工具", """Java 项目不一定带 mvnw / gradlew；干净电脑上只有 JDK 时，还需要 Maven 或 Gradle 才能构建。
· 设置 → 环境 → 「构建工具 · Maven/Gradle」：点「安装 Maven」或「安装 Gradle」；默认装当前最新稳定版，便携解压到 %APPDATA%\\LizardAgent\\runtime，不需要管理员，不改系统 PATH。
· Maven 约 9MB，优先 dlcdn 官方，失败切阿里云 / 华为云；官方 .sha512 动态校验。Gradle 约 135MB，优先 services.gradle.org，失败切腾讯云 / 华为云；用官方 SHA256 校验。
· 两个都依赖 JDK：没装 JDK 会先提示，不会盲装；装好后自动设置 MAVEN_HOME / GRADLE_HOME 并把 bin 加入当前软件 PATH。
· 项目里有 mvnw / gradlew 时仍然优先项目包装器；没有包装器时才用这里的便携版本，不会覆盖项目自己的版本。
· AI 也能直接调用：maven_list / maven_versions / maven_install、gradle_list / gradle_versions / gradle_install；安装动作默认逐次确认。
· env_status 会单独列出构建工具状态；「一键补齐」只补 Python / Node.js / Git / Go / Java 五项核心运行时，不默认下载 135MB 的 Gradle。"""),
    ("archive", "29. 文件打包、解压与哈希", """桌面 Agent 也应该能安全地处理 zip，而不是让你去开压缩软件。
· 看结构：fs_zip_list(path, limit=500) 先列条目、原始/压缩大小和是否加密，再决定解压到哪。
· 打包：fs_zip(path, dest, include_hidden=true, overwrite=false)；目录会保留顶层文件夹名，目标默认同目录同名 .zip，默认不覆盖，目标不能放进要打包的源目录。
· 解压：fs_unzip(path, dest, overwrite=false)；默认解到去掉 .zip 的目录，默认不覆盖已有文件；会拦绝对路径、盘符、..、符号链接和跳出目标目录的条目；加密条目按单条失败处理。
· 安全边界：解压前检查 50000 个条目、8GB 总量；超了直接拒绝或停止，已解出的文件保留；写入先落临时文件再替换，避免半截文件。
· 哈希：fs_hash(path, algo="sha256")，支持 md5 / sha1 / sha224 / sha256 / sha384 / sha512；大文件按 1MB 分块读，不整文件进内存。
· 只支持 zip，不要假装能解 rar / 7z；打包和解压默认逐次确认，列表和哈希只读。"""),
    ("sites", "30. 站点库：安卓同源 31 个站点", """设置 → 站点库，把安卓端「蜥蜴AI」的 31 个站点搬到桌面，左侧列表、右侧说明，一个站一行。

状态怎么看
· 直连可用：桌面内置真实接口，选中后点「设为线路」就能聊。当前是 Agent123、nokeep、chagpt.ai、gpt.me 四个。
· 需浏览器登录 / 注入：站点有对话页，但接口要登录态或站点票据；点「打开站点」登录，再把请求填到「网页注入」。
· 需登录：豆包、Kimi、千问、元宝、DeepSeek、智谱、文心、混元等，桌面不内置 Cookie，登录后走网页注入。
· nokeep：免登录直连，接口会先回 402 工作量证明题，软件自动解出 x-freeguard 再重试；不用你开浏览器。
· 搜索站：夸克是搜索站，没有对话输入框。
· 需梯子：ChatGPT、Claude、Gemini、Grok、Perplexity、Copilot、Poe、Mistral，国内直连不通。

怎么用
1) 左侧选一个站，右侧看首页、状态、备注和功能。
2) 直连站直接「设为线路」，或「测直连」先发一句「只回复两个字：在线」。
3) 登录站先「打开站点」登录，再「填入网页注入」，把对话接口路径、Cookie、body 模板补全。
4) 「打开站点」只开系统浏览器，不会把 Cookie 偷进软件；要不要注入由你决定。"""),
]


class Tutorial(tk.Toplevel):
    def __init__(self, master):
        tk.Toplevel.__init__(self, master)
        self.title("蜥蜴AI Agent · 教程")
        try:
            icons.apply(self)
        except Exception:
            pass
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
