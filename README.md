# 凌零 Agent Runtime

[![tests](https://github.com/hm-yep/L-Agent/actions/workflows/tests.yml/badge.svg)](https://github.com/hm-yep/L-Agent/actions/workflows/tests.yml)

**契约驱动的智能体执行框架**：33 个工具统一契约、计划编排、失败分类与恢复、权限三态治理、过程审计与回滚。桌面端只是它的一个可选交互形态，同一套执行层同时服务 API 与网页调试台。

`33 tools（27 个真实执行 + 6 个纯界面动画） · 904 passed / 1 skipped · 117 contract checks · 32 条扰动任务 56.25% → 81.25%（离线合成集，非真实模型评测）`

上面四个数字都由 `tools/check_contracts.py` 每次运行核对，包括这一行。

仓库：github.com/hm-yep/L-Agent · [English README](README.en.md)

## 架构分层

```
┌──────────────────────────────────────────────┐
│ 交互层   桌面（PyQt5） · 网页调试台 · API      │
├──────────────────────────────────────────────┤
│ 编排层   Plan-and-Execute · 多智能体 · 重规划  │
├──────────────────────────────────────────────┤
│ 执行层   工具分发 · 看门狗 · 失败恢复策略      │
├──────────────────────────────────────────────┤
│ 契约层   工具 schema · 前置/后置 · 可逆性      │
├──────────────────────────────────────────────┤
│ 治理层   权限三态 · 路径白名单 · 审计哈希链    │
├──────────────────────────────────────────────┤
│ 模型层   LoRA → 云端 → 离线规则（三级降级）    │
└──────────────────────────────────────────────┘
```

| 模块 | 职责 | 定位 |
|---|---|---|
| `framework/tool_schema.py` | 33 个工具导出 Function Calling / MCP schema | 契约层核心 |
| `framework/effect_spec.py` | 前置/后置条件、可逆性、幂等性 | 契约层核心 |
| `framework/recovery.py` | 七类失败分类与恢复策略表 | 执行层核心 |
| `framework/effect_journal.py` | 撤销账本、状态哈希链 | 治理层核心 |
| `framework/policy.py` | 权限三态、路径白名单 | 治理层核心 |
| `framework/core.py` | 执行编排、重规划与看门狗 | 编排层 |
| `ui/` | PyQt5 桌面界面 | 可选交互形态 |
| `tools/` | 文档生成、评测、schema 导出 | 扩展能力 |

> 桌宠、气泡、文档工厂是这套执行层的消费级外壳；平台能力不依赖它们，API 与网页调试台复用同一套契约与治理。

## 它能做什么

把一句话拆成计划、逐项执行本机与联网动作，交付可验收的成果（PPT / Word / Excel / 网页报告），并能把做过的改动撤销、把做过的流程存成技能重放。

## 能力 / 边界对照

下表的「主链路」指桌面对话链路（`framework/core.py`）；「旁路」指不经过该链路的独立入口。未列入主链路的能力，不写成桌面版已具备。

| 能力 | 真实状态 | 入口 / 边界 |
|---|---|---|
| 33 个动作（Function Calling 协议） | 桌面主链路 | `framework/action_parser.py` 的 `VALID_ACTIONS` 为动作全集；请求默认原生工具调用（`tools` + `tool_choice`），网关不认（400/404/422）自动退回 JSON 动作协议 |
| 观察-行动循环 | 桌面主链路 | `framework/agent_loop.py`：工具结果以 11 字段观察回灌给模型，失败可换参数重试；步数 6 / 调用 3 / 墙钟 90 秒 / 同动作同参数连两次判打转，到顶如实说明停因 |
| 交付验收 | 桌面主链路 | `framework/verifier.py`：先代码硬校验（文件/页数/行数/引用来源），再可选模型校验；问题如实标注，不假装完成 |
| 经验回灌 | 桌面主链路 | `framework/evolution.py` 的 `RuleStore.as_prompt()`：学到的规则翻成人话进【经验】块（≤8 条 / ≤400 字）；真实多步成功轨迹存 `data/exemplars.json` 当 few-shot |
| 上下文瘦身 | 桌面主链路 | 工具按这句话粗筛（`tool_schema.select_tools`，默认 ≤12 个）；历史超过 4 轮压成摘要，最近 4 轮保留原文 |
| 撤销账本（后悔药） | 桌面主链路 | `framework/effect_journal.py`：8 可逆 / 15 无副作用 / 1 撤销自身 / 6 明确不可逆 / 0 未分类，有单测钉死 |
| 技能层（save_skill / run_skill） | 桌面主链路 | `framework/skill_store.py`：只收 11 个确定性安全动作，重放零模型调用，有 import 拦截器证明 |
| Plan-and-Execute | 桌面主链路 | 15 轮预算 + 2 次重规划 |
| Quality Gate | 桌面主链路 | 识别「API 成功但结果不可用」，换词重搜 / 内容重写 / 降级 |
| GLM-4.6V 屏幕视觉 | 桌面主链路 | `see_screen`：截图 → 压缩 → 编码 → 注入上下文 |
| 传统 CV 视觉定位 | 桌面主链路 | `screen_locate`：`framework/vision_locator.py` 边缘+连通域粗定位 / 多尺度模板匹配 + NMS，纯 OpenCV，不依赖模型 Key |
| 文档工厂 | 桌面主链路 | PPT / Word / Excel / HTML |
| 多智能体 Planner→Executor→Reviewer | 仅 API | `framework/multi_agent.py` 只在 `/agent/run` 端点调用；`framework/core.py` 零引用 |
| 知识库（内置字符 n-gram 索引，可选 Chroma + BGE） | 桌面主链路（对话页开关） | 装好即用、不下载模型；装了 `requirements-rag.txt` 且嵌入模型已缓存时自动升级为向量检索 |
| Whisper 语音 | 仅网页调试台 | `/voice`、`/voice/chat` 两个端点 |
| LoRA 微调 | 桌面主链路（可选 provider） | `framework/lora_engine.py` 是主链路的**第一个 provider**：开关打开后先问本地基座+适配器，答得不合动作协议就退给云端；只吃当前这一句用户输入；缺依赖 / 缺权重时如实降级，不假装答了 |

33 个动作按用途分 8 类（口径以 `VALID_ACTIONS` 为准，[产品功能介绍](产品功能介绍.md) 与本文一致）：桌面交互与动画、系统控制与电源、文档工厂、屏幕视觉、联网检索与本机阅读、数据分析、任务台 / 规划 / 记忆、撤销与技能。其中 `think`、`show_bubble`、`show_card`、`move_to`、`idle`、`jump` 六个是纯界面表演，不产生外部副作用；真正干活的执行动作是 27 个。

## 评测：扰动下把事办成，且「进化」不是摆设

本项目的深度不在功能清单，而在**用同一批扰动任务跑「学习前 / 学习后」两臂，用数字证明进化机制真的有用**。完整报告落盘在 [`docs/eval/benchmark.md`](docs/eval/benchmark.md) 与 [`docs/eval/capability.md`](docs/eval/capability.md)，CI 每次运行都会重新生成并以此为卡口。

| 指标 | 学习前 | 学习后 | 变化 |
| --- | --- | --- | --- |
| 完成率（32 条带扰动任务） | 56.25%（18/32） | 81.25%（26/32） | **+25.00 个百分点** |
| 质量门通过率 | 81.25% | 93.75% | +12.50% |
| 被真实规则/偏好救回的任务 | — | 8 条 | — |
| 如实保留的硬失败样本 | — | 6 条 | — |

- 系统会从失败轨迹里归纳规则与偏好（换词重搜 / 补足文档 / 跳过坏路径 / 显式确认 / 别联网兜底），学习后完成率提升 **25 个百分点**，8 条任务被真实救回。
- **另外 6 条硬失败我保留着不刷满分**——满分评测没有区分度。CI 里用 `--min-delta 10` 做回归阈值：若未来某次改动把「进化」能力改坏（提升掉到 10pp 以下），CI 直接红。
- 口径：这是**离线确定性链路**的能力抽样（零真实 LLM 调用），与 pytest 单测互补；「真实大模型下的完成率/拦截率/token」属下一阶段（见下文「在线一臂」）。

## 5 分钟 Quick Start

### 安装

桌面核心（含 PyQt5 界面）：

```bash
pip install -r requirements.txt
```

只需要 API 服务时：

```bash
pip install -r requirements-api.txt
```

可选依赖按用途拆分：`requirements-rag.txt`（LangChain + Chroma + BGE）、`requirements-voice.txt`（Whisper）、`requirements-finetune.txt`（LoRA 训练）、`requirements-dev.txt`（开发 / 测试）。

### 无 Key 能看到什么

桌面版默认 `USE_REAL_AI=False`，不配 Key 走离线规则兜底。Windows / Linux 均直接启动：

```bash
python main.py
```

- 33 个动作里的工具意图（提醒、待办、文档、电源等）由离线规则引擎响应；
- 撤销（`undo_last`）与技能重放（`run_skill`）是纯本地代码路径，零模型调用，照样能用；
- 闲聊给兜底回复；
- 想要「不配 Key 也能自然对话」：装上本地微调模型（见下文「本地微调模型（LoRA）」），它接进主链路当第一个 provider。

### 配 Key 后能看到什么

把 Key 写进环境变量 `DEEPSEEK_API_KEY`，或在启动后通过托盘 → 设置界面填写，才启用真实模型。两处都只写在本机，不进仓库。

```bash
# Windows (CMD)
set DEEPSEEK_API_KEY=你的Key
python main.py

# Linux / macOS
export DEEPSEEK_API_KEY=你的Key
python main.py
```

启用真实模型后：自然语言对话、Plan-and-Execute 规划、GLM-4.6V 屏幕视觉、联网检索、文档工厂生成带真实内容的成果。

### 本地微调模型（LoRA）：不配 Key 也能真对话

云端 Key 之外，主链路还有第二个 provider：**本地微调模型**（基座 + PEFT 适配器）。在设置界面「本地微调模型（LoRA，选填）」里打开开关、填好基座与适配器路径即可，配置会写进本机 `user_settings.json`，下次启动读回同样的值。

```bash
# 1) 装可选依赖（训练与推理都在这组里）
pip install -r requirements-finetune.txt

# 2) 训练出适配器（41 条样本，产物在 finetune/output，不入库）
python finetune/train_lora.py

# 3) 设置界面填「适配器：finetune/output」，点「测试加载」
```

**实测数字（本机 RTX 5070 Laptop，真实权重与真实推理，不是 mock）**：

| 口径 | 可用（没退云端） | 动作全对 | 参数全对 | 平均耗时 |
|---|---|---|---|---|
| 训练集 41 条 | 100% | 100% | 100% | 2.34 秒/条 |
| 未参与训练的同义改写 10 条 | 100% | 60% | 60% | 1.85 秒/条 |

训练：240 步（batch 2 × 累积 4 × 40 轮），184 秒，`train_loss` 0.48，适配器 8.7 MB（可训练参数占 0.141%）。

**这两个数字要一起看**：训练集内 100% 是「背下来」的分数，泛化 60% 才是真实水平。41 条样本覆盖 33 个动作里的 27 个，但仍只覆盖词面——换一种说法，模型会吐动作池里不存在的名字（「声音太大了，调到25」得到 `reduce_volume`、「算了，别关机了」得到 `close_app`），被协议判成不合规并退回云端。这是如实降级，不是故障；要补泛化只能加样本，加轮数没用。

`finetune/data/holdout_v1_trained.jsonl` 是上一轮那份 holdout（10 条），本轮已并入训练集；现在的 `holdout.jsonl` 是重新写的另一组同义改写。**所以这次的 60% 不能和上一轮的 60% 直接比——题换了。**

```bash
python tools/eval_lora.py                                        # 训练集
python tools/eval_lora.py --data finetune/data/holdout.jsonl     # 未参与训练的同义改写
```

云端模型不锁定单一厂商：设置 →「云端模型」选预设（DeepSeek / Kimi / 通义千问 /
智谱 / OpenAI / OpenRouter / 硅基流动 / Ollama / LM Studio），或自定义任意 OpenAI
兼容地址；配一个「备用档」后，主模型欠费/超时/Key 失效会自动切过去答完这一轮
（只救那次请求，不改你保存的选择），并在回复开头说明切到了哪家。

路由顺序（`framework/ai_engine.py` 的 `_request_model`）：**本地微调 → 云端模型 → 离线规则兜底**。边界写在明处，不夸大：

- 本地通路只吃**当前这一句用户输入**（长期记忆 / 检索资料 / 人设提示词不进本地模型），覆盖的是「一句话 → 动作序列」这类短指令；
- 本地答得不合动作协议（吐了残缺 JSON、动作不在 33 个动作池里）就**退给云端**，云端没配 Key 再退到离线规则——不会拿半截 JSON 显示给用户；
- 缺依赖、缺权重、加载失败都如实降级并说明原因，不假装「本地模型答了」；
- 训练与推理用**同一份提示词模板**（`framework/lora_format.py`），避免「训的是 A、跑的是 B」这种白训。

网页调试台（API 侧）走的是它自己那条链路（`api/server.py` 直接调云端模型），**不经过本地微调**——本地微调只服务桌面主链路。

详见 [ADR 0010](docs/adr/0010-lora-as-main-chain-provider.md)。

单独启动 API 服务与网页调试台：

```bash
uvicorn api.server:app --host 127.0.0.1 --port 8000
```

浏览器打开 `http://127.0.0.1:8000/` 即为网页调试台；Windows 下双击 `release/凌零桌面AI助手.exe` 启动桌面助手，命令行加 `--api` 同时启动 API 服务，详见 [exe 使用说明](docs/EXE_USAGE.md)。API 相关环境变量：

- `LINGLING_API_TOKEN`：访问令牌，未配置时只接受本机回环请求；
- `LINGLING_API_ORIGINS`：CORS 白名单；
- `DEEPSEEK_API_KEY`：`/chat` 等端点调用真实模型时使用。

### 网页调试台的按钮可用性

页面加载时先读 `GET /health`，按服务端真实能力决定控件能否点击；不可用的一律置灰，并在页首写明缺什么依赖，而不是让用户点完才收到 500/503。

| 控件 | 对应能力 | 需要什么 | 不满足时 |
|---|---|---|---|
| 发送 / Enter | `POST /chat` | `DEEPSEEK_API_KEY` | 置灰并提示配置 Key |
| 🤖 多智能体 | `POST /agent/run` | `DEEPSEEK_API_KEY` | 置灰；后端无 Key 时明确回报，不再只说「详见日志」 |
| 📚 入库 / 使用知识库 | `POST /ingest/text`、`use_rag` | 无（内置索引随包发布） | 开箱可用；装了 `requirements-rag.txt` 且模型已缓存时召回更准 |
| 🎤 按住说话 | `POST /voice/chat` | `requirements-voice.txt` + `DEEPSEEK_API_KEY` | 置灰；缺依赖时后端返回明确的 503 |
| 联网搜索 | `use_search` | `WEBSEARCH_API_KEY` | 置灰，避免「勾了等于没勾」 |
| 🧹 新会话 | `DELETE /sessions/{sid}` | 已有会话 | 无会话时置灰 |
| 重新检测 | `GET /health` | 无 | 始终可用，填完令牌可手动重查 |
| 读本机文件 / 授权确认条 | `POST /chat` → `pending_grant` → `POST /grant/{gid}` | 无 | 始终可用；桌宠开着时走桌面锚点，两端共用同一份授权 |
| 访问令牌 | `X-API-Key` | 服务端配置了 `LINGLING_API_TOKEN` | 首页是静态页、免令牌可达；其余接口仍需令牌（含 `/grant/{gid}`） |

只装 `requirements-api.txt` 且不配 Key 时，桌面版还有离线规则兜底，**网页调试台没有**：对话类控件会如实置灰。Docker 部署即使设了令牌也能打开首页填写令牌再使用。后端另有 `/ingest/file`、`/search`、`/tasks/*`、`/sessions/*` 等真实端点，可走 `/docs` 调用；调试台不放没有接线的按钮。

## 桌面形态与工作台

桌宠本体是紧凑的无边框角色（尺寸由 `config.PET_SIZE` 决定），适合常驻桌面；但读长回复、看表格、翻轨迹需要真正的窗口。`ui/workspace_window.py` 是一个标准 `QMainWindow`，外观对标 WorkBuddy 的深色主窗口：

- **三处点开**：右键角色 →「打开工作台」；托盘菜单 →「打开工作台」；单击角色弹出的输入条 →「⛶ 工作台」按钮。
- **最大化**：有系统标题栏与最小化/最大化/关闭按钮，双击标题栏或点「⛶ 最大化 / 还原」都能铺满屏幕；首次打开默认最大化，之后记住你的选择。
- **布局对标 WorkBuddy**：左侧品牌导航边栏（含版本、分组计数、底部「查看更新」入口）、主区顶部标题栏（含右侧图标）、主区底部全局命令栏（「今天帮你做些什么？」输入框 + 圆形发送按钮）。顶行那排「文件 / 编辑 / 窗口 / 工具 / 帮助 / 关于」菜单栏已撤掉——窗口级操作（主题 / 最大化 / 回桌宠）都在顶栏，退出走桌宠右键菜单与托盘，多一排菜单只是难看。命令栏只留真接通的输入与发送，不再摆 @ 上下文 / 分支 / 访问级别 / 模型这类没有对应能力的空壳控件。窗口最底下一条只留操作反馈，轮次 / 失败率 / 模型这类运行状态挂在导航「本机数据」的悬浮提示上，要看细节就去「执行轨迹」页。详见 [ADR 0011 工作台底栏收敛](docs/adr/0011-workbench-bottom-bar.md)。
- **默认深色**：预设深色主题（贴近截图风格），「◐」按钮可切回浅色；窗口尺寸、最大化状态、主题都保存在本机 `workspace.ini`。
- **关闭不退出**：点 X 或按 Esc 只隐藏窗口，桌宠与托盘继续常驻；再点一次入口立刻回来。
- **五个页签，一个隐藏页**：对话（与桌宠气泡同步，长回复附读取证据卡）、**自我进化**（一张记忆列表：事实 / 喜好 / 踩坑经验，靠类型列区分，可按类型筛选、按内容搜索，可删可清空，还能「导出记忆…」存成一个文件带走、在另一台电脑「导入记忆…」继承）、我的技能、我的交付、关于与设置（版本与要点 + 数据位置 + 隐私 + 执行轨迹入口 + 「撤销全部本机访问」）。第 6 个页面「执行轨迹」（事件、动作、失败、状态哈希链，可一键生成时间线 HTML）是工程面板——排障和讲实现时要用，摆在主界面上会让产品像调试器，所以**不占导航位，入口收在关于页**。数据全部来自真实 Store，不是演示假数据。
- **桌宠右键与页签一一对应**：菜单分组与顺序照抄工作台左导航（常用：对话 / 自我进化 / 我的技能 / 我的交付；系统：关于与设置），点哪个就直接落到工作台那一页；桌宠不再为「自我进化」另弹一个简化对话框，也不再有多出来的「快捷 / 工具」组（同一功能两套界面就是不同步的来源）。撤销、待办、提醒、工作流、日志由凌零在对话里按需自己处理，界面上不再单列手动入口；音量、电源、截屏识屏、搜索、文档生成、数据分析这类「说一句就好」的能力不占按钮位。「修改文件（PPT/Word）」并进聊天框的「选文件」：选到 PPT/Word 直接进入修改流程，原件只读、输出新文件。
- **多会话**：对话页顶部有「对话 1 / 2 / 3」标签与「新建对话 / 删除当前」，各会话的消息分开保存（`memory.json` 按 `sessions` 分组），切换回来记录还在；删除只删当前这条，长期记忆与偏好不受影响。
- **记忆按需注入**：每轮只把与当前问题相关的长期记忆拼进系统提示词（最多 8 条 / 900 字），用字符二元组与英文词的重合度打分，同分偏向新记的；一条都不沾边时退回最近几条，保证问「你记得什么」答得上来。记忆再多也不会把提示词撑爆、让模型记混。

- **桌面与网页是同一个产品**：工作台「网页调试台」页用内嵌浏览器加载的就是浏览器访问的那个 URL（`http://127.0.0.1:8000/`），不是另做一套简化版。会话、本机文件授权与视觉令牌全部共用：浏览器点「允许整个文件夹」后，桌宠读同目录文件不再弹卡；工作台换肤时网页一起换。没起服务时这一页给一个真能点的「启动本地服务」按钮（后台线程起 uvicorn，端口占用则复用已在跑的那份），不偷偷拉起进程。服务的唯一启动出处是 `framework/api_service.py`，`python main.py --api` 也走它。

- **六个能力默认全开，没有开关可关**：事件轨迹 / 偏好学习 / 偏好自动归纳 / 自我进化 / 计划依赖图 / 契约严格模式一律常开，关于页只讲版本、数据与隐私；旧 `user_settings.json` 里存过的 `false` 也不再读回，避免历史设置让能力被永久关着却找不到地方打开。运行期建/撤子系统的 `Framework.set_capability` 仍保留给程序内部使用。详见 [ADR 0005 能力开关](docs/adr/0005-runtime-capability-switches.md)。
- **截图联动**：抓屏前工作台会一并隐藏，不会入镜。

### 三个「为什么这样设计」

1. **撤销用世界快照求差集，而不是逐动作写 undo**：每轮开工拍一次可观测世界（音量 / 待办 / 提醒 / 交付 / 长期记忆），收口求差集，只按差集下逆操作，撤完再求一次差集自证。判据只有一份，动作实现改了什么这里就看见什么，不会漂移。详见 [ADR 0001](docs/adr/0001-undo-by-world-diff.md)。
2. **技能层只收确定性动作，重放零模型调用**：只把「参数完全由用户的话决定」的 10 个动作收进技能，拒收 `create_doc`，缺任一槽位整条拒跑。这样重放不依赖模型、不依赖网络，API 欠费时也能用。详见 [ADR 0002](docs/adr/0002-skill-replay-zero-llm.md)。
3. **主链路单一真源，旁路能力显式标边界**：桌面对话链路只认 `framework/core.py`；多智能体、Whisper 各有独立入口，不塞进主链路，也不写成「桌面版已具备」；知识库虽跑在独立子进程里（原生库隔离），但对话页的「知识库」开关直接用它，且内置索引不依赖任何可选包；LoRA 则相反——它是主链路里的一个 **provider**（`framework/ai_engine.py` 的路由顺序：本地微调 → 云端模型 → 离线规则兜底），写清楚它的边界（只吃当前一句用户输入、答不好就退云端）。这么做是为了让「某个能力能不能在桌面上用」有唯一答案，而不是靠形容词描述。

完整架构图见 [docs/架构说明.md](docs/架构说明.md)，手动验收脚本见 [docs/QUICK_START.md](docs/QUICK_START.md)；本版新增的设计决策见 [ADR 0003 偏好与自我进化](docs/adr/0003-preference-and-evolution.md)、[ADR 0004 可验证执行](docs/adr/0004-verifiable-execution.md) 、[ADR 0005 能力开关运行期可翻且必须落盘](docs/adr/0005-runtime-capability-switches.md)、[ADR 0006 会话内路径授权与统一文件读取层](docs/adr/0006-session-path-grants.md)、[ADR 0007 跨端共用授权通道](docs/adr/0007-cross-end-shared-grant-channel.md)与 [ADR 0008 写动作的可还原性分类](docs/adr/0008-restorable-write-actions.md)、[ADR 0009 进程级 Qt 属性必须在 QApplication 之前设](docs/adr/0009-qt-attribute-before-qapplication.md)、[ADR 0010 本地微调模型作为主链路的 provider](docs/adr/0010-lora-as-main-chain-provider.md)与 [ADR 0011 工作台底栏收敛](docs/adr/0011-workbench-bottom-bar.md)。

## 深度：从工具编排到可验证执行

把能力分三层看，判据是「系统能不能证明自己干过什么、能不能拿证据改自己」：

| 层 | 问的问题 | 典型机制 | 本项目现状 |
|---|---|---|---|
| L0 工具编排 | 一句话能不能拆成计划、逐项执行并交付可验收的成果 | 33 个动作的 Function Calling、Plan-and-Execute、质量门、文档工厂 | 已落地，是桌面对话主链路的执行底座（见「能力 / 边界对照」） |
| L1 可验证执行 | 干过什么能不能回放、撤销能不能指认到任意轮、副作用有没有契约 | append-only 事件流 + 哈希链、33 个动作副作用契约与对合证明、计划 DAG 增量重算、任意轮回滚、单文件时间线 | 已落地为验证层，详见 [ADR 0004](docs/adr/0004-verifiable-execution.md) |
| L2 自主改进 | 能不能从交流里发现偏好、从重复失败里归纳调整，并量化有没有变好 | 结构化偏好 + 证据门槛规则归纳、`tools/benchmark.py` 学习前后对照 | 在离线确定性评测链路里可量化，详见 [ADR 0003](docs/adr/0003-preference-and-evolution.md) |

三层不是替代关系：L1 的事件流同时给 L2 供料，`effect_journal.py` 的世界快照判据在 L1 里继续作为撤销判据。当前项目以 L0 为执行底座、L1 为验证层；L2 的对照结论来自离线确定性链路，不等同于联网或真实大模型表现。

### 怎么自己验证

以下命令都在仓库根目录执行，不联网、不需要 API Key。

**1. 扰动评测（学习前后对照）**

```bash
python tools/benchmark.py
```

固定种子（默认 42）、32 条任务 / 10 类扰动、离线确定性链路，输出学习前后完成率、提升百分点、被救回任务 id 与失败原因分类；可选 `--json` 导出结果、`--append-history` 追加历史、`--threshold` 调卡口、`--seed` 换种子。实测（2026-11-15）：学习前 56.25%（18/32）→ 学习后 81.25%（26/32），提升 25.00 个百分点，8 条任务被救回，仍如实保留 6 条硬失败。

**2. 事件流时间线**

```bash
python tools/trace_view.py --trace data/trajectory.jsonl --out timeline.html
```

生成单文件可交互 HTML：按轮分组、哈希链、失败高亮、只看失败过滤、深浅色自适应、HTML 转义、无 CDN；撤销账本只显示数量不显示明细。`data/trajectory.jsonl` 在启动 `python main.py` 并产生几轮对话后才会有内容。

**3. 偏好自动发现（对话例子）**

启动 `python main.py`，在输入条依次说：

- 「我喜欢深色 PPT」→ 再说「做个 PPT 介绍凌零」，下一份 PPT 默认用深色主题（当次显式 `style` 仍优先）；
- 「简洁点」→ 后续回答按简洁口径（配 Key 走真实模型时最直观）；
- 「以后别联网」→ 后续 `web_search` 动作在执行前被跳过，气泡说明按偏好不联网。

偏好抽取是纯本地规则，不需要说「记住」、不需要模型；`data/preferences.json` 里只存命中短语与原话哈希，不存原话。

## 目录结构

```
framework/   Agent 主链路：动作解析、计划执行、质量门、效果记账、技能层、系统控制
             effect_journal.py   撤销账本（世界快照求差集）
             skill_store.py      技能层（零模型重放）
             action_registry.py  动作契约单一真源
             path_guard.py       本机文件读取判据（allow / grant / deny 三态）
             grants.py           会话内路径授权记录（只活在本次运行，不落盘）
             file_reader.py      统一读取层：文本/代码/Office/PDF/压缩包/目录
             trajectory.py       append-only 事件流（哈希链 / 任意轮回滚）
             preference.py       偏好自动发现与落盘
             evolution.py        问题驱动的规则归纳与淘汰
             effect_spec.py      33 个动作副作用契约与对合证明
             plan_graph.py       计划 DAG 编译与增量重算
             prompt_blocks.py    共享提示词块（人设等）
             lora_engine.py      本地微调运行时（主链路的第一个 provider）
             lora_format.py      LoRA 提示词格式单一真源（训练与推理共用）
api/         FastAPI 服务层 + 网页调试台（api/static/index.html）
             /agent/run 接 framework/multi_agent.py；/voice、/voice/chat 接 Whisper
ui/          PyQt5 桌面窗口、立绘、排印与计划卡片
             workspace_window.py  可最大化的主工作台（八页 / 导航七项、深浅色主题、记住尺寸；对话页顶部带多智能体与知识库开关）
             pet_window.py        无边框桌宠本体与三处工作台入口
assets/      立绘帧动画、图标
tests/       pytest 单元测试
tools/       集成自检、契约检查、能力评测集、扰动评测与立绘处理工具
             test_agent_features.py  157 项集成自检
             check_contracts.py      CI 契约检查（117 项）
             eval_tasks.py          端到端能力评测集（38 条）
             benchmark.py           带扰动的学习前后对照评测
             trace_view.py          事件流渲染成单文件时间线 HTML
             verify_lora_runtime.py  真机验证本地微调通路（造极小随机基座 + 真 PEFT 适配器）
finetune/    LoRA 训练脚本（41 条样本）；训练与产品推理共用
             framework/lora_format.py 的提示词格式
docs/        架构图、ADR、角色素材预览、上手手册与历史归档
data/        运行时产物（记忆、任务台、向量库、日志、事件流 / 偏好 / 规则），已在 .gitignore 排除
```

## 测试与评测

各类口径分开看，不混称「测试套件」：

| 口径 | 命令 | 实测结果（2026-12-17） | 说明 |
|---|---|---|---|
| pytest 单测 | `pytest -q` | 904 passed / 1 skipped | 收集 `tests/` 下的单元测试（含 API 安全、路径白名单、契约、状态复位、端到端接线 8 项、统一字体系统 4 项、UI 控件接线回归、关于页能力默认常开且无开关 1 项、知识库内置索引与发送等待 3 项、跨端授权真实链路 11 项、工作台内置网页面板 5 项、附件粘贴与拖放 5 项、自我进化记忆导出/导入回环 3 项、本地微调接入 28 项、观察-行动循环 21 项、协议层 17 项、交付验收 16 项、经验回灌 8 项、成功案例与数据闭环 8 项、主链路接线 25 项、流程攻略本 43 项） |
| 契约检查 | `python tools/check_contracts.py` | 117/117 通过 | 校验动作契约、三套人设、依赖清单、API 安全护栏、L1/L2 接线、统一字体系统、三份文档数字一致性（含首屏摘要）、UI 控件接线与开关落盘链路，本地微调（格式单一真源、主链路 provider 接线、不合协议退云端、重依赖不进主链路、开关与路径落盘、设置界面真控件、真机验证脚本在），以及本机文件读取三态判定、授权卡三按钮、跨端锚点鉴权、超时按拒、一条请求一张卡且队列按 gid 归还、授权收尾槽不许 abort 进程、撤销真清空、格式文案单一出处、批量读取预算、可还原写动作、评测分类覆盖与线框图标、WebEngine 属性设在 QApplication 之前、降级文案按原因分开；文档里的 pytest 条数与契约条数都由脚本对着真实运行结果核，写错就红 |
| tools 集成自检 | `python tools/test_agent_features.py` | 157 通过 / 0 失败 | 需单独运行的集成自检，证明技能/撤销零模型调用 |
| 能力评测集 | `python tools/eval_tasks.py` | 38/38 通过 | 离线确定性任务的端到端通过率 + 失败原因分类 |
| 启动冒烟 | `python main.py --selftest` | 34/34 通过 | 离屏环境跳过 2 项依赖真实屏幕几何的布局断言；含「QApplication 之后仍能起 WebEngine」这一项，专门盯对话页内置网页的初始化时机；CI 自动运行 |
| 扰动评测 | `python tools/benchmark.py` | 学习前 56.25% → 学习后 81.25%（+25.00 pp） | 本版新增：32 条任务 / 10 类扰动、固定种子、离线确定性；8 条任务被救回，仍保留 6 条硬失败 |
| 真机验证（本地微调） | `python tools/verify_lora_runtime.py` | 链路通 | 不联网、不下大模型：现场造一个极小的随机基座 + 真 PEFT 适配器，走完「加载 → 续写 → 主链路协议校验」；需要 `requirements-finetune.txt` |

契约检查与扰动评测是本版补齐的两项机器校验口径：前者管跨文件一致性，后者管「进化是否真的有用」。扰动评测是离线确定性链路的能力抽样，不等同于联网或真实大模型表现；与 pytest 单测互补。

CI 依次执行：语法检查 → 契约检查 → pytest（带覆盖率）→ 启动冒烟 → 157 项集成自检 → 能力评测集。前四项共用同一套 `requirements-dev.txt` 安装路径，不再手工列包绕过依赖清单。

## 工程现状：不好看的部分也写在明面

这一节不是卖点，是体检结果，方便外部判断它值不值得读：

| 指标 | 实测（2026-12-18） | 怎么量的 |
|---|---|---|
| `framework/core.py` | 5,315 行、194 个函数 | 行数 + `^\s+def ` 计数 |
| `ui/workspace_window.py` | 4,350 行 | 同上 |
| 宽泛 `except Exception` | 242 处 | 全仓 `except Exception` 计数 |
| 函数返回注解 | 1,441 个函数里 628 个有（43.6%） | AST 遍历 `framework/ ui/ api/` |
| 静态检查 | 无 `pyproject.toml` / `mypy.ini` / `.pre-commit-config.yaml`，没跑 ruff / mypy / black | 文件存在性 |
| 贡献 | 40 个 commit、单一作者 | `git log` |

结论自己先说：**`core.py` 与 `workspace_window.py` 是两个上帝对象**，多人并行改同一条链路会互相踩；没有类型检查与 lint 门禁，质量靠 117 条契约检查与 904 passed / 1 skipped 的测试套件兜底。这些是当前状态，不是「以后会改」的承诺。

## 安全说明

- **Key 不入库**：`DEEPSEEK_API_KEY` 只从环境变量或设置界面读取，仓库内不含真实密钥；`data/` 为运行时产物，已被 `.gitignore` 排除。
- **API 鉴权**：访问令牌从 `LINGLING_API_TOKEN` 读取，未配置时只接受本机回环请求；CORS 白名单由 `LINGLING_API_ORIGINS` 配置。
- **文件读取默认拒绝**：`framework/path_guard.py` 做三态判定（`allow` 根目录内直接读 / `grant` 需要用户点头一次 / `deny` 终态拒），敏感项（`.ssh`、`.env`、凭据、`user_settings.json`）**即使授权也读不到**；`framework/grants.py` 的会话内授权只在本次运行里有效、不落盘，「允许整个文件夹」按路径段包含，不会溢出到兄弟目录。上传文件名也会做路径归一校验。见 [ADR 0006 会话内路径授权与统一文件读取层](docs/adr/0006-session-path-grants.md)。
- **桌面与网页共用一条授权通道**：桌面进程起只监听 `127.0.0.1` 的授权锚点，网页端把判定/答复/撤销都交给它；发现文件只有端口与一次性令牌，不含路径；`/grant/{gid}` 继承 app 级鉴权，绝不匿名可达。桌宠没开时网页端用同一套状态机自持（授权只在该服务内有效）。120 秒未答按**拒绝**处理并在下一次响应说明。见 [ADR 0007](docs/adr/0007-cross-end-shared-grant-channel.md)。
- **写动作先留退路**：`edit_doc` 写前先把原件复制到 `data/doc_backups/` 并记撤销账本，输出新文件，原件只读；副本落不上就停下。这一类记作 `restorable`（可还原，但逆操作来自副本而不是世界快照差集），见 [ADR 0008](docs/adr/0008-restorable-write-actions.md)。
- **日志脱敏**：运行日志不落明文密钥。
- **数据本地化**：对话记忆、任务台、交付登记均为本地 JSON 文件，不上传第三方。
- **新增落盘文件已脱敏**：本版新增 `data/trajectory.jsonl`、`data/preferences.json`、`data/rules.json` 三个本地文件，均随 `data/` 由 `.gitignore` 排除；`sanitize()` 丢掉敏感键、路径只留 basename、超长字符串截断，用户原话只以哈希出现；`tools/trace_view.py` 生成的时间线对撤销账本只显示数量、不显示明细。
- **测试隔离**：环境变量 `LINGLING_DATA_DIR` 可覆盖 `framework.utils.app_data_dir()`；`tests/conftest.py`、`tools/test_agent_features.py` 与 CI 都设了它，测试产物不写进真实用户 `data/`。

## Docker

```bash
docker build -t lingling-api .
docker run -e DEEPSEEK_API_KEY=你的Key \
           -e LINGLING_API_TOKEN=换成一个随机串 \
           -p 8000:8000 lingling-api
```

镜像的启动命令是 `uvicorn api.server:app`，**只跑 API 服务**，不运行桌面 UI（PyQt5），基础依赖仅 `requirements-api.txt`。镜像监听 `0.0.0.0`，所以**必须**设置 `LINGLING_API_TOKEN`，调用时带 `X-API-Key: <token>`；未配置令牌时服务只接受回环请求，容器外访问返回 403。

可选能力用构建参数编入：`docker build --build-arg WITH_RAG=1 ...` 或 `WITH_VOICE=1`，两者都会显著增大镜像体积。

## 角色素材

![六姿态立绘总览](docs/preview/01_六姿态安装总览.png)

骑士形象的立绘安装总览，属于角色素材，不是产品界面截图。其余预览图见 `docs/preview/`。

## License

[MIT](LICENSE)
