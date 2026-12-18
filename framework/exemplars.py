# -*- coding: utf-8 -*-
"""成功案例 few-shot（P2）：把真实跑通的多步轨迹当范例注入提示词。

只收**真实模型跑出来**的多步成功轨迹：用户原话（脱敏）+ 工具调用序列 +
一句结果。为什么值得做：模型看一遍「同样的话，别人是怎么把工具排成序列
的」，比读十行抽象规则更容易照着做。

硬约束（都写在代码里，不靠自觉）：
  * 只收云端真实模型跑通的轮次（mock/离线规则不算，那学的是规则表）；
  * 至少 2 个工具动作才算「多步」，少于 2 步不叫经验；
  * 路径一律只留 basename，正文（content/text）一律不存；
  * 条数上限，按最近使用排序，选的时候按与用户这句话的重合度挑 1~2 条。

零 Qt、零网络：只读写一个 JSON 文件。
"""

import json
import os
import re
import threading

from framework.utils import text_terms

FILE_NAME = "exemplars.json"
MAX_ITEMS = 40            # 最多存几条
MAX_STEPS = 8             # 单条轨迹最多记几步
MAX_TEXT = 120            # 用户原话最多留多长
_KEEP_PARAMS = ("app", "doc_type", "query", "path", "chart", "anchor", "skill",
                "name", "text", "instruction", "fact")
_SPEECH = frozenset({"show_bubble", "think", "idle", "jump", "move_to",
                     "show_card"})

_LOCK = threading.RLock()


def _path(explicit: str = None) -> str:
    if explicit:
        return str(explicit)
    from framework.utils import app_data_dir
    return os.path.join(app_data_dir(), FILE_NAME)


def _basename(value: str) -> str:
    return str(value or "").replace("\\", "/").rstrip("/").split("/")[-1][:60]


def _clean_text(value: str, limit: int = MAX_TEXT) -> str:
    s = re.sub(r"\s+", " ", str(value or "")).strip()
    # 附件拼出来的路径不出现在范例里：只留文件名
    s = re.sub(r"[\"「]([A-Za-z]:[\\/]|[^\"」]{2,}[\\/])[^\"」]+[\"」]",
               lambda m: "「%s…」" % _basename(m.group(0)), s)
    return s[:limit]


def summarize_step(action: dict) -> dict:
    """把一步动作压成「动作名 + 关键参数」，正文与样式不进范例。"""
    action = action if isinstance(action, dict) else {}
    name = str(action.get("action") or "")
    params = {}
    for key in _KEEP_PARAMS:
        value = action.get(key)
        if not value or key not in action:
            continue
        if key in ("path",):
            params[key] = _basename(value)
        elif key in ("text", "instruction", "fact"):
            params[key] = _clean_text(value, 80)
        elif isinstance(value, (str, int, float)):
            params[key] = value
    return {"action": name, "params": params}


def load(path: str = None) -> list:
    """读全部范例（坏文件当空，绝不让它拖垮对话）。"""
    try:
        with open(_path(path), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return []
    items = data.get("items") if isinstance(data, dict) else None
    return [x for x in (items or []) if isinstance(x, dict)]


def save(items: list, path: str = None) -> bool:
    """原子写；失败只返回 False（范例是锦上添花）。"""
    payload = {"schema": 1, "items": list(items)[-MAX_ITEMS:]}
    target = _path(path)
    tmp = target + ".tmp"
    try:
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        from framework.utils import safe_replace
        safe_replace(tmp, target)
        return True
    except OSError:
        return False


def record(user_text: str, actions: list, provider: str = "",
           path: str = None) -> dict:
    """记一条真实多步成功轨迹；不合条件返回 {}（调用方据此判断记没记）。"""
    if str(provider or "") != "cloud":
        return {}                    # 只收真实云端模型跑出来的
    steps = [summarize_step(a) for a in (actions or [])
             if isinstance(a, dict) and a.get("action") not in _SPEECH]
    if len(steps) < 2:
        return {}
    # 同一种动作重复出现的轨迹不能当范例：模型会照着学「干两次」。
    # 实测一条 analyze_data ×2 的旧轨迹把模型带成「一次任务调两次分析」，
    # 第二次必然撞上原地打转，整轮白跑。
    if len({s.get("action") for s in steps}) != len(steps):
        return {}
    item = {"text": _clean_text(user_text), "steps": steps[:MAX_STEPS],
            "ts": 0.0}
    with _LOCK:
        items = [x for x in load(path) if x.get("text") != item["text"]]
        import time
        item["ts"] = round(time.time(), 3)
        items.append(item)
        save(items, path)
    return item


def score(item: dict, query: str) -> float:
    """重合度打分：与 select_relevant_facts 同一套字符二元组口径。"""
    q = set(text_terms(query))
    if not q:
        return 0.0
    text = str(item.get("text") or "")
    steps = " ".join(str(s.get("action") or "") for s in item.get("steps") or [])
    return len(q & set(text_terms(text))) * 1.0 + len(q & set(text_terms(steps))) * 0.5


def select(query: str, limit: int = None, path: str = None) -> list:
    """按与用户这句话的重合度挑几条范例；一条都不沾边就不给。"""
    from framework import config
    cap = int(limit if limit is not None
              else getattr(config, "EXEMPLARS_MAX", 2))
    items = load(path)
    scored = [(score(x, query), x) for x in items]
    scored = [pair for pair in scored if pair[0] > 0]
    scored.sort(key=lambda pair: -pair[0])
    return [x for _s, x in scored[:max(0, cap)]]


def render(items: list) -> str:
    """把范例渲染成可读文本（进【成功案例】块）。"""
    lines = []
    for index, item in enumerate(items or [], 1):
        steps = []
        for step in item.get("steps") or []:
            params = step.get("params") or {}
            args = "，".join("%s=%s" % (k, v) for k, v in params.items())
            steps.append("%s(%s)" % (step.get("action"), args) if args
                         else str(step.get("action")))
        if not steps:
            continue
        lines.append("%d. 用户说「%s」→ %s"
                     % (index, item.get("text") or "", " → ".join(steps)))
    return "\n".join(lines)


def as_prompt(query: str, path: str = None) -> str:
    """给 AIWorker 用的入口：选 + 渲染，一步到位。"""
    return render(select(query, path=path))
