# -*- coding: utf-8 -*-
"""流程攻略本测试：召回判据、提炼清洗、曲折检测、落盘与兜底。

隔离原则与其它用例一致：所有 Store 注入 tmp_path，绝不写脏真实 data/；
Framework 单例上的 playbooks 用完还原，避免影响后续用例。
真断言，不写 assert True。
"""

import json
from types import SimpleNamespace

import pytest

from framework import config, playbook

# QApplication 必须留一个模块级引用，否则新建的 app 会被立刻 GC，
# 连带删除它名下的 Framework 单例（后续调用报 "has been deleted"）。
_APP = None


TRANSCRIPT = (
    "用户：帮我配置 ROS2 环境，装 humble\n"
    "凌零：先执行 `sudo apt install ros-humble-desktop`，"
    "然后 `source /opt/ros/humble/setup.bash`\n"
    "用户：报错说找不到 rosdep\n"
    "凌零：先执行 `sudo apt install python3-rosdep`，"
    "再 `sudo rosdep init`，然后 `rosdep update`\n"
    "用户：还是不行，权限不够\n"
    "凌零：加 sudo 重新执行 `sudo rosdep init`\n"
    "用户：跑通了，感谢\n"
)

DRAFT = {
    "title": "Ubuntu 22.04 配置 ROS2 Humble 环境",
    "problem": "装 ros2 humble 时 rosdep 装不上、init 权限不够",
    "keywords": ["ros2", "humble", "rosdep", "ubuntu"],
    "preconditions": "Ubuntu 22.04，有 sudo 权限",
    "steps": [
        "1. 执行 `sudo apt install ros-humble-desktop`",
        "2. 执行 `source /opt/ros/humble/setup.bash`",
        "3. 执行 `sudo apt install python3-rosdep`",
        "4. 执行 `sudo rosdep init`，再执行 `rosdep update`",
    ],
    "traps": ["直接用 rosdep update 会报找不到命令，要先装 python3-rosdep",
              "不加 sudo 执行 rosdep init 会因权限不足失败"],
}


@pytest.fixture
def store(tmp_path):
    return playbook.PlaybookStore(str(tmp_path / "playbooks.json"))


# ------------------------------------------------------------
# 召回判据
# ------------------------------------------------------------
def test_score_matches_same_topic_only():
    """同类问题该命中，无关话题和空话一律 0 分（不能靠「配置」这种泛词认领）。"""
    assert playbook.score(DRAFT, "帮我配置 ros2 环境，humble 装不上") >= 0.34
    assert playbook.score(DRAFT, "把这份 PPT 改成蓝色主题") == 0.0
    assert playbook.score(DRAFT, "你好") == 0.0


def test_score_ignores_pure_version_fragments():
    """「2026 年的报告」不能被 22.04 这种版本碎片拽进 ROS 攻略。"""
    assert playbook.score(DRAFT, "整理一下 2026 年的报告") == 0.0


def test_keywords_drop_stopwords_and_numbers():
    words = playbook.keywords_of("Ubuntu 22.04 配置 ROS2 环境",
                                 ["配置", "环境", "22"])
    assert "ros2" in words
    assert "ubuntu" in words
    assert "配置" not in words and "环境" not in words
    assert "22" not in words


# ------------------------------------------------------------
# 提炼清洗：防编造是重点
# ------------------------------------------------------------
def test_clean_draft_keeps_steps_and_traps():
    clean, why = playbook.clean_draft(DRAFT, TRANSCRIPT)
    assert why == ""
    assert clean is not None
    assert len(clean["steps"]) == 4
    assert clean["steps"][0].startswith("执行 ")      # 编号被剥掉
    assert len(clean["traps"]) == 2
    assert clean["keywords"]


def test_clean_draft_rejects_invented_command():
    """模型补一条原文里没有的命令 → 整条拒收，理由是「怕是编的」。"""
    bad = dict(DRAFT, steps=list(DRAFT["steps"])
               + ["5. 执行 `sudo apt install ros-humble-navigation2`"])
    clean, why = playbook.clean_draft(bad, TRANSCRIPT)
    assert clean is None
    assert "编的" in why
    assert "navigation2" in why


def test_clean_draft_rejects_single_step():
    clean, why = playbook.clean_draft(dict(DRAFT, steps=["执行 `rosdep update`"]),
                                      TRANSCRIPT)
    assert clean is None
    assert "2 步" in why


def test_clean_draft_strips_duplicate_steps():
    dup = dict(DRAFT, steps=list(DRAFT["steps"]) + list(DRAFT["steps"]))
    clean, _why = playbook.clean_draft(dup, TRANSCRIPT)
    assert len(clean["steps"]) == 4


def test_parse_extraction_handles_code_fence():
    raw = "```json\n" + json.dumps(DRAFT, ensure_ascii=False) + "\n```"
    assert playbook.parse_extraction(raw)["title"] == DRAFT["title"]
    assert playbook.parse_extraction("我觉得这样就行") is None
    assert playbook.parse_extraction("") is None


def test_command_spans_finds_backticks_and_command_words():
    spans = playbook.command_spans("执行 `sudo apt update`，然后 source 一下")
    assert any("sudo apt update" in s for s in spans)


# ------------------------------------------------------------
# 存储：合并、上限、成效与停用
# ------------------------------------------------------------
def test_store_add_and_merge_same_title(store):
    item, merged = store.add(DRAFT, source=TRANSCRIPT)
    assert item and not merged
    again, merged2 = store.add(DRAFT, source=TRANSCRIPT)
    assert merged2 is True
    assert len(store.all()) == 1
    assert again["traps"] == item["traps"]          # 坑取并集，不重复


def test_store_merges_new_traps_from_second_round(store):
    store.add(DRAFT, source=TRANSCRIPT)
    second = dict(DRAFT, traps=["重启终端后要重新 source，否则 ros2 命令找不到"])
    item, merged = store.add(second, source=TRANSCRIPT)
    assert merged is True
    assert len(item["traps"]) == 3


def test_store_cap_drops_least_used(store, monkeypatch):
    monkeypatch.setattr(config, "PLAYBOOK_MAX", 2)
    for i in range(3):
        item, _ = store.add(dict(DRAFT, title="问题 %d" % i), source=TRANSCRIPT)
        assert item is not None
    assert len(store.all()) == 2


def test_store_match_respects_threshold(store):
    store.add(DRAFT, source=TRANSCRIPT)
    assert len(store.match("配置 ros2 humble 环境")) == 1
    assert store.match("给我写一份周报") == []


def test_store_record_use_retires_after_three_failures(store):
    item, _ = store.add(DRAFT, source=TRANSCRIPT)
    for _ in range(3):
        store.record_use(item["id"], ok=False)
    saved = store.get(item["id"])
    assert saved["enabled"] is False
    assert saved["disabled_reason"]
    # 停用后不再被召回
    assert store.match("配置 ros2 humble 环境") == []


def test_store_record_use_success_raises_confidence(store):
    item, _ = store.add(DRAFT, source=TRANSCRIPT)
    before = store.get(item["id"])["confidence"]
    store.record_use(item["id"], ok=True)
    assert store.get(item["id"])["confidence"] > before


def test_store_remove_and_clear(store):
    item, _ = store.add(DRAFT, source=TRANSCRIPT)
    assert store.remove(item["id"]) is True
    assert store.remove(item["id"]) is False
    store.add(DRAFT, source=TRANSCRIPT)
    store.clear()
    assert store.all() == []


def test_store_restore_skips_same_title(store, tmp_path):
    store.add(DRAFT, source=TRANSCRIPT)
    other = playbook.PlaybookStore(str(tmp_path / "other.json"))
    other.add(DRAFT, source=TRANSCRIPT)
    assert store.restore(other.all()) == 0       # 同标题不重复
    other.add(dict(DRAFT, title="换一题"), source=TRANSCRIPT)
    assert store.restore(other.all()) == 1


def test_store_survives_broken_file(tmp_path):
    path = tmp_path / "playbooks.json"
    path.write_text("{ 不是 json", encoding="utf-8")
    store = playbook.PlaybookStore(str(path))
    assert store.all() == []                     # 坏文件当空，不炸
    item, _ = store.add(DRAFT, source=TRANSCRIPT)
    assert item is not None


# ------------------------------------------------------------
# 提示词块
# ------------------------------------------------------------
def test_as_prompt_contains_steps_and_traps(store):
    store.add(DRAFT, source=TRANSCRIPT)
    hits = store.match("配置 ros2 humble 环境")
    text = store.as_prompt(hits)
    assert "【已有攻略】" in text
    assert "步骤" in text and "坑" in text
    assert "sudo apt install ros-humble-desktop" in text


def test_as_prompt_respects_budget(store):
    store.add(DRAFT, source=TRANSCRIPT)
    hits = store.match("配置 ros2 humble 环境")
    text = store.as_prompt(hits, max_chars=60)
    assert "【已有攻略】" in text
    assert "sudo apt install" not in text   # 预算不够就停在标题，不硬塞整条攻略


def test_as_prompt_empty_without_hits(store):
    assert store.as_prompt([]) == ""


# ------------------------------------------------------------
# 曲折检测
# ------------------------------------------------------------
def test_session_watch_needs_success_and_turns():
    w = playbook.SessionWatch(cooldown=0)
    w.note_user_text("报错了")
    w.note_actions(2)
    w.note_turn("配置 ros2")
    assert w.should_offer() is False       # 只有失败、没走通：不提议
    w.note_turn("ros2 还是不行")
    assert w.should_offer() is False       # 轮数够了但还没成功
    w.note_user_text("跑通了")
    assert w.should_offer() is True


def test_session_watch_cooldown_asks_once():
    w = playbook.SessionWatch(cooldown=900)
    w.failures, w.turns, w.success = 5, 3, True
    w.note_turn("配置 ros2")
    assert w.should_offer() is True
    assert w.should_offer() is False       # 冷却期内不再问


def test_user_signal_failure_wins():
    assert playbook.user_signal("还是不行，又报错了") == "failure"
    assert playbook.user_signal("跑通了，感谢") == "success"
    assert playbook.user_signal("那明天再说") == ""


def test_format_transcript_keeps_latest_and_skips_tool_roles():
    pairs = [("tool", "执行结果"), ("user", "第一句"), ("assistant", "第二句")]
    text = playbook.format_transcript(pairs)
    assert "用户：第一句" in text
    assert "凌零：第二句" in text
    assert "执行结果" not in text


# ------------------------------------------------------------
# evolve_memory：导出/导入带上攻略（旧文件缺字段也要能导）
# ------------------------------------------------------------
def _fake_fw(store):
    class _Memory:
        def __init__(self):
            self.facts = ["我喜欢深色"]

        def remember_fact(self, text):
            if text in self.facts:
                return False
            self.facts.append(text)
            return True

    return SimpleNamespace(
        memory=_Memory(),
        prefs=SimpleNamespace(all=lambda: []),
        rules=SimpleNamespace(all=lambda: []),
        playbooks=store,
    )


def test_evolve_memory_exports_playbooks(store, tmp_path):
    from framework import evolve_memory
    store.add(DRAFT, source=TRANSCRIPT)
    path = str(tmp_path / "记忆.json")
    counts = evolve_memory.dump_to(path, _fake_fw(store))
    assert counts["playbooks"] == 1
    data = json.loads(open(path, encoding="utf-8").read())
    assert data["schema"] == evolve_memory.SCHEMA
    assert data["playbooks"][0]["title"] == DRAFT["title"]


def test_evolve_memory_imports_playbooks(store, tmp_path):
    from framework import evolve_memory
    store.add(DRAFT, source=TRANSCRIPT)
    path = str(tmp_path / "记忆.json")
    evolve_memory.dump_to(path, _fake_fw(store))

    target = playbook.PlaybookStore(str(tmp_path / "target.json"))
    added = evolve_memory.load_to(path, _fake_fw(target))
    assert added["playbooks"] == 1
    assert len(target.all()) == 1


def test_evolve_memory_accepts_old_file_without_playbooks(store, tmp_path):
    """schema 2 的老记忆文件没有 playbooks 字段：导入照常，攻略记 0。"""
    from framework import evolve_memory
    path = str(tmp_path / "old.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"format": evolve_memory.FORMAT, "schema": 2,
                   "facts": ["旧记忆"]}, f, ensure_ascii=False)
    added = evolve_memory.load_to(path, _fake_fw(store))
    assert added["playbooks"] == 0
    assert added["facts"] == 1


# ------------------------------------------------------------
# Framework 集成：确认词、落盘、成效、提议
# ------------------------------------------------------------
@pytest.fixture
def fw(tmp_path, monkeypatch):
    global _APP
    from PyQt5.QtWidgets import QApplication
    # 必须留住引用：不赋值的话新建的 app 会被立刻 GC，随后所有 QObject
    # （包括 Framework 单例）跟着被删，用起来就是 "has been deleted"。
    _APP = QApplication.instance() or QApplication([])
    from framework.core import Framework
    try:
        framework = Framework.instance()
        framework.objectName()      # 碰一下 C++ 侧：已被删会抛 RuntimeError
    except RuntimeError:
        # 前面的用例把 app 销毁过，单例只剩 Python 包装：重建一个。
        Framework._instance = None
        framework = Framework.instance()
    saved = (framework.playbooks, framework._pb_watch, framework._pb_pending,
             framework._pb_worker, framework._pb_cancel, framework._pb_source,
             framework._pb_last_used)
    framework.playbooks = playbook.PlaybookStore(str(tmp_path / "pb.json"))
    framework._pb_watch = playbook.SessionWatch(cooldown=0)
    framework._pb_pending = None
    framework._pb_worker = None
    framework._pb_cancel = False
    framework._pb_source = ""
    framework._pb_last_used = []
    bubbles = []
    monkeypatch.setattr(framework, "show_bubble", lambda t: bubbles.append(t))
    monkeypatch.setattr(framework, "_said",
                        lambda t: framework.memory.add("user", t))
    yield framework, bubbles
    (framework.playbooks, framework._pb_watch, framework._pb_pending,
     framework._pb_worker, framework._pb_cancel, framework._pb_source,
     framework._pb_last_used) = saved


def test_confirm_word_starts_extraction(fw, monkeypatch):
    framework, _bubbles = fw
    calls = []
    monkeypatch.setattr(framework, "_start_playbook_extract",
                        lambda text: calls.append(text))
    framework._pb_pending = TRANSCRIPT
    assert framework._handle_playbook_reply("记") is True
    assert calls == [TRANSCRIPT]
    assert framework._pb_pending is None


def test_decline_word_records_nothing(fw):
    framework, bubbles = fw
    framework._pb_pending = TRANSCRIPT
    assert framework._handle_playbook_reply("不用") is True
    assert framework._pb_pending is None
    assert any("不记了" in b for b in bubbles)


def test_long_sentence_releases_pending(fw):
    """用户在说别的事（长句）：放弃这次提议，把话交回正常流程。"""
    framework, _bubbles = fw
    framework._pb_pending = TRANSCRIPT
    assert framework._handle_playbook_reply(
        "算了这个先不管，帮我把桌面上的表格分析一下") is False
    assert framework._pb_pending is None


def test_on_playbook_done_saves(fw):
    framework, bubbles = fw
    framework._pb_source = TRANSCRIPT
    framework._on_playbook_done(True, "", DRAFT)
    assert len(framework.playbooks.all()) == 1
    assert any("记下了一条攻略" in b for b in bubbles)


def test_on_playbook_done_rejects_invented(fw):
    framework, bubbles = fw
    framework._pb_source = TRANSCRIPT
    bad = dict(DRAFT, steps=list(DRAFT["steps"])
               + ["5. 执行 `sudo apt install ros-humble-navigation2`"])
    framework._on_playbook_done(True, "", bad)
    assert framework.playbooks.all() == []
    assert any("编的" in b for b in bubbles)


def test_on_playbook_done_reports_failure(fw):
    framework, bubbles = fw
    framework._on_playbook_done(False, "模型没返回内容", None)
    assert framework.playbooks.all() == []
    assert any("没返回内容" in b for b in bubbles)


def test_stopped_user_discards_result(fw):
    framework, bubbles = fw
    framework._pb_source = TRANSCRIPT
    framework._pb_cancel = True
    framework._on_playbook_done(True, "", DRAFT)
    assert framework.playbooks.all() == []
    assert bubbles == []
    framework._pb_cancel = False


def test_settle_playbook_use_marks_outcome(fw):
    framework, _bubbles = fw
    item, _ = framework.playbooks.add(DRAFT, source=TRANSCRIPT)
    framework._pb_last_used = [item["id"]]
    framework._settle_playbook_use("跑通了")
    saved = framework.playbooks.get(item["id"])
    assert saved["uses"] == 1 and saved["successes"] == 1

    framework._pb_last_used = [item["id"]]
    framework._settle_playbook_use("还是不行")
    saved = framework.playbooks.get(item["id"])
    assert saved["uses"] == 2 and saved["failures"] == 1


def test_settle_playbook_use_ignores_silence(fw):
    framework, _bubbles = fw
    item, _ = framework.playbooks.add(DRAFT, source=TRANSCRIPT)
    framework._pb_last_used = [item["id"]]
    framework._settle_playbook_use("帮我看看这个文件")
    assert framework.playbooks.get(item["id"])["uses"] == 0


def test_maybe_offer_playbook_after_struggle(fw):
    framework, bubbles = fw
    framework.memory.history = [{"role": "user", "content": TRANSCRIPT},
                                {"role": "assistant", "content": "先装 rosdep"}]
    framework._pb_watch.failures = 3
    framework._pb_watch.turns = 2
    framework._pb_watch.success = True
    framework._current_user_text = "配置 ros2 环境"
    framework._maybe_offer_playbook()
    assert framework._pb_pending
    assert any("攻略" in b for b in bubbles)


def test_maybe_offer_playbook_skips_without_struggle(fw):
    framework, bubbles = fw
    framework.memory.history = [{"role": "user", "content": "你好"}]
    framework._current_user_text = "你好"
    framework._maybe_offer_playbook()
    assert framework._pb_pending is None
    assert bubbles == []


def test_request_playbook_from_session_needs_content(fw):
    framework, _bubbles = fw
    framework.memory.history = [{"role": "user", "content": "你好"}]
    ok, why = framework.request_playbook_from_session()
    assert ok is False
    assert "太短" in why


# ------------------------------------------------------------
# 工作台：攻略在「自我进化」页里能看见、能删、能看全文
# ------------------------------------------------------------
@pytest.fixture
def window(fw, tmp_path, monkeypatch):
    from ui.workspace_window import WorkspaceWindow, page_index
    framework, _bubbles = fw
    saved = (config.MULTI_AGENT_ENABLED, config.KB_ENABLED)
    config.MULTI_AGENT_ENABLED = False
    config.KB_ENABLED = False
    w = WorkspaceWindow(framework, settings_path=str(tmp_path / "ws.ini"))
    try:
        w.switch_page(page_index("evolve"))
        yield w, framework, page_index
    finally:
        config.MULTI_AGENT_ENABLED, config.KB_ENABLED = saved
        w.detach()
        w.hide()


def _playbook_row(w):
    for row in range(w._memory_table.rowCount()):
        cell = w._memory_table.item(row, 0)
        if cell is not None and cell.text() == "攻略":
            return row
    return -1


def test_workspace_lists_playbook_in_memory_table(window):
    w, framework, _page = window
    framework.playbooks.add(DRAFT, source=TRANSCRIPT)
    w._refresh_evolve()
    assert w._memory_chips["playbook"].text().startswith("攻略")
    assert "攻略 1" in w._memory_chips["playbook"].text()
    row = _playbook_row(w)
    assert row >= 0
    assert DRAFT["title"] in w._memory_table.item(row, 1).text()


def test_workspace_deletes_playbook(window):
    w, framework, _page = window
    item, _ = framework.playbooks.add(DRAFT, source=TRANSCRIPT)
    w._refresh_evolve()
    w._memory_table.selectRow(_playbook_row(w))
    w._delete_evolve_row()
    assert framework.playbooks.all() == []
    assert _playbook_row(w) == -1


def test_workspace_detail_dialog_shows_steps(window, monkeypatch):
    """双击看全文：弹出来的正文要有步骤和坑，而不只是标题。"""
    from ui import workspace_window as ww
    w, framework, _page = window
    framework.playbooks.add(DRAFT, source=TRANSCRIPT)
    w._refresh_evolve()
    shown = []

    class _Box:
        Ok = 1                 # setStandardButtons(QMessageBox.Ok) 用的是类属性

        def __init__(self, *a, **k):
            shown.append(self)

        def setWindowTitle(self, _t):
            pass

        def setTextFormat(self, *_a):
            pass

        def setText(self, text):
            self.text = text

        def setStandardButtons(self, *_a):
            pass

        def exec_(self):
            return 0

    monkeypatch.setattr(ww, "QMessageBox", _Box)
    w._memory_table.selectRow(_playbook_row(w))
    w._show_memory_detail()
    assert shown and "sudo apt install ros-humble-desktop" in shown[0].text
    assert "坑" in shown[0].text
