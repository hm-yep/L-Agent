# -*- coding: utf-8 -*-
"""交付验收（P3）单测：硬校验优先、模型校验解析、结论合并。"""

import os
import types

from framework import verifier


def _write(tmp_path, name, content="x" * 4096):
    path = tmp_path / name
    path.write_text(content, encoding="utf-8")
    return str(path)


def test_missing_file_is_reported(tmp_path):
    result = verifier.verify_doc("doc", str(tmp_path / "不存在.docx"))
    assert result["passed"] is False
    assert any(verifier.ISSUE_FILE_MISSING in x for x in result["issues"])


def test_tiny_file_is_reported_as_empty(tmp_path):
    path = _write(tmp_path, "a.docx", "短")
    result = verifier.verify_doc("doc", path)
    assert result["passed"] is False
    assert any(verifier.ISSUE_FILE_EMPTY in x for x in result["issues"])


def test_html_with_text_passes(tmp_path):
    path = _write(tmp_path, "report.html", "<html><body>" + "内容" * 400
                  + "</body></html>")
    result = verifier.verify_doc("html", path)
    assert result["passed"] is True
    assert result["issues"] == []


def test_analysis_requires_rows_and_chart(tmp_path):
    csv_path = _write(tmp_path, "a.csv")
    result = verifier.verify_analysis(csv_path, "", 0)
    assert result["passed"] is False
    codes = " ".join(result["issues"])
    assert verifier.ISSUE_TABLE_EMPTY in codes
    result2 = verifier.verify_analysis(csv_path, str(tmp_path / "缺图.png"), 6)
    assert result2["passed"] is False
    assert verifier.ISSUE_CHART_MISSING in " ".join(result2["issues"])


def test_answer_links_must_exist_in_notes():
    notes = "【联网搜索】来源：https://example.com/a"
    good = verifier.verify_answer("详见 https://example.com/a", notes)
    assert good["passed"] is True
    bad = verifier.verify_answer("详见 https://fake.example/b", notes)
    assert bad["passed"] is False
    assert any(verifier.ISSUE_LINK_NOT_IN_NOTES in x for x in bad["issues"])


def test_answer_without_notes_is_not_checked_for_links():
    result = verifier.verify_answer("随便答一句 https://whatever", "")
    assert result["passed"] is True


def test_empty_answer_is_reported():
    result = verifier.verify_answer("   ", "有资料")
    assert result["passed"] is False


def test_parse_model_verdict_accepts_strict_json():
    assert verifier.parse_model_verdict(
        '{"pass": true, "issues": [], "suggestion": ""}')["passed"] is True
    bad = verifier.parse_model_verdict(
        '```json\n{"pass": false, "issues": ["缺数据来源"], '
        '"suggestion": "补上引用"}\n```')
    assert bad["passed"] is False
    assert bad["issues"] == ["缺数据来源"]


def test_parse_model_verdict_fails_open():
    """校验器自己解析不出来时放行，不许卡住交付。"""
    result = verifier.parse_model_verdict("我看不懂，但内容还行")
    assert result["passed"] is True
    assert result["used_model"] is False


def test_merge_keeps_hard_failures():
    hard = verifier.verify_analysis("", "", 0)
    model = {"passed": True, "issues": [], "suggestion": "", "used_model": True}
    merged = verifier.merge(hard, model)
    assert merged["passed"] is False
    assert merged["model_used"] is True
    assert merged["hard"]


def test_model_check_is_skipped_without_key(monkeypatch):
    from framework import config
    monkeypatch.setattr(config, "DEEPSEEK_API_KEY", "")
    result = verifier.verify_with_model("文档", "需求", "内容")
    assert result == {"passed": True, "issues": [], "suggestion": "",
                      "used_model": False}


def test_describe_is_human_readable():
    text = verifier.describe({"passed": False, "issues": ["缺数据来源"],
                              "suggestion": "补上引用"})
    assert "验收发现问题" in text and "补上引用" in text
    assert verifier.describe({"passed": True}) == "验收通过"


def test_build_model_request_includes_subject():
    payload = verifier.build_model_request("PPT", "做份季度汇报", "共 8 页")
    assert payload["messages"][0]["role"] == "system"
    assert "做份季度汇报" in payload["messages"][1]["content"]


def test_ppt_slides_returns_zero_for_unreadable_file(tmp_path):
    path = _write(tmp_path, "fake.pptx", "not a ppt")
    assert verifier.ppt_slides(path) == 0


def test_ppt_pages_issue_when_too_few(tmp_path, monkeypatch):
    monkeypatch.setattr(verifier, "ppt_slides", lambda _p: 3)
    path = _write(tmp_path, "deck.pptx", "x" * 9000)
    result = verifier.verify_doc("ppt", path, min_slides=5)
    assert result["passed"] is False
    assert verifier.ISSUE_PPT_TOO_FEW in " ".join(result["issues"])


def test_doc_text_length_never_raises(tmp_path):
    path = _write(tmp_path, "a.docx", "x")
    assert isinstance(verifier.doc_text_length(path), int)


def test_model_request_carries_trusted_tool_data():
    """验收请求必须带上工具真实结果，否则真数字会被判成「无法核对」。

    真 BUG：只给交付内容时，analyze_data 算出的 6115 / 均值 2568 被验收员
    判为「无法核对、疑似编造」，还建议改成定性描述——正确结论被主动降级。
    """
    req = verifier.build_model_request("文档（ppt）", "做份PPT", "{}",
                                      evidence="按 index 从高到低前 5：甲=6,115")
    user = req["messages"][1]["content"]
    assert "可信数据" in user and "6,115" in user
    assert "不要】建议把具体数字改成" in verifier.MODEL_PROMPT


def test_describe_keeps_bubble_short():
    """issues 一整段话原样拼进气泡会变成检讨书，必须截短。"""
    result = {"passed": False,
              "issues": ["甲" * 120, "乙" * 120, "丙" * 120],
              "suggestion": "丁" * 200}
    text = verifier.describe(result)
    assert len(text) < 220
    assert "等 3 项" in text
