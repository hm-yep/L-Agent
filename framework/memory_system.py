# -*- coding: utf-8 -*-
"""记忆系统：对话记忆 + 用户偏好

- 记录最近 20 轮对话，调用 AI 时作为上下文传入
- 从对话中提取用户偏好（城市、兴趣等）
- 所有记忆保存为 JSON 文件，重启后保留
"""

import json
import os
import re
import time

# 同一会话的时间间隔阈值（秒），超过则视为新的一轮对话
SESSION_GAP_SEC = 10 * 60

from framework import config
from framework.utils import app_data_dir, logger


class MemorySystem:
    """对话记忆系统（JSON 持久化）

    多会话：所有对话按「会话」分组存在同一个文件里，`self.history` 永远
    指向当前会话的消息列表。工作台顶部可以新建 / 切换 / 删除会话；
    长期记忆（facts）与偏好是全局的，不随会话走。
    """

    def __init__(self):
        self.history = []          # 当前会话的消息 [{"role","content"}, ...]
        self._sessions = []        # [{"id","title","created","updated","messages"}]
        self._current_id = ""
        self.preferences = {}      # {"city": "...", "interests": [...]}
        self.facts = []            # 长期记忆：用户明确让记住的事实（字符串）
        self._file = os.path.join(app_data_dir(), config.MEMORY_FILE)
        self.load()

    # ------------------------------------------------------------
    # 多会话
    # ------------------------------------------------------------
    def _ensure_sessions(self):
        if not self._sessions:
            first = self._make_session()
            self._sessions.append(first)
            self._current_id = first["id"]
            self.history = first["messages"]
        elif not any(s["id"] == self._current_id for s in self._sessions):
            self._current_id = self._sessions[-1]["id"]
            self.history = self._current_session().setdefault("messages", [])

    def _sync_current(self):
        """把界面/调用方手里的 history 同步进当前会话（单条数据源仍是 history）。"""
        self._ensure_sessions()
        self._current_session()["messages"] = self.history

    def _title_from(self, text: str):
        """第一条用户消息的前截断做标题（跳过附件拼出的指令行）。"""
        session = self._current_session()
        if (session.get("title") or "新对话") != "新对话":
            return
        first = ""
        for line in str(text or "").splitlines():
            line = line.strip()
            if not line or line.startswith(("读一下", "分析一下")):
                continue
            first = line
            break
        if first:
            session["title"] = first[:18] + ("…" if len(first) > 18 else "")

    @staticmethod
    def _make_session(title: str = "新对话") -> dict:
        now = time.time()
        sid = "s%d" % int(now * 1000)
        return {"id": sid, "title": title or "新对话",
                "created": now, "updated": now, "messages": []}

    def _current_session(self) -> dict:
        for session in self._sessions:
            if session["id"] == self._current_id:
                return session
        return self._sessions[0]

    def current_session_id(self) -> str:
        self._ensure_sessions()
        return self._current_id

    def sessions(self) -> list:
        """给界面用的会话摘要（按创建顺序，最早的在最前）。"""
        self._sync_current()
        return [{"id": s["id"], "title": s.get("title") or "新对话",
                 "updated": s.get("updated", 0),
                 "count": len(s.get("messages") or []),
                 "current": s["id"] == self._current_id}
                for s in self._sessions]

    def new_session(self) -> str:
        """新建一个空会话并切过去，返回它的 id。"""
        self.save()                    # 先把当前会话的消息落盘
        session = self._make_session()
        while any(s["id"] == session["id"] for s in self._sessions):
            session["id"] += "x"
        self._sessions.append(session)
        self._current_id = session["id"]
        self.history = session["messages"]
        self.save()
        logger.info(f"[Memory] 新建会话 {session['id']}")
        return session["id"]

    def switch_session(self, sid: str) -> bool:
        """切到某个会话；找不到返回 False（界面据此不做任何变化）。"""
        self._ensure_sessions()
        target = next((s for s in self._sessions if s["id"] == sid), None)
        if target is None:
            return False
        self.save()
        self._current_id = sid
        self.history = target.setdefault("messages", [])
        self._trim()
        self.save()
        logger.info(f"[Memory] 切换会话 {sid}")
        return True

    def delete_session(self, sid: str) -> bool:
        """删掉整个会话（连同消息）；删的是当前会话时自动切到剩下的一个。"""
        self._ensure_sessions()
        if len(self._sessions) <= 1:
            # 只剩一个：删内容但保留会话壳，界面不会出现「没有对话」的空白
            if sid != self._current_id:
                return False
            self.history.clear()
            self._current_session()["messages"] = self.history
            self._current_session()["title"] = "新对话"
            self.save()
            return True
        before = len(self._sessions)
        self._sessions = [s for s in self._sessions if s["id"] != sid]
        if len(self._sessions) == before:
            return False
        if self._current_id == sid:
            self._current_id = self._sessions[-1]["id"]
            self.history = self._current_session().setdefault("messages", [])
        self.save()
        logger.info(f"[Memory] 删除会话 {sid}")
        return True

    # ------------------------------------------------------------
    # 对话历史
    # ------------------------------------------------------------
    def add(self, role: str, content: str, meta: dict = None):
        """新增一条对话记录（带时间戳），超出上限时裁剪。

        `meta` 是可选的附加信息（如「读取证据」），只跟着这条消息走，
        供工作台的对话页渲染成证据卡；不传就与以前完全一样。
        """
        entry = {"role": role, "content": content, "ts": time.time()}
        if meta:
            entry["meta"] = meta
        self._ensure_sessions()
        self.history.append(entry)
        if role == "user":
            self._title_from(content)
        self._trim()
        self._extract_preferences(content)
        self.save()

    def add_pair(self, user_text: str, reply_text: str):
        """成对记录一轮对话"""
        now = time.time()
        self._ensure_sessions()
        self.history.append(
            {"role": "user", "content": user_text, "ts": now}
        )
        self._title_from(user_text)
        self.history.append(
            {"role": "assistant", "content": reply_text, "ts": now + 0.1}
        )
        self._trim()
        self._extract_preferences(user_text)
        self.save()

    # ------------------------------------------------------------
    # 会话记录（供输入框下方的历史折叠面板使用）
    # ------------------------------------------------------------
    def get_pairs(self) -> list:
        """
        整理成一轮轮对话：
        [{"user": 问, "reply": 答, "ts": 时间戳, "new_session": 是否新会话}, ...]
        """
        pairs = []
        pending = None
        last_ts = None
        for item in self.history:
            if item.get("role") == "user":
                pending = {"user": item.get("content", ""),
                           "ts": item.get("ts", 0)}
            elif item.get("role") == "assistant" and pending is not None:
                ts = item.get("ts", 0) or pending["ts"]
                pairs.append({
                    "user": pending["user"],
                    "reply": item.get("content", ""),
                    "ts": ts,
                    # 与上一条间隔超过阈值就划分为新会话
                    "new_session": (last_ts is None
                                    or (ts - last_ts) > SESSION_GAP_SEC),
                })
                last_ts = ts
                pending = None
        if pending is not None:      # 只问未答的也算一条
            pairs.append({
                "user": pending["user"], "reply": "",
                "ts": pending["ts"],
                "new_session": (last_ts is None
                                or (pending["ts"] - last_ts) > SESSION_GAP_SEC),
            })
        return pairs

    def delete_pair(self, index: int) -> bool:
        """
        删除第 index 轮对话（用户消息与其回答一起删除，0 起始）。
        索引与 get_pairs() 返回的顺序一致，成功返回 True。
        """
        seen = -1
        for i, item in enumerate(self.history):
            if item.get("role") == "user":
                seen += 1
                if seen == index:
                    end = i + 1
                    if (end < len(self.history)
                            and self.history[end].get("role") == "assistant"):
                        end += 1
                    del self.history[i:end]
                    self.save()
                    logger.info(f"[Memory] 已删除第 {index + 1} 轮对话")
                    return True
        return False

    def turn_count(self) -> int:
        """对话轮数"""
        return len(self.get_pairs())

    def get_context(self, max_turns: int = None) -> list:
        """获取对话上下文（供 AI 调用）"""
        n = (max_turns or config.MEMORY_MAX_TURNS) * 2
        return list(self.history[-n:])

    def clear_history(self) -> int:
        """只清空对话记录，保留长期记忆与偏好（「新建对话」用）。

        返回被清掉的条数。刻意不复用 clear()：clear() 会连 facts /
        preferences 一起删掉，那是「清空全部记忆」，不是开一轮新对话。
        """
        n = len(self.history)
        if not n:
            return 0
        self.history.clear()
        self._current_session()["title"] = "新对话"
        self.save()
        logger.info(f"[Memory] 已清空 {n} 条对话记录（长期记忆保留）")
        return n

    def clear(self):
        """清空全部记忆（对话记录 + 长期事实 + 偏好）"""
        self.clear_history()
        self.preferences.clear()
        self.facts.clear()
        self.save()
        logger.info("[Memory] 记忆已清空")

    def _trim(self):
        """只保留最近 MEMORY_MAX_TURNS 轮（1轮=user+assistant两条）"""
        max_items = config.MEMORY_MAX_TURNS * 2
        if len(self.history) > max_items:
            self.history = self.history[-max_items:]

    # ------------------------------------------------------------
    # 长期记忆（用户明确要求记住的事实，跨会话注入 AI 提示词）
    # ------------------------------------------------------------
    def remember_fact(self, text: str) -> bool:
        """
        记住一条事实（去重、截断、上限 MAX_FACTS 条）。
        :return: 是否真的新增了（False 表示重复或为空）
        """
        text = (text or "").strip()
        if not text:
            return False
        if len(text) > config.FACT_TEXT_MAX:
            text = text[:config.FACT_TEXT_MAX]
        if any(f.lower() == text.lower() for f in self.facts):
            return False
        self.facts.append(text)
        if len(self.facts) > config.MAX_FACTS:
            self.facts = self.facts[-config.MAX_FACTS:]
        self.save()
        logger.info(f"[Memory] 长期记忆 +1: {text}")
        return True

    def forget_fact(self, index: int) -> str | None:
        """删除第 index 条长期记忆（0 起始），返回被删内容；越界返回 None"""
        if 0 <= index < len(self.facts):
            text = self.facts.pop(index)
            self.save()
            logger.info(f"[Memory] 长期记忆 -1: {text}")
            return text
        return None

    def forget_fact_by_text(self, text: str) -> str | None:
        """按内容删掉一条长期记忆（回退「记住」这一步；序号会动，内容靠得住）"""
        for i in range(len(self.facts) - 1, -1, -1):
            if self.facts[i] == text:
                return self.forget_fact(i)
        return None

    def get_facts_text(self) -> str:
        """长期记忆注入 AI 提示词用；没有时返回空串"""
        return "\n".join(f"- {f}" for f in self.facts)

    # ------------------------------------------------------------
    # 偏好提取
    # ------------------------------------------------------------
    def _extract_preferences(self, text: str):
        """从用户输入中提取偏好信息（城市/兴趣）"""
        if not text:
            return
        m = re.search(r"(我在|我在用|我在玩|我在看|我喜欢|我爱)([\w\u4e00-\u9fa5]{1,10})",
                      text)
        if m:
            key, value = m.group(1).strip("我在用看欢喜爱"), m.group(2)
            if key in ("city", "城市") or "天气" in text:
                self.preferences["city"] = value
            else:
                interests = self.preferences.setdefault("interests", [])
                if value not in interests:
                    interests.append(value)
                    self.preferences["interests"] = interests[-10:]

    # ------------------------------------------------------------
    # 持久化
    # ------------------------------------------------------------
    def save(self):
        """保存到 JSON 文件（当前会话 + 全部会话 + 全局长期记忆）"""
        try:
            self._sync_current()
            data = {"sessions": self._sessions, "current": self._current_id,
                    "history": self.history,
                    "preferences": self.preferences, "facts": self.facts}
            with open(self._file, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
        except OSError as e:
            logger.warning(f"[Memory] 保存失败: {e}")

    def load(self):
        """从 JSON 文件加载（重启后保留）"""
        if not os.path.exists(self._file):
            return
        try:
            with open(self._file, encoding="utf-8") as f:
                data = json.load(f)
            sessions = data.get("sessions")
            if isinstance(sessions, list) and sessions:
                self._sessions = [s for s in sessions
                                  if isinstance(s, dict) and s.get("id")]
                for session in self._sessions:
                    session.setdefault("messages", [])
                    session.setdefault("title", "新对话")
                self._current_id = str(data.get("current") or "")
                self._ensure_sessions()
                self.history = self._current_session()["messages"]
            else:
                # 老版本只有一个对话：迁进「对话 1」，原来的记录不丢
                session = self._make_session("对话 1")
                session["messages"] = list(data.get("history", []))
                self._sessions = [session]
                self._current_id = session["id"]
                self.history = session["messages"]
            self.preferences = data.get("preferences", {})
            self.facts = [str(f) for f in data.get("facts", [])
                          if str(f).strip()]
            self._trim()
            logger.info(f"[Memory] 已加载 {len(self._sessions)} 个会话"
                        f"（当前 {len(self.history)} 条）、"
                        f"{len(self.facts)} 条长期记忆")
        except (OSError, json.JSONDecodeError) as e:
            logger.warning(f"[Memory] 加载失败: {e}")
            self.history = []
            self._sessions = []
            self._current_id = ""
            self._ensure_sessions()
