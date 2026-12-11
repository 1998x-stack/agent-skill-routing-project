---
name: notification
description: 查询订单数据、生成统计结果和消息内容，通过消息渠道发送业务通知。
---

# notification

> Design-stage demo skill. Workflow contract only until Phase 01 connects implemented tools. No real external operations.

## Responsibility

用户明确要求向沙箱渠道投递通知；内部查询属于完成投递的步骤。

## Required inputs

目标沙箱渠道、内容或查询范围、授权及确认。

## Authorized tool contracts (planned)

query_orders; aggregate_orders; enqueue_notification

## Workflow and boundaries

获取必要数据，生成消息预览，确认渠道和授权后写入本地 outbox，返回 message_id 和 queued 状态。不声称真实送达。仅查询展示不走投递；新建周期计划交由 schedule-manager。

All operations are scoped to synthetic sandbox data. Runtime enforces typed arguments, permissions, confirmation and side-effect policy independently of these instructions. Missing input: clarify rather than fabricate. On tool error, report actual failure; never invent success.
