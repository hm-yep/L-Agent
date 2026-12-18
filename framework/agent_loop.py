# -*- coding: utf-8 -*-
"""观察-行动循环（P1）：把工具执行结果回灌给模型，让它看着结果改方案。

为什么要这一层
--------------
改造之前，模型是「一次性 JSON 生成器」：一轮里定完全部动作，中途报错、
文件不存在、路径被拒，结果都只落在气泡和日志里，模型自己看不到，下一轮
还是照着原来的想象继续编。聪明程度被这个用法封顶了。

本模块只管循环里**确定性的那部分**，不碰 Qt、不碰网络：

  * 观察契约：`make_observation()` 产出 11 个字段，字段表只有这一份；
  * 回灌文本：`observations_block()` / `render_tool_messages()`；
  * 预算：步数、模型调用数、墙钟、token，任一超限都给出**明确的停因**；
  * 打转检测：同一动作 + 同一参数连续出现，比现有重规划预算更硬；
  * 如实收尾：`final_report()` 只说做成了什么、停在哪、为什么。

模型调用（`call_model`）与动作执行（`run_action`）由调用方注入：
单测里可以塞假模型按序返回 tool_calls，桌面主链路里由 core.py 驱动。
"""

import time

# 观察契约的字段（单一出处）：改这里就等于改契约，测试会盯着。
OBS_FIELDS = ("ok", "kind", "action", "error_code", "message", "retryable",
              "hint", "affected", "artifacts", "truncated")

# 失败码枚举（不是复用 recovery 的策略表，两者用 ERROR_TO_RECOVERY 映射）
ERROR_CODES = (
    "file_not_found",    # 路径不存在
    "path_denied",       # 授权被拒 / 路径不在允许范围
    "format_unsupported",  # 格式不支持（读不了、生成不了）
    "parse_failed",      # 解析失败（文件坏了、JSON 残缺、表格算不出）
    "invalid_params",    # 参数非法（缺参、类型错、越界）
    "network",           # 网络异常
    "rate_limited",      # 限流 / 额度不足
    "timeout",           # 超时
    "grant_pending",     # 等用户授权
    "skipped_by_rule",   # 被偏好 / 学到的规则跳过
    "output_rejected",   # 产出不合格（质量门 / 验证器打回）
)

# 观察码 ↔ 恢复策略类别：recovery.decide() 吃的是右边这套 kind。
ERROR_TO_RECOVERY = {
    "file_not_found": "precondition",
    "path_denied": "permission",
    "format_unsupported": "precondition",
    "parse_failed": "tool_error",
    "invalid_params": "invalid_output",
    "network": "model_error",
    "rate_limited": "model_error",
    "timeout": "timeout",
    "grant_pending": "permission",
    "skipped_by_rule": "no_progress",
    "output_rejected": "tool_error",
}

_RECOVERY_TO_ERROR = {v: k for k, v in ERROR_TO_RECOVERY.items()}

# 这些失败换参数/换路径就有救，值得让模型再试一次
RETRYABLE_CODES = frozenset({
    "file_not_found", "path_denied", "format_unsupported", "invalid_params",
    "network", "rate_limited", "timeout",
})

# 说话/表演类动作：算「观察」但不计入工具步数
SPEECH_ACTIONS = frozenset({
    "show_bubble", "think", "idle", "jump", "move_to", "show_card"})

MESSAGE_MAX = 300

# 停因 → 给用户看的如实说明
STOP_TEXT = {
    "model_done": "模型给出了最终答复",
    "max_steps": "工具步数到上限",
    "max_calls": "模型调用次数到上限",
    "deadline": "单轮耗时到上限",
    "max_tokens": "单轮 token 到上限",
    "repeated": "同一动作同一参数反复重试（原地打转）",
    "cancelled": "用户取消",
    "interrupted": "用户插话，本轮先收尾",
    "model_error": "模型请求失败",
    "grant_pending": "等用户授权",
    "no_action": "模型没给动作",
}

# 打转判定时忽略的字段：正文/样式/内容结构不算「参数相同」的依据，
# 它们动辄上千字，参与签名只会让每条都不一样，检测不到原地打转。
_SIGNATURE_SKIP = frozenset({"content", "style", "design", "text", "question"})


def _clip(text, limit=MESSAGE_MAX) -> tuple:
    """截断到 limit，返回 (文本, 是否被截断)。"""
    s = str(text or "").strip()
    if len(s) <= limit:
        return s, False
    return s[:limit].rstrip() + "…", True


def redact_paths(text: str) -> str:
    """把用户目录前缀换成 ~：观察里保留文件名，但不把整条绝对路径写进上下文。"""
    s = str(text or "")
    try:
        import os
        home = os.path.expanduser("~")
        if home and home not in ("~", "/", "\\"):
            for variant in {home, home.replace("\\", "/"), home.replace("/", "\\")}:
                s = s.replace(variant, "~")
    except Exception:              # noqa: BLE001 脱敏失败不影响主流程
        pass
    return s


def error_code_for(kind: str, default: str = "invalid_params") -> str:
    """recovery 的失败类别 → 观察码（保持两套表一一对应）。"""
    return _RECOVERY_TO_ERROR.get(str(kind or ""), default)


def recovery_kind(error_code: str) -> str:
    """观察码 → recovery.decide() 认的失败类别。"""
    return ERROR_TO_RECOVERY.get(str(error_code or ""), "tool_error")


def make_observation(action: str, ok: bool = True, kind: str = "tool",
                     error_code: str = "", message: str = "",
                     retryable=None, hint: str = "", affected=None,
                     artifacts=None) -> dict:
    """按契约造一条观察：字段齐全、长度受控、路径脱敏。"""
    name = str(action or "")
    if kind not in ("tool", "speech", "system") \
            or (kind == "tool" and name in SPEECH_ACTIONS):
        kind = "speech" if name in SPEECH_ACTIONS else "tool"
    code = str(error_code or "")
    if not ok and code not in ERROR_CODES:
        code = "parse_failed"
    text, truncated = _clip(redact_paths(message))
    if retryable is None:
        retryable = (not ok) and code in RETRYABLE_CODES
    return {
        "ok": bool(ok),
        "kind": kind,
        "action": name,
        "error_code": "" if ok else code,
        "message": text,
        "retryable": bool(retryable),
        "hint": _clip(hint, 160)[0],
        "affected": [str(x) for x in (affected or [])][:8],
        "artifacts": [x for x in (artifacts or []) if isinstance(x, dict)][:8],
        "truncated": bool(truncated),
    }


def normalize_observation(obs: dict) -> dict:
    """把外部传进来的观察补齐成契约形状（缺字段就填默认值）。"""
    src = obs if isinstance(obs, dict) else {}
    return make_observation(
        src.get("action", ""),
        ok=bool(src.get("ok", True)),
        kind=src.get("kind", "tool"),
        error_code=src.get("error_code", ""),
        message=src.get("message", ""),
        retryable=src.get("retryable", None),
        hint=src.get("hint", ""),
        affected=src.get("affected") or [],
        artifacts=src.get("artifacts") or [])


def summarize(obs: dict) -> str:
    """一条观察压成一行（回灌给模型 / 写日志都用这个口径）。"""
    obs = normalize_observation(obs)
    mark = "✅" if obs["ok"] else "❌"
    line = "%s %s" % (mark, obs["action"] or "未知动作")
    if obs["ok"]:
        if obs["message"]:
            line += "：%s" % obs["message"]
    else:
        line += " [%s]" % (obs["error_code"] or "parse_failed")
        if obs["message"]:
            line += "：%s" % obs["message"]
        line += "（可换参数重试）" if obs["retryable"] else "（换方案，别重试）"
    if obs["hint"]:
        line += "；建议：%s" % obs["hint"]
    if obs["artifacts"]:
        names = []
        for item in obs["artifacts"]:
            label = item.get("name") or item.get("path") or item.get("kind") or ""
            extra = item.get("summary") or ""
            names.append(("%s（%s）" % (label, extra)) if extra else str(label))
        line += "；产物：%s" % "、".join(n for n in names if n)
    if obs["truncated"]:
        line += "…"
    return line


def observations_block(observations, max_chars=None) -> str:
    """把本轮全部观察拼成回灌块；超出预算就从最老的开始丢。"""
    from framework import config
    budget = int(max_chars or getattr(config, "AGENT_LOOP_OBS_TOTAL", 2400))
    lines = [summarize(obs) for obs in (observations or [])]
    lines = [ln for ln in lines if ln]
    if not lines:
        return ""
    kept, used = [], 0
    for line in reversed(lines):
        if kept and used + len(line) + 1 > budget:
            break
        kept.append(line)
        used += len(line) + 1
    kept.reverse()
    dropped = len(lines) - len(kept)
    head = ("【工具执行结果】以下是上一轮工具的真实结果（不是猜测，"
            "请据此决定下一步；做完了就用 show_bubble 汇报，没做成要如实说明）：")
    body = "\n".join("- " + line for line in kept)
    if dropped:
        body += "\n- （另有 %d 条较早结果未列出，已超出上下文预算）" % dropped
    return head + "\n" + body


def render_tool_messages(calls, observations, protocol: str = "fc") -> list:
    """把观察还原成「下一轮该看到的消息」。

    - fc 且拿得到原始 tool_calls：按 OpenAI 契约回 assistant(tool_calls) +
      tool(tool_call_id)；这是原生循环的形态；
    - 其它情况（JSON 协议 / 网关不认 tools）：退回一条 user 角色的观察块，
      两种协议共用同一份契约文本，行为不会分叉。
    """
    calls = list(calls or [])
    block = observations_block(observations)
    if not block:
        return []
    if protocol == "fc" and calls and all(c.get("id") for c in calls):
        raw = [{"id": c["id"], "type": "function",
                "function": {"name": c.get("name", ""),
                             "arguments": c.get("arguments", "{}")}}
               for c in calls]
        messages = [{"role": "assistant", "content": "", "tool_calls": raw}]
        for index, call in enumerate(calls):
            obs = observations[index] if index < len(observations) else {}
            messages.append({"role": "tool", "tool_call_id": call["id"],
                             "content": summarize(obs)})
        return messages
    return [{"role": "user", "content": block}]


# ------------------------------------------------------------
# 预算与打转检测
# ------------------------------------------------------------
class LoopBudget:
    """一轮循环的硬预算：步数 / 模型调用 / 墙钟 / token。"""

    def __init__(self, max_steps=6, max_calls=3, deadline_s=90,
                 max_tokens=0, clock=None, started_at=None):
        self.max_steps = max(1, int(max_steps))
        self.max_calls = max(1, int(max_calls))
        self.deadline_s = max(1, int(deadline_s))
        self.max_tokens = max(0, int(max_tokens or 0))
        self._clock = clock or time.monotonic
        self.started_at = self._clock() if started_at is None else started_at
        self.steps = 0
        self.calls = 0
        self.tokens = 0
        self.reason = ""

    @classmethod
    def from_config(cls, clock=None):
        from framework import config
        return cls(
            max_steps=getattr(config, "AGENT_LOOP_MAX_STEPS", 6),
            max_calls=getattr(config, "AGENT_LOOP_MAX_CALLS", 3),
            deadline_s=getattr(config, "AGENT_LOOP_DEADLINE_S", 90),
            max_tokens=getattr(config, "AGENT_LOOP_MAX_TOKENS", 0),
            clock=clock)

    def elapsed(self) -> float:
        return max(0.0, self._clock() - self.started_at)

    def expired(self) -> str:
        """到顶就返回停因（空串 = 还能继续）。"""
        if self.reason:
            return self.reason
        if self.calls >= self.max_calls:
            return "max_calls"
        if self.steps >= self.max_steps:
            return "max_steps"
        if self.max_tokens and self.tokens >= self.max_tokens:
            return "max_tokens"
        if self.elapsed() >= self.deadline_s:
            return "deadline"
        return ""

    def can_continue(self) -> bool:
        return not self.expired()

    def spend_call(self, tokens: int = 0):
        self.calls += 1
        self.tokens += max(0, int(tokens or 0))

    def spend_step(self):
        self.steps += 1

    def stop(self, reason: str):
        if not self.reason:
            self.reason = str(reason or "model_done")


class RepetitionGuard:
    """同一动作 + 同一参数连续两次 → 原地打转，立刻收尾。

    比「重规划次数」更硬：重规划预算管的是「步骤推不动」，这里管的是
    「同一件事反复试」。两次相同的调用不可能是进展，第三次必然是浪费。
    """

    def __init__(self, limit: int = 2):
        self.limit = max(2, int(limit))
        self._last = None
        self._run = 0

    @staticmethod
    def signature(action: dict) -> tuple:
        action = action if isinstance(action, dict) else {}
        name = str(action.get("action") or "")
        params = []
        for key in sorted(action):
            if key == "action" or key in _SIGNATURE_SKIP:
                continue
            value = action.get(key)
            if isinstance(value, (dict, list)):
                value = json_dumps(value)
            params.append("%s=%s" % (key, value))
        return (name, tuple(params))

    def record(self, action) -> bool:
        """记一次调用；返回 True 表示「已经原地打转」。"""
        sig = self.signature(action)
        if sig == self._last:
            self._run += 1
        else:
            self._last, self._run = sig, 1
        return self._run >= self.limit


def json_dumps(value) -> str:
    """稳定序列化（签名用，不落盘）。"""
    import json
    try:
        return json.dumps(value, sort_keys=True, ensure_ascii=False,
                          separators=(",", ":"), default=str)
    except (TypeError, ValueError):
        return str(value)


# ------------------------------------------------------------
# 同步循环（单测与工具链用；桌面主链路用同一套契约事件驱动）
# ------------------------------------------------------------
class LoopResult:
    """一次循环的结局：做了哪些动作、看到了什么、为什么停。"""

    def __init__(self, stop_reason, observations=None, actions=None,
                 calls=0, steps=0, tokens=0, content="", elapsed=0.0):
        self.stop_reason = stop_reason
        self.observations = list(observations or [])
        self.actions = list(actions or [])
        self.calls = int(calls)
        self.steps = int(steps)
        self.tokens = int(tokens)
        self.content = str(content or "")
        self.elapsed = float(elapsed)

    def stop_text(self) -> str:
        return STOP_TEXT.get(self.stop_reason, self.stop_reason or "")

    def done_actions(self) -> list:
        return [o["action"] for o in self.observations
                if o.get("ok") and o.get("kind") == "tool"]

    def failed(self) -> list:
        return [o for o in self.observations if not o.get("ok")]


def final_report(result: LoopResult) -> str:
    """如实汇报：做成了什么、卡在哪、为什么（不假装完成）。"""
    done = result.done_actions()
    failed = result.failed()
    parts = []
    if done:
        parts.append("做成了：" + "、".join(dict.fromkeys(done)))
    if failed:
        parts.append("没做成：" + "、".join(
            dict.fromkeys("%s（%s）" % (o["action"], o["error_code"])
                          for o in failed)))
    if result.stop_reason != "model_done":
        reason = STOP_TEXT.get(result.stop_reason, result.stop_reason)
        parts.append("停在「%s」：%s" % (reason, reason_detail(result)))
    return "；".join(parts) if parts else "这一轮没有可汇报的结果"


def reason_detail(result: LoopResult) -> str:
    """停因的补充说明：把数字说清楚，用户才知道是不是该调大预算。"""
    mapping = {
        "max_steps": "%d 步工具动作已用完" % result.steps,
        "max_calls": "%d 次模型调用已用完" % result.calls,
        "deadline": "耗时 %.1f 秒" % result.elapsed,
        "max_tokens": "累计 %d token" % result.tokens,
        "repeated": "同一动作同一参数反复出现",
        "cancelled": "用户点了停止",
        "interrupted": "用户发了新指令",
        "model_error": "模型请求没有成功",
        "grant_pending": "还等你点头授权",
        "no_action": "模型这一轮没给动作",
        "model_done": "模型给出了最终答复",
    }
    return mapping.get(result.stop_reason, "")


class AgentLoop:
    """注入式同步循环：call_model 出工具调用，run_action 出观察。

    调用方约定（纯数据，不依赖任何框架对象）：
      * call_model(messages) -> {"tool_calls": [{"id","name","arguments"}],
                                 "content": str, "tokens": int}
      * run_action(action_or_call) -> observation dict（11 字段）
    """

    def __init__(self, call_model, run_action, budget=None, guard=None,
                 protocol="fc", on_event=None):
        self._call_model = call_model
        self._run_action = run_action
        self.budget = budget or LoopBudget.from_config()
        self.guard = guard or RepetitionGuard()
        self.protocol = protocol
        self._on_event = on_event or (lambda *_a, **_k: None)

    def run(self, messages, max_steps=None) -> LoopResult:
        messages = list(messages or [])
        limit = int(max_steps or self.budget.max_steps)
        observations, actions = [], []
        content = ""
        while True:
            reason = self.budget.expired()
            if reason:
                break
            try:
                reply = self._call_model(messages) or {}
            except Exception as e:        # noqa: BLE001 模型异常=如实收尾
                self._on_event("model_error", error=str(e))
                self.budget.stop("model_error")
                break
            self.budget.spend_call(reply.get("tokens") or 0)
            calls = reply.get("tool_calls") or []
            content = str(reply.get("content") or "")
            if not calls:
                self.budget.stop("model_done")
                break
            messages.append({"role": "assistant", "content": content})
            round_obs, round_calls = [], []
            for call in calls:
                if self.budget.steps >= min(limit, self.budget.max_steps):
                    self.budget.stop("max_steps")
                    break
                action = _call_to_action(call)
                spinning = self.guard.record(action)
                # 刚拿到授权的情况例外：世界状态变了，同样的动作值得再试一次
                if spinning and observations \
                        and observations[-1].get("error_code") == "grant_pending":
                    spinning = False
                if spinning:
                    # 原地打转：不再调工具，也不浪费模型调用
                    self.budget.stop("repeated")
                    round_obs.append(make_observation(
                        action.get("action", ""), ok=False,
                        error_code="invalid_params",
                        message="同样的动作和参数刚刚已经试过一次",
                        retryable=False,
                        hint="换个做法：换路径、先 list_dir 确认，或如实说明做不到"))
                    break
                self.budget.spend_step()
                obs = normalize_observation(self._run_action(call))
                round_obs.append(obs)
                round_calls.append(call)
                actions.append(action)
                observations.append(obs)
                self._on_event("observation", observation=obs)
                if self.budget.expired():
                    break
            if round_obs:
                messages.extend(
                    render_tool_messages(round_calls, round_obs, self.protocol))
            if self.budget.expired():
                break
        if not self.budget.reason:
            # expired() 会按计数给出真实停因（步数/调用/token/墙钟），
            # 直接写 model_done 会把「预算用尽」谎报成「模型答完了」。
            self.budget.stop(self.budget.expired() or "model_done")
        return LoopResult(self.budget.reason, observations, actions,
                          calls=self.budget.calls, steps=self.budget.steps,
                          tokens=self.budget.tokens, content=content,
                          elapsed=self.budget.elapsed())


def _call_to_action(call) -> dict:
    """把工具调用压成动作字典（与 JSON 协议同一形状）。"""
    import json
    if isinstance(call, dict) and call.get("action"):
        return dict(call)
    name = str((call or {}).get("name") or "")
    args = (call or {}).get("arguments")
    if isinstance(args, str):
        try:
            args = json.loads(args or "{}")
        except (json.JSONDecodeError, ValueError):
            args = {}
    action = {"action": name}
    if isinstance(args, dict):
        action.update(args)
    return action


def should_followup(observations, hint_budget: int = 1) -> tuple:
    """一轮动作跑完，还要不要再问模型一次？

    :return: (要不要, 原因)。原因只有三种：
        failure  —— 有工具失败了，必须让模型看到原因再决定
        hint     —— 成功了但观察里带了明确的下一步建议（如「这是表格，用 analyze_data」）
        ""       —— 不需要，本轮就该结束
    """
    obs = [normalize_observation(o) for o in (observations or [])]
    tools = [o for o in obs if o["kind"] == "tool"]
    if any(not o["ok"] for o in tools):
        return True, "failure"
    if hint_budget > 0 and any(o["ok"] and o["hint"] for o in tools):
        return True, "hint"
    return False, ""
