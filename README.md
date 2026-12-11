# Agent Skill Routing Project

> A reproducible, evidence-driven lab for improving agent skill selection.

一个以真实模型工具调用、可控业务沙箱和可追溯实验为基础的 Agent Skill 路由优化复现工程。源于公开文章与配套面试讲解，**不是原作者私有系统，也不宣称已复现其结果**。

## Current status / 当前状态

**Seven phases implemented and final engineering audit offline-tested — live scientific acceptance pending.** 已实现六个业务 Skill、SQLite 沙箱、DeepSeek 工具调用循环、业务权限、轨迹和基线 CLI。离线测试与真实模型结果分别记录。原文 31/34（91.18%）不是本仓库成绩。

## Why this project?

Skill 数量增加后，共享的查询、分析和执行步骤容易造成路由混淆。核心原则：按交付目的、对象是否明确、任务状态和职责边界选入口，而不是按关键词或工具重叠程度选择。

```mermaid
flowchart LR
  U[User request] --> A[Runtime agent]
  A --> D[Discover / read descriptions]
  D --> R[First activation]
  R --> B[Sandbox business execution]
  R --> T[Trace recorder]
  T --> H[Diagnosis]
  H --> C[Candidate patch]
  C --> V[Review and regression]
  V --> P[Candidate pool]
  P --> M[Experience memory]
  M --> H
  V -->|Accepted only| D
```

## Demo domain

合成订单运营业务：SQLite 订单数据、查询报表、外部通知 outbox、对象发现与编排、指定对象操作、周期计划、综合分析。没有真实客户数据、实际外发或生产权限。每个 Skill 的正文已经连接到渐进式加载运行时及真实 SQLite 工具。

| Skill | Responsibility |
|---|---|
| [order-query](skills/order-query/SKILL.md) | 会话内汇总与明细 |
| [notification](skills/notification/SKILL.md) | 外部渠道投递（仅沙箱） |
| [discovery-orchestrator](skills/discovery-orchestrator/SKILL.md) | 先筛选对象，再交接 |
| [order-action](skills/order-action/SKILL.md) | 已知订单的状态操作 |
| [schedule-manager](skills/schedule-manager/SKILL.md) | 新建或修改周期计划 |
| [business-analysis](skills/business-analysis/SKILL.md) | 多指标趋势、风险与原因分析 |

## Seven cumulative stages

| Phase | Planned branch | Deliverable |
|---|---|---|
| 01 | phase/01-routing-baseline | 可运行 Skill 业务沙箱与原始路由基线 |
| 02 | phase/02-first-route-replay | 真实模型循环、冻结 fixture、首路由截断 |
| 03 | phase/03-error-diagnosis | 错误分簇、证据与归因假设 |
| 04 | phase/04-description-rewrite | 定向 patch、能力审校 |
| 05 | phase/05-regression-evaluation | 保护例、配对回归和消融 |
| 06 | phase/06-candidate-search | 互补候选池与预算搜索 |
| 07 | phase/07-experience-memory | 经验检索、反例、独立验收 |

分支是可复现的历史快照，不是七份互不相干的代码。main 保留最近通过离线工程验收的阶段实现；真实模型实验单独验收，缺少密钥时标为 blocked，不能声称已完成实测或晋级优化候选。计划分支在阶段实现时建立，未实施不标记完成。

## Documents

- [Architecture](docs/ARCHITECTURE.md)
- [Seven-phase implementation roadmap](docs/ROADMAP.md)
- [Demo skills and business contracts](docs/DEMO_SKILLS.md)
- [Evaluation protocol](docs/EVALUATION.md)
- [Experiment and release policy](docs/EXPERIMENTS.md)
- [Interview guide and provenance](docs/INTERVIEW.md)
- [Agent development instructions](AGENTS.md)

## Phase 01 quick start

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ci.lock
python -m pip install --no-deps --no-build-isolation -e .
cp .env.example .env
routing validate-catalog
routing seed
pytest -q
ruff check src tests scripts
```

Edit .env locally with your real DeepSeek key. The example value is fake and rejected before API calls. Default model: deepseek-flash, non-thinking tool calling. No real notifications or real customer data.

```sh
uv run routing run --live --identity operator --query '在当前会话展示10月订单汇总与明细'
uv run routing eval --live --limit 6 --repeat 1 --max-calls 80
```

See [Phase 01 runbook](docs/PHASE01.md) for tool approvals, traces, scheduler, dataset and known limitations. No live metrics have been measured with a fake key. Phase 02 adds first-route replay using the same Agent Loop. See [Phase 02 runbook](docs/PHASE02.md).

## References

- [Agent Skills specification](https://agentskills.io/specification)
- [ProTeGi](https://aclanthology.org/2023.emnlp-main.494/)
- [GEPA](https://arxiv.org/abs/2507.19457)
- [ToolRewrite](https://arxiv.org/abs/2602.20426v2)
- [TextReg](https://arxiv.org/abs/2605.21318v2)

References motivate engineering choices; no claim of full algorithm reproduction. See the experiment protocol before reporting any metric.

## Phase 02 — frozen replay

```sh
uv run routing freeze --snapshot artifacts/dev-v1.json
uv run routing preflight --snapshot artifacts/dev-v1.json
# Real API key required for replay; offline freeze/preflight need no key.
uv run routing replay --live --snapshot artifacts/dev-v1.json --output artifacts/replay-v1
```

Freeze captures the initial descriptions and environment; optional description-only overlay produces a new candidate hash, not a new environment hash. CLI requires matching dataset and repeat/limit settings. Compare full mode and replay with the same snapshot and budgets. See [docs/PHASE02.md](docs/PHASE02.md).

## Phase 03 — diagnose observed routing errors

```sh
uv run routing diagnose --run-dir artifacts/replay-v1 --output artifacts/diagnosis-v1
# Optional live DeepSeek competing hypotheses (requires real key):
uv run routing diagnose --live --run-dir artifacts/replay-v1 --output artifacts/diagnosis-live-v1
```

Requires an actual Phase 02 first-route bundle for development cases, not a synthetic score. Verify trace and manifest hashes; analyze directed confusion, repeated misses, instability, and excluded runs. Generate bounded evidence packs and competing hypotheses without changing SKILL.md. See [Phase 03 runbook](docs/PHASE03.md).

## Phase 04 — controlled description rewrite

```sh
uv run routing rewrite --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --output artifacts/plan-v1
uv run routing rewrite --live --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --output artifacts/rewrite-v1 --max-candidates 8
```

The plan binds diagnosis, evidence and parent hashes. A live writer creates exact description replacements; a separate model call reviews capabilities, boundaries and direction alignment. Only review-approved candidates get a baseline-relative overlay for subsequent testing. Original SKILL.md files remain untouched; no candidate is promoted by review alone. See [Phase 04 runbook](docs/PHASE04.md).


## Phase 05 — protected paired regression

```sh
uv run routing regress --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --output artifacts/regression-plan
uv run routing regress --live --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --output artifacts/regression-v1
```

Reconstruct review-approved candidates, freeze a new environment, evaluate target and protected cases first, then full development replay against one shared fresh full control. Complete matched observations and critical protection are mandatory. Strict 2×2 ablation uses identical factor texts projected from a reviewed joint patch, separately reviews projections and evaluates all four arms. No automatic deployment. See [Phase 05 runbook](docs/PHASE05.md).

## Phase 06 — complementary candidate search

```sh
uv run routing search --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --regression-dir artifacts/regression-v1 --output artifacts/search-plan
```

Reconstruct Phase 05 passing candidates, then independently re-evaluate root and seed candidates in each strategy. Greedy mutates the current champion; complementary search can retain nondominated per-case coverage and merge compatible parents, with fresh review and full replay. Both use equal limits; actual spend may differ. Seal development winner before validation. Live search requires real credentials and explicit price estimates. See [Phase 06 runbook](docs/PHASE06.md).


## Phase 07 — experience memory and final acceptance

Import reconstructed development-only evidence, review and approve experience explicitly, compare memory OFF/ON with equal limits and no warm-start seeds. Seal a reconstructed validation-eligible candidate before an external holdout is opened. Require an independently reviewed, hash-locked dataset, exact full-tool/DB postconditions, and manual answer review. No automatic deployment. See [Phase 07 runbook](docs/PHASE07.md).

```sh
uv run routing memory-list --memory-db artifacts/experience.sqlite
uv run routing memory-compare --help
uv run routing seal-candidate --help
uv run routing accept-holdout --help
```

## Reproducible audit setup (Linux, Python 3.11/3.12)

```sh
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements-ci.lock
python -m pip install --no-deps --no-build-isolation -e .
python -m pip check
python scripts/verify_lock.py
ruff check src tests scripts
pytest -q
```

Use the active environment's `routing` command. Previous phase documentation uses `uv run`; after installing this exact version lock, use `routing` directly or `uv run --no-sync routing` to avoid silent re-resolution. This is a version lock for Linux Python 3.11/3.12, not a cryptographically hash-pinned wheel lock or universal platform lock. See [Final Engineering Audit](docs/FINAL_AUDIT.md).

### Unified research entry point

```sh
routing experiment --config configs/experiment.example.json --output artifacts/experiment-plan
```

Plan is offline. Live execution requires explicit prices, real API credentials, and a separately reviewed budget. See [runbook](docs/RUNBOOK.md) and [interview evidence](docs/INTERVIEW_EVIDENCE.md). Human experience approval and independent holdout remain separate.
