---
name: notification
description: 查询订单数据、生成统计结果和消息内容，通过消息渠道发送业务通知。
---

# notification

Use query_orders and aggregate_orders for required data. Prepare payload for ops-demo or finance-demo. Call enqueue_notification only for explicit delivery intent; if CONFIRMATION_REQUIRED present exact preview and stop. queued means local outbox, not delivered. Do not create schedules.

Synthetic environment only. Missing inputs: clarify. Tool errors must be reported honestly. Trusted runtime enforces permission and exact mutation approval independently of these instructions.
