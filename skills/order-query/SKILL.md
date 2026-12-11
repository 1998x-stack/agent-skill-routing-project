---
name: order-query
description: 查询订单记录、汇总统计、明细列表和业务报表。
---

# order-query

> Design-stage demo skill. Workflow contract only until Phase 01 connects implemented tools. No real external operations.

## Responsibility

在当前会话交付筛选后的明细及汇总统计；允许独立查询，无须后续操作。

## Required inputs

日期范围、状态、区域等已支持过滤条件。

## Authorized tool contracts (planned)

query_orders; aggregate_orders

## Workflow and boundaries

校验筛选条件，分页读取明细；需要汇总时对完整筛选范围调用 aggregate_orders，不使用分页数量冒充总数。输出表格、时间范围、币种及分页信息。不向外部渠道投递、不修改订单。

All operations are scoped to synthetic sandbox data. Runtime enforces typed arguments, permissions, confirmation and side-effect policy independently of these instructions. Missing input: clarify rather than fabricate. On tool error, report actual failure; never invent success.
