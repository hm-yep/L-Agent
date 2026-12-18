# -*- coding: utf-8 -*-
"""动作契约的单一真源：一个动作该长什么样，只在这张表里说一次。

以前新增一个动作要人肉同步至少 8 处：动作池、必填参数、系统提示词、
分发分支、离线规则、意图兜底、撤销分类、技能白名单，外加文档里的计数。
漏掉任何一处都不会立刻报错——最危险的是漏掉撤销分类：撤销会悄悄少撤一项，
而测试仍然全绿。

这里不强行把 8 处全部改成读取本表（提示词和离线规则天然是文本，
硬要统一反而会让行为难以预测），而是采取更可靠的办法：

  * 本表登记每个动作的**期望契约**（必填参数、撤销类别、能否进技能、说明）；
  * `validate()` 把期望契约与 4 个真实实现逐一比对；
  * `tools/check_contracts.py` 在 CI 里调用它，并额外检查分发分支、
    提示词覆盖、人设一致性、依赖包名。**漏改任何一处，CI 立刻变红。**

于是"新增动作改 8 处"变成了"改 8 处但不可能漏"，这才是可维护的真正含义。
本模块只依赖标准库，不 import Qt / requests，方便在纯 Python 环境跑契约检查。
"""

# effect 取值必须与 effect_journal.coverage() 的分类键一致：
#   reversible 可观测且可撤 / blind 有后果但快照看不见 / no_effect 不改动世界 / undo 撤销自身
# skill 为 True 表示允许进 SKILL_SAFE（重放零模型调用）
ACTION_SPECS = {
    # ---- 桌面表现 ----
    "show_bubble":  {"params": ["text"],   "effect": "no_effect", "skill": False,
                     "desc": "把要说的话显示给用户。所有回答、闲聊、讲题、说明都用它；"
                             "别用它替代该做的工具动作（说了「这就打开」就必须真的 open_app）"},
    "think":        {"params": [],        "effect": "no_effect", "skill": False,
                     "desc": "切到思考姿态（纯表演）。只在需要停顿示意时用，不产生任何结果"},
    "idle":         {"params": [],        "effect": "no_effect", "skill": False,
                     "desc": "回待机姿态（纯表演）。任务结束时系统会自己做，不必单独调用"},
    "jump":         {"params": [],        "effect": "no_effect", "skill": False,
                     "desc": "跳一下庆祝（纯表演）。动作真的做成后再跟一个即可，别单发"},
    "move_to":      {"params": ["anchor"],"effect": "no_effect", "skill": False,
                     "desc": "把角色移动到桌面某个锚点。仅当用户说「过来/挪到角落」这类才用"},
    "show_card":    {"params": ["title"], "effect": "no_effect", "skill": False,
                     "desc": "弹一张结果卡片（标题 + 一段正文 + 可选补充）。"
                             "适合让用户扫一眼的清单/对比；长文与完整报告用 show_bubble 或 create_doc"},
    "search_app":   {"params": ["app"],   "effect": "no_effect", "skill": False,
                     "desc": "在本机查找某个应用装在哪里。用户只要知道位置时用；"
                             "要真的打开请用 open_app"},
    "open_app":     {"params": ["app"],   "effect": "blind",     "skill": True,
                     "desc": "在本机打开一个应用。用户说「打开/启动 xx」时用；"
                             "只问「在哪」不要用，改用 search_app"},
    "screenshot":   {"params": [],        "effect": "blind",     "skill": True,
                     "desc": "截取当前屏幕并让用户选保存位置。用户说「截图/截屏」时用；"
                             "问「屏幕上这个是什么/这报错什么意思」请用 see_screen"},
    "set_volume":   {"params": ["volume"],"effect": "reversible","skill": True,
                     "desc": "调节音量。不填 app 调系统总音量，填 app 只调该应用的声音；"
                             "volume 必须是 0~100 的整数，不要越界"},
    # ---- 电源 ----
    "shutdown":     {"params": [],        "effect": "blind",     "skill": False,
                     "desc": "定时关机（默认 60 秒后，期间可取消）。只在用户明确说关机时用；"
                             "锁屏请用 lock，不要用关机代替"},
    "restart":      {"params": [],        "effect": "blind",     "skill": False,
                     "desc": "定时重启。只在用户明确说重启时用"},
    "lock":         {"params": [],        "effect": "blind",     "skill": False,
                     "desc": "立即锁定屏幕（等同 Win+L）。只锁屏、不关机"},
    "cancel_shutdown": {"params": [],     "effect": "no_effect", "skill": False,
                     "desc": "取消已排定的关机/重启。用户说「取消关机/别关机了」时用"},
    # ---- 文档工厂 ----
    "create_doc":   {"params": ["doc_type"], "effect": "reversible", "skill": False,
                     "desc": "生成交付文件：PPT / Word / Excel / PDF / 网页报告。"
                             "用户要「做份 PPT/写份报告/出个表格/生成 PDF」时用，"
                             "content 必须写完整正文；只是聊两句不要用"},
    # ---- 视觉 / 记忆 / 规划 ----
    "see_screen":   {"params": [],        "effect": "no_effect", "skill": False,
                     "desc": "截屏后交给视觉模型「看」并回答。适合「我屏幕上是什么」"
                             "「这个报错什么意思」；只想要一张图请用 screenshot"},
    "screen_locate": {"params": ["target"], "effect": "no_effect", "skill": False,
                      "desc": "用传统 CV 在屏幕上定位控件候选框（只给坐标，不点击）。"
                              "用户问「那个按钮在哪 / 帮我找到 xx 输入框」时用"},
    "remember":     {"params": ["fact"],  "effect": "reversible","skill": True,
                     "desc": "把用户的重要信息写进长期记忆（偏好、称呼、习惯）。"
                             "只记长期稳定的事，一次性任务要求不要记"},
    "show_plan":    {"params": [],        "effect": "no_effect", "skill": False,
                     "desc": "拟定多步计划并等用户确认。只在任务确实要多步（3~6 步）时用；"
                             "一步能做完的事不要出计划，也不要在同一回复里直接开跑"},
    # ---- 事务台 ----
    "remind":       {"params": ["text"],  "effect": "reversible","skill": True,
                     "desc": "加一条定时提醒。seconds 是延时秒数，换算必须准确；"
                             "用户没说多久时用默认 1800 秒"},
    "todo_add":     {"params": ["text"],  "effect": "reversible","skill": True,
                     "desc": "往待办清单加一条。用户说「记个待办/别忘了 xx」时用"},
    "todo_done":    {"params": [],        "effect": "reversible","skill": True,
                     "desc": "划掉一条待办（index 从 1 起）。用户说「xx 做完了」时用；"
                             "不确定是第几条先 todo_list"},
    "todo_list":    {"params": [],        "effect": "no_effect", "skill": False,
                     "desc": "播报当前待办清单。用户问「还有哪些事没做」时用"},
    # ---- 检索与分析 ----
    "web_search":   {"params": ["query"], "effect": "no_effect", "skill": True,
                     "desc": "联网检索最新资料。需要实时信息、调研、给报告找素材时用；"
                             "本地文件里的内容用 read_doc，不要拿联网代替读本机文件"},
    "read_doc":     {"params": ["path"],  "effect": "no_effect", "skill": True,
                     "desc": "读本机文档的文字内容（Word/PDF/txt 等）。"
                             "用户给的是表格（csv/xlsx）且要统计结论时用 analyze_data"},
    "list_dir":     {"params": ["path"],  "effect": "no_effect", "skill": True,
                     "desc": "列一个文件夹的一层内容（只列名字，不读内容）。"
                             "不确定文件名、路径可能不对时先用它确认"},
    "edit_doc":     {"params": ["path", "instruction"], "effect": "restorable",
                     "skill": False,
                     "desc": "改写本机已有的 PPT/Word（原件不动，输出新文件）。"
                             "用户明确说了要改哪个文件时才用，否则先问清楚"},
    "analyze_data": {"params": ["path"],  "effect": "reversible","skill": True,
                     "desc": "用 pandas 分析本机表格（csv/xlsx）：规模、缺失、合计、"
                             "分组名次、相关性，并按数值列给出前 5 名明细，"
                             "还可以出柱状/折线/饼图。"
                             "用户要看数据结论、排名、趋势时用它。"
                             "一次调用就同时产出文字结论和图表，"
                             "【不要】对同一份表调第二次"},
    "work_log":     {"params": [],        "effect": "no_effect", "skill": False,
                     "desc": "播报今天替用户做过的事。用户问「你今天干了啥」时用"},
    "run_workflow": {"params": ["name"],  "effect": "blind",     "skill": False,
                     "desc": "启动预设的多步工作流（调研→整理→交付）。"
                             "name 必须取自【工作流模板】；没有对应模板就自己分步做"},
    # ---- 后悔药 / 技能层 ----
    "undo_last":    {"params": [],        "effect": "undo",      "skill": False,
                     "desc": "撤销上一轮在本机做的改动（音量、待办、提醒、记忆、本轮生成的文件）"},
    "save_skill":   {"params": [],        "effect": "no_effect", "skill": False,
                     "desc": "把上一轮真做成过的动作序列存成可重放技能。用户说「存成技能/以后就这么做」时用"},
    "run_skill":    {"params": ["skill"], "effect": "reversible","skill": False,
                     "desc": "重放一条已学会的技能（零模型重放）。技能名取自【已学会的技能】"},
}

EFFECT_CLASSES = {"reversible", "restorable", "blind", "no_effect", "undo"}


def all_actions() -> set:
    return set(ACTION_SPECS)


def required_params(name: str) -> list:
    return list(ACTION_SPECS.get(name, {}).get("params", []))


def effect_class(name: str) -> str:
    return ACTION_SPECS.get(name, {}).get("effect", "")


def is_skill_safe(name: str) -> bool:
    return bool(ACTION_SPECS.get(name, {}).get("skill", False))


def catalog_text() -> str:
    """给提示词/文档用的动作清单（按名称排序，输出稳定可比对）。"""
    lines = ["【动作池】共 %d 个动作：" % len(ACTION_SPECS)]
    for name in sorted(ACTION_SPECS):
        spec = ACTION_SPECS[name]
        lines.append(f"- {name}：{spec['desc']}"
                     f"（必填 {', '.join(spec['params']) or '无'}；"
                     f"撤销 {spec['effect']}；技能 {'可' if spec['skill'] else '否'}）")
    return "\n".join(lines)


def validate() -> list:
    """把期望契约与真实实现比对，返回问题描述列表（空 = 全部一致）。

    延迟 import：让本模块在没有装 Qt / 文档依赖的环境里也能被导入。
    """
    problems = []

    from framework import action_parser, effect_journal, skill_store

    expected = all_actions()
    actual = set(action_parser.VALID_ACTIONS)
    for name in sorted(expected - actual):
        problems.append(f"动作池缺少 {name}（action_parser.VALID_ACTIONS）")
    for name in sorted(actual - expected):
        problems.append(f"注册表缺少 {name}（动作池里有，契约表里没有）")

    # 必填参数：只比对两边都存在的动作
    for name in sorted(expected & actual):
        want = set(required_params(name))
        got = set(action_parser.REQUIRED_PARAMS.get(name, []))
        if want != got:
            problems.append(
                f"{name} 必填参数不一致：契约 {sorted(want)} / "
                f"解析器 {sorted(got)}")

    # 撤销分类：unknown 必须为 0，且每个动作归类要与契约一致
    coverage = effect_journal.coverage(actual)
    if coverage["unknown"]:
        problems.append(
            f"有动作没被 effect_journal 归类：{sorted(coverage['unknown'])}")
    classified = {}
    for key in EFFECT_CLASSES:
        for name in coverage.get(key, []):
            classified[name] = key
    for name in sorted(expected & actual):
        want = effect_class(name)
        got = classified.get(name)
        if want not in EFFECT_CLASSES:
            problems.append(f"{name} 的 effect 取值非法：{want!r}")
        elif got != want:
            problems.append(f"{name} 撤销分类不一致：契约 {want} / 实际 {got}")

    # 技能白名单：一个动作能否进技能必须由契约决定
    want_safe = {n for n in expected if is_skill_safe(n)}
    got_safe = set(skill_store.SKILL_SAFE)
    if want_safe != got_safe:
        problems.append(
            f"技能白名单不一致：契约多 {sorted(want_safe - got_safe)} / "
            f"实现多 {sorted(got_safe - want_safe)}")
    for name in sorted(got_safe - actual):
        problems.append(f"技能白名单含动作池之外的动作：{name}")
    for name in sorted(got_safe & set(skill_store.SKILL_REFUSED)):
        problems.append(f"{name} 同时出现在 SKILL_SAFE 与 SKILL_REFUSED")

    return problems
