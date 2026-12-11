# -*- coding: utf-8 -*-
"""从一份文件或文件夹里归纳技能（草案）。

分工：
  - 这里只负责「读资料 → 交给模型 → 解析成草案」，不碰磁盘写操作；
  - 真正入库由 skill_store.add_draft() 做（它守着 SKILL_SAFE 白名单）；
  - 调用模型的网络请求在 ai_engine.propose_skill_llm()。

设计约束沿用 ADR 0002：**模型只在「学」的时候调一次，重放时零模型调用。**
所以这里产出的是动作序列模板（参数写成 {槽位}），不是自然语言说明。
"""

import json
import os
import re

from PyQt5.QtCore import QThread, pyqtSignal

from framework import ai_engine, file_reader, config
from framework.utils import logger

_MAX_LISTED = 40      # 文件夹最多列多少个文件
_MAX_SAMPLE = 3       # 最多抽几份示例读正文
_MAX_CHARS = 1200     # 每份示例读多少字
_MAX_FILE_CHARS = 4000


def _read_text(path: str) -> str:
    try:
        res = file_reader.read(path)
    except Exception as e:                       # noqa: BLE001 读不出就当没有
        logger.debug(f"[SkillLearn] 读取失败 {path}: {e}")
        return ""
    if isinstance(res, dict) and res.get("ok"):
        return (res.get("text") or "").strip()
    return ""


def summarize_path(path: str) -> str:
    """把文件/文件夹变成一段能交给模型的摘要。读不出内容时退化为文件名。"""
    path = os.path.abspath(path)
    if os.path.isdir(path):
        names = []
        for dp, dn, fn in os.walk(path):
            dn[:] = [d for d in dn
                     if not d.startswith(".") and d != "__pycache__"]
            for f in sorted(fn):
                if f.startswith("."):
                    continue
                names.append(os.path.relpath(os.path.join(dp, f), path))
                if len(names) >= _MAX_LISTED:
                    break
            if len(names) >= _MAX_LISTED:
                break
        samples = []
        for rel in names[:_MAX_SAMPLE]:
            body = _read_text(os.path.join(path, rel))
            if body:
                samples.append(f"--- {rel} ---\n{body[:_MAX_CHARS]}")
        return ("这是一个文件夹，路径 basename：%s\n共列出 %d 个文件：\n%s"
                "\n\n其中几份的内容摘录：\n%s"
                % (os.path.basename(path), len(names),
                   "\n".join(names), "\n\n".join(samples) or "（没能读出正文）"))

    body = _read_text(path)
    try:
        size = os.path.getsize(path)
    except OSError:
        size = 0
    head = ("这是一个文件，basename：%s，大小 %d 字节。\n内容摘录：\n%s"
            % (os.path.basename(path), size,
               body[:_MAX_FILE_CHARS] if body else "（正文读不出，只能按文件名判断）"))
    return head


def parse_draft(raw: str):
    """从模型回复里抠出 JSON 草案；抠不出就返回 None（不猜）。"""
    text = (raw or "").strip()
    if not text:
        return None
    m = re.search(r"\{[\s\S]*\}", text)
    if not m:
        return None
    try:
        obj = json.loads(m.group(0))
    except (ValueError, TypeError):
        return None
    steps = obj.get("steps")
    if not isinstance(steps, list) or not steps:
        return None
    clean = [s for s in steps if isinstance(s, dict) and s.get("action")]
    if not clean:
        return None
    return {
        "name": str(obj.get("name") or "").strip()[:config.SKILL_NAME_MAX],
        "reason": str(obj.get("reason") or "").strip(),
        "steps": clean,
    }


class SkillLearnWorker(QThread):
    """后台读资料 + 调一次模型，避免卡住工作台。"""

    done = pyqtSignal(bool, str, object)   # (成功与否, 失败原因, 草案 dict)

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = path

    def run(self):
        try:
            summary = summarize_path(self.path)
            if not summary.strip():
                self.done.emit(False, "这个文件/文件夹我没读出可用内容", None)
                return
            raw = ai_engine.propose_skill_llm(summary)
            if not (raw or "").strip():
                self.done.emit(
                    False, "模型没有返回结果（检查 API Key 或稍后重试）", None)
                return
            draft = parse_draft(raw)
            if not draft:
                self.done.emit(False, "模型返回的不是有效的技能草案", None)
                return
            self.done.emit(True, "", draft)
        except Exception as e:                   # noqa: BLE001 不炸主程序
            logger.warning(f"[SkillLearn] 归纳失败: {e}")
            self.done.emit(False, f"学习失败：{e}", None)
