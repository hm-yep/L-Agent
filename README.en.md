# LingLing (凌零) Agent Runtime

[![tests](https://github.com/hm-yep/L-Agent/actions/workflows/tests.yml/badge.svg)](https://github.com/hm-yep/L-Agent/actions/workflows/tests.yml)

A contract-driven agent runtime: one contract per tool, plan-orchestration, failure
classification, three-state permission gating, and an append-only audit log with undo.
A PyQt5 desktop pet is one optional front-end; the same execution layer also serves an
HTTP API and a web console.

`33 tools (27 real actions + 6 pure UI animations) · 904 passed / 1 skipped · 117 contract checks`

Every number on this line is checked by `tools/check_contracts.py` on each run — including
this line itself.

## What is actually verified

| Claim | How it is checked | Honest scope |
|---|---|---|
| Tool contracts, undo, permission chain | 117 contract checks + 904 passed / 1 skipped | Local, deterministic, no model needed |
| Docs never drift from reality | Contract compares doc numbers against a real `pytest --collect-only` | Catches stale numbers, not wrong claims |
| 27 tools produce real effects, 6 only animate | `VALID_ACTIONS` + effect-spec contract | The 6 animation tools have no side effects |
| Robustness under perturbation | 56.25% → 81.25% on 32 synthetic tasks | **Offline rule engine, synthetic fixtures, zero real LLM** |

## What is NOT proven

- **No credible real-model benchmark.** The only real-LLM eval has 38 prompts, n=1. A
  second run was voided by an API billing failure. The 50% figure does not count.
- **Local fine-tune is memorization.** 41 training samples, 60% holdout. In-distribution
  is 100%; that is recall, not generalization.
- **Some advertised capabilities are not on the desktop main path.** Multi-agent planning,
  Whisper voice, and Chroma RAG live in the API/web console or are optional extras. The
  desktop app does not route through them.
- **Two god objects.** `framework/core.py` (5,315 lines, 194 functions) and
  `ui/workspace_window.py` (4,350 lines). No ruff/mypy/black config, 242 broad
  `except Exception`, ~44% of functions carry a return annotation. Single author, 40 commits.

## Quick start

```bash
python -m venv .venv && .venv\Scripts\activate      # Windows
pip install -r requirements.txt
python main.py                                      # no API key needed: offline rules answer
```

With a key (any OpenAI-compatible provider — DeepSeek, Kimi, Qwen, GLM, OpenAI,
OpenRouter, SiliconFlow, or a local Ollama / LM Studio):

Settings → 云端模型 → pick a provider → paste the key → Save. Two steps; endpoint and
model are filled in automatically. Everything else lives under “高级设置”.

Linux: no Windows-only module is imported at module level (registry access is guarded by
`sys.platform`), but Linux is **not** CI-tested — treat it as untested, not supported.

## Verify it yourself

```bash
python -m pytest -q                 # 904 passed / 1 skipped
python tools/check_contracts.py     # 117/117
python main.py --selftest           # 34/34
```

## Docs

- [README.md](README.md) — full Chinese documentation (architecture, capabilities, boundaries)
- [产品功能介绍.md](产品功能介绍.md) — feature guide with eval tables and their sample sizes
- [docs/QUICK_START.md](docs/QUICK_START.md) — 5-minute setup

## License

MIT
