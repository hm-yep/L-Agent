# -*- coding: utf-8 -*-
"""长期记忆注入：按问题挑相关的几条，不把整包记忆塞进提示词。"""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PyQt5.QtWidgets import QApplication  # noqa: E402

from framework import config  # noqa: E402
from framework.ai_engine import AIWorker, select_relevant_facts  # noqa: E402

_APP = None


@pytest.fixture(scope="module", autouse=True)
def _qt_app():
    global _APP
    _APP = QApplication.instance() or QApplication([])
    yield


FACTS = "\n".join(
    ["- 用户叫王智德，做的是产品经理"] +
    ["- 第%d条：周末喜欢去公园散步" % i for i in range(1, 25)] +
    ["- 用户做 PPT 时偏好深色背景，标题用金色强调"]
)


def test_irrelevant_memories_are_left_out():
    text = select_relevant_facts(FACTS, "帮我做一份深色PPT，标题要突出")
    assert "深色背景" in text
    assert "公园散步" not in text          # 24 条无关记忆不该跟着走
    assert len(text.splitlines()) <= config.MEMORY_PROMPT_MAX_ITEMS
    assert len(text) <= config.MEMORY_PROMPT_MAX


def test_no_overlap_falls_back_to_recent_and_stays_bounded():
    text = select_relevant_facts(FACTS, "今天天气怎么样")
    assert text, "一条都不重合时也要给最近几条，别让「你记得什么」答不上来"
    assert len(text.splitlines()) <= config.MEMORY_PROMPT_MAX_ITEMS
    assert len(text) <= config.MEMORY_PROMPT_MAX


def test_small_memory_set_is_kept_verbatim():
    small = "- 用户喜欢深色主题\n- 用户叫小明"
    assert select_relevant_facts(small, "随便聊聊") == small


def test_prompt_only_carries_selected_facts():
    base = AIWorker("帮我做一份PPT", [], "活泼")._messages()[0]["content"]
    worker = AIWorker("帮我做一份PPT", [], "活泼", facts=FACTS)
    system = worker._messages()[0]["content"]
    assert "深色背景" in system
    assert "公园散步" not in system
    injected = len(system) - len(base)
    assert injected <= config.MEMORY_PROMPT_MAX + 120
