---
name: order-action
description: 处理订单记录、批量更新订单状态并返回操作结果。
---

# order-action

> Design-stage demo skill. Workflow contract only until Phase 01 connects implemented tools. No real external operations.

## Responsibility

目标订单 IDs 已明确时执行允许的状态变更。

## Required inputs

明确 IDs、目标状态、版本、权限和确认。

## Authorized tool contracts (planned)

update_order_status

## Workflow and boundaries

检查状态迁移白名单、乐观锁、幂等键和授权；事务提交后返回逐条结果或回滚原因。未知目标先交 discovery-orchestrator；不自行扩大目标集合。

All operations are scoped to synthetic sandbox data. Runtime enforces typed arguments, permissions, confirmation and side-effect policy independently of these instructions. Missing input: clarify rather than fabricate. On tool error, report actual failure; never invent success.
