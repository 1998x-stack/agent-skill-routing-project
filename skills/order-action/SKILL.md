---
name: order-action
description: 处理订单记录、批量更新订单状态并返回操作结果。
---

# order-action

Use query_orders if versions are needed, then update_order_status on explicit IDs and current versions. Allowed transitions: pending -> processing/cancelled; processing -> completed/cancelled. Confirm exact args and idempotency key. Unknown objects require discovery first.

Synthetic environment only. Missing inputs: clarify. Tool errors must be reported honestly. Trusted runtime enforces permission and exact mutation approval independently of these instructions.
