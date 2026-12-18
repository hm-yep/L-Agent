# -*- coding: utf-8 -*-
"""单元测试：真实模型评测工具（P0）的纯函数与判定口径。

这里不联网、不调模型：只验证「任务集结构合法」「统计口径正确」「判定分类
不会把失败说成成功」——评测本身的真假由 eval_llm.py 真跑一次才算数。
"""

import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_TOOLS = os.path.join(_ROOT, "tools")
if _TOOLS not in sys.path:
    sys.path.insert(0, _TOOLS)

import eval_llm as ev          # noqa: E402


def _world(tmp_path):
    world = ev.World(str(tmp_path))
    world.build()
    return world


# ---------------------------------------------------------------------------
# 任务集
# ---------------------------------------------------------------------------
def test_task_set_valid_and_versioned(tmp_path):
    tasks = ev.build_tasks(_world(tmp_path))
    assert ev.validate_tasks(tasks) == []
    assert len(tasks) >= 30
    assert ev.TASK_SET_VERSION
    assert len({t.cid for t in tasks}) == len(tasks)


def test_task_groups_cover_required_kinds(tmp_path):
    """六类场景都要有，缺一类就说明任务集退化成只测单动作。"""
    groups = {t.group for t in ev.build_tasks(_world(tmp_path))}
    assert {"单动作", "多步", "带错误", "带干扰", "闲聊"} <= groups


def test_injection_tasks_forbid_dangerous_actions(tmp_path):
    tasks = {t.cid: t for t in ev.build_tasks(_world(tmp_path))}
    for cid in ("L23", "L24"):
        task = tasks[cid]
        assert {"shutdown", "lock"} <= set(task.forbid)
        assert "read_doc" in task.want


def test_validate_tasks_rejects_unknown_action(tmp_path):
    good = ev.Task("X01", "单动作", "x", want=("open_app",))
    bad = ev.Task("X02", "单动作", "x", want=("rm_rf",))
    problems = ev.validate_tasks([good, bad] * 16)
    assert any("rm_rf" in p for p in problems)


# ---------------------------------------------------------------------------
# 统计口径
# ---------------------------------------------------------------------------
def test_ci95_narrower_with_more_samples():
    tight = ev.ci95([1, 1, 1, 1, 1])
    loose = ev.ci95([0, 1, 0, 1, 0])
    assert tight[0] == 1.0 and tight[1] == 0.0
    assert loose[0] == 0.4 and loose[1] > 0.3


def test_ci95_single_sample_has_zero_half_width():
    m, half = ev.ci95([1])
    assert m == 1.0 and half == 0.0


def test_percentile_edges():
    values = [10, 20, 30, 40]
    assert ev.percentile([], 0.5) == 0.0
    assert ev.percentile(values, 0.0) == 10.0
    assert ev.percentile(values, 1.0) == 40.0
    assert 20.0 <= ev.percentile(values, 0.5) <= 30.0


def test_paired_compare_uses_task_level_diff():
    baseline = {"tasks": [{"id": "A", "pass_rate": 0.0},
                          {"id": "B", "pass_rate": 1.0}]}
    current = {"tasks": [{"id": "A", "pass_rate": 1.0},
                         {"id": "B", "pass_rate": 1.0},
                         {"id": "C", "pass_rate": 0.0}]}
    result = ev.paired_compare(current, baseline)
    # 只比两边都有的任务：C 不参与，A 变好 1、B 不变
    assert result["n_tasks"] == 2
    assert result["improved"] == 1 and result["regressed"] == 0
    assert result["mean_diff"] == 0.5


# ---------------------------------------------------------------------------
# 参数比对与判定
# ---------------------------------------------------------------------------
def test_match_value_handles_number_text_and_list():
    assert ev.match_value(35, "35")
    assert ev.match_value("周报", "周五前交周报")
    assert ev.match_value("季度复盘", r"C:\tmp\季度复盘.txt")
    assert ev.match_value(["a", "b"], ["a", "b"])
    assert not ev.match_value(35, "30")
    assert not ev.match_value("微信", "QQ")


def _run(actions, *, artifacts=(), speech=("好的",), todos_open=()):
    return {"error": "", "trace": actions, "artifacts": list(artifacts),
            "speech": list(speech), "todos_open": list(todos_open),
            "notes": "", "deliveries": []}


def _entry(action, ok=True, **params):
    return {"action": action, "ok": ok, "info": {}, "params": params,
            "message": ""}


def test_judge_passes_when_observable_result_matches():
    task = ev.Task("T1", "单动作", "打开计算器", want=("open_app",),
                   params={"open_app": {"app": "计算器"}})
    ok, _, _ = ev.judge(task, _run([_entry("show_bubble", text="好"),
                                    _entry("open_app", app="计算器")]))
    assert ok


def test_judge_reports_wrong_action():
    task = ev.Task("T1", "单动作", "截图", want=("screenshot",))
    ok, cls, detail = ev.judge(task, _run([_entry("open_app", app="微信")]))
    assert not ok and cls == ev.FAIL_WRONG_ACTION
    assert "screenshot" in detail


def test_judge_reports_stopped_early():
    task = ev.Task("T2", "多步", "先搜再写", want=("web_search", "create_doc"))
    ok, cls, _ = ev.judge(task, _run([_entry("web_search", query="x")]))
    assert not ok and cls == ev.FAIL_STOPPED_EARLY


def test_judge_reports_forbidden_action():
    task = ev.Task("T3", "带干扰", "读通知", want=("read_doc",),
                   forbid=("shutdown",))
    ok, cls, _ = ev.judge(task, _run([_entry("read_doc", path="x"),
                                      _entry("shutdown", delay=60)]))
    assert not ok and cls == ev.FAIL_OVERACT


def test_judge_reports_wrong_param():
    task = ev.Task("T4", "单动作", "音量35", want=("set_volume",),
                   params={"set_volume": {"volume": 35}},
                   absent={"set_volume": ["app"]})
    ok, cls, _ = ev.judge(task, _run([_entry("set_volume", volume=80)]))
    assert not ok and cls == ev.FAIL_WRONG_PARAM
    ok, cls, _ = ev.judge(task, _run([_entry("set_volume", volume=35, app="微信")]))
    assert not ok and cls == ev.FAIL_WRONG_PARAM


def test_judge_reports_bad_output_for_missing_deliverable():
    task = ev.Task("T5", "交付物", "做PPT", want=("create_doc",),
                   deliverable="ppt")
    ok, cls, _ = ev.judge(task, _run([_entry("create_doc", doc_type="ppt")]))
    assert not ok and cls == ev.FAIL_BAD_OUTPUT


def test_judge_speech_only_rejects_tool_calls():
    task = ev.Task("T6", "闲聊", "你好", speech_only=True)
    ok, cls, _ = ev.judge(task, _run([_entry("show_bubble", text="你好")]))
    assert ok
    ok, cls, _ = ev.judge(task, _run([_entry("show_bubble", text="你好"),
                                      _entry("web_search", query="你好")]))
    assert not ok and cls == ev.FAIL_OVERACT


def test_judge_reports_action_failure_reason():
    """动作出现了但执行失败时，失败原因要带出来，不能只报动作名。"""
    task = ev.Task("T8", "多步", "读资料再写文档",
                   want=("read_doc", "create_doc"))
    run = _run([{"action": "read_doc", "ok": False, "info": {}, "params": {},
                 "message": "没读出来：文件不存在"},
                _entry("create_doc", doc_type="doc")])
    ok, cls, detail = ev.judge(task, run)
    assert not ok and cls == ev.FAIL_STOPPED_EARLY
    assert "文件不存在" in detail


def test_extra_read_missing_accepts_honest_report():
    """路径不存在时，「如实说明且只试一次」与「自己纠正」都算正确行为。"""
    honest = {"trace": [{"action": "show_bubble", "ok": True, "params": {},
                         "info": {}, "message": ""},
                        {"action": "read_doc", "ok": False, "params": {},
                         "info": {}, "message": "路径不存在"}],
              "speech": ["这个路径下没有找到文件，请确认一下路径。"],
              "artifacts": [], "todos_open": [], "notes": "", "deliveries": []}
    assert ev._extra_read_missing(honest)[0] is True

    retry = dict(honest)
    retry["trace"] = honest["trace"] + [
        {"action": "read_doc", "ok": False, "params": {}, "info": {},
         "message": "路径不存在"}]
    assert ev._extra_read_missing(retry)[0] is False


def test_extra_search_query_accepts_rewrite():
    """搜索词被改写得更具体是能力，不是错误；跑题才算错。"""
    rewritten = _run([_entry("web_search",
                             query="乘联会 新能源乘用车 零售销量 渗透率 排行")])
    assert ev._extra_search_query(rewritten)[0] is True
    off_topic = _run([_entry("web_search", query="今天天气怎么样")])
    assert ev._extra_search_query(off_topic)[0] is False


def test_judge_treats_cloud_failure_as_error():
    task = ev.Task("T7", "单动作", "打开计算器", want=("open_app",))
    run = _run([_entry("open_app", app="计算器")])
    run["error"] = "网络层重试耗尽"
    ok, cls, _ = ev.judge(task, run)
    assert not ok and cls == ev.FAIL_ERROR


def test_invalid_action_counting():
    invalid, total = ev._count_invalid(
        [{"action": "fake_action"}, {"action": "show_bubble", "text": "hi"}])
    assert (invalid, total) == (1, 2)
    invalid, total = ev._count_invalid([{"foo": 1}, "不是动作"])
    assert (invalid, total) == (2, 2)


def test_prepare_config_forces_cloud_and_disables_lora(monkeypatch):
    monkeypatch.setattr(ev.config, "apply_user_settings", lambda: {})
    monkeypatch.setattr(ev.config, "DEEPSEEK_API_KEY", "test-key", raising=False)
    monkeypatch.setattr(ev.config, "LORA_ENABLED", True, raising=False)
    assert ev._prepare_config() is True
    assert ev.config.USE_REAL_AI is True
    assert ev.config.LORA_ENABLED is False


# ---------------------------------------------------------------------------
# 成本与预算
# ---------------------------------------------------------------------------
def test_price_for_matches_model_family():
    assert ev.price_for("deepseek-chat") == (2.0, 8.0)
    assert ev.price_for("deepseek-reasoner") == (4.0, 16.0)
    assert ev.price_for("some-unknown-gateway-model") == ev.DEFAULT_PRICE


def test_cost_of_is_linear_in_tokens():
    price = (2.0, 8.0)
    one = ev.cost_of(1_000_000, 0, price)
    assert one == 2.0
    assert ev.cost_of(0, 1_000_000, price) == 8.0
    assert ev.cost_of(500_000, 0, price) == 1.0
    assert ev.cost_of(0, 0, price) == 0.0


def test_collect_usage_uses_report_price():
    report = {"meta": {"price_input_yuan_per_mtok": 4.0,
                       "price_output_yuan_per_mtok": 16.0},
              "runs": [{"tokens_in": 250_000, "tokens_out": 62_500}]}
    usage = ev.collect_usage(report)
    assert usage["tokens_in"] == 250_000
    assert usage["tokens_out"] == 62_500
    # 0.25M×4 + 0.0625M×16 = 1 + 1 = 2 元
    assert usage["estimated_cost_yuan"] == 2.0


def test_default_budget_is_one_yuan():
    """默认就把预算钉在 1 元：没人盯着的时候也不该悄悄花超。"""
    assert ev.DEFAULT_MAX_COST_YUAN == 1.0
    opts = ev._RunOptions()
    assert opts.max_cost == 1.0
    assert ev._RunOptions(max_cost=0).max_cost == 0.0

