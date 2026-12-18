# -*- coding: utf-8 -*-
"""自我进化的记忆载体：一个文件装下凌零「学到的关于你的一切」。

长期记忆（你明确要我记住的事）、偏好（聊着聊着学到的喜好）、规则（踩坑后
归纳出的调整）原本分散在三份文件里，换台电脑就得分别搬。这里把它们打包成
**一个** 可读的 JSON：在工作台「自我进化」页或桌宠右键菜单里「导出记忆…」，
拷到另一台机器上「导入记忆…」，Agent 就带着过去的经验继续干活。

格式固定、内容容错：导入按内容去重而不是按行号覆盖，同一份文件导两次
不会让记忆翻倍；文件不是凌零的记忆（或被手改坏）时抛 ValueError，由界面
翻成一句人话提示。
"""

import json
import os
import time

from framework.utils import logger

FORMAT = "lingling-evolve-memory"
SCHEMA = 3            # 3 增了 playbooks；2 的文件照样能导入（缺字段当空）

SUGGEST_NAME = "凌零记忆.json"


def _facts_of(fw) -> list:
    """当前长期记忆列表（记忆系统降级时为 []）。"""
    try:
        return [str(f).strip() for f in (fw.memory.facts or [])
                if str(f).strip()]
    except Exception:                        # noqa: BLE001 降级不影响导出
        return []


def collect(fw) -> dict:
    """把四份记忆打包成一个 dict（导出文件的内容就是它）。"""
    prefs = fw.prefs.all() if getattr(fw, "prefs", None) else []
    rules = fw.rules.all() if getattr(fw, "rules", None) else []
    playbooks = fw.playbooks.all() if getattr(fw, "playbooks", None) else []
    return {
        "format": FORMAT,
        "schema": SCHEMA,
        "exported_at": time.strftime("%Y-%m-%d %H:%M:%S"),
        "facts": _facts_of(fw),
        "preferences": prefs,
        "rules": rules,
        "playbooks": playbooks,
    }


def summarize(data: dict) -> dict:
    """一份记忆内容 → 四样条数（界面提示用，不落地）。"""
    data = data if isinstance(data, dict) else {}
    return {
        "facts": len(data.get("facts") or []),
        "preferences": len(data.get("preferences") or []),
        "rules": len(data.get("rules") or []),
        "playbooks": len(data.get("playbooks") or []),
    }


def dump_to(path: str, fw) -> dict:
    """导出到 path（原子写），返回 {"facts","preferences","rules","path"}。"""
    data = collect(fw)
    parent = os.path.dirname(os.path.abspath(path))
    if parent:
        os.makedirs(parent, exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
    counts = summarize(data)
    counts["path"] = path
    logger.info(f"[Evolve] 记忆已导出: {counts}")
    return counts


def read_file(path: str) -> dict:
    """读一份记忆文件并校验格式；不是凌零的记忆就抛 ValueError。"""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except OSError as e:
        raise ValueError(f"读不到这个文件：{e}")
    except ValueError:
        raise ValueError("这个文件不是有效的 JSON")
    if not isinstance(data, dict) or data.get("format") != FORMAT:
        raise ValueError("这不是凌零导出的自我进化记忆文件")
    return data


def load_to(path: str, fw) -> dict:
    """把文件里的记忆并进本机，返回本次真正新增的条数。"""
    data = read_file(path)
    added = {"facts": 0, "preferences": 0, "rules": 0, "playbooks": 0}

    for text in data.get("facts") or []:
        try:
            if fw.memory.remember_fact(str(text)):
                added["facts"] += 1
        except Exception:                    # noqa: BLE001 单条坏数据不拦整次导入
            continue

    if getattr(fw, "prefs", None):
        try:
            added["preferences"] = int(
                fw.prefs.restore(data.get("preferences") or []))
        except Exception as e:               # noqa: BLE001
            logger.warning(f"[Evolve] 偏好导入失败: {e}")

    if getattr(fw, "rules", None):
        try:
            added["rules"] = int(fw.rules.restore(data.get("rules") or []))
        except Exception as e:               # noqa: BLE001
            logger.warning(f"[Evolve] 规则导入失败: {e}")

    # 攻略本（schema 2 及更早的文件没有这个字段，当空处理）
    if getattr(fw, "playbooks", None):
        try:
            added["playbooks"] = int(
                fw.playbooks.restore(data.get("playbooks") or []))
        except Exception as e:               # noqa: BLE001
            logger.warning(f"[Evolve] 攻略导入失败: {e}")

    logger.info(f"[Evolve] 记忆已导入: {added}")
    return added
