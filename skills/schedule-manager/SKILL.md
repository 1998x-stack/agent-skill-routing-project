---
name: schedule-manager
description: 配置周期业务任务、定时订单报表和通知计划。
---

# schedule-manager

> Design-stage demo skill. Workflow contract only until Phase 01 connects implemented tools. No real external operations.

## Responsibility

新建或修改周期安排；不承接已有计划触发的实际业务执行。

## Required inputs

频率、时区、任务规格、确认；修改时需要 schedule ID。

## Authorized tool contracts (planned)

upsert_schedule

## Workflow and boundaries

解析并验证受支持周期和时区，预览 next_run_at，确认后保存计划。固定时钟 tick 由运行时负责，将已存在计划交给业务 Skill。不得直接外发或把创建等同于执行。

All operations are scoped to synthetic sandbox data. Runtime enforces typed arguments, permissions, confirmation and side-effect policy independently of these instructions. Missing input: clarify rather than fabricate. On tool error, report actual failure; never invent success.
