---
name: business-analysis
description: 查询业务数据，进行订单趋势、指标对比、风险和异常原因分析。
---

# business-analysis

> Design-stage demo skill. Workflow contract only until Phase 01 connects implemented tools. No real external operations.

## Responsibility

跨时间、区域或多个指标的分析与证据化解释。

## Required inputs

分析对象、比较区间和指标；必要时澄清。

## Authorized tool contracts (planned)

aggregate_orders; compare_metrics; query_orders

## Workflow and boundaries

计算比较指标、变化率和分母，引用实际数据，零分母单列。原因只作为证据支持的假设，明确限制。不声称因果已验证；简单明细查询由 order-query 承接。

All operations are scoped to synthetic sandbox data. Runtime enforces typed arguments, permissions, confirmation and side-effect policy independently of these instructions. Missing input: clarify rather than fabricate. On tool error, report actual failure; never invent success.
