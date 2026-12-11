# Agent Skill Routing Project

> A reproducible, evidence-driven lab for improving agent skill selection.

一个以真实模型工具调用、可控业务沙箱和可追溯实验为基础的 Agent Skill 路由优化复现工程。源于公开文章与配套面试讲解，**不是原作者私有系统，也不宣称已复现其结果**。

## Current status / 当前状态

**Design baseline — implementation pending.** 本次先建立完整方案与六个演示 Skill；七阶段代码、测试和实测报告随后按验收门槛逐级推进。无实测结果时不展示准确率、提速倍数或通过率。原文的 31/34（91.18%）是其开发集结果，不是本仓库成绩。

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

合成订单运营业务：SQLite 订单数据、查询报表、外部通知 outbox、对象发现与编排、指定对象操作、周期计划、综合分析。没有真实客户数据、实际外发或生产权限。每个 Skill 的正文是待实现的工作流契约，尚未连接运行时。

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

分支是可复现的历史快照，不是七份互不相干的代码。main 始终指向最近验收的阶段；设计期指向设计基线。计划分支在阶段实现时建立，未实施不标记完成。

## Documents

- [Architecture](docs/ARCHITECTURE.md)
- [Seven-phase implementation roadmap](docs/ROADMAP.md)
- [Demo skills and business contracts](docs/DEMO_SKILLS.md)
- [Evaluation protocol](docs/EVALUATION.md)
- [Experiment and release policy](docs/EXPERIMENTS.md)
- [Interview guide and provenance](docs/INTERVIEW.md)
- [Agent development instructions](AGENTS.md)

## Planned quick start (not available yet)

Python 3.11+, uv, SQLite, pytest; one real model API adapter first, then optional native-runtime adapters. Commands below are target interfaces, not claims of working software.

```sh
uv sync
uv run pytest -q
uv run routing seed
uv run routing run --case demo-query --mode full
uv run routing eval --split dev --repeat 3 --mode first-route
```

Live model runs require user-configured API credentials and an explicit budget. Offline scripted responses test the harness only and never count as model results. The demo uses a local outbox and simulated scheduler, not a live messaging or scheduling service.

## References

- [Agent Skills specification](https://agentskills.io/specification)
- [ProTeGi](https://aclanthology.org/2023.emnlp-main.494/)
- [GEPA](https://arxiv.org/abs/2507.19457)
- [ToolRewrite](https://arxiv.org/abs/2602.20426v2)
- [TextReg](https://arxiv.org/abs/2605.21318v2)

References motivate engineering choices; no claim of full algorithm reproduction. See the experiment protocol before reporting any metric.
