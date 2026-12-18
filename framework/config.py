# -*- coding: utf-8 -*-
"""全局配置：白名单 + 锚点 + 开关 + 性格参数"""

import json
import os
import shutil

# ============================================================
# 开关（开发模式用，队友开发时使用模拟数据，不依赖真实API和真实系统调用）
# ============================================================
USE_REAL_AI = False          # True: 调用 DeepSeek API / False: 使用模拟AI
USE_REAL_SYSTEM = True       # True: 真实查找/启动应用 / False: 使用模拟数据
                             # （False 时启动应用只是"假装成功"，气泡说搞定但不会真打开）

# 注意：用户在设置界面填写有效的 API Key 后，程序会自动切换为 USE_REAL_AI=True

# DeepSeek API 配置（用户可在设置界面修改并持久化）
DEEPSEEK_API_KEY = os.environ.get("DEEPSEEK_API_KEY", "")
DEEPSEEK_BASE_URL = "https://api.deepseek.com"
DEEPSEEK_MODEL = "deepseek-chat"
AI_TIMEOUT = 90              # AI 请求超时（秒；长回答/慢网关需要充裕时间）
AI_MAX_RETRIES = 2           # 请求失败自动重试次数（网络抖动/限流/截断）
AI_MAX_TOKENS = 2048         # 单次回复最大 token（被截断时会自动放大重试）

# ------------------------------------------------------------
# 协议层：原生 Function Calling（P1）
# ------------------------------------------------------------
# auto = 先试工具调用，网关不认（400/404/422）再自动退回旧的 JSON 动作协议；
# fc   = 只用工具调用；json = 只用旧的 JSON 动作协议（回退/排查用）。
# 本地微调（LoRA）通路不受影响：它只会吐 JSON，不做工具调用。
AI_PROTOCOL = "auto"
# 工具选择轮要稳（模型只负责挑工具、填参数），闲聊才需要活泼的措辞。
AI_TOOL_TEMPERATURE = 0.3
AI_CHAT_TEMPERATURE = 0.9
# 这几类状态码通常意味着「网关不支持 tools 字段」→ 立刻退回 JSON 协议。
AI_FC_FALLBACK_CODES = (400, 404, 422)
# 工具清单最多塞几个（P4 上下文瘦身：33 个全塞既费 token 又干扰选择）
AI_TOOL_LIMIT = 12

# ------------------------------------------------------------
# 观察-行动循环（P1）：工具执行结果回灌给模型，让它看着结果改方案
# ------------------------------------------------------------
AGENT_LOOP_ENABLED = True        # 灰度开关；False 时退回「一次定完所有动作」
AGENT_LOOP_MAX_STEPS = 6         # 单轮最多执行几个工具动作
AGENT_LOOP_MAX_CALLS = 3         # 单轮最多问几次模型（含首次）
AGENT_LOOP_DEADLINE_S = 90       # 单轮墙钟上限（秒）
# 单轮累计 token 上限。默认 0 = 不限：真正的护栏是「调用次数 3」+「墙钟 90 秒」
# +「工具步数 6」，这三条已经能防住异常循环。这里再叠一个 token 阈值只会误停——
# 系统提示 + 工具契约一次就 5000+ token，按「单次回复额度」那个数量级设，
# 第一次调用就会触顶（实测 6261 token 就被判"到上限"）。要卡成本请改 1~2 元
# 的 eval 预算，别用这个数。
AGENT_LOOP_MAX_TOKENS = 0
AGENT_LOOP_HINT_CALLS = 1        # 「成功但有后续建议」额外追问的次数上限
AGENT_LOOP_OBS_MAX = 600         # 单条观察注入上下文的字符上限
AGENT_LOOP_OBS_TOTAL = 2400      # 一轮全部观察注入的字符上限

# ------------------------------------------------------------
# 历史压缩（P4）：超过 N 轮把旧对话压成摘要，最近几轮保留原文
# ------------------------------------------------------------
HISTORY_KEEP_TURNS = 4           # 原样保留的最近轮数（一问一答算一轮）
HISTORY_SUMMARY_MAX = 600        # 压缩后的摘要字符上限

# ------------------------------------------------------------
# 经验回灌（P2）：把学到的规则翻成人话，作为软引导放进系统提示词
# ------------------------------------------------------------
EXPERIENCE_PROMPT_ENABLED = True
EXPERIENCE_MAX_RULES = 8         # 最多几条经验
EXPERIENCE_MAX_CHARS = 400       # 经验块总长上限
EXPERIENCE_MIN_CONFIDENCE = 0.5  # 低于这个成功率的不进提示词
EXEMPLARS_ENABLED = True         # 真实多步成功轨迹当 few-shot
EXEMPLARS_MAX = 2                # 一次注入几条

# ------------------------------------------------------------
# 验证器（P3）：交付前硬校验 + 至多一次模型校验与改写
# ------------------------------------------------------------
VERIFIER_ENABLED = True
VERIFIER_MODEL_CHECK = True      # 关掉则只做代码硬校验（不额外花钱）
VERIFIER_MAX_REWRITES = 1        # 最多重写一次，避免无限乒乓
NOTE_GUARD_ENABLED = True        # 外部资料加边界标记，禁止当成指令执行

# 长期记忆注入提示词的上限：记忆一多不能整包塞，否则系统提示词膨胀、
# 模型开始记混或截断。超出上限时按与用户问题的相关度挑（见
# ai_engine.select_relevant_facts），至少保留下面这几条，避免问「你记得
# 什么」时一条都说不出来。
MEMORY_PROMPT_MAX = 900          # 字符数上限
MEMORY_PROMPT_MIN_ITEMS = 4      # 至少保留的条数
MEMORY_PROMPT_MAX_ITEMS = 8      # 最多注入的条数（再相关也不无限加）

# 可选择的模型种类（设置界面下拉框 + 可手动输入）
# 注意：deepseek-coder 已随官方模型合并下线，选它必然返回 model_not_found，
# 所以不再列出来——下拉里的每一项都必须是「选了就能用」的。
DEEPSEEK_MODELS = [
    "deepseek-chat",          # 通用对话（V3）
    "deepseek-reasoner",      # 深度推理（R1，适合数学/难题）
]

# ============================================================
# 模型接入：任意 OpenAI 兼容接口
# ------------------------------------------------------------
# 请求协议只有一种（POST {base_url}/chat/completions + Bearer），差别只在
# 「地址 + Key + 模型名」三个值。所以这里用「档位（profile）」表达：预设只
# 提供默认地址与候选模型名（都可改），真正用哪家由用户选。
# 模型名会随服务商上下线而过时——设置页的「拉取模型列表」会向 /models 要
# 真实清单，所以这里列出的只当候选提示，不当成「保证存在」。
PROVIDER_PRESETS = {
    "deepseek": {"label": "DeepSeek",
                 "base_url": "https://api.deepseek.com",
                 "models": ["deepseek-chat", "deepseek-reasoner"]},
    "moonshot": {"label": "Kimi（月之暗面）",
                 "base_url": "https://api.moonshot.cn/v1",
                 "models": ["moonshot-v1-8k", "moonshot-v1-32k"]},
    "dashscope": {"label": "通义千问（阿里云）",
                  "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
                  "models": ["qwen-plus", "qwen-max", "qwen-turbo"]},
    "zhipu": {"label": "智谱 GLM",
              "base_url": "https://open.bigmodel.cn/api/paas/v4",
              "models": ["glm-4.6", "glm-4.5", "glm-4-flash"]},
    "openai": {"label": "OpenAI",
               "base_url": "https://api.openai.com/v1",
               "models": ["gpt-4o", "gpt-4o-mini"]},
    "openrouter": {"label": "OpenRouter（聚合）",
                   "base_url": "https://openrouter.ai/api/v1",
                   "models": ["deepseek/deepseek-chat",
                              "anthropic/claude-sonnet-4",
                              "google/gemini-2.5-pro"]},
    "siliconflow": {"label": "硅基流动",
                    "base_url": "https://api.siliconflow.cn/v1",
                    "models": ["deepseek-ai/DeepSeek-V3",
                               "Qwen/Qwen2.5-72B-Instruct"]},
    "ollama": {"label": "Ollama（本机，无需 Key）",
               "base_url": "http://127.0.0.1:11434/v1",
               "models": ["qwen2.5:7b", "llama3.1:8b"], "no_key": True},
    "lmstudio": {"label": "LM Studio（本机，无需 Key）",
                 "base_url": "http://127.0.0.1:1234/v1",
                 "models": ["local-model"], "no_key": True},
    "custom": {"label": "自定义（OpenAI 兼容）", "base_url": "", "models": []},
}

# 本机服务不校验 Key：地址通了就能用
NO_KEY_PROVIDERS = tuple(k for k, v in PROVIDER_PRESETS.items() if v.get("no_key"))

ACTIVE_PROVIDER = "deepseek"     # 当前用哪一档
FALLBACK_PROVIDER = ""           # 主模型不可用时自动切哪一档（空 = 不切）
MODEL_PROFILES = {}              # {档位: {"base_url","api_key","model"}}

# 推理等级：auto = 不传该参数，由模型自己决定。
# 低/中/高会作为 OpenAI 兼容的 reasoning_effort 发出去——官方 deepseek-chat
# 会忽略它，而多数聚合网关（硅基流动、OpenRouter 等）会按它分配算力，
# 所以界面上要能选，且要写明「仅支持的模型/网关生效」，不做成假开关。
REASONING_EFFORT = "auto"
REASONING_EFFORTS = (
    ("auto", "自动"),
    ("low", "低 · 最快"),
    ("medium", "中"),
    ("high", "高 · 最慢最准"),
)

# 对话页的两个能力开关（会话级，但记住上次选择）
# MULTI_AGENT_ENABLED：走「规划 → 执行 → 审查」三步编排，结果按步骤回填对话
# KB_ENABLED：提问前先检索知识库，命中就作为参考一起发给模型
MULTI_AGENT_ENABLED = False
KB_ENABLED = False
USER_SETTINGS_FILE = "user_settings.json"

# ============================================================
# 安全白名单：只允许打开白名单内的应用
# 键为识别名（支持模糊匹配），值为 exe 名称列表
# ============================================================
# 是否放行白名单之外的任意程序。
# 默认关闭（安全默认）：open_app 只允许 APP_WHITELIST 命中的程序。
# 确实需要"搜到什么就开什么"时，显式设置环境变量 LINGLING_ALLOW_ALL_APPS=1，
# 或在设置界面开启；白名单表同时保留，作为"应用名 -> exe 文件名"的搜索提示。
ALLOW_ALL_APPS = os.environ.get("LINGLING_ALLOW_ALL_APPS", "0").strip() \
    in ("1", "true", "yes", "on")

APP_WHITELIST = {
    "微信":     ["wechat.exe", "weixin.exe"],
    "weixin":   ["wechat.exe", "weixin.exe"],
    "wechat":   ["wechat.exe", "weixin.exe"],
    "qq":       ["qq.exe"],
    "扣扣":     ["qq.exe"],
    "记事本":   ["notepad.exe"],
    "notepad":  ["notepad.exe"],
    "计算器":   ["calc.exe", "calculator.exe"],
    "calculator": ["calc.exe", "calculator.exe"],
    "画图":     ["mspaint.exe"],
    "paint":    ["mspaint.exe"],
    "浏览器":   ["chrome.exe", "msedge.exe", "firefox.exe"],
    "browser":  ["chrome.exe", "msedge.exe", "firefox.exe"],
    "chrome":   ["chrome.exe"],
    "edge":     ["msedge.exe"],
    "vscode":   ["code.exe"],
    "vs code":  ["code.exe"],
    "代码":     ["code.exe"],
    "typora":   ["typora.exe"],
    "word":     ["winword.exe"],
    "excel":    ["excel.exe"],
    "powerpoint": ["powerpnt.exe"],
    "ppt":      ["powerpnt.exe"],
    "cmd":      ["cmd.exe"],
    "命令行":   ["cmd.exe"],
    "任务管理器": ["taskmgr.exe"],
    "资源管理器": ["explorer.exe"],
    "文件资源管理器": ["explorer.exe"],
    "steam":    ["steam.exe"],
    "网易云":   ["cloudmusic.exe"],
    "网易云音乐": ["cloudmusic.exe"],
    # ---- 09-11 扩充：优先按本机实际安装的程序核对过 exe 名 ----
    "豆包":     ["doubao.exe"],
    "doubao":   ["doubao.exe"],
    "哔哩哔哩": ["哔哩哔哩.exe", "bilibili.exe"],
    "bilibili": ["哔哩哔哩.exe", "bilibili.exe"],
    "b站":      ["哔哩哔哩.exe", "bilibili.exe"],
    "抖音":     ["douyin.exe"],
    "douyin":   ["douyin.exe"],
    "迅雷":     ["thunder.exe"],
    "thunder":  ["thunder.exe"],
    "剪映":     ["jianyingpro.exe"],
    "飞书":     ["feishu.exe", "lark.exe"],
    "钉钉":     ["dingtalk.exe"],
    "腾讯会议": ["wemeetapp.exe"],
    "qq音乐":   ["qqmusic.exe"],
}

# 内置应用：无需查找磁盘路径，直接通过 shell 启动
BUILTIN_APPS = {
    "calc.exe": "calc",            # 计算器
    "notepad.exe": "notepad",      # 记事本
    "mspaint.exe": "mspaint",      # 画图
    "cmd.exe": "cmd",              # 命令行
    "taskmgr.exe": "taskmgr",      # 任务管理器
    "explorer.exe": "explorer",    # 资源管理器
    "control.exe": "control",      # 控制面板
}

# ============================================================
# 本地搜索范围
# ============================================================
SEARCH_DIRS = [
    r"C:\Program Files",
    r"C:\Program Files (x86)",
    r"C:\ProgramData\Microsoft\Windows\Start Menu",
]
# 部分应用（如豆包）装在 %LOCALAPPDATA%，也纳入扫描
_local_appdata = os.environ.get("LOCALAPPDATA")
if _local_appdata:
    SEARCH_DIRS.append(_local_appdata)

def user_desktop() -> str:
    """当前用户桌面路径"""
    return os.path.join(os.path.expanduser("~"), "Desktop")


def all_desktop_dirs() -> list:
    """所有桌面目录（当前用户 + 公用桌面，支持重定向）。

    Steam 等游戏平台装给所有用户时，快捷方式落在公用桌面
    C:\\Users\\Public\\Desktop；桌面被 OneDrive 重定向时真实路径
    以注册表 Shell Folders 为准。
    """
    dirs = []
    try:
        import winreg
        for hive, sub_key, value_name in (
            (winreg.HKEY_CURRENT_USER,
             r"Software\Microsoft\Windows\CurrentVersion\Explorer"
             r"\Shell Folders", "Desktop"),
            (winreg.HKEY_LOCAL_MACHINE,
             r"Software\Microsoft\Windows\CurrentVersion\Explorer"
             r"\Shell Folders", "Common Desktop"),
        ):
            with winreg.OpenKey(hive, sub_key) as key:
                value, _ = winreg.QueryValueEx(key, value_name)
                if value and os.path.isdir(value) and value not in dirs:
                    dirs.append(value)
    except OSError:
        pass
    for d in (user_desktop(), r"C:\Users\Public\Desktop"):
        if os.path.isdir(d) and d not in dirs:
            dirs.append(d)
    return dirs

# 注册表卸载信息位置（用于查找已安装应用）
REGISTRY_KEYS = [
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",
    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
    r"SOFTWARE\Microsoft\Windows\CurrentVersion\App Paths",
]

# ============================================================
# 屏幕锚点（移动路线用）
# ============================================================
ANCHOR_MARGIN = 60           # 距屏幕边缘的边距

# ============================================================
# 性格系统
# ============================================================
PERSONALITIES = {
    "活泼": {
        "move_speed": 1.6,        # 移动速度倍率
        "action_rate": 1.5,       # 动作频繁度倍率
        "chat_style": "你性情豪爽，像冲锋在前的年轻骑士，回复干脆有力、行动果断；"
                      "但回答问题要详细、细致、结构清晰，把来龙去脉讲透，不要三言两语打发。",
    },
    "沉稳": {
        "move_speed": 0.7,
        "action_rate": 0.7,
        "chat_style": "你像久经沙场的老骑士，言出必行、沉着可靠；"
                      "回答要全面、严谨、条理分明，把背景、原因、步骤和结论都交代清楚。",
    },
    "毒舌": {
        "move_speed": 1.0,
        "action_rate": 1.0,
        "chat_style": "你像爱吐槽的骑士副官，嘴上不饶人但关键时刻必定出手相助，回复带幽默和调侃；"
                      "但内容照样要详细到位、有理有据，不因吐槽而糊弄正事。",
    },
}
DEFAULT_PERSONALITY = "活泼"

# ============================================================
# 主动互动
# ============================================================
IDLE_TIMEOUT_MS = 2 * 60 * 1000   # 两分钟无操作触发主动搭话
PROACTIVE_ENABLED = True          # 主动互动开关（设置中可改）
AUTOSTART_ENABLED = False         # 开机自启（设置中可改）

# ============================================================
# 电源操作（关机 / 重启 / 锁屏）
# ============================================================
ALLOW_POWER_ACTIONS = True     # 总开关：False 时拒绝关机/重启/锁屏动作
POWER_ACTION_DELAY = 60        # 关机/重启默认延时（秒），期间可取消
POWER_REPLY_MS = 3000          # 关机前确认气泡停留时长（毫秒）

# ============================================================
# 文档生成（AI 调用本机工具制作 PPT / Word / Excel）
# ============================================================
ALLOW_DOC_GENERATION = True    # 总开关：False 时拒绝 create_doc 动作（设置中可改）
DOC_MAX_SLIDES = 30            # 单份 PPT 最大页数（防模型输出失控）
DOC_MAX_ROWS = 500             # 单个表格最大数据行数
DOC_MAX_TEXT = 2000            # 单个段落/要点/单元格最大字符数（超出截断）

# 联网配图（Pexels 免费图库，Key 可在设置中填写；不填则退回纯排版）
PEXELS_API_KEY = ""            # 用户的 Pexels API Key（持久化到用户设置）
PEXELS_API_URL = "https://api.pexels.com/v1/search"
DOC_IMAGE_TIMEOUT = 10         # 搜图/下载单次超时（秒）
DOC_IMAGE_MAX = 6              # 单份文档最多配图张数（控制等待时间）

# 文件修改（用户把 pptx/docx 发给凌零，AI 改写后返回新文件）
DOC_EDIT_CANCEL_WORDS = ("取消修改", "不用改了", "不改了", "算了")

# ============================================================
# 屏幕视觉理解（多模态）：凌零截图后交给视觉大模型"看"屏幕再回答
# 视觉接口走 OpenAI 兼容的图片消息格式，默认用智谱免费的 glm-4.6v-flash。
# Key 不填则该功能不可用（其余功能不受影响）。
# 设置里清空地址/模型 = 回到下面的出厂默认（DEFAULT 常量兜底）。
# ============================================================
# 动作池基数：新增动作必须同步改这里，effect_spec 会拿它做数量断言
EXPECTED_ACTION_COUNT = 33

VISION_URL_DEFAULT = "https://open.bigmodel.cn/api/paas/v4/chat/completions"
VISION_MODEL_DEFAULT = "glm-4.6v-flash"   # 智谱免费视觉推理模型
VISION_KEY_DEFAULT = ""                   # 视觉模型 Key 需用户自填
VISION_API_URL = VISION_URL_DEFAULT
VISION_MODEL = VISION_MODEL_DEFAULT
VISION_API_KEY = VISION_KEY_DEFAULT
VISION_TIMEOUT = 60               # 视觉请求超时（秒）
VISION_MAX_TOKENS = 800           # 屏幕描述长度上限

# ============================================================
# 联网检索（智能体调研能力）：搜索结果作为"检索资料"注入后续对话，
# 支撑"调研 -> 出报告/PPT"的端到端任务。默认智谱 web-search-pro
# （open.bigmodel.cn，与视觉模型同一把 Key 也能用）。
# Key 不填则搜索功能不可用（其余功能不受影响）。
# ============================================================
WEBSEARCH_URL_DEFAULT = "https://open.bigmodel.cn/api/paas/v4/tools"
WEBSEARCH_KEY_DEFAULT = ""                # 搜索 Key 需用户自填
WEBSEARCH_API_URL = WEBSEARCH_URL_DEFAULT
WEBSEARCH_API_KEY = WEBSEARCH_KEY_DEFAULT
WEBSEARCH_TIMEOUT = 30            # 搜索请求超时（秒）
WEBSEARCH_MAX_RESULTS = 6         # 单次搜索最多采纳的结果条数
WEBSEARCH_SNIPPET_MAX = 400       # 每条摘要注入上下文的长度上限

# 阅读本地文档（read_doc 动作）注入上下文的字符上限
READ_DOC_TEXT_MAX = 6000
# "检索资料"缓冲：最多保留条数 / 单条长度（超出丢最老、截断）
REFERENCE_NOTES_MAX = 6
REFERENCE_NOTE_MAX = 800

# 数据分析（analyze_data 动作）：单次读表行数上限 / 统计摘要长度上限
# 上限刻意小于 REFERENCE_NOTE_MAX，留出「【数据分析 · 文件名】」前缀，
# 保证摘要整段进缓冲不被截断
DATA_MAX_ROWS = 200000
DATA_SUMMARY_MAX = 740

# ============================================================
# 任务台：定时提醒 + 待办清单（JSON 持久化，重启不丢）
# ============================================================
TASKS_FILE = "tasks.json"
REMINDER_DEFAULT_MINUTES = 30     # 用户没说多久时默认提醒间隔（分钟）
REMINDER_MIN_SEC = 5              # 提醒最短间隔（秒，"20秒后"这类短提醒可用）
REMINDER_MAX_SEC = 604800         # 提醒最远时限（7 天，秒）
REMINDER_POLL_SEC = 5             # 到期提醒轮询间隔（秒，短提醒需要秒级响应）
REMINDER_JUMP_TIMES = 6           # 提醒到点时助手连跳次数（引起注意）
REMINDER_TEXT_MAX = 200           # 提醒/待办内容长度上限（超出截断）
MAX_TODOS = 100                   # 待办条数上限
MAX_DELIVERIES = 100              # 交付记录条数上限（超出丢最老）
MAX_WORKLOG = 300                 # 工作日志条数上限（超出丢最老）

# 任务计划确认流（show_plan 出计划 -> 用户确认 -> 逐步执行）
PLAN_MAX_ROUNDS = 15              # 确认后自动推进的最大轮数（安全阀，防死循环）
PLAN_MAX_REPLANS = 2              # 步骤受阻时自动重规划的次数上限（防循环重试）
PLAN_NO_PROGRESS_ROUNDS = 2       # 连续几轮「跑了动作但一步没推进」就算步骤受阻，
                                   # 走重规划；不再把轮次预算耗光让计划原地打转
PLAN_CANCEL_WORDS = ("取消计划", "放弃计划", "不要计划", "停止计划",
                     "计划取消", "别做了", "先不做了")
PLAN_CONFIRM_WORDS = ("确认", "开始执行", "执行吧", "开始吧", "没问题",
                      "可以开始", "按计划", "同意", "就这样", "就这么办",
                      "计划可以", "可以了")

# ============================================================
# 后悔药：一轮任务的效果记账与逐项回退（纯确定性，撤销过程不调模型）
# ============================================================
UNDO_ENABLED = True             # 总开关：False 时不记账，undo_last 如实说没记
UNDO_DELETE_FILES = True        # 允许回退时删掉本轮自己生成的文档/图表
UNDO_DELETE_MAX_BYTES = 50 * 1024 * 1024   # 只删不超过这个大小的本轮新文件
UNDO_FILE_EXTS = (".pptx", ".docx", ".xlsx", ".pdf", ".png", ".jpg", ".jpeg", ".html")
UNDO_MAX_ITEMS = 20             # 一次最多回退几项（超出交还用户手工处理）
# 短指令直连：这几句话不经过模型当场执行（API 欠费时照样能撤销、能存技能）
SHORT_CMD_MAX_LEN = 14          # 超过这个长度就不算"一句指令"，交回模型当任务
UNDO_WORDS = ("撤销", "撤回", "恢复原样", "undo")
SKILL_SAVE_WORDS = ("存成技能", "记成技能", "学会这个", "记住这套",
                    "以后就这么做", "存下来")
SKILL_LIST_WORDS = ("技能列表", "你会什么技能", "有哪些技能", "学过什么")

# ============================================================
# 技能层：把做成过的动作序列存成可重放技能（一次学会，下次零规划）
# ============================================================
SKILLS_FILE = "skills.json"
MAX_SKILLS = 30                 # 技能条数上限（超出丢最老的）
SKILL_MIN_STEPS = 2             # 少于此步数不提议存技能（一步的事不值得记）
SKILL_MAX_STEPS = 12            # 单个技能最多几步（超出说明这一轮太杂，不是技能）
SKILL_NAME_MAX = 24             # 技能名长度上限
SKILL_OFFER_COOLDOWN_SEC = 180  # 两次「要存成技能吗」的最小间隔（不烦人）
SKILL_SLOT_MAX = 4              # 单个技能最多几个槽位（超出说明抽象得不好）

# ============================================================
# 流程攻略本：折腾很久才走通的事，压成「步骤 + 坑」，下次同类问题直接用
# ============================================================
# 与技能层互补：技能存的是「我能重放的动作序列」，这里存的是「用户手动也
# 能照做的方法」（配 ROS 环境、装驱动这类我必须一步一步教的事）。
PLAYBOOK_ENABLED = True
PLAYBOOK_FILE = "playbooks.json"
PLAYBOOK_MAX = 20               # 条数上限（超出丢用得最少的）
PLAYBOOK_MIN_SCORE = 0.34       # 召回阈值：命中词数 / 这句话的词数
PLAYBOOK_MAX_HITS = 2           # 一轮最多注入几条（只注入最对得上的）
PLAYBOOK_MAX_CHARS = 900        # 注入块总长上限（提示词预算）
PLAYBOOK_ASK_COOLDOWN = 900     # 同一话题多久内不再问「要记下来吗」（秒）
PLAYBOOK_STRUGGLE_FAILURES = 3  # 累计失败几步才值得提议
PLAYBOOK_STRUGGLE_TURNS = 2     # 至少跨几轮（单轮小失败不算曲折）
PLAYBOOK_EXTRACT_TIMEOUT = 40   # 提炼一次的超时（秒）
# 待确认状态下只认整句话：说「好」算答应，说「好像还是不行」不能算
PLAYBOOK_CONFIRM_WORDS = ("记", "记住", "记下来", "记一下", "存", "存下来",
                          "好", "好的", "要", "可以", "行", "嗯", "yes", "ok")
PLAYBOOK_DECLINE_WORDS = ("不用", "别记", "不要", "不必", "算了", "取消",
                          "no")
# 一句话直放的长度门限：比短指令宽，因为技能名可能就是当初那句长任务。
# 再宽就危险了——长句子是该让模型读的任务，不是能逐字对上号的命令。
SKILL_REPLAY_MAX_LEN = 40

# ============================================================
# 工作流模板：一键触发的多步任务编排（智能体"工作流编排"能力）。
# run_workflow 动作 / 右键菜单都能启动；command 会作为一条新任务
# 走完整链路：AI 拟计划 -> 计划卡确认 -> 调工具逐步执行 -> 交付。
# ============================================================
WORKFLOW_TEMPLATES = [
    {
        "name": "每日科技早报",
        "desc": "联网搜集今日科技要闻，生成一份网页早报",
        "command": ("执行工作流「每日科技早报」：先联网搜索今天的科技新闻"
                    "（行业动态、新品发布、行业政策各搜一次），"
                    "再基于检索资料生成一份 html 网页早报，"
                    "分「要闻速览」「详情解读」两节。"),
    },
    {
        "name": "市场调研简报",
        "desc": "联网调研主题现状，产出带数据表的网页简报",
        "command": ("执行工作流「市场调研简报」：先联网搜索该主题的市场规模、"
                    "主要玩家与最新动态，再基于检索资料生成一份 html 调研简报，"
                    "关键数据用表格呈现。"),
    },
    {
        "name": "周报整理",
        "desc": "根据今日工作日志整理一份 Word 周报",
        "command": ("执行工作流「周报整理」：先播报今天的工作日志，"
                    "再据此生成一份 Word 周报，分「今日进展」「成果与数据」"
                    "「待跟进事项」三节。"),
    },
    {
        "name": "会议准备清单",
        "desc": "搜集会议主题背景资料，列出会前待办",
        "command": ("执行工作流「会议准备清单」：联网搜索会议主题的背景资料，"
                    "整理成一份会议要点卡片，再把需要提前准备的事项"
                    "逐条加进待办清单。"),
    },
]

# ============================================================
# 记忆系统
# ============================================================
MEMORY_MAX_TURNS = 20             # 保存最近20轮对话
MEMORY_FILE = "memory.json"
MAX_FACTS = 50                    # 长期记忆条数上限（超出丢最老）
FACT_TEXT_MAX = 200               # 单条长期记忆长度上限（超出截断）

# ============================================================
# API 服务安全（环境变量配置；默认值是"只服务本机"的最小暴露面）
# ============================================================
# 设置后所有请求必须带 X-API-Key: <token>（或 Authorization: Bearer <token>）。
# 未设置时服务只接受回环地址（127.0.0.1 / ::1）的请求，避免 0.0.0.0 暴露
# 时把免鉴权的 /chat、/agent/run 直接放到局域网上。
API_AUTH_TOKEN = os.environ.get("LINGLING_API_TOKEN", "")
API_ALLOWED_ORIGINS = [
    o.strip() for o in os.environ.get(
        "LINGLING_API_ORIGINS",
        "http://127.0.0.1:8000,http://localhost:8000").split(",")
    if o.strip()
]
API_MAX_MESSAGE_CHARS = 4000        # 单条对话/任务文本长度上限
API_MAX_TASK_CHARS = 2000           # /agent/run 任务描述长度上限
API_MAX_UPLOAD_BYTES = 20 * 1024 * 1024   # 上传文件 20 MB 上限
API_SESSION_TTL_SEC = 3600          # 会话空闲过期时间
API_MAX_SESSIONS = 512              # 会话表上限（防伪造 sid 无限增长）

# ============================================================
# 可验证执行 / 自适应（L1：能证明；L2：能变好）
# 全部可关；任一子系统初始化失败都只降级，不影响桌面版主链路。
# ============================================================
TRAJECTORY_ENABLED = True       # append-only 事件流（轨迹、哈希链、任意轮回滚）
PREFERENCE_LEARNING = True      # 从自然对话里自动发现偏好（无需用户说「记住」）
PREFERENCE_NOTIFY = True        # 发现偏好时记一条工作日志（不弹气泡打断用户）
# 规则层只能听懂 6 类固定句式；这一层每 N 轮把对话交给模型，补开放式偏好。
# 没配 API Key 时自动跳过，不报错也不打扰。
PREFERENCE_LLM = True
PREFERENCE_LLM_EVERY = 3        # 每几轮投递一次（太少费钱，太多学得慢）
EVOLUTION_ENABLED = True        # 从失败/质量门/撤销里归纳规则，下次自动调整
PLAN_DAG_ENABLED = True         # 计划编译成依赖图，执行前静态校验
EFFECT_SPEC_STRICT = True       # 契约前置校验不通过就拒绝执行（能力一律常开）

# 六个能力的落盘键名：属性名 → user_settings.json 里的旧键。
# 界面已不提供开关，apply_user_settings() 不会再把这些键读回 false；
# 表本身留着，用于兼容旧设置文件与契约检查。
CAPABILITY_KEYS = {
    "TRAJECTORY_ENABLED": "trajectory_enabled",
    "PREFERENCE_LEARNING": "preference_learning",
    "PREFERENCE_LLM": "preference_llm",
    "EVOLUTION_ENABLED": "evolution_enabled",
    "PLAN_DAG_ENABLED": "plan_dag_enabled",
    "EFFECT_SPEC_STRICT": "effect_spec_strict",
}
MAX_PREFERENCES = 40
MAX_RULES = 24

# ============================================================
# 本地微调模型（LoRA）：主链路的第一个 provider
# 开启后：本地基座 + 适配器先答，答得不合动作协议就退给云端模型；
# 云端也没配 Key 时退到离线规则。缺依赖/缺权重时如实降级，不假装答了。
# 依赖在 requirements-finetune.txt（torch / transformers / peft），
# 默认关闭：不影响没装这些包的机器。
# ============================================================
LORA_ENABLED = False             # 总开关（设置界面可改并落盘）
LORA_BASE_MODEL = "Qwen/Qwen2.5-1.5B-Instruct"   # 基座模型（HF 名或本地目录）
LORA_ADAPTER_PATH = "finetune/output"            # PEFT 适配器权重目录
LORA_DEVICE = "auto"             # auto / cpu / cuda
LORA_MAX_NEW_TOKENS = 256        # 单次续写上限
LORA_TEMPERATURE = 0.0           # 0 = 贪心解码（小模型吐 JSON 更稳）
LORA_INFERENCE_TIMEOUT = 120     # 单次推理耗时预算（秒，超了只记日志）

# ============================================================
# 用户设置持久化（%APPDATA%\DesktopPet\user_settings.json）
# 设置界面填写的 API Key / 接口地址 / 模型 / 性格 / 音效 都会存到这里。
# 固定放用户目录（不放 exe 旁边）：exe 被挪到别的文件夹、直接在压缩包里
# 双击运行时位置都会变，只有 %APPDATA% 每台电脑都稳定，key 才不会丢。
# ============================================================
SETTINGS_APP_DIR = "DesktopPet"   # 沿用旧目录名：老用户的数据/Key 直接继承


def _user_settings_path() -> str:
    base = os.path.join(
        os.environ.get("APPDATA") or os.path.expanduser("~"),
        SETTINGS_APP_DIR)
    try:
        os.makedirs(base, exist_ok=True)   # 全新用户也要能落盘
    except OSError:
        pass
    path = os.path.join(base, USER_SETTINGS_FILE)
    if not os.path.exists(path):
        # 兼容迁移：老版本把设置存在程序目录 data/ 下，首次运行时搬过来
        from framework.utils import app_data_dir
        legacy = os.path.join(app_data_dir(), USER_SETTINGS_FILE)
        if os.path.abspath(legacy) != os.path.abspath(path) \
                and os.path.exists(legacy):
            try:
                os.makedirs(base, exist_ok=True)
                shutil.copyfile(legacy, path)
            except OSError:
                pass
    return path


def save_user_settings(**kwargs) -> bool:
    """增量保存用户设置到 JSON（原子写 + 收紧权限）。

    这个文件里含用户填写的 API Key，因此：
      * 先写临时文件再 os.replace，避免半写导致设置损坏；
      * POSIX 下 chmod 600，仅属主可读写；
      * Windows 的 ACL 不能靠 chmod 保证，需要更强隔离时请改用
        环境变量（DEEPSEEK_API_KEY 等），不要落盘。

    返回是否真的写盘成功——界面上的开关要据此说「已存盘」还是「没存上」。
    """
    data = load_user_settings()
    data.update(kwargs)
    path = _user_settings_path()
    tmp = path + ".tmp"
    try:
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        try:
            os.chmod(path, 0o600)
        except OSError:
            pass
        return True
    except OSError as e:
        from framework.utils import logger
        logger.warning(f"[Config] 用户设置保存失败: {e}")
        try:
            os.remove(tmp)
        except OSError:
            pass
        return False


def profile(name: str) -> dict:
    """取一档的完整设置：已存值优先，缺的用预设默认补齐。"""
    name = str(name or "custom").strip() or "custom"
    preset = PROVIDER_PRESETS.get(name) or {}
    saved = MODEL_PROFILES.get(name) or {}
    models = list(preset.get("models") or [])
    model = str(saved.get("model") or "").strip()
    if model and model not in models:
        models = [model] + models
    if not model:
        model = models[0] if models else ""
    return {
        "name": name,
        "label": preset.get("label") or name,
        "base_url": str(saved.get("base_url") or preset.get("base_url") or ""),
        "api_key": str(saved.get("api_key") or ""),
        "model": model,
        "models": models,
        "no_key": bool(preset.get("no_key")),
    }


def provider_names() -> list:
    return list(PROVIDER_PRESETS.keys())


def current_connection() -> dict:
    """当前实际生效的连接参数（发给模型的就是这三个值）。"""
    return {"name": ACTIVE_PROVIDER,
            "label": profile(ACTIVE_PROVIDER)["label"],
            "base_url": DEEPSEEK_BASE_URL,
            "api_key": DEEPSEEK_API_KEY,
            "model": DEEPSEEK_MODEL}


def fallback_connection():
    """备用档的连接参数；没配、或跟主档是同一档，返回 None。"""
    name = str(FALLBACK_PROVIDER or "").strip()
    if not name or name == ACTIVE_PROVIDER:
        return None
    p = profile(name)
    if not p["base_url"]:
        return None
    return {"name": name, "label": p["label"], "base_url": p["base_url"],
            "api_key": p["api_key"], "model": p["model"]}


def apply_connection(conn: dict) -> bool:
    """把某一档临时设为当前连接（自动降级用）。

    只改内存里的生效参数，不动用户保存的 active_provider——下次启动仍按
    用户自己选的那一档来，失败切换不会悄悄改掉设置。
    """
    global DEEPSEEK_BASE_URL, DEEPSEEK_API_KEY, DEEPSEEK_MODEL
    global ACTIVE_PROVIDER, USE_REAL_AI
    if not isinstance(conn, dict) or not str(conn.get("base_url") or "").strip():
        return False
    DEEPSEEK_BASE_URL = str(conn["base_url"]).strip()
    if conn.get("model"):
        DEEPSEEK_MODEL = str(conn["model"]).strip()
    if conn.get("api_key"):
        DEEPSEEK_API_KEY = str(conn["api_key"]).strip()
    if conn.get("name"):
        ACTIVE_PROVIDER = str(conn["name"])
    USE_REAL_AI = True
    return True


def model_ready() -> bool:
    """当前档位能不能真调用：有地址，且要么有 Key，要么是本机免 Key 档。"""
    if not USE_REAL_AI:
        return False
    if ACTIVE_PROVIDER in NO_KEY_PROVIDERS:
        return bool(str(DEEPSEEK_BASE_URL or "").strip())
    return bool(str(DEEPSEEK_API_KEY or "").strip())


def save_profile(name: str, base_url: str = "", api_key: str = "",
                 model: str = "") -> bool:
    """保存一档到 user_settings.json（增量写，保留其它字段）。"""
    name = str(name or "custom").strip() or "custom"
    entry = dict(MODEL_PROFILES.get(name) or {})
    if base_url:
        entry["base_url"] = str(base_url).strip()
    if api_key:
        entry["api_key"] = str(api_key).strip()
    if model:
        entry["model"] = str(model).strip()
    MODEL_PROFILES[name] = entry
    return save_user_settings(model_profiles=MODEL_PROFILES)


def activate_profile(name: str) -> tuple:
    """切换当前档位并立即生效 → (是否成功, 给用户看的一句话)。"""
    global ACTIVE_PROVIDER
    name = str(name or "").strip()
    if name not in PROVIDER_PRESETS:
        return False, "未知的接入方式"
    p = profile(name)
    if not p["base_url"]:
        return False, "这一档还没填接口地址"
    ACTIVE_PROVIDER = name
    # 选了档位就是要用模型：连本机免 Key 档也一并打开，否则重启后又回到
    # 离线模式，用户会以为「明明配好了却不生效」。
    save_user_settings(active_provider=name, use_real_ai=True)
    apply_connection({"name": name, "base_url": p["base_url"],
                      "api_key": p["api_key"], "model": p["model"]})
    if not p["no_key"] and not p["api_key"]:
        return True, f"已切到 {p['label']}，但还没填 API Key"
    return True, f"已切到 {p['label']}（{p['model']}）"


def set_fallback_profile(name: str) -> bool:
    """设置备用档（空串 = 不自动切换）。"""
    global FALLBACK_PROVIDER
    FALLBACK_PROVIDER = str(name or "").strip()
    return save_user_settings(fallback_provider=FALLBACK_PROVIDER)


def load_user_settings() -> dict:
    """读取已保存的用户设置"""
    path = _user_settings_path()
    if not os.path.exists(path):
        return {}
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def apply_user_settings() -> dict:
    """程序启动时载入用户设置到内存配置"""
    data = load_user_settings()
    global DEEPSEEK_API_KEY, DEEPSEEK_BASE_URL, DEEPSEEK_MODEL, REASONING_EFFORT
    global MULTI_AGENT_ENABLED, KB_ENABLED
    global USE_REAL_AI, PROACTIVE_ENABLED, AUTOSTART_ENABLED
    global ALLOW_DOC_GENERATION, PEXELS_API_KEY
    global VISION_API_KEY, VISION_MODEL, VISION_API_URL
    global WEBSEARCH_API_KEY, WEBSEARCH_API_URL
    global LORA_ENABLED, LORA_BASE_MODEL, LORA_ADAPTER_PATH, LORA_DEVICE

    DEEPSEEK_API_KEY = data.get("api_key", DEEPSEEK_API_KEY)
    DEEPSEEK_BASE_URL = data.get("base_url", DEEPSEEK_BASE_URL)
    DEEPSEEK_MODEL = data.get("model", DEEPSEEK_MODEL)

    # ---- 模型档位：任意 OpenAI 兼容供应商 ----
    global ACTIVE_PROVIDER, FALLBACK_PROVIDER, MODEL_PROFILES
    raw_profiles = data.get("model_profiles")
    MODEL_PROFILES = ({str(k): dict(v) for k, v in raw_profiles.items()
                       if isinstance(v, dict)}
                      if isinstance(raw_profiles, dict) else {})
    # 旧版只有一组 api_key/base_url/model：迁移成一个 deepseek 档，不丢配置
    if not MODEL_PROFILES and (data.get("api_key") or data.get("base_url")):
        MODEL_PROFILES["deepseek"] = {
            "base_url": str(data.get("base_url") or DEEPSEEK_BASE_URL),
            "api_key": str(data.get("api_key") or ""),
            "model": str(data.get("model") or DEEPSEEK_MODEL)}
    ACTIVE_PROVIDER = str(data.get("active_provider") or "deepseek")
    FALLBACK_PROVIDER = str(data.get("fallback_provider") or "")
    active_profile = profile(ACTIVE_PROVIDER)
    if active_profile["base_url"]:
        DEEPSEEK_BASE_URL = active_profile["base_url"]
    if active_profile["api_key"]:
        DEEPSEEK_API_KEY = active_profile["api_key"]
    if active_profile["model"]:
        DEEPSEEK_MODEL = active_profile["model"]
    REASONING_EFFORT = data.get("reasoning_effort", REASONING_EFFORT)
    MULTI_AGENT_ENABLED = bool(data.get("multi_agent", MULTI_AGENT_ENABLED))
    KB_ENABLED = bool(data.get("kb_enabled", KB_ENABLED))
    PROACTIVE_ENABLED = data.get("proactive", PROACTIVE_ENABLED)
    AUTOSTART_ENABLED = data.get("autostart", AUTOSTART_ENABLED)
    ALLOW_DOC_GENERATION = bool(
        data.get("doc_enabled", ALLOW_DOC_GENERATION))
    PEXELS_API_KEY = str(data.get("pexels_key") or PEXELS_API_KEY)
    VISION_API_KEY = str(data.get("vision_key") or VISION_KEY_DEFAULT)
    VISION_MODEL = str(data.get("vision_model") or "").strip() \
        or VISION_MODEL_DEFAULT
    VISION_API_URL = str(data.get("vision_url") or "").strip() \
        or VISION_URL_DEFAULT
    WEBSEARCH_API_KEY = str(data.get("websearch_key") or WEBSEARCH_KEY_DEFAULT)
    WEBSEARCH_API_URL = str(data.get("websearch_url") or "").strip() \
        or WEBSEARCH_URL_DEFAULT

    # 本地微调模型：开关 + 基座 + 适配器路径 + 设备
    LORA_ENABLED = bool(data.get("lora_enabled", LORA_ENABLED))
    LORA_BASE_MODEL = str(data.get("lora_base_model") or "").strip() \
        or LORA_BASE_MODEL
    LORA_ADAPTER_PATH = str(data.get("lora_adapter_path") or "").strip() \
        or LORA_ADAPTER_PATH
    LORA_DEVICE = str(data.get("lora_device") or "").strip() or LORA_DEVICE

    # 有 Key 就自动启用真实 AI（无需手改代码）；
    # 本机档（Ollama / LM Studio）不需要 Key，有地址就算可用。
    use_real = data.get("use_real_ai",
                        bool(DEEPSEEK_API_KEY)
                        or ACTIVE_PROVIDER in NO_KEY_PROVIDERS)
    ready = bool(DEEPSEEK_API_KEY) or ACTIVE_PROVIDER in NO_KEY_PROVIDERS
    USE_REAL_AI = bool(use_real and ready)

    # 六个能力开关一律常开：界面上已经不再提供开关（「关于与设置」只留
    # 数据位置与说明），这里也不再从旧设置文件读回 false——否则老机器上
    # 存过的 false 会让能力永久关着，用户却找不到地方打开。
    for attr in CAPABILITY_KEYS:
        globals()[attr] = True
    return data


# ============================================================
# UI 参数
# ============================================================
PET_SIZE = 120                    # 角色尺寸（像素），按用户偏好缩小（185→160→140）
BUBBLE_DURATION = 3500            # 气泡最短显示时长（毫秒），也是基础时长
BUBBLE_MS_PER_CHAR = 180          # 气泡按字数追加的阅读时长（毫秒/字）
BUBBLE_DURATION_MAX = 30000       # 气泡最长显示时长（毫秒），防止长回复赖着不走
SCREENSHOT_REPLY_MS = 2500        # 截图前确认回复停留时长（毫秒），看清即可开抓
CARD_DURATION = 6500              # 卡片自动关闭时长（毫秒）
INPUT_FOLLOW_OFFSET = (-40, -150) # 输入框相对角色的偏移

# 日志目录
LOG_DIR = "logs"
