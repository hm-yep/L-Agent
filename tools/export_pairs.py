# -*- coding: utf-8 -*-
"""P5 数据闭环（可选支线）：把真实跑过的轨迹导出成微调样本对。

只做**收集**这一步，不做重训。原因写在最前面，免得有人以为跑一遍这个脚本
就能让模型变聪明：

  * 云端模型的权重改不了（方案文档的前提）；
  * 本地 LoRA 只在「无网络兜底」时用，样本要攒到几百条才有意义；
  * 真正需要 GPU 的重训在 finetune/ 里，本脚本只负责把数据准备成那个格式。

数据来源（都必须是**真实运行**产生的，mock/离线规则跑出来的不算）：

  1. `data/exemplars.json`：真实云端模型跑通的多步轨迹（用户原话 + 动作序列）；
  2. `data/trajectory.jsonl`：turn_end 里带 `ok=false` 或 undo 账本的轮次，
     作为「这版输出被撤销/失败」的负样本标记（只记标记，不拿它当正样本）。

输出：`data/finetune_pairs.jsonl`，每条一行：
    {"instruction", "input", "output", "source", "schema"}

用法：
    python tools/export_pairs.py                # 导出并打印统计
    python tools/export_pairs.py --out X.jsonl  # 指定输出
    python tools/export_pairs.py --dry-run      # 只统计，不写文件
"""

import argparse
import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _ROOT not in sys.path:
    sys.path.insert(0, _ROOT)

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except (AttributeError, ValueError, OSError):
    pass

from framework import exemplars                     # noqa: E402
from framework import lora_format                    # noqa: E402
from framework.utils import app_data_dir             # noqa: E402

SCHEMA = 1
DEFAULT_OUT = "finetune_pairs.jsonl"


def _output_of(item: dict) -> str:
    """范例的五步动作 → 与推理时同一口径的 JSON 输出。"""
    actions = []
    for step in item.get("steps") or []:
        action = {"action": step.get("action")}
        action.update(step.get("params") or {})
        actions.append(action)
    return json.dumps(actions, ensure_ascii=False)


def collect_exemplar_pairs(path: str = None) -> list:
    pairs = []
    for item in exemplars.load(path):
        text = str(item.get("text") or "").strip()
        output = _output_of(item)
        if not text or not output:
            continue
        pairs.append({
            "instruction": lora_format.instruction_for(text),
            "input": "",
            "output": output,
            "source": "exemplar",
            "schema": SCHEMA,
        })
    return pairs


def collect_negative_turns(traj_path: str = None) -> list:
    """被撤销 / 以失败收尾的轮次：只做标记，供人工挑选后纠正。"""
    path = traj_path or os.path.join(app_data_dir(), "trajectory.jsonl")
    if not os.path.isfile(path):
        return []
    turns, current = {}, None
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    event = json.loads(line)
                except ValueError:
                    continue
                turn_id = event.get("turn_id") or ""
                if event.get("kind") == "turn_start":
                    current = turn_id
                    turns.setdefault(turn_id, {"ok": True, "undo": False})
                elif current and event.get("kind") == "turn_end":
                    info = turns.setdefault(current, {"ok": True, "undo": False})
                    if event.get("ok") is False:
                        info["ok"] = False
                    ledger = (event.get("payload") or {}).get("undo_ledger")
                    if ledger:
                        info["undo"] = True
    except OSError:
        return []
    return [{"turn_id": tid, "ok": info["ok"], "undo": info["undo"],
             "source": "trajectory"}
            for tid, info in turns.items()
            if (not info["ok"]) or info["undo"]]


def write_pairs(pairs: list, out_path: str) -> int:
    """按 lora_format 的单一真源拼训练文本，写 JSONL。"""
    written = 0
    with open(out_path, "w", encoding="utf-8") as f:
        for pair in pairs:
            row = dict(pair)
            row["text"] = lora_format.build_training_text(
                pair["instruction"], pair.get("input", ""), pair["output"])
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            written += 1
    return written


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="导出微调样本对（P5 数据闭环）")
    parser.add_argument("--exemplars", default="", help="范例文件路径")
    parser.add_argument("--trajectory", default="", help="轨迹文件路径")
    parser.add_argument("--out", default="", help="输出 JSONL 路径")
    parser.add_argument("--dry-run", action="store_true", help="只统计不写文件")
    args = parser.parse_args(argv)

    pairs = collect_exemplar_pairs(args.exemplars or None)
    negatives = collect_negative_turns(args.trajectory or None)
    out_path = args.out or os.path.join(app_data_dir(), DEFAULT_OUT)

    print(f"正样本（真实多步成功轨迹）：{len(pairs)} 条")
    print(f"待纠正轮次（失败 / 被撤销）：{len(negatives)} 条")
    print(f"门槛：本地 LoRA 至少攒到 300 条再考虑重训（当前 {len(pairs)} 条）")
    if args.dry_run:
        print("--dry-run：未写文件")
        return 0
    if not pairs:
        print("没有可用正样本：先真实跑几轮多步任务（云端模型），再导出")
        return 0
    written = write_pairs(pairs, out_path)
    print(f"已写 {written} 条到 {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
