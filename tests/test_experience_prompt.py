# -*- coding: utf-8 -*-
"""经验回灌（P2）单测：学到的规则必须真的能翻成人话，且受条数/长度约束。

这里不测「有没有用」（那是 eval_llm --lessons 的事），只测口径：
只输出有效规则、按成功率排序、超长截断、绝不带绝对路径。
"""

import json

from framework import config
from framework.evolution import RuleStore, rule_sentence


def _store(tmp_path):
    return RuleStore(str(tmp_path / "rules.json"))


def _write(store, rules):
    data = {"schema": 1, "rules": {r["id"]: r for r in rules}, "pending": {}}
    with open(store.path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def _rule(rid, family, pattern, confidence=0.7, enabled=True, triggers=2,
          successes=1, failures=0, adjustment=None):
    return {"id": rid, "family": family, "pattern": pattern,
            "adjustment": adjustment or {},
            "triggers": triggers, "successes": successes,
            "failures": failures, "confidence": confidence,
            "enabled": enabled, "evidence": [],
            "created_at": 0.0, "updated_at": 0.0, "disabled_reason": ""}


def test_empty_store_gives_empty_prompt(tmp_path):
    assert _store(tmp_path).as_prompt() == ""


def test_rules_become_human_lessons(tmp_path):
    store = _store(tmp_path)
    _write(store, [
        _rule("search_too_broad:a", "search_too_broad",
              {"action": "web_search"}),
        _rule("doc_too_thin:b", "doc_too_thin", {"doc_type": "ppt"},
              adjustment={"min_slides": 8}),
    ])
    text = store.as_prompt()
    assert "联网搜索" in text
    assert "PPT" in text and "8 页" in text
    assert text.startswith("- ")


def test_low_confidence_and_disabled_rules_are_hidden(tmp_path):
    store = _store(tmp_path)
    _write(store, [
        _rule("search_too_broad:a", "search_too_broad",
              {"action": "web_search"}, confidence=0.2),
        _rule("doc_too_thin:b", "doc_too_thin", {"doc_type": "doc"},
              confidence=0.9, enabled=False),
    ])
    assert store.as_prompt() == ""


def test_prompt_is_capped_by_count_and_length(tmp_path):
    store = _store(tmp_path)
    rules = []
    for i in range(20):
        rules.append(_rule("search_too_broad:%d" % i, "search_too_broad",
                           {"action": "web_search"},
                           confidence=0.5 + i / 100.0))
    _write(store, rules)
    text = store.as_prompt()
    assert len(text.splitlines()) <= config.EXPERIENCE_MAX_RULES
    assert len(text) <= config.EXPERIENCE_MAX_CHARS + 8


def test_higher_confidence_comes_first(tmp_path):
    store = _store(tmp_path)
    _write(store, [
        _rule("search_too_broad:low", "search_too_broad",
              {"action": "web_search"}, confidence=0.55),
        _rule("doc_too_thin:high", "doc_too_thin", {"doc_type": "ppt"},
              confidence=0.95, adjustment={"min_slides": 10}),
    ])
    lines = store.as_prompt().splitlines()
    assert "PPT" in lines[0]


def test_rule_sentence_never_leaks_absolute_path(tmp_path):
    rule = _rule("path_unreadable:z", "path_unreadable",
                 {"basename": "季度复盘.docx"},
                 adjustment={"skip_action": True})
    line = rule_sentence(rule)
    assert "季度复盘.docx" in line
    assert ":" not in line.replace("：", "")


def test_rule_sentence_handles_unknown_family():
    assert rule_sentence({"family": "unknown", "pattern": {}}) == ""
    assert rule_sentence({}) == ""


def test_wildcard_rule_reads_naturally():
    line = rule_sentence(_rule("user_undid:w", "user_undid", {"action": "*"},
                               adjustment={"require_confirm": True}))
    assert "先问一句" in line
