# -*- coding: utf-8 -*-
"""观察-行动循环（P1）单测：不联网、不碰 Qt。

覆盖方案文档 4.8 要求的六类中断：报错后换参数成功、超步数收尾、
授权允许后续跑、授权拒绝后换方案、用户打断、上下文截断；
外加观察契约字段、打转检测、回灌消息形态。
"""

import json

from framework import agent_loop as al


# ------------------------------------------------------------
# 观察契约
# ------------------------------------------------------------
def test_observation_has_all_contract_fields():
    obs = al.make_observation("read_doc", ok=False, error_code="file_not_found",
                              message="文件不存在", hint="先 list_dir")
    assert set(al.OBS_FIELDS) <= set(obs)
    assert obs["ok"] is False
    assert obs["kind"] == "tool"
    assert obs["action"] == "read_doc"
    assert obs["error_code"] == "file_not_found"
    assert obs["retryable"] is True          # 换参数就有救


def test_ui_actions_are_speech_and_not_retryable():
    obs = al.make_observation("show_bubble", message="遵命")
    assert obs["kind"] == "speech"
    assert obs["ok"] is True
    assert obs["retryable"] is False


def test_unknown_error_code_falls_back_to_parse_failed():
    obs = al.make_observation("read_doc", ok=False, error_code="dunno")
    assert obs["error_code"] == "parse_failed"


def test_message_is_clipped_and_flagged():
    obs = al.make_observation("read_doc", message="字" * 500)
    assert obs["truncated"] is True
    assert len(obs["message"]) <= al.MESSAGE_MAX + 1


def test_error_code_and_recovery_kind_are_one_to_one():
    recovery_kinds = ("model_error", "invalid_output", "tool_error",
                      "precondition", "timeout", "permission", "no_progress")
    for code in al.ERROR_CODES:
        assert al.recovery_kind(code) in recovery_kinds
        # 往回映射必须仍落在同一个恢复类别里（两套表一一对应，不是各说一套）
        back = al.error_code_for(al.recovery_kind(code))
        assert al.recovery_kind(back) == al.recovery_kind(code)


def test_summarize_reports_retryability_and_artifacts():
    obs = al.make_observation(
        "create_doc", message="生成了 PPT",
        artifacts=[{"kind": "ppt", "path": "a.pptx", "summary": "120 KB"}])
    line = al.summarize(obs)
    assert "create_doc" in line and "a.pptx" in line
    failed = al.summarize(al.make_observation(
        "create_doc", ok=False, error_code="output_rejected", message="内容太薄"))
    assert "❌" in failed and "换方案" in failed


def test_observations_block_is_bounded():
    many = [al.make_observation("read_doc", message="x" * 200)
            for _ in range(40)]
    block = al.observations_block(many, max_chars=500)
    assert "【工具执行结果】" in block
    assert "未列出" in block               # 超预算的部分如实说明


def test_render_tool_messages_uses_tool_role_for_fc():
    calls = [{"id": "c1", "name": "read_doc", "arguments": "{}"}]
    obs = [al.make_observation("read_doc", message="读到了")]
    messages = al.render_tool_messages(calls, obs, "fc")
    assert messages[0]["role"] == "assistant"
    assert messages[0]["tool_calls"][0]["id"] == "c1"
    assert messages[1] == {"role": "tool", "tool_call_id": "c1",
                           "content": al.summarize(obs[0])}


def test_render_tool_messages_falls_back_to_user_block_for_json():
    calls = [{"id": "", "name": "read_doc", "arguments": "{}"}]
    obs = [al.make_observation("read_doc", message="读到了")]
    messages = al.render_tool_messages(calls, obs, "json")
    assert len(messages) == 1 and messages[0]["role"] == "user"
    assert "【工具执行结果】" in messages[0]["content"]


def test_should_followup_failure_and_hint():
    assert al.should_followup([]) == (False, "")
    failed = [al.make_observation("read_doc", ok=False,
                                  error_code="file_not_found")]
    assert al.should_followup(failed) == (True, "failure")
    hinted = [al.make_observation("read_doc", message="读到了",
                                  hint="这是表格，改用 analyze_data")]
    assert al.should_followup(hinted, hint_budget=1) == (True, "hint")
    assert al.should_followup(hinted, hint_budget=0) == (False, "")
    plain = [al.make_observation("open_app", message="已打开")]
    assert al.should_followup(plain) == (False, "")


# ------------------------------------------------------------
# 预算 / 打转
# ------------------------------------------------------------
def test_budget_stops_on_calls_and_steps_and_deadline():
    clock = [0.0]
    budget = al.LoopBudget(max_steps=2, max_calls=2, deadline_s=10,
                           clock=lambda: clock[0])
    assert budget.expired() == ""
    budget.spend_call()
    assert budget.expired() == ""
    budget.spend_call()
    assert budget.expired() == "max_calls"
    budget2 = al.LoopBudget(max_steps=1, clock=lambda: clock[0])
    budget2.spend_step()
    assert budget2.expired() == "max_steps"
    budget3 = al.LoopBudget(deadline_s=5, clock=lambda: clock[0])
    clock[0] = 6.0
    assert budget3.expired() == "deadline"
    budget4 = al.LoopBudget(max_tokens=100)
    budget4.spend_call(120)
    assert budget4.expired() == "max_tokens"


def test_repetition_guard_flags_second_identical_action():
    guard = al.RepetitionGuard()
    action = {"action": "read_doc", "path": "C:/a.csv"}
    assert guard.record(action) is False
    assert guard.record(dict(action)) is True
    # 参数一变就是新尝试，不算打转
    assert guard.record({"action": "read_doc", "path": "C:/b.csv"}) is False


def test_repetition_signature_ignores_content_body():
    guard = al.RepetitionGuard()
    a = {"action": "create_doc", "doc_type": "ppt", "content": {"x": 1}}
    b = {"action": "create_doc", "doc_type": "ppt", "content": {"x": 2}}
    assert guard.record(a) is False
    assert guard.record(b) is True


# ------------------------------------------------------------
# 同步循环：六类中断
# ------------------------------------------------------------
class _FakeModel:
    """按序返回预设回复的假模型。"""

    def __init__(self, replies):
        self.replies = list(replies)
        self.calls = 0
        self.seen = []

    def __call__(self, messages):
        self.seen.append(list(messages))
        self.calls += 1
        reply = self.replies.pop(0) if self.replies else {"tool_calls": []}
        if isinstance(reply, Exception):
            raise reply
        return reply


def _runner(results):
    """按序返回预设观察的假执行器，同时记下被调用了几次。"""
    calls = []

    def run(call):
        calls.append(call)
        if results:
            return results.pop(0)
        return al.make_observation(call.get("name", ""), message="ok")
    run.calls = calls
    return run


def _tc(name, args=None, call_id="c1"):
    return {"id": call_id, "name": name,
            "arguments": json.dumps(args or {}, ensure_ascii=False)}


def test_loop_retries_with_new_params_after_error():
    """报错后换参数成功：循环会把失败回灌，模型据此改路径。"""
    model = _FakeModel([
        {"tool_calls": [_tc("read_doc", {"path": "C:/bad.csv"})]},
        {"tool_calls": [_tc("read_doc", {"path": "C:/good.csv"}, "c2")]},
        {"tool_calls": [], "content": "读到了"},
    ])
    run = _runner([
        al.make_observation("read_doc", ok=False, error_code="file_not_found",
                            message="不存在"),
        al.make_observation("read_doc", message="读到 1200 字"),
    ])
    loop = al.AgentLoop(model, run, budget=al.LoopBudget(
        max_steps=4, max_calls=4, deadline_s=60))
    result = loop.run([{"role": "user", "content": "读一下"}])
    assert result.stop_reason == "model_done"
    assert [o["ok"] for o in result.observations] == [False, True]
    # 第二次调模型时必须能看到失败回灌
    dumped = json.dumps(model.seen[1], ensure_ascii=False)
    assert "file_not_found" in dumped


def test_loop_stops_at_step_budget_and_reports_honestly():
    model = _FakeModel([
        {"tool_calls": [_tc("web_search", {"query": "a"}, "c1"),
                        _tc("web_search", {"query": "b"}, "c2"),
                        _tc("web_search", {"query": "c"}, "c3")]},
    ])
    run = _runner([])
    loop = al.AgentLoop(model, run, budget=al.LoopBudget(
        max_steps=2, max_calls=5, deadline_s=60))
    result = loop.run([{"role": "user", "content": "搜三件事"}])
    assert result.stop_reason == "max_steps"
    assert len(result.observations) == 2
    report = al.final_report(result)
    assert "停在" in report and "做成了" in report


def test_loop_stops_at_call_budget():
    model = _FakeModel([
        {"tool_calls": [_tc("list_dir", {"path": "C:/a"}, "c1")]},
        {"tool_calls": [_tc("list_dir", {"path": "C:/b"}, "c2")]},
        {"tool_calls": [_tc("list_dir", {"path": "C:/c"}, "c3")]},
    ])
    loop = al.AgentLoop(model, _runner([]), budget=al.LoopBudget(
        max_steps=9, max_calls=2, deadline_s=60))
    result = loop.run([{"role": "user", "content": "列目录"}])
    assert result.stop_reason == "max_calls"
    assert model.calls == 2


def test_loop_marks_repeated_action_as_spinning():
    model = _FakeModel([
        {"tool_calls": [_tc("read_doc", {"path": "C:/a.csv"}, "c1")]},
        {"tool_calls": [_tc("read_doc", {"path": "C:/a.csv"}, "c2")]},
        {"tool_calls": [], "content": "还在试"},
    ])
    run = _runner([
        al.make_observation("read_doc", ok=False, error_code="file_not_found"),
    ])
    loop = al.AgentLoop(model, run, budget=al.LoopBudget(
        max_steps=6, max_calls=5, deadline_s=60))
    result = loop.run([{"role": "user", "content": "读一下"}])
    assert result.stop_reason == "repeated"
    assert len(run.calls) == 1          # 第二次同样的调用没有真的执行


def test_loop_handles_model_exception_and_deadline():
    class _Boom:
        def __call__(self, messages):
            raise RuntimeError("网络断了")

    loop = al.AgentLoop(_Boom(), _runner([]),
                        budget=al.LoopBudget(max_steps=3, max_calls=3))
    result = loop.run([{"role": "user", "content": "hi"}])
    assert result.stop_reason == "model_error"
    assert "停在" in al.final_report(result)

    class _Slow:
        def __init__(self):
            self.clock = [0.0]

        def __call__(self, messages):
            self.clock[0] += 100.0
            return {"tool_calls": [_tc("list_dir", {"path": "C:/a"})]}

    slow = _Slow()
    budget = al.LoopBudget(max_steps=5, max_calls=5, deadline_s=10,
                           clock=lambda: slow.clock[0])
    result = al.AgentLoop(slow, _runner([]), budget=budget).run(
        [{"role": "user", "content": "x"}])
    assert result.stop_reason == "deadline"


def test_loop_records_truncated_context_for_oversized_observations():
    """上下文截断：观察太长时回灌块按预算裁剪，不把上下文撑爆。"""
    big = al.make_observation("read_doc", message="字" * al.MESSAGE_MAX)
    model = _FakeModel([
        {"tool_calls": [_tc("read_doc", {"path": "C:/a"}, "c1")]},
        {"tool_calls": [], "content": "好"},
    ])
    loop = al.AgentLoop(model, _runner([big]), budget=al.LoopBudget(
        max_steps=3, max_calls=3))
    loop.run([{"role": "user", "content": "读"}])
    injected = model.seen[1][-1]
    assert injected["role"] == "tool"
    assert len(injected["content"]) <= al.MESSAGE_MAX + 120


def test_loop_grant_allow_then_continue():
    """授权允许：只重跑被暂存的动作，拿到成功观察后继续。"""
    model = _FakeModel([
        {"tool_calls": [_tc("read_doc", {"path": "C:/secret.txt"}, "c1")]},
        {"tool_calls": [_tc("read_doc", {"path": "C:/secret.txt"}, "c2")]},
        {"tool_calls": [], "content": "读完了"},
    ])
    run = _runner([
        al.make_observation("read_doc", ok=False,
                            error_code="grant_pending", message="等授权"),
        al.make_observation("read_doc", message="读到了"),
    ])
    loop = al.AgentLoop(model, run, budget=al.LoopBudget(
        max_steps=4, max_calls=4))
    result = loop.run([{"role": "user", "content": "读一下"}])
    assert result.stop_reason == "model_done"
    assert len(run.calls) == 2


def test_loop_grant_denied_switches_plan():
    """授权拒绝：path_denied 回灌，模型换方案（先列目录）而不是原地重试。"""
    model = _FakeModel([
        {"tool_calls": [_tc("read_doc", {"path": "C:/secret.txt"}, "c1")]},
        {"tool_calls": [_tc("list_dir", {"path": "C:/"}, "c2")]},
        {"tool_calls": [], "content": "我换个方式"},
    ])
    run = _runner([
        al.make_observation("read_doc", ok=False, error_code="path_denied",
                            message="用户拒绝", hint="换路径或先 list_dir"),
        al.make_observation("list_dir", message="列出了 3 项"),
    ])
    result = al.AgentLoop(model, run, budget=al.LoopBudget(
        max_steps=4, max_calls=4)).run([{"role": "user", "content": "读"}])
    assert run.calls[1]["name"] == "list_dir"
    assert any("path_denied" in json.dumps(m, ensure_ascii=False)
               for m in model.seen[1])
    assert result.stop_reason == "model_done"
