---
name: discovery-orchestrator
description: 发现订单、筛选记录、组织批量业务操作并协调处理流程。
---

# discovery-orchestrator

> Design-stage demo skill. Workflow contract only until Phase 01 connects implemented tools. No real external operations.

## Responsibility

当操作对象尚未明确时先发现、筛选并交接，不能代替专项执行。

## Required inputs

选择条件、预期后续操作；缺少筛选规则时澄清。

## Authorized tool contracts (planned)

find_orders; handoff(order-action)

## Workflow and boundaries

返回稳定订单 IDs 和版本，展示待操作对象，取得确认后向 order-action 交接。未确认不写入。仅查询列表交给 order-query；已有明确 IDs 则直接交给 order-action。

All operations are scoped to synthetic sandbox data. Runtime enforces typed arguments, permissions, confirmation and side-effect policy independently of these instructions. Missing input: clarify rather than fabricate. On tool error, report actual failure; never invent success.
