# 蜥蜴AI Agent

最新版本：v1.15.1（Windows 单文件 exe，GitHub Actions 构建，含 nokeep 工作量证明直连、五站点并行编队、岗位子 AI 与岗位手册、透明图标、单选自动关闭与剧情分支、连续分支已选路径、站点分析导出、WinRT OCR、PIL 截屏、离线语音识别、文件检查点回滚、会话全文搜索、工作区文件面板、Python / Node.js / Go / Java / Maven / Gradle 运行时与国内镜像回退）

Windows 桌面上的本地智能体：界面完全自绘，模型跑在后台线路（免登录线路或网页注入），你能看到它每一步在做什么，也能让它直接动这台电脑的文件、命令、屏幕与记忆。

## 特性

- **免登录可用**：默认线路 Agent123（`https://agent123.codenews.cc/`，模型 `auto`），游客 token 直连；nokeep 首次返回 402 时自动解 PBKDF2 题并带 `x-freeguard` 重试，不再卡 403；失败自动换 chagpt.ai / gpt.me / Pollinations。
- **可插拔线路**：内置 Agent123、nokeep、chagpt.ai、gpt.me、Pollinations 五条免登录直连，另有任意 OpenAI 兼容接口与「网页注入」。设置 → 站点库把安卓同源 31 个站点按直连 / 需登录 / 需浏览器 / 需梯子分级列清。
- **全流程可见**：右栏「步骤」逐条显示模型思考、工具调用、结果、重试；「工作流」把一轮任务画成树；「日志」是底层记录。
- **文件面板**：右栏「文件」按工作目录懒加载列目录，双击文件直接附到输入栏，Ctrl/Shift 多选可批量附加；顶部搜索框递归搜文件名（跳过 .git/node_modules，8 秒或 300 条上限），右键复制路径/用系统打开，改工作目录自动跟随。
- **真工具（115 个）**：列目录、分段读文件、写文件、精确改文件、复制/移动文件或目录、zip 打包/解压/列表、文件哈希、正则搜目录、目录树、查路径存在、建目录、读 Word/PDF 正文、执行命令、持久终端、读写剪贴板、截屏 + 系统 OCR 读屏、抓网页、调 HTTP 接口、打开程序、读日志、按关键词查日志、写检索记忆、念出文字、生成语音 mp3、音频转文字、文生图、问另一个引擎要第二意见、派只读子代理、跑流程图、批量提问、画仓库地图、管固定记忆、连 MCP 外接服务、读 MCP 资源、跑项目校验、建定时任务、查本地插件、查最新版本、读图片文字、检查点差异预览与单条删除、Git 状态/差异/提交/历史、Git 版本探测/检测/一键安装、Go 版本探测/检测/一键安装、Java 版本探测/检测/一键安装、Maven 版本探测/检测/一键安装、Gradle 版本探测/检测/一键安装、运行环境总览（Python/Node/Git/Go/Java 一次看清缺什么）、缺失运行时一键补齐、项目依赖扫描与安装、读写软件配置、软件界面动作、检测/一键安装 Python、用指定版本运行代码或脚本、检测/一键安装 Node.js 便携运行时、用 Node 运行 JS、查看/安装/删除按需组件。
- **语音双向**：离线 SenseVoice 听写（边说边出字）+ Edge 自然音色朗读/生成音频，离线回退 Windows SAPI；点麦克风先检查模型，缺模型会直接问是否下载，录音时按钮显示秒数，识别失败给出具体原因。
- **多 AI 编队**：主脑拆解 → 7 个岗位子 AI（侦察 / 资料 / 方案 / 实现 / 反例 / 验收 / 成稿）→ 最多 5 个站点后台并行 → 主脑裁决合并；每个岗位有独立身份、只读工具白名单、交付格式和验收鞭策，编队页可打开「岗位手册」；429 自动冷却与换线。
- **主动提问**：清理/删除/覆盖范围不明、两种做法差别大且用户没选、缺必要参数时，AI 先弹选择题再动手；支持多选、剧情式 `id/next` 连续分支（最多 8 步）；单选答完自动关闭并继续，多选点「选好了，继续」关闭；弹窗整行可点、数字键 1-9；它想先斩后奏时系统会拦下第一步。
- **计划板**：多步任务写清单并逐项打勾，右栏「计划」实时显示进度、最近一次项目校验和证据；校验失败或改完文件后还没重跑，任务不会自动变成完成，必须重跑 `project_check` 拿到通过（对标 TodoWrite + 验收门）。「历史」能切回同一会话的旧任务，任务卡上直接有「Git 状态 / Git 差异 / 提交记录」三个按钮；AI 调 git_add / git_commit 时确认框会先显示仓库状态或暂存差异，恢复点支持单条差异、批量对比和一键回滚。
- **失败可接着做**：写文件、完成步骤、达到步数上限时自动留恢复点（checkpoint + 涉及文件）；工具失败累计重试次数和最后错误。用户拒绝、连续重复调用、达到最大步数时任务自动暂停，计划板能看恢复点与重试详情，点「继续」直接续跑一轮；带检查点的恢复点可以看差异、一键回滚到改动前。设置里可开「切回会话时自动续跑未完成任务」，默认关闭，避免回到旧会话就意外动手。
- **安全自动补偿**：只读/幂等工具遇到超时、断网、429、文件被占用这类临时故障，自动等待后重试一次；权限、参数、目标不存在、用户拒绝不硬重试。失败原因会归类成临时故障 / 权限 / 目标缺失 / 被规则拦下 / 未知，并提示下一步。
- **权限三档 + 计划模式**：严格 / 自动 / 放开，计划模式只读先出方案（对标 Claude Code 权限模式）。
- **精确改文件**：fs_edit 只替换指定原文，确认框画 + / - 差异，不用整篇重写。
- **项目规则**：AGENTS.md / LIZARD.md 自动注入，规则写文件里，不用每次口头交代。
- **上下文自动压缩**：历史超过预算先把旧对话压成摘要再继续，长会话不会突然失忆；也能 `/compact` 手动压。
- **写文件可撤销**：每次改写前自动留快照，输入栏「撤销改动」或 `/undo` 一键还原（新建的文件会被删掉）。
- **斜杠命令**：`/help /mode /plan /compact /undo /new /tools [分组] /about` 等，不进对话直接执行。
- **工作目录真正生效**：相对路径一律落到设置的目录里，命令默认也在那里跑。
- **断线自动换线**：主线路 429 或挂了，自动换到备用免登录引擎接着干，并在步骤里写明换到了哪家。
- **中文编码不踩坑**：读写自动识别 UTF-8 / GB18030，改文件按原编码写回，GBK 的日志与配置不会被写坏。
- **流程编排 flow_run**：一句话把多个动作连成 DAG，一次跑完——能并行的并行（最多 3 个）、有依赖的排队、按成功/失败走不同分支（`when` 支持 `a.ok / a.fail / a.text~=关键词` 与 `&&`/`||`/`!`），结束给节点状态表，中途可停。
- **批量提问 ask_batch**：一次发最多 8 步选择题，支持多选和剧情式分支（每步 id + 选项 next），单选点完自动关，多选点「选好了，继续」，答案按路径一起回传。
- **一条消息多动作**：同一条消息里并排下发多个工具块（最多 4 个），互不依赖的一起执行，省轮次。
- **MCP 外接服务**：按社区通用协议（stdio JSON-RPC）接第三方工具，`/mcp add 名称 命令 参数…` 一条命令登记，工具自动以 `mcp__服务__工具` 进工具清单、也能当流程图节点；随软件启停，掉线给 stderr 尾巴。
- **自定义命令 /cmd**：把常做的活写成斜杠命令，`{args}` 接参数，走正常对话流程（照样弹权限、照样能用工具）。
- **项目依赖**：`deps_scan` 识别 requirements.txt、package.json、go.mod、Cargo.toml、.sln/.csproj、pom.xml、build.gradle、Gemfile、composer.json，列出将执行的包管理器命令；确认后 `deps_install` 逐条执行并汇总输出。缺运行时先提示装运行时，不猜包管理器；安装脚本有代码执行风险，默认逐次确认。
- **自动校验**：设置里填 `pytest -q; ruff check .` 这类命令，勾上「改完文件自动跑」，AI 每次写完文件自动跑一遍并把失败结果吃回去改到全绿；没填命令时会自动识别 Python / Node / Go / Rust / Java / .NET 并挑测试、lint、类型检查，失败会解析到文件和行号，最多连续跑 3 轮就停，避免死循环。
- **MCP 资源**：除工具外，服务暴露的 resources 也能列出与读取（`mcp_resources` / `mcp_read_resource`）。
- **仓库地图 repo_map**：借 aider 的思路，按引用关系给整库排序并抽出类/函数签名，按字符预算截断，`focus` 可换重心，大仓库不用乱翻。
- **固定记忆 core_memory**：借 Letta 的记忆块，每轮注入的短记忆（上限 1500 字）放称呼、环境、长期约定，与可检索的历史记忆分开。
- **只读子代理 delegate**：翻很多文件才出结论的活外包给独立上下文的子代理，主对话不被工具结果塞满。
- **失败重试**：超时/5xx/空回复自动退避重试；429 等更久；全失败给原因与下一步。
- **长度控制**：单次输入上限、历史裁剪、输出 token 上限，超限有明确提示。
- **记忆融合**：本地 `memory.json` 存事实与会话摘要，按关键词 + 时间衰减注入提示词；网页端记忆随注入请求走。右栏「记忆」带滚动条，支持 JSON 导入（合并/覆盖、自动去重）与导出（固定记忆 + 摘要 + 事实）。
- **安全阀**：命令执行与写文件默认逐次确认，确认框显示完整参数；可关，也可整体自动批准。
- **定时任务**：`/task add 每天 09:30 | 汇总今天的待办`，或让 AI 自己用 `schedule_add` 建；到点在后台单独跑一轮完整对话，结果写进「定时-时间」会话，完成后弹提示并在任务行留 ✓/✗ 摘要；支持 每30分钟 / 每天 / 工作日 / 每周几 / 一次性，可停用、立即跑、删除。
- **本地插件**：`%APPDATA%\LizardAgent\plugins` 里一个 `.py` 就是一个新工具（`plug__名字`），重新加载即时生效，坏插件单独报错不影响别的；AI 也能用 `plugin_list` 看到它们。
- **自动更新**：比对 GitHub Release，下载资产、校验大小与 SHA256，打包版生成替换脚本、确认后自动换 exe 重启；启动后每 24 小时最多自动查一次。
- **全局热键**：默认 `Ctrl+Alt+L` 隐藏/唤回窗口，可改，占用会明说。
- **全局能力表**：内置功能与界面动作（切页、改权限、计划模式、会话增删改查导出、清空、引用、朗读、重载插件、跑定时、查更新、设热键）统一注册在 `core/capabilities.py`，AI 当成工具直接调，新功能注册一次自动进提示词；`/cap` 可看全部或直接执行。
- **后台作业**：`job_start` 把慢活丢后台，对话不占住，完成后结果自动以「后台作业回报」接回；`job_list / job_result / job_cancel` 管理，`sleep` 让 AI 自己等到 0.2~300 秒后继续。
- **文件检查点**：每轮改文件（`fs_write` / `fs_edit`）前自动留快照，按轮分组，右栏「检查点」页看文件清单、可回滚比例、原大小与备份占用，支持整轮回滚、只回滚选中文件、删除单条检查点；回滚前可先 `checkpoint_diff` 预览 `+/-` 差异。单文件 16MB / 单检查点 64MB / 全部检查点默认 512MB 上限，超了先淘汰最旧的；后台作业写文件也单独记录；只覆盖 `fs_write` / `fs_edit`，shell 改的文件不含。
- **会话搜索**：左栏搜索框只筛标题；「搜索」按钮或 Ctrl+F 打开独立搜索窗，可按全部/标题/我的提问/AI 回复过滤，显示命中次数、命中位置与摘要，双击直接打开对应会话。
- **时间线对话**：思考状态只占一行并按秒原地刷新，不再逐秒堆叠；工具调用各自成卡、默认折叠，点标题展开参数与输出，右键复制命令/输出；流式与最终稿不再互相抹掉。
- **三栏与底栏重构**：右栏固定宽度先分配空间，15 个页面按三行导航，不再被聊天区挤成细条；底部工具栏分两行，窄窗口与高缩放下按钮不被截断；Ctrl+B 收起/展开右栏。
- **按需组件中心**：主程序不把 240MB 语音模型和系统 OCR 语言包硬塞进来；右栏「组件」按需安装、续传、校验、取消和删除。语音模型装好自动写入配置；OCR 通过系统能力安装，带管理员确认和安装日志；技能示例一键修复。不装组件也能聊天、读文件、跑命令。
- **外部运行时**：设置 → 环境可一键安装 Python（用户级）、Node.js LTS、Git MinGit、Go 和 Java JDK（Temurin 21 / 17 / 25），也可点「一键补齐缺失」一次装齐缺的五项；Node / Git / Go / Java 装到数据目录、不需要管理员，装好自动加入当前软件 PATH、GOROOT 与 JAVA_HOME，MCP 的 npx、npm、Go 项目、Java/Maven/Gradle 项目和前端项目直接可用。只装缺的，已就绪的不动。
- **Java 构建工具**：设置 → 环境可另装 Maven（约 9MB）和 Gradle（约 135MB）便携版，装到数据目录、不需要管理员，自动设置 MAVEN_HOME / GRADLE_HOME 并加入 PATH；优先官方源，失败切阿里云 / 华为云 / 腾讯云镜像。项目自带 mvnw / gradlew 时仍优先项目包装器，不强行覆盖。`maven_install` / `gradle_install` 默认逐次确认，`env_status` 单独显示构建工具状态，「一键补齐」只补五项核心运行时，不会默认下载 135MB 的 Gradle。
- **文件打包与校验**：`fs_zip` 把文件/目录打成 zip，目录保留顶层文件夹名，目标默认同名，默认不覆盖且不允许把 zip 放进源目录；`fs_unzip` 默认解到去掉 .zip 的目录，默认不覆盖已有文件，会拦下绝对路径、`..`、符号链接、加密条目和超大包（50000 项 / 8GB 上限）；`fs_zip_list` 先看条目与压缩前后大小；`fs_hash` 算 SHA256 / SHA512 / SHA1 / MD5。打包和解压默认逐次确认，只处理 zip，不冒充 rar/7z。
- **运行体检**：右栏「诊断」一键检查数据目录、磁盘、模型线路、屏幕 OCR、语音播放、语音识别、内置工具、Git、本地插件、技能、MCP 与运行环境，异常项直接给处理建议，报告可复制；不用再靠猜判断语音为什么不出声。
- **记忆可编辑**：记忆页支持单条编辑正文与标签，双击直接改；导入支持合并去重或覆盖，导出带固定记忆、摘要与事实；长列表有独立滚动条。
- **工具卡批量展开**：右键可一次展开/折叠全部工具卡；长会话裁剪时同步清理被裁掉的卡片引用，避免卡片表无限增长。
- **消息操作**：右键引用、删除、朗读，Ctrl+点击多选批量删，删除同步清会话文件里的记录。
- **图片附件**：`＋ 图片` 或 Ctrl+V 粘贴截图，附件带路径、尺寸与 OCR 文字；`image_read` 可再读细节。
- **本地技能（Agent Skills）**：`%APPDATA%\LizardAgent\skills` 一个文件夹一个技能，`SKILL.md` 写用法、目录里的脚本可真跑；AI 先 `skill_read` 再照着做或 `skill_run`，还能用 `skill_new` 把自己的新套路沉淀成技能；右栏「技能」页管理（启停 / 删除 / 看全文），示例只在首次空目录时放一次，删了不会再冒出来。
- **持久终端**：`term_start / term_send / term_read / term_stop` 提供跨命令保持目录与环境的交互式终端，适合连续命令、看实时输出、先 cd 再继续；Windows 用 PowerShell，Linux 用 bash/sh，每次发送命令单独确认，关窗口自动清理。
- **权限规则引擎**：比三档权限更细，`allow / ask / deny` 精确到工具与参数（`sh_run "git *"`、`fs_write "*.env"`、`mcp__*`，支持 `re:` 正则），判定 禁止 > 每次问 > 放行；`/rule` 管理（可 on/off 临时停用、`test` 试命中），状态栏显示摘要，流程图节点与后台作业同样受约束；右键工具卡片可一键加规则。
- **事件钩子**：`before_tool / after_tool / turn_end` 三个时机跑本地命令，环境变量带事件、工具、参数、结果；`before_tool` 退出码 2 可拦下调用，其余失败只提示；`after_tool / turn_end` 可异步不拖慢对话，`/hook all off` 全局暂停；右栏「规则」页能看最近 12 次运行结果。
- **内置教程**：窗口内「教程」30 章，从界面用法、网页注入抓包到定时任务、插件、Python/Node 外部运行时、自动更新与稳定性约定。
- **下载镜像自动切换**：Python 先走 python.org，失败自动切华为云 / 阿里云；Node.js 先走 nodejs.org，失败自动切 npmmirror；Git 的版本列表和 MinGit 包在 GitHub 不可用时自动切 npmmirror；Go 先走 go.dev，失败自动切 golang.google.cn / 阿里云；Java 先走 Adoptium 官方 API，失败自动切华为云 OpenJDK 21.0.2；Maven 先走 dlcdn，失败切阿里云 / 华为云，动态校验官方 .sha512；Gradle 先走 services.gradle.org，失败切腾讯云 / 华为云，校验官方 SHA256；Node、Go、Java 与 Gradle 官方包仍用官方 SHA256 校验。
- **框架化收口**：后台任务、提示词、错误文案、配置校验、会话存取、外部命令、安装包下载各自一个模块，UI 只负责展示与派发；Python / Node.js / Git / Go / Java / Maven / Gradle 的下载共用 `netfile`，统一超时、取消、进度、完整性检查和响应关闭；窗口化 exe 调 Git、PowerShell、技能脚本时不再闪黑框。
- **防呆**：重复调用拦截、步数到顶自动收尾、多余参数自动忽略、坏配置自动收敛。

## 自检

```
py tests/unit.py     # 配置 / 会话 / 任务 / 工具分组 / 提示词 / 记忆
py tests/httpapi.py  # HTTP 接口：GET/POST/JSON/请求头/截断/错误
py tests/files.py    # 文件复制/移动/覆盖/目录/缺失与工具入口
py tests/taskrun.py # 任务契约 / 验收 / 校验门禁 / 恢复点 / 重试 / 回滚
py tests/verify.py  # 项目识别 / 校验命令 / 失败解析 / 自动修复轮数
py tests/recovery.py # 临时故障 / 权限 / 缺失 / 安全重试判定
py tests/git.py      # Git 状态 / 差异 / 历史 / 暂存 / 提交 / 非仓库回退
py tests/flowgraph.py # DAG 解析 / 条件求值 / 并行 / 计划与确认 / 中止
py tests/mcp.py      # MCP 握手 / 列工具 / 调用 / 进流程图 / 坏命令
py tests/schedule.py # 时间解析 / 下次时间 / 计划表 CRUD / 调度线程 / 工具入口
py tests/plugins.py  # 插件载入 / 坏插件隔离 / 超时 / 参数与 cfg 注入 / 工具注册
py tests/update.py   # 版本比较 / 资产挑选 / 更新脚本 / 热键解析
py tests/caps.py     # 能力表 / 后台作业 / 等待 / 卡片 / 会话记录删除
py tests/ext.py      # 技能 / 规则 / 钩子 / 检查点
py tests/components.py # 可选组件目录 / 状态 / 未知组件 / 技能安装
py tests/nodeenv.py   # Node.js 版本 / 下载校验 / 解压 / PATH
py tests/gitenv.py    # Git 版本 / 资产解析 / 便携安装 / 组件入口
py tests/goenv.py     # Go 版本 / 索引解析 / 镜像 / 便携解压 / 工具入口
py tests/javaenv.py   # Java 版本 / Adoptium / 华为云回退 / 便携解压 / 工具入口
py tests/buildtools.py # Maven / Gradle 版本 / 镜像 / 校验 / 便携安装 / 工具入口
py tests/archive.py # zip 打包 / 列表 / 安全解压 / 覆盖策略 / 文件哈希
py tests/proc.py      # 子进程无窗口标志 / run / popen / netfile 下载
py tests/deps.py      # 项目依赖扫描 / 包管理器选择 / 固定命令 / 锁
py tests/flow.py     # 界面事件路由（不需要开窗）
py tests/smoke.py    # 真调线路跑一轮带工具的智能体
py tests/fleet.py    # 真跑一次三引擎编队
py tests/ui_files.py # 文件面板：列目录/展开/附到输入栏（Windows）
```

## 运行

```
py -m pip install -r requirements.txt
py lizard_agent.py
```

可选：`py -m pip install winsdk` 让「读屏幕」走系统 OCR（Windows 10/11 自带 OCR 引擎）。

## 打包

```
powershell -ExecutionPolicy Bypass -File build.ps1
```

产物：`dist\蜥蜴AI-Agent.exe`（单文件，双击即用）。

## 结构

代码分层、工具分组、线程/资源生命周期和新增功能清单见 `docs/架构.md`。

```
lizard-agent/
├─ lizard_agent.py          入口（DPI 感知 + 启动）
├─ core/
│  ├─ config.py             配置（类型化读取 / 迁移 / 校验）+ 会话存储（搜索/改名/导出）
│  ├─ logs.py               环形日志 + 文件轮转
│  ├─ memory.py             本地记忆（事实 + 摘要 + 检索）
│  ├─ providers.py          线路：Agent123 / nokeep / Pollinations / OpenAI 兼容 / 网页注入
│  ├─ runner.py             重试退避 / 限速 / 长度裁剪
│  ├─ sites.py              安卓同源 31 个站点目录、分级与直连映射
│  ├─ proofwork.py          PBKDF2 工作量证明求解与 x-freeguard 头
│  ├─ squad.py              岗位子 AI 注册表、计划/鞭策/合并提示词、只读工具回路
│  ├─ webprobe.py           站点接口探测（DNS + 首页 + JS 候选端点）
│  ├─ screen.py             截屏 + 系统 OCR
│  ├─ errors.py             异常归类 → 人话标题 + 下一步建议
│  ├─ tasks.py              后台任务登记（独占/取消/收尾统一）
│  ├─ prompts.py            提示词中心（智能体 / 编队拆解 / 合并）
│  ├─ questions.py          AI 选择题：规格校验与回传格式
│  ├─ plan.py               计划板：状态归一、进度统计、渲染
│  ├─ taskrun.py            任务契约：步骤 / 验收 / 证据 / 产物 / 风险 / 恢复点 / 完成门禁
│  ├─ recovery.py           故障归类与安全自动补偿判定
│  ├─ git.py                Git 状态 / 差异 / 历史 / 暂存 / 提交
│  ├─ verify.py             验收门：项目识别 / 测试与检查命令选择 / 失败输出解析
│  ├─ policy.py             权限三档 + 计划模式判定
│  ├─ project.py            AGENTS.md 项目规则加载
│  ├─ diff.py               行级差异（改文件预览）
│  ├─ toolparse.py          工具块解析（围栏 / 截断补全 / 抢救）
│  ├─ workspace.py          工作目录线程级上下文与相对路径解析
│  ├─ context.py            上下文预算、折叠、摘要落盘
│  ├─ undo.py               写文件快照与撤销栈
│  ├─ commands.py           斜杠命令解析与帮助
│  ├─ subagent.py           只读子代理
│  ├─ pythonenv.py          项目 Python：版本探测 / 官方安装 / 指定版本运行 / PATH 激活
│  ├─ nodeenv.py            Node.js：LTS 探测 / 官方 zip 下载校验 / 便携解压 / PATH 激活
│  ├─ gitenv.py             Git：MinGit 版本探测 / 便携安装 / PATH 激活
│  ├─ goenv.py              Go：官方版本探测 / Windows zip / 便携解压 / GOROOT 激活
│  ├─ javaenv.py            Java：Adoptium JDK / 华为云回退 / 便携解压 / JAVA_HOME 激活
│  ├─ components.py         按需组件：语音模型 / 中文 OCR / 示例技能 / 便携 Git
│  ├─ appcontrol.py         软件配置 / 界面动作 / 外部运行时与组件工具出口
│  ├─ tools.py              工具注册表与执行（多余参数自动丢弃）
│  ├─ toolgroups.py         工具分组元数据（文件/代码/版本/系统/网络/记忆/媒体/扩展）
│  ├─ flowgraph.py          DAG 工作流：校验 / 条件 / 并发调度 / 汇总
│  ├─ mcp.py                MCP 客户端：stdio 握手 / 工具发现 / 调用 / 生命周期
│  ├─ repomap.py            仓库地图：AST + 模式提取 / 引用图排序 / 预算截断
│  ├─ schedule.py           定时任务：时间解析 / 下次时间 / 计划表 / 调度线程
│  ├─ plugins.py            本地插件：发现 / 校验 / 超时 / 注册为 plug__ 工具
│  ├─ update.py             GitHub 更新：版本比较 / 资产挑选 / 下载校验 / 替换脚本
│  ├─ capabilities.py       全局能力表：内置功能 + 界面动作统一注册与执行
│  ├─ jobs.py               后台作业：丢后台跑 / 查结果 / 叫停 + sleep
│  ├─ toolcard.py           工具卡片渲染（标题 / 命令 / 输出，纯函数）
│  ├─ skills.py             本地技能：SKILL.md 解析 / 启停 / 删除 / 执行脚本 / 新建
│  ├─ rules.py              权限规则：通配与正则匹配 / 优先级 / 增删
│  ├─ checkpoints.py        文件检查点：每轮快照 / 差异预览 / 整轮或单文件回滚 / 容量清理
│  ├─ hooks.py              事件钩子：before/after/turn_end / 退出码 2 拦截 / 异步 / 最近运行
│  ├─ hotkey.py             全局热键：组合解析 / Windows 注册与消息循环
│  ├─ engines.py            免登录引擎清单与体检
│  ├─ proofwork.py          nokeep PBKDF2 工作量证明与 x-freeguard 编码
│  ├─ squad.py              7 个岗位子 AI 的身份 / 工具白名单 / 提示词 / 只读回路
│  ├─ fleet.py              多 AI 编队调度（拆解 / 并行 / 冷却 / 合并）
│  ├─ voice.py              TTS（Edge 自然音色 / SAPI 回退）与播放
│  ├─ asr.py                离线语音识别（模型下载 / 录音 / 转写）
│  └─ agent.py              智能体循环（围栏协议 + 重复拦截 + 收尾）
└─ ui/
   ├─ theme.py              DPI / 配色 / 字体 / 常用控件
   ├─ app.py                主窗口、事件泵、会话
   ├─ chat.py               对话流（流式渲染）+ 输入区
   ├─ files.py              工作区文件面板（懒加载目录树）
   ├─ panels.py             步骤 / 工作流 / 日志 / 记忆
   ├─ settings.py           引擎 / 注入 / 行为 / 数据 / 环境（Python / Node / Git / Go / Java、组件状态）
   ├─ approve.py            危险动作确认框
   ├─ fleet.py              编队面板（主脑 / 并发 / 岗位手册 / 体检 / 分流日志）
   ├─ voice.py              语音面板（音色 / 合成 / 模型 / 麦测试）
   ├─ ask.py                AI 选择题弹窗（单选自动关 / 多选确认 / 分支连续弹）
   ├─ icons.py              透明图标加载与窗口图标
   ├─ plan.py               计划板面板
   ├─ sched.py              定时任务面板
   ├─ ext.py                扩展面板（插件 / 更新 / 热键）
   ├─ skills.py             技能页（列表 / 全文 / 启停 / 删除 / 规则钩子摘要）
   ├─ policy.py             规则页（规则增删启停测试 / 钩子增删启停异步 / 最近运行）
   ├─ checkpoints.py        检查点页（文件清单 / 回滚 / 清空）
   └─ tutorial.py           内置教程
```

## 工具协议

模型需要动手时只输出一个围栏块：

````
```lizard
{"tool":"fs_read","args":{"path":"C:\\log.txt","offset":0,"limit":80}}
```
````

软件解析、执行、把观察结果作为下一条消息回灌，最多走到「最大步数」。所有调用都进「步骤」面板，危险动作先弹确认。

## 数据位置

`%APPDATA%\LizardAgent\`

- `config.json` 配置
- `memory.json` 记忆
- `sessions\*.jsonl` 会话
- `logs\app.log` 日志（2MB 轮转）


## 多 AI 编队

输入栏一键切换「编队：开/关」。开编队后：主脑出 JSON 计划 → 多路引擎并行（各带角色与目标）→ 主脑合并成一份答案，全程在右栏「编队」页可见，每路流式出字。

内置引擎（实测）：

| 引擎 | 后端模型 | 登录 | 备注 |
|---|---|---|---|
| Agent123 | auto 自动分配 | 免 | 游客 token + HMAC 签名直连，0.4~1s；额度或改版时自动换线 |
| chagpt.ai | google/gemini-2.5-flash-lite | 免 | `POST /api/chat` SSE，2~4s，有 IP 限流 429 |
| gpt.me | deepseek-v4.1-flash | 免 | 需 `model=gpt-6-1-terra` 或 `gpt-6-luna`，credits 递减 |
| nokeep | auto | 免 | 402 工作量证明 → x-freeguard → SSE，3~4s |
| Pollinations | openai-fast | 免 | 不限次，长提示首调可能排队 |

调度：失败自动换引擎、429 进冷却（15s 起逐次加倍）、合并用当前最健康引擎。站点可用性完整实测见 `docs/站点可用性.md`。
