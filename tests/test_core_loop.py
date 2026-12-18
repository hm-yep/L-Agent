# -*- coding: utf-8 -*-
"""主链路接线单测（P1）：观察层与循环驱动必须真的接进 core.py。

这些用例的意义：`framework/agent_loop.py` 自己的单测只证明「状态机是对的」，
但方案文档点名过「模块有了却没接线」是常见坑。这里直接对着 Framework 实例
验证：预算建了、观察有 11 字段、打转会丢动作、插话会排队、停因会说出来。
"""

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest                                    # noqa: E402
from PyQt5.QtWidgets import QApplication         # noqa: E402

from framework import agent_loop, config         # noqa: E402
from framework import core                        # noqa: E402
from framework.core import Framework             # noqa: E402

_APP = None                  # 模块级：见 fw fixture 里的说明


@pytest.fixture
def fw():
    # 留住 QApplication 的引用：不赋值的话新建的 app 会被立刻 GC，
    # 之后所有 QObject（含 Framework 单例）跟着被删。
    global _APP
    _APP = QApplication.instance() or QApplication([])
    f = Framework.instance()
    f.tasks.todos = []
    f.tasks.reminders = []
    f.tasks.deliveries = []
    f._interrupted_text = ""
    yield f
    f._obs = None
    f._busy = False
    f._interrupted_text = ""
    f._last_undo = None
    f._undo_history = []
    f._world_before = None
    f._turn_actions = []


def test_begin_turn_builds_loop_budget(fw, monkeypatch):
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("打开微信")
    assert isinstance(fw._loop_budget, agent_loop.LoopBudget)
    assert fw._loop_budget.calls == 1        # 首次请求也计入调用预算
    assert fw._turn_observations == [] and fw._loop_messages == []
    assert fw._loop_guard is not None


def test_observation_contract_is_filled_by_core(fw, monkeypatch):
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("读一下这份表")
    fw._begin_observation({"action": "read_doc", "path": "C:/a/销售.xlsx"})
    fw.show_bubble("读完了")
    fw._close_observation()
    assert len(fw._turn_observations) == 1
    obs = fw._turn_observations[0]
    assert set(agent_loop.OBS_FIELDS) <= set(obs)
    assert obs["ok"] is True and obs["kind"] == "tool"
    assert obs["message"] == "读完了"


def test_failure_note_becomes_error_code(fw, monkeypatch):
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("读一下")
    fw._begin_observation({"action": "read_doc", "path": "C:/没这个.docx"})
    fw._note_plan_failure("文件不存在", kind="precondition",
                          error_code="file_not_found")
    fw._close_observation()
    obs = fw._turn_observations[0]
    assert obs["ok"] is False
    assert obs["error_code"] == "file_not_found"
    assert obs["retryable"] is True
    assert "list_dir" in obs["hint"]


def test_speech_actions_are_marked_as_speech(fw, monkeypatch):
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("打个招呼")
    fw._begin_observation({"action": "show_bubble", "text": "你好"})
    fw._close_observation()
    assert fw._turn_observations[0]["kind"] == "speech"


def test_repeated_action_is_dropped_and_reported(fw, monkeypatch):
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("读一下")
    action = [{"action": "read_doc", "path": "C:/a.csv"}]
    assert fw._drop_repeated_actions(list(action)) == action
    assert fw._drop_repeated_actions(list(action)) == []
    assert fw._loop_stop_reason == "repeated"


def test_loop_does_not_continue_while_waiting_for_grant(fw, monkeypatch):
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("读一下")
    fw._current_user_text = "读一下"
    fw._turn_observations = [agent_loop.make_observation(
        "read_doc", ok=False, error_code="path_denied")]
    fw._grant_queues = {"gid": [{"action": "read_doc"}]}
    try:
        assert fw._agent_loop_try_continue() is False
        assert fw._loop_stop_reason == "grant_pending"
    finally:
        fw._grant_queues = {}


def test_loop_does_not_continue_when_disabled(fw, monkeypatch):
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", False)
    fw._begin_turn("读一下")
    fw._current_user_text = "读一下"
    fw._turn_observations = [agent_loop.make_observation(
        "read_doc", ok=False, error_code="file_not_found")]
    assert fw._agent_loop_try_continue() is False


def test_loop_does_not_continue_inside_plan(fw, monkeypatch):
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("做个调研报告")
    fw._current_user_text = "做个调研报告"
    fw._turn_observations = [agent_loop.make_observation(
        "read_doc", ok=False, error_code="file_not_found")]
    fw._plan = object()
    try:
        assert fw._agent_loop_try_continue() is False
    finally:
        fw._plan = None


def test_stop_notice_tells_the_truth(fw, monkeypatch):
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("读一下")
    fw._loop_stop_reason = "max_steps"
    text = fw._loop_stop_notice()
    assert "工具步数到上限" in text and "没有假装做成" in text
    fw._loop_stop_reason = "model_done"
    assert fw._loop_stop_notice() == ""


def test_interrupt_is_queued_and_replayed(fw, monkeypatch):
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("做份 PPT")
    fw._busy = True
    fired = []
    monkeypatch.setattr("framework.core.QTimer.singleShot",
                        lambda ms, fn: fired.append(fn))
    fw._queue_interrupt("先别做，帮我查天气")
    assert fw._interrupted_text == "先别做，帮我查天气"
    assert fw._loop_stop_reason == "interrupted"
    fw._busy = False
    fw._run_interrupted_text()
    assert fired, "安全点必须真的把插话排进下一轮"
    assert fw._interrupted_text == ""


def test_pending_grant_observation_is_discarded(fw, monkeypatch):
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("读一下")
    fw._begin_observation({"action": "read_doc", "path": "C:/a.csv"})
    fw._obs["pending_grant"] = True
    fw._close_observation()
    assert fw._turn_observations == []      # 没有结论的动作不写观察


def test_observation_message_uses_real_result_not_opening_bubble(fw, monkeypatch):
    """真 BUG：analyze_data 的结论写在 _reply_parts 里，气泡只有一句「遵命，这就
    分析」。回灌时若只取气泡，模型会以为没真分析，于是又调一次同一个动作（实测
    原地打转）。观察摘要必须取真实结果。
    """
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("分析这份表")
    fw._begin_observation({"action": "analyze_data", "path": "C:/a.csv"})
    fw.show_bubble("遵命，这就分析。")
    fw._reply_parts.append("数据规模：50 行 × 7 列；index 合计 128447；图表已生成")
    fw._close_observation()
    obs = fw._turn_observations[-1]
    assert "50 行" in obs["message"]
    assert "遵命" not in obs["message"]
    assert obs["hint"] and "不要再分析同一份表" in obs["hint"]


def test_third_same_tool_action_is_blocked(fw, monkeypatch):
    """真 BUG：list_dir 成功后自动排「基于资料回答」跟进轮，模型在那一轮又要
    list_dir，于是无限追下去（实测 30 秒内十几次）。同一动作第 3 次必须被挡。
    """
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("读一下表格")
    finished = []
    monkeypatch.setattr(fw, "_finish_action", lambda: finished.append(1))
    fw._turn_action_counts = {"list_dir": 2}
    fw._turn_sig_counts = {fw._action_signature(
        {"action": "list_dir", "path": "C:/Users/Public"}): 2}
    fw._action_queue = [{"action": "list_dir", "path": "C:/Users/Public"}]
    fw._run_next_action_inner()
    assert finished, "超限时要正常收尾，不能卡住"
    assert fw._loop_stop_reason == "repeated"
    assert "list_dir" not in [a.get("action") for a in fw._turn_actions]


def test_followup_rounds_are_capped(fw, monkeypatch):
    """跟进轮最多两次：再来一轮还是同一份资料，只会空转。"""
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    scheduled = []
    monkeypatch.setattr("framework.core.QTimer.singleShot",
                        lambda ms, fn: scheduled.append(fn))
    fw._begin_turn("读一下")
    for _ in range(4):
        fw._schedule_followup()
    assert len(scheduled) == 2
    assert fw._loop_stop_reason == "repeated"


def test_grant_pending_flag_is_cleared_once_actions_resume(fw, monkeypatch):
    """授权答完后不能残留 grant_pending，否则本轮结尾会误报「停在等授权」。"""
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("读一下")
    fw._loop_stop_reason = "grant_pending"
    fw._begin_observation({"action": "list_dir", "path": "C:/Users/Public"})
    assert fw._loop_stop_reason == ""


def test_verifier_hook_reports_issue_honestly(fw, monkeypatch):
    """验收不通过要如实说出来（写进回复与工作日志），不许静默放过。"""
    monkeypatch.setattr(config, "VERIFIER_ENABLED", True)
    fw._begin_turn("做份 PPT")
    fw._reply_parts = []
    fw._report_verdict("create_doc", {
        "passed": False, "issues": ["正文只有 3 页（要求至少 5 页）"],
        "suggestion": "补两页", "hard": ["ppt_too_few_pages"], "model_used": False})
    assert any("自查" in str(x) for x in fw._reply_parts)


def test_loop_does_not_reask_after_followup_answered(fw, monkeypatch):
    """跟进轮已经答完就别再问一遍：实测会把同一份结论整段说两遍。"""
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("分析这份表")
    fw._followup_count = 1
    fw._reply_parts = ["数据规模：50 行 × 7 列；前三是甲、乙、丙"]
    fw._turn_observations = [{"action": "analyze_data", "ok": True,
                              "kind": "tool", "hint": "结论已进上下文"}]
    assert fw._agent_loop_try_continue() is False


def test_verify_evidence_collects_tool_results(fw, monkeypatch):
    """验收员能用的「可信数据」= 本轮工具观察 + 检索资料。"""
    monkeypatch.setattr(config, "VERIFIER_ENABLED", True)
    fw._begin_turn("分析表格")
    fw._turn_observations = [{"action": "analyze_data", "ok": True,
                              "message": "按 index 从高到低前 5：甲=6,115"}]
    assert "6,115" in fw._verify_evidence()


def test_relocate_moves_last_delivery_instead_of_regenerating(fw, monkeypatch, tmp_path):
    """「存到下载」应该挪走刚生成的那份，而不是再做一份新的。

    真 BUG：说「存桌面」时模型又调了一次 create_doc，桌面多出一个带时间戳的
    重复文件。这条指令由程序直接处理，不给模型重新生成的机会。
    """
    src = tmp_path / "报告.pptx"
    src.write_bytes(b"x" * 10)
    target = tmp_path / "downloads"
    target.mkdir()
    monkeypatch.setattr("framework.doc_generator.resolve_location",
                        lambda key: str(target) if key == "downloads" else "")
    fw._last_delivery = {"kind": "ppt", "path": str(src)}
    assert fw._try_relocate("存到下载") is True
    assert not src.exists()
    assert (target / "报告.pptx").exists()
    assert fw._last_delivery["path"].endswith("报告.pptx")


def test_relocate_ignores_sentences_with_other_requests(fw, tmp_path):
    """长句里夹着别的要求，不能当成「只挪文件」抢走。"""
    src = tmp_path / "报告.pptx"
    src.write_bytes(b"x")
    fw._last_delivery = {"kind": "ppt", "path": str(src)}
    assert fw._try_relocate("把这份报告再改一下语气，然后放到下载里，谢谢") is False


def test_cancel_current_stops_turn_honestly(fw, monkeypatch):
    """点停止：中断并如实说「停下了」，不能假装做完。"""
    fw._begin_turn("做个长任务")
    fw._busy = True
    fw._action_queue = [{"action": "create_doc"}]
    bubbles = []
    monkeypatch.setattr(fw, "show_bubble", lambda t, *a, **k: bubbles.append(t))
    fw.cancel_current()
    assert fw._busy is False and fw._action_queue == []
    assert fw._loop_stop_reason == "interrupted"
    assert bubbles and "停下" in bubbles[0]


def test_search_fatal_errors_are_recognised():
    """欠费/配额这类错误换关键词也没用，必须识别成「别再试」。"""
    err = 'HTTP 429: {"error":{"code":"1113","message":"余额不足或无可用资源包,请充值。"}}'
    assert core.search_is_fatal(err) is True
    assert core.search_is_fatal("insufficient quota") is True
    assert core.search_is_fatal("结果为空") is False
    assert core.search_is_fatal("timed out") is False


def test_blocked_search_is_not_retried(fw, monkeypatch):
    """搜索欠费后，后面再来的 web_search 一律不执行（实测白跑 4 轮）。"""
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    fw._begin_turn("调研一下")
    fw._search_blocked = True
    done = []
    monkeypatch.setattr(fw, "_finish_action", lambda: done.append(1))
    fw._action_queue = [{"action": "web_search", "query": "换个词再搜"}]
    try:
        fw._run_next_action_inner()
        assert done, "跳过时也要正常收尾，不能卡住"
        # 不写停因：本轮回复里已经有「这次没联网」的过渡句，再补一句
        # 「停在原地打转」只是给用户看技术流水账。
        assert fw._loop_stop_reason == ""
    finally:
        fw._search_blocked = False        # 别把这面旗留给后面的用例


# ------------------------------------------------------------
# 实测回归：撤销跨轮、搜索欠费自相矛盾、验收器文件名误报
# ------------------------------------------------------------
def test_undo_ledger_survives_quiet_turns(fw, monkeypatch):
    """中间夹着纯聊天/搜索失败时，上一份可撤账不许被抹掉。

    实测：生成文档后隔了三轮才说「撤销刚才那份文档」，旧实现每轮无条件
    清账，结果回一句「我没改动什么」——等于把承诺过的退回吞了。
    """
    from framework import effect_journal
    monkeypatch.setattr(config, "EXEMPLARS_ENABLED", False)
    before = effect_journal.normalize(volume=30)
    after = effect_journal.normalize(volume=60)
    fw._last_undo = None
    fw._turn_actions = [{"action": "set_volume"}]
    fw._world_before = before
    monkeypatch.setattr(fw, "_world_snapshot", lambda: after)
    fw._review_effects_inner(offer=False)
    assert fw._last_undo and fw._last_undo["items"]

    # 下一轮什么都没动：账必须还在
    fw._turn_actions = [{"action": "web_search"}]
    fw._world_before = after
    fw._review_effects_inner(offer=False)
    assert fw._last_undo is not None, "空轮次把上一轮的撤销账抹掉了"
    fw._last_undo = None
    fw._turn_actions = []
    fw._world_before = None


def test_verify_doc_gives_verifier_the_real_filename(fw, monkeypatch):
    """验收员必须看到真实落盘文件名，不能拿 JSON 里的正文 title 当文件名。"""
    from framework import verifier
    captured = {}
    monkeypatch.setattr(config, "VERIFIER_ENABLED", True)
    monkeypatch.setattr(config, "VERIFIER_MODEL_CHECK", True)
    monkeypatch.setattr(verifier, "verify_doc", lambda k, p: {"passed": True})
    monkeypatch.setattr(verifier, "merge", lambda a, b: b)
    monkeypatch.setattr(
        verifier, "verify_with_model",
        lambda kind, subject, details, evidence="": (
            captured.update(details=details) or {"passed": True}))
    monkeypatch.setattr(fw, "_report_verdict", lambda *a, **k: None)

    fw._verify_doc("docx", os.path.join("C:/tmp", "热度榜分析报告.docx"),
                   {"title": "剧集热度榜分析：我，许可领跑"})
    assert captured["details"].startswith("实际交付文件：热度榜分析报告.docx")


def test_undo_without_ledger_writes_a_reply(fw, monkeypatch):
    """没账可撤时也要写进本轮回复，否则工作台一直显示上一轮的旧回答。"""
    spoken = []
    monkeypatch.setattr(fw, "show_bubble", lambda t: spoken.append(t))
    monkeypatch.setattr(fw, "_finish_action", lambda: None)
    fw._last_undo = None
    fw._undo_history = []          # 别让别处留下的账把这条用例变成"撤到东西"
    fw._reply_parts = []
    fw._do_undo_last({})
    assert any("没改动什么" in t for t in spoken)
    assert any("没改动什么" in p for p in fw._reply_parts)


def test_undo_picks_what_user_named(fw, monkeypatch):
    """说「撤销那份文档」撤的必须是文档，不是中间记的那两条记忆。

    实测：生成文档后插了一轮「记住……」，账被顶掉，撤销把记忆删了、文档还在，
    还回一句「退回 1 项」。这里按用户点名的类型在多轮账里挑。
    """
    monkeypatch.setattr(config, "EXEMPLARS_ENABLED", False)
    base = {"volume": None, "facts": [], "reminders": [],
            "todos": [], "deliveries": []}
    after_doc = dict(base, deliveries=["C:/x.docx"])
    after_fact = dict(base, deliveries=["C:/x.docx"], facts=["项目叫凌零"])

    fw._undo_history = []
    fw._last_undo = None
    fw._world_before = base
    fw._turn_actions = [{"action": "create_doc"}]
    fw._current_user_text = "生成一份 Word 文档"
    monkeypatch.setattr(fw, "_world_snapshot", lambda: after_doc)
    fw._review_effects_inner(offer=False)

    fw._world_before = after_doc
    fw._turn_actions = [{"action": "remember"}]
    fw._current_user_text = "记住我的项目叫凌零"
    monkeypatch.setattr(fw, "_world_snapshot", lambda: after_fact)
    fw._review_effects_inner(offer=False)

    fw._world_before = after_fact
    fw._turn_actions = [{"action": "show_bubble"}]
    fw._current_user_text = "谢谢"
    fw._review_effects_inner(offer=False)

    fw._current_user_text = "撤销刚才生成的那份文档"
    picked = fw._pick_undo()
    kinds = {i["kind"] for i in picked["items"]}
    assert "delivery" in kinds and "fact" not in kinds

    fw._current_user_text = "撤销刚才记的那条记忆"
    kinds2 = {i["kind"] for i in fw._pick_undo()["items"]}
    assert "fact" in kinds2

    fw._undo_history = []
    fw._last_undo = None
    fw._world_before = None
    fw._turn_actions = []


def test_undo_uses_the_ledger_rounds_start_time(fw, monkeypatch):
    """跨轮撤销删文件：时间基准必须是生成那一轮，不是撤销这一轮。

    删文件关卡要判「文件是不是本轮之后诞生的」。拿撤销轮的时间去比，
    隔了几轮的交付永远被判成「不是我生成的」，撤销就白报一次失败。
    """
    from framework import effect_journal
    calls = {}
    monkeypatch.setattr(
        effect_journal, "apply_ops",
        lambda ops, api, started_at=0.0: (calls.update(t=started_at), [])[1])
    monkeypatch.setattr(fw, "show_bubble", lambda t: None)
    monkeypatch.setattr(fw, "set_emotion", lambda t: None)
    monkeypatch.setattr(fw, "show_card", lambda *a, **k: None)
    monkeypatch.setattr(fw, "_finish_action", lambda: None)
    monkeypatch.setattr(fw, "_world_snapshot",
                        lambda: {"volume": None, "facts": [], "reminders": [],
                                 "todos": [], "deliveries": []})
    entry = {"items": [{"kind": "delivery", "reversible": True,
                        "label": "生成了文件 a.docx", "path": "C:/a.docx",
                        "undo": {"op": "delete_file", "path": "C:/a.docx"}}],
             "spots": [], "before": {}, "started_at": 111.0}
    fw._undo_history = [entry]
    fw._last_undo = entry
    fw._current_user_text = "撤销刚才生成的那份文档"
    fw._turn_started_at = 999.0
    fw._do_undo_last({})
    assert calls["t"] == 111.0
    fw._undo_history = []
    fw._last_undo = None


def test_repeat_delivery_still_has_undo_ledger(fw, monkeypatch):
    """同名文件第二次生成也要有撤销账。

    交付记录是持久化的，快照前后一样，diff 会判成「本轮没生成文件」；
    实测这就是「撤销刚才那份文档」撤不到的原因。
    """
    monkeypatch.setattr(config, "EXEMPLARS_ENABLED", False)
    base = {"volume": None, "facts": [], "reminders": [], "todos": [],
            "deliveries": ["C:/x.docx"]}
    fw._undo_history = []
    fw._last_undo = None
    fw._turn_deliveries = ["C:/x.docx"]
    fw._turn_actions = [{"action": "create_doc"}]
    fw._current_user_text = "再生成一份 x.docx"
    fw._world_before = base
    monkeypatch.setattr(fw, "_world_snapshot", lambda: base)
    fw._review_effects_inner(offer=False)
    paths = [i.get("path") for e in fw._undo_history for i in e["items"]]
    assert "C:/x.docx" in paths, "同名重生成没有记账，撤销会撤空"
    fw._undo_history = []
    fw._turn_deliveries = []
    fw._last_undo = None
    fw._world_before = None
    fw._turn_actions = []


def test_search_quota_still_answers_with_known_knowledge(fw, monkeypatch):
    """搜索额度用尽后，这一轮要把话答完，而不是断在半空。

    提示里必须明令禁止再联网，且只补一次——反复挣扎比不答更烦。
    """
    monkeypatch.setattr(config, "AGENT_LOOP_ENABLED", True)
    started = []
    monkeypatch.setattr(fw, "_start_ai_worker",
                        lambda msg, **kw: started.append(msg))
    fw._current_user_text = "帮我搜一下最新进展"
    fw._plan = None
    fw._followup_scheduled = False
    fw._doc_edit = None
    fw._grant_queues = {}
    fw._ai_worker = None
    fw._followup_count = 0
    fw._reply_parts = [core.SEARCH_DOWN_REPLY]
    fw._loop_budget = agent_loop.LoopBudget.from_config()
    fw._loop_budget.spend_call()
    fw._turn_observations = [{"action": "web_search", "ok": False,
                              "kind": "tool"}]
    fw._search_blocked = True
    fw._search_blocked_answered = False

    assert fw._agent_loop_try_continue() is True
    assert "不要再调用 web_search" in started[0]

    fw._turn_observations = [{"action": "web_search", "ok": False,
                              "kind": "tool"}]
    assert fw._agent_loop_try_continue() is False, "欠费续答只允许一次"
    fw._search_blocked = False
    fw._turn_observations = []


def test_search_lead_in_is_replaced_not_stacked(fw):
    """「遵命，这就去查」要换掉，不能留着再补一句查不了（读起来自相矛盾）。"""
    fw._reply_parts = ["遵命，这就去查 2026 年 AI 助手的最新进展，稍等。",
                       "另外你想看哪一类？"]
    fw._replace_search_lead_in(core.SEARCH_DOWN_REPLY)
    joined = "".join(fw._reply_parts)
    assert "这就去查" not in joined
    assert "稍等" not in joined
    assert "另外你想看哪一类？" in joined, "用户相关的说明不许一起删掉"
    assert core.SEARCH_DOWN_REPLY in joined
    assert "额度用尽" in core.SEARCH_DOWN_TOAST
