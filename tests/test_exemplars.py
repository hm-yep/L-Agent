# -*- coding: utf-8 -*-
"""成功案例 few-shot（P2）+ 数据闭环（P5）单测。

守住口径：只收真实云端多步轨迹、只留文件名与短参数、按重合度挑选；
导出样本对时用 lora_format 这一份模板。
"""

import json
import os

from framework import exemplars, lora_format


def _path(tmp_path):
    return str(tmp_path / "exemplars.json")


def test_record_requires_cloud_provider(tmp_path):
    item = exemplars.record("查资料再出报告", [
        {"action": "web_search", "query": "新能源"},
        {"action": "create_doc", "doc_type": "html", "content": {"x": 1}},
    ], provider="offline", path=_path(tmp_path))
    assert item == {}
    assert exemplars.load(_path(tmp_path)) == []


def test_record_requires_two_tool_steps(tmp_path):
    assert exemplars.record("打开微信", [
        {"action": "show_bubble", "text": "遵命"},
        {"action": "open_app", "app": "微信"},
    ], provider="cloud", path=_path(tmp_path)) == {}


def test_record_stores_steps_without_bodies_or_abs_paths(tmp_path):
    path = _path(tmp_path)
    item = exemplars.record(
        '读一下 "C:/Users/me/Desktop/季度复盘.docx" 再做份 Word',
        [{"action": "read_doc", "path": "C:/Users/me/Desktop/季度复盘.docx"},
         {"action": "create_doc", "doc_type": "doc",
          "content": {"sections": [{"paragraphs": ["很长" * 100]}]}}],
        provider="cloud", path=path)
    assert item
    steps = item["steps"]
    assert steps[0]["params"]["path"] == "季度复盘.docx"
    assert "content" not in steps[1]["params"]      # 正文绝不入盘
    raw = open(path, encoding="utf-8").read()
    assert "C:/Users/me/Desktop" not in raw
    assert "很长很长" not in raw


def test_record_dedupes_same_user_text(tmp_path):
    path = _path(tmp_path)
    actions = [{"action": "web_search", "query": "a"},
               {"action": "create_doc", "doc_type": "doc"}]
    exemplars.record("同一句话", actions, provider="cloud", path=path)
    exemplars.record("同一句话", actions, provider="cloud", path=path)
    assert len(exemplars.load(path)) == 1


def test_select_picks_by_overlap(tmp_path):
    path = _path(tmp_path)
    exemplars.record("查新能源车销量再做网页报告", [
        {"action": "web_search", "query": "新能源"},
        {"action": "create_doc", "doc_type": "html"}],
        provider="cloud", path=path)
    exemplars.record("分析销售明细表并出柱状图", [
        {"action": "analyze_data", "path": "C:/x/销售明细.csv"},
        {"action": "create_doc", "doc_type": "xlsx"}],
        provider="cloud", path=path)
    picked = exemplars.select("帮我分析这份销售明细", path=path)
    assert picked and "销售明细" in json.dumps(picked, ensure_ascii=False)
    assert exemplars.select("今天天气怎么样", path=path) == []


def test_render_reads_like_a_trace(tmp_path):
    path = _path(tmp_path)
    exemplars.record("先搜再写", [
        {"action": "web_search", "query": "新能源"},
        {"action": "create_doc", "doc_type": "html"}],
        provider="cloud", path=path)
    text = exemplars.as_prompt("先搜再写", path=path)
    assert "用户说「先搜再写」" in text
    assert "web_search(query=新能源)" in text


def test_prompt_block_appears_in_messages():
    from framework import ai_engine
    worker = ai_engine.AIWorker("继续", [], "活泼",
                                exemplars="1. 用户说「x」→ web_search(query=a)")
    text = worker._messages()[0]["content"]
    assert "【成功案例】" in text and "web_search" in text


def test_export_pairs_builds_training_text(tmp_path):
    from tools import export_pairs
    ex_path = _path(tmp_path)
    exemplars.record("查资料再出报告", [
        {"action": "web_search", "query": "新能源"},
        {"action": "create_doc", "doc_type": "html"}],
        provider="cloud", path=ex_path)
    pairs = export_pairs.collect_exemplar_pairs(ex_path)
    assert len(pairs) == 1
    assert '"action": "web_search"' in pairs[0]["output"]
    out = str(tmp_path / "pairs.jsonl")
    assert export_pairs.write_pairs(pairs, out) == 1
    row = json.loads(open(out, encoding="utf-8").read().strip())
    assert row["text"] == lora_format.build_training_text(
        row["instruction"], row["input"], row["output"])
    assert row["source"] == "exemplar"


def test_duplicate_action_trajectory_is_rejected(tmp_path):
    """同一种动作重复出现的轨迹不能当范例：模型会照着学「干两次」。"""
    got = exemplars.record(
        "读三份表",
        [{"action": "analyze_data", "path": "a.csv"},
         {"action": "analyze_data", "path": "b.csv"}],
        provider="cloud", path=str(tmp_path / "ex.json"))
    assert got == {}
