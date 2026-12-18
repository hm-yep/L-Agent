# -*- coding: utf-8 -*-
"""工具契约的统一导出层：一份契约，三种消费形态。

数据只来自 action_registry.ACTION_SPECS（名称 / 描述 / 必填参数）和
effect_spec.SPECS（前置 / 后置 / 可逆 / 幂等 / 逆操作），本模块不重新定义
任何动作的行为，只做格式转换：

  * export_openai_tools()：OpenAI Function Calling 的 tools 数组；
  * export_mcp_tools()：MCP tools/list 的返回格式，带 annotations；
  * export_prompt_text()：给模型看的人话版工具清单。

为什么要这一层：
    动作契约原本只服务本项目内部（提示词 + 执行分发 + 撤销账本）。把它
    导出成标准 schema 后，同一套工具可以被外部编排器、MCP 客户端或别的
    模型直接消费，契约才真正成为「对外接口」而不只是内部约定。
"""

import json

from framework import action_registry
from framework.effect_spec import SPECS as EFFECT_SPECS

# create_doc 的规范类型；测试会与 effect_spec._DOC_ALIASES 交叉验证，
# 防止这里和撤销契约各说一套。
DOC_TYPES = ("ppt", "doc", "xlsx", "pdf", "html")

# ACTION_SPECS 只登记必填参数；少量动作有可选参数，在这里补充。
# 键必须能在 action_parser.PARAM_ALIASES 里找到（测试交叉验证，防止编造）。
OPTIONAL_PARAMS = {
    "shutdown": ["delay"],
    "restart": ["delay"],
    "see_screen": ["question"],
    "show_card": ["size"],
    # 下面这些是「模型必须有机会填」的参数：不给 schema，Function Calling
    # 下模型就不知道可以带正文/文件名，只能回一个空壳动作。
    "create_doc": ["filename", "content", "location"],
    "analyze_data": ["group_by", "x_col", "y_col", "chart"],
    "remind": ["seconds"],
    "todo_done": ["index", "text"],
    "web_search": ["count"],
    "screen_locate": ["template"],
    "show_plan": ["steps"],
}

# 参数名 → JSON Schema 片段；未收录的参数按 string 处理。
# 说明写「填什么、什么格式」，示例写一个真实可用的值——模型照着示例填，
# 比读十行抽象描述都管用。
PARAM_SCHEMAS = {
    "text": {"type": "string",
             "description": "要说的话 / 待办内容 / 提醒内容（一句完整的人话）"},
    "volume": {"type": "integer", "minimum": 0, "maximum": 100,
               "description": "目标音量百分比，整数 0-100（示例：35）"},
    "delay": {"type": "integer", "minimum": 0, "maximum": 3600,
              "description": "延时秒数，0 表示立即执行（示例：30）"},
    "doc_type": {"type": "string", "enum": list(DOC_TYPES),
                 "description": "文档类型：ppt / doc / xlsx / pdf / html"},
    "filename": {"type": "string",
                 "description": "文件名（可带扩展名，不带则按类型补；示例：季度复盘.docx）"},
    "content": {"type": "object",
                "description": "完整正文结构：ppt 用 slides、doc/pdf/html 用 sections、"
                               "xlsx 用 sheets（不要只给标题）"},
    "location": {"type": "string",
                 "description": "保存位置：desktop / documents / downloads / 绝对路径"},
    "path": {"type": "string",
             "description": "本机文件或文件夹的完整路径（示例：C:/Users/me/Desktop/销售明细.csv）"},
    "anchor": {"type": "string",
               "enum": ["top_left", "top_right", "bottom_left",
                        "bottom_right", "center", "taskbar", "tray"],
               "description": "桌面锚点位置"},
    "skill": {"type": "string", "description": "已保存的技能名称（取自【已学会的技能】）"},
    "app": {"type": "string", "description": "应用名（示例：微信 / 计算器 / chrome）"},
    "question": {"type": "string",
                 "description": "要问屏幕的问题（示例：这个报错是什么意思）"},
    "target": {"type": "string",
               "description": "要找的屏幕控件描述（示例：登录按钮）"},
    "template": {"type": "string", "description": "模板图的本机完整路径"},
    "fact": {"type": "string",
             "description": "要长期记住的一句话陈述（示例：用户喜欢深色风格的 PPT）"},
    "steps": {"type": "array", "items": {"type": "string"},
              "description": "3~6 条具体可执行的步骤（示例：['搜索行业数据','整理要点','生成 PPT']）"},
    "seconds": {"type": "number", "minimum": 5,
                "description": "延时的秒数，要换算准确（1分25秒=85，半小时=1800）"},
    "index": {"type": "integer", "minimum": 1,
              "description": "待办序号，从 1 开始"},
    "query": {"type": "string",
              "description": "联网搜索词，精炼成关键词（示例：2026 新能源汽车销量）"},
    "count": {"type": "integer", "minimum": 1, "maximum": 10,
              "description": "搜索条数，默认 5"},
    "instruction": {"type": "string",
                    "description": "改写要求（示例：每页加一句总结，语气正式一点）"},
    "name": {"type": "string",
             "description": "工作流模板名（必须取自【工作流模板】）"},
    "size": {"type": "string", "description": "卡片的补充说明（可省）"},
    "group_by": {"type": "string", "description": "按哪一列分组（示例：区域）"},
    "x_col": {"type": "string", "description": "横轴列（类别列）"},
    "y_col": {"type": "string", "description": "纵轴数值列（示例：销售额）"},
    "chart": {"type": "string", "enum": ["bar", "line", "pie", "none"],
              "description": "图表类型：bar 柱状 / line 折线 / pie 饼图 / none 只给文字结论"},
}

# 副作用类别 → MCP 工具注解。MCP 的 annotations 正好是这三个提示，
# 所以撤销契约可以直接映射过去，不需要另写一份安全分级。
_EFFECT_HINTS = {
    "no_effect": {"readOnlyHint": True, "destructiveHint": False},
    "reversible": {"readOnlyHint": False, "destructiveHint": False},
    "restorable": {"readOnlyHint": False, "destructiveHint": False},
    "blind": {"readOnlyHint": False, "destructiveHint": True},
    "undo": {"readOnlyHint": False, "destructiveHint": False},
}

_SAFETY = {
    "no_effect": "low",
    "reversible": "medium",
    "restorable": "medium",
    "blind": "high",
    "undo": "low",
}

_FALLBACK_EFFECT = {
    "pre": "", "post": "", "reversible": False, "idempotent": False,
    "inverse": None,
}


def parameters_schema(action: str) -> dict:
    """把必填 + 可选参数拼成 JSON Schema（object）。"""
    spec = action_registry.ACTION_SPECS[action]
    required = list(spec.get("params", []))
    optional = list(OPTIONAL_PARAMS.get(action, []))
    properties = {}
    for key in required + optional:
        properties[key] = dict(
            PARAM_SCHEMAS.get(key, {"type": "string", "description": key}))
    schema = {"type": "object", "properties": properties}
    if required:
        schema["required"] = required
    return schema


def tool_schema(action: str) -> dict:
    """单个工具的完整契约：描述、参数、前后置条件、可逆性、安全等级。"""
    spec = action_registry.ACTION_SPECS[action]
    effect = EFFECT_SPECS.get(action) or _FALLBACK_EFFECT
    hints = dict(_EFFECT_HINTS.get(spec["effect"],
                                   _EFFECT_HINTS["no_effect"]))
    hints["idempotentHint"] = bool(effect["idempotent"])
    return {
        "name": action,
        "description": spec["desc"],
        "parameters": parameters_schema(action),
        "precondition": effect["pre"],
        "postcondition": effect["post"],
        "reversible": bool(effect["reversible"]),
        "idempotent": bool(effect["idempotent"]),
        "inverse": effect["inverse"],
        "effect": spec["effect"],
        "safety": _SAFETY.get(spec["effect"], "medium"),
        "skill_safe": bool(spec.get("skill", False)),
        "annotations": hints,
    }


def all_tool_schemas() -> list:
    return [tool_schema(name) for name in sorted(action_registry.ACTION_SPECS)]


# ------------------------------------------------------------
# 工具动态筛选（P4：上下文瘦身）
# ------------------------------------------------------------
# 每次都必给的「高频底座」：说话、出计划、读/搜/分析/生成、打开应用。
# 其余动作按用户这句话里的关键词补进来，33 个 schema 不必全塞给模型。
CORE_TOOLS = (
    "show_bubble", "show_plan", "create_doc", "web_search",
    "read_doc", "list_dir", "analyze_data", "open_app", "remind",
)

# 关键词 → 动作。命中即把对应动作加进清单；一个都没命中就只给底座。
TOOL_KEYWORDS = {
    "search_app": ("找一下", "找找", "在哪", "查找", "安装在哪", "装在哪"),
    "screenshot": ("截图", "截屏", "屏幕截图", "抓屏"),
    "see_screen": ("看看我屏幕", "屏幕上", "报错", "这个界面", "这个页面"),
    "screen_locate": ("按钮在哪", "输入框", "图标在哪", "定位", "找到这个"),
    "set_volume": ("音量", "声音大", "声音小", "静音", "调小", "调大"),
    "shutdown": ("关机", "关电脑", "关掉电脑"),
    "restart": ("重启", "重新启动"),
    "lock": ("锁屏", "锁一下", "锁定屏幕"),
    "cancel_shutdown": ("取消关机", "别关机", "取消重启"),
    "remember": ("记住", "我叫", "我喜欢", "以后都", "别忘了我"),
    "todo_add": ("待办", "加一条", "记一下要做", "别忘了"),
    "todo_done": ("做完了", "完成了", "划掉"),
    "todo_list": ("待办", "还有哪些事", "要做的事"),
    "edit_doc": ("改一下这份", "修改这份", "把这份", "改写", "改改"),
    "work_log": ("你今天", "干了啥", "工作日志", "汇报一下"),
    "run_workflow": ("工作流", "早报", "按模板", "跑个流"),
    "undo_last": ("撤销", "撤回", "恢复原样", "undo"),
    "save_skill": ("存成技能", "记成技能", "学会这个", "以后就这么做"),
    "run_skill": ("技能", "上次那套", "重放"),
    "show_card": ("卡片", "清单", "对比一下"),
    "jump": ("跳一下", "庆祝"),
    "move_to": ("过来", "挪到", "移到"),
    "think": ("想想",),
    "idle": ("待机", "回来"),
}


def select_tools(text: str, limit: int = None) -> list:
    """按用户这句话粗筛工具清单（P4）。

    规则刻意保守：底座动作永远在，其余按关键词补；补到上限就按底座优先截断。
    返回的是**动作名列表**（调用方再按名字取 schema），保证顺序稳定可比对。
    `limit` 为 0 / None 或大于动作总数时不做筛选（排查用）。
    """
    total = len(action_registry.ACTION_SPECS)
    if limit is None:
        from framework import config
        try:
            limit = int(getattr(config, "AI_TOOL_LIMIT", 0) or 0)
        except (TypeError, ValueError):
            limit = 0
    cap = total if not limit or limit >= total else int(limit)
    if cap >= total:
        return [name for name in sorted(action_registry.ACTION_SPECS)]

    low = str(text or "").lower()
    picked = [name for name in CORE_TOOLS if name in action_registry.ACTION_SPECS]
    for name in sorted(TOOL_KEYWORDS):
        if name in picked or name not in action_registry.ACTION_SPECS:
            continue
        if any(word.lower() in low for word in TOOL_KEYWORDS[name]):
            picked.append(name)
    # 先按优先级截断（底座在前），再排序输出：清单稳定、便于命中缓存
    return sorted(picked[:cap])


def export_openai_tools(names=None) -> list:
    """OpenAI Function Calling 的 tools 数组。

    `names` 为 None 时导出全部；给了动作名就只导出这几个（P4 动态筛选）。
    """
    items = all_tool_schemas() if names is None else [
        tool_schema(name) for name in names
        if name in action_registry.ACTION_SPECS]
    return [{
        "type": "function",
        "function": {
            "name": item["name"],
            "description": item["description"],
            "parameters": item["parameters"],
        },
    } for item in items]


def export_mcp_tools() -> list:
    """MCP tools/list 的返回格式：inputSchema + annotations。"""
    return [{
        "name": item["name"],
        "description": item["description"],
        "inputSchema": item["parameters"],
        "annotations": item["annotations"],
    } for item in all_tool_schemas()]


def export_prompt_text() -> str:
    """给模型看的人话版清单：描述 + 参数 + 前后置 + 安全等级。"""
    tools = all_tool_schemas()
    lines = ["【工具契约】共 %d 个工具：" % len(tools)]
    for item in tools:
        params = ", ".join(item["parameters"].get("required", [])) or "无"
        lines.append(
            f"- {item['name']}：{item['description']}；必填 {params}；"
            f"前置 {item['precondition']}；后置 {item['postcondition']}；"
            f"可逆 {'是' if item['reversible'] else '否'}；"
            f"幂等 {'是' if item['idempotent'] else '否'}；"
            f"风险 {item['safety']}")
    return "\n".join(lines)


def export_all() -> dict:
    return {
        "openai": export_openai_tools(),
        "mcp": export_mcp_tools(),
        "prompt": export_prompt_text(),
    }


def dumps(payload) -> str:
    """统一 JSON 序列化口径：中文不转义，缩进 2，便于人读和 diff。"""
    return json.dumps(payload, ensure_ascii=False, indent=2)
