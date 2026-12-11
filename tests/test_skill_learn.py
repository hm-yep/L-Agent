# -*- coding: utf-8 -*-
"""从文件/文件夹学技能：草案解析 + 入库存档。

守两条红线：
  1. 只收 SKILL_SAFE 里的动作（create_doc / shutdown 这类一律拒收）；
  2. 存下来的步骤必须能零模型重放，即 fill() 只做槽位替换。
"""

from framework import skill_store
from framework.skill_learn import parse_draft


def _store(tmp_path):
    return skill_store.SkillStore(str(tmp_path / "skills.json"))


def test_parse_draft_reads_fenced_json():
    raw = ('```json\n{"name":"发票汇总","reason":"把发票汇总成表","steps":['
           '{"action":"read_doc","path":"{路径}"},'
           '{"action":"analyze_data","path":"{路径}"}]}\n```')
    draft = parse_draft(raw)
    assert draft is not None
    assert draft["name"] == "发票汇总"
    assert len(draft["steps"]) == 2


def test_parse_draft_rejects_useless_reply():
    assert parse_draft("") is None
    assert parse_draft("我看不懂这份资料") is None
    assert parse_draft('{"name":"空的","steps":[]}') is None


def test_only_unsafe_actions_is_rejected(tmp_path):
    """create_doc 重放等于把旧文档再发一遍，必须被拒。"""
    store = _store(tmp_path)
    item, why = store.add_draft("危险技能", [
        {"action": "create_doc", "topic": "{主题}"},
        {"action": "shutdown"},
    ])
    assert item is None
    assert "可安全重放" in why


def test_unsafe_action_is_filtered_out(tmp_path):
    """混进一条危险动作时，只剔掉它，其余安全步骤照常入库。"""
    store = _store(tmp_path)
    item, why = store.add_draft("混合技能", [
        {"action": "create_doc", "topic": "{主题}"},
        {"action": "read_doc", "path": "{路径}"},
        {"action": "analyze_data", "path": "{路径}"},
    ])
    assert item is not None, why
    assert len(item["steps"]) == 2
    assert all(s["action"] != "create_doc" for s in item["steps"])


def test_draft_is_stored_and_replays_zero_llm(tmp_path):
    store = _store(tmp_path)
    item, why = store.add_draft("读目录再分析", [
        {"action": "list_dir", "path": "{路径}"},
        {"action": "analyze_data", "path": "{路径}"},
    ], source="来自报表文件夹")
    assert item and not why
    assert item["slots"] == ["路径"]
    assert item["source"] == "来自报表文件夹"

    steps, missing = skill_store.fill(item, {"路径": "D:/报表"})
    assert not missing
    assert steps == [{"action": "list_dir", "path": "D:/报表"},
                     {"action": "analyze_data", "path": "D:/报表"}]


def test_same_draft_is_not_stored_twice(tmp_path):
    store = _store(tmp_path)
    steps = [{"action": "list_dir", "path": "{路径}"},
             {"action": "analyze_data", "path": "{路径}"}]
    first, _ = store.add_draft("第一次", steps)
    second, why = store.add_draft("第二次", steps)
    assert first is not None
    assert second is None
    assert "已经会了" in why


def test_single_step_draft_is_rejected(tmp_path):
    store = _store(tmp_path)
    item, why = store.add_draft("只有一步", [
        {"action": "list_dir", "path": "{路径}"},
    ])
    assert item is None
    assert "一步" in why
