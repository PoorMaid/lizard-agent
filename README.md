# 蜥蜴AI Agent

最新版本：v1.5.0（Windows 单文件 exe，GitHub Actions 构建，含 winsdk OCR、PIL 截屏、离线语音识别与在线自然音色合成）

Windows 桌面上的本地智能体：界面完全自绘，模型跑在后台线路（免登录线路或网页注入），你能看到它每一步在做什么，也能让它直接动这台电脑的文件、命令、屏幕与记忆。

## 特性

- **免登录可用**：默认线路 Pollinations（`https://text.pollinations.ai/openai`，模型 `openai-fast`），开箱即聊。
- **可插拔线路**：任意 OpenAI 兼容接口（base_url + key + 模型），或「网页注入」把某个站点自己的对话接口接进来，页面完全不用打开。
- **全流程可见**：右栏「步骤」逐条显示模型思考、工具调用、结果、重试；「工作流」把一轮任务画成树；「日志」是底层记录。
- **真工具（28 个）**：列目录、分段读文件、写文件、精确改文件、正则搜目录、目录树、查路径存在、建目录、读 Word/PDF 正文、执行命令、读写剪贴板、截屏 + 系统 OCR 读屏、抓网页、打开程序、读日志、按关键词查日志、写检索记忆、念出文字、生成语音 mp3、音频转文字、文生图、问另一个引擎要第二意见、派只读子代理。
- **语音双向**：离线 SenseVoice 听写（边说边出字）+ Edge 自然音色朗读/生成音频，离线回退 Windows SAPI。
- **多 AI 编队**：主脑拆解、多引擎并行、主脑合并；429 自动冷却与换线。
- **主动提问**：需求含糊时 AI 自己出选择题（标题、选项、说明都是它当场写的），弹窗点选后回灌给它继续（对标 Claude Code 的 AskUserQuestion）。
- **计划板**：多步任务写清单并逐项打勾，右栏「计划」实时显示进度（对标 TodoWrite）。
- **权限三档 + 计划模式**：严格 / 自动 / 放开，计划模式只读先出方案（对标 Claude Code 权限模式）。
- **精确改文件**：fs_edit 只替换指定原文，确认框画 + / - 差异，不用整篇重写。
- **项目规则**：AGENTS.md / LIZARD.md 自动注入，规则写文件里，不用每次口头交代。
- **上下文自动压缩**：历史超过预算先把旧对话压成摘要再继续，长会话不会突然失忆；也能 `/compact` 手动压。
- **写文件可撤销**：每次改写前自动留快照，输入栏「撤销改动」或 `/undo` 一键还原（新建的文件会被删掉）。
- **斜杠命令**：`/help /mode /plan /compact /undo /new /tools /about` 等，不进对话直接执行。
- **工作目录真正生效**：相对路径一律落到设置的目录里，命令默认也在那里跑。
- **断线自动换线**：主线路 429 或挂了，自动换到备用免登录引擎接着干，并在步骤里写明换到了哪家。
- **中文编码不踩坑**：读写自动识别 UTF-8 / GB18030，改文件按原编码写回，GBK 的日志与配置不会被写坏。
- **只读子代理 delegate**：翻很多文件才出结论的活外包给独立上下文的子代理，主对话不被工具结果塞满。
- **失败重试**：超时/5xx/空回复自动退避重试；429 等更久；全失败给原因与下一步。
- **长度控制**：单次输入上限、历史裁剪、输出 token 上限，超限有明确提示。
- **记忆融合**：本地 `memory.json` 存事实与会话摘要，按关键词 + 时间衰减注入提示词；网页端记忆随注入请求走。
- **安全阀**：命令执行与写文件默认逐次确认，确认框显示完整参数；可关，也可整体自动批准。
- **内置教程**：窗口内「教程」16 章，从界面用法、网页注入抓包到语音与稳定性约定。
- **框架化收口**：后台任务、提示词、错误文案、配置校验、会话存取各自一个模块，UI 只负责展示与派发。
- **防呆**：重复调用拦截、步数到顶自动收尾、多余参数自动忽略、坏配置自动收敛。

## 自检

```
py tests/unit.py     # 配置 / 会话 / 任务 / 工具 / 提示词 / 记忆
py tests/flow.py     # 界面事件路由（不需要开窗）
py tests/smoke.py    # 真调线路跑一轮带工具的智能体
py tests/fleet.py    # 真跑一次三引擎编队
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

```
lizard-agent/
├─ lizard_agent.py          入口（DPI 感知 + 启动）
├─ core/
│  ├─ config.py             配置（类型化读取 / 迁移 / 校验）+ 会话存储（搜索/改名/导出）
│  ├─ logs.py               环形日志 + 文件轮转
│  ├─ memory.py             本地记忆（事实 + 摘要 + 检索）
│  ├─ providers.py          线路：Pollinations / OpenAI 兼容 / 网页注入
│  ├─ runner.py             重试退避 / 限速 / 长度裁剪
│  ├─ webprobe.py           站点接口探测（DNS + 首页 + JS 候选端点）
│  ├─ screen.py             截屏 + 系统 OCR
│  ├─ errors.py             异常归类 → 人话标题 + 下一步建议
│  ├─ tasks.py              后台任务登记（独占/取消/收尾统一）
│  ├─ prompts.py            提示词中心（智能体 / 编队拆解 / 合并）
│  ├─ questions.py          AI 选择题：规格校验与回传格式
│  ├─ plan.py               计划板：状态归一、进度统计、渲染
│  ├─ policy.py             权限三档 + 计划模式判定
│  ├─ project.py            AGENTS.md 项目规则加载
│  ├─ diff.py               行级差异（改文件预览）
│  ├─ toolparse.py          工具块解析（围栏 / 截断补全 / 抢救）
│  ├─ workspace.py          工作目录线程级上下文与相对路径解析
│  ├─ context.py            上下文预算、折叠、摘要落盘
│  ├─ undo.py               写文件快照与撤销栈
│  ├─ commands.py           斜杠命令解析与帮助
│  ├─ subagent.py           只读子代理
│  ├─ tools.py              工具注册表与执行（多余参数自动丢弃）
│  ├─ engines.py            免登录引擎清单与体检
│  ├─ fleet.py              多 AI 编队调度（拆解 / 并行 / 冷却 / 合并）
│  ├─ voice.py              TTS（Edge 自然音色 / SAPI 回退）与播放
│  ├─ asr.py                离线语音识别（模型下载 / 录音 / 转写）
│  └─ agent.py              智能体循环（围栏协议 + 重复拦截 + 收尾）
└─ ui/
   ├─ theme.py              DPI / 配色 / 字体 / 常用控件
   ├─ app.py                主窗口、事件泵、会话
   ├─ chat.py               对话流（流式渲染）+ 输入区
   ├─ panels.py             步骤 / 工作流 / 日志 / 记忆
   ├─ settings.py           引擎 / 注入 / 行为 / 数据
   ├─ approve.py            危险动作确认框
   ├─ fleet.py              编队面板（引擎勾选 / 体检 / 分流日志）
   ├─ voice.py              语音面板（音色 / 合成 / 模型 / 麦测试）
   ├─ ask.py                AI 选择题弹窗
   ├─ plan.py               计划板面板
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
| chagpt.ai | google/gemini-2.5-flash-lite | 免 | `POST /api/chat` SSE，2~4s，有 IP 限流 429 |
| gpt.me | deepseek-v4.1-flash | 免 | 需 `model=gpt-6-1-terra` 或 `gpt-6-luna`，credits 递减 |
| Pollinations | openai-fast | 免 | 不限次，长提示首调可能排队 |

调度：失败自动换引擎、429 进冷却（15s 起逐次加倍）、合并用当前最健康引擎。站点可用性完整实测见 `docs/站点可用性.md`。
