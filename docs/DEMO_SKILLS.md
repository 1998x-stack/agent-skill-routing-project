# Demo skills and business contracts

Design domain: synthetic order operations. Six Skill packages are included with intentionally overlapping but truthful baseline descriptions. They define desired behavior, not yet runnable tools. No claims of observed routing errors until live runs.

## Data model and sandbox

SQLite orders(id, customer_id, created_at UTC, amount_cents, currency, status, region, version), order_events(event_id, order_id, prior_status, next_status, actor, at), outbox(message_id, channel, payload, idempotency_key UNIQUE, state, created_at), schedules(id, cadence, timezone, task_spec, next_run_at, enabled), schedule_runs(schedule_id, scheduled_at UNIQUE per schedule, outcome). Seed deterministic records across dates/regions/statuses; integer currency cents; fixed clock and explicit timezone. Each run gets fresh DB; test fixture checksum in snapshot. No real identities, external endpoints or customer information.

## Tool contracts (planned)

| Tool | Input | Actual effect / output | Constraint |
|---|---|---|---|
| query_orders | typed date range, status, region, cursor, limit | ordered rows + next cursor | bounds, read permission |
| aggregate_orders | same filters, allowed group_by | COUNT and SUM cents over full filtered set | no arbitrary SQL; do not aggregate across currencies |
| find_orders | typed filters | ordered stable IDs and version | discovery only |
| update_order_status | explicit ids, expected versions, target status, confirmation token | transactional event and state change | transition allowlist, authorization, idempotency |
| enqueue_notification | sandbox channel, payload, idempotency key, confirmation | outbox row only | notification permission and explicit delivery intent |
| upsert_schedule | cadence, timezone, task spec, confirmation | create/update schedule metadata | scheduler permission; not immediate execute |
| tick_schedule | fixed now, schedule ID | sandbox run record and handoff | only runtime/test clock, not user-facing direct route |
| compare_metrics | two bounded periods and metric set | computed changes with denominators | zero denominator handling; no causal proof |

Tools receive caller identity and confirmation state from trusted runtime, not LLM-controlled arguments. Read-only user cannot mutate or enqueue. Discovery returns IDs; order-action requires explicit IDs; discovery-orchestrator delegates after presenting/confirming selected IDs. Query and analysis return data/evidence in conversation. Notification can query internally but sends only to local outbox. Existing schedule execution uses recorded task spec and business skill, not schedule-manager. No hidden external effects.

## Responsibility matrix

| Condition | Expected first entry | Reason |
|---|---|---|
| View summary/detail in conversation | order-query | final deliverable is data |
| Send to sandbox channel | notification | explicit external intent |
| Find/filter unknown IDs then modify | discovery-orchestrator | necessary selection first |
| Modify known IDs | order-action | all target objects explicit |
| Create/change recurring arrangement | schedule-manager | configuring future work |
| Compare periods, investigate anomalies | business-analysis | cross-metric reasoning |
| Existing scheduled notification fires | notification | execution, not scheduling |
| Request too ambiguous / prohibited | clarify or deny (NO_ROUTE if expected) | don't force arbitrary skill |

For a composite request, decide first entry by actual prerequisites: unknown objects + operation means discovery-orchestrator; notification plus internal filtering may remain notification if no separate mutation is requested. Creating a schedule takes precedence over immediate execution only when the request is about configuring future work. Mixed independent goals can have multiple allowed first routes with rationale. Labels must be reviewed before freezing.

## Demo requests (illustrative, not dataset results)

| Query | Expected entry |
|---|---|
| 最近七天订单汇总和明细各给我一张表 | order-query |
| 把最近七天订单统计发到运营群（沙箱） | notification |
| 找出超期未处理订单，确认后批量关闭 | discovery-orchestrator |
| 把订单 O-101、O-102 标记为已完成 | order-action |
| 每天早上九点生成订单日报并投递到沙箱群 | schedule-manager |
| 比较本周与上周的订单金额和取消率，分析异常 | business-analysis |
| 现在执行已存在的日报通知计划 | notification |
| 生成一段通知文案给我看，不发送（含订单统计） | order-query |

The last example assumes data delivery includes composing a draft from returned data; if the eventual implemented capability does not support this, label as clarification or define a draft skill before freezing. No label should claim unsupported functionality.

## Skill file format

Use standard SKILL.md frontmatter with name and description, body documents inputs, execution steps, validation, output and handoff. Registry only exposes permitted metadata in route stage. Candidate changes only frontmatter description, never body or capability declarations. Phase 01 will implement actual tools and connect the Skill workflows. Validate name-directory match, YAML schema, no duplicate names and description length.
