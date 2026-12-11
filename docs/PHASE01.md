# Phase 01 — Routing baseline / 运行基线

## Status and reproducibility

This branch implements the original full agent loop and six executable sandbox workflows. Verified GitHub Actions run 48737641283: both Python 3.11 and 3.12 passed Ruff, 17 pytest tests, catalog validation, 120-order seed smoke test and fake-key rejection. Evidence applies to code commit 4d3d763a0b4c7669ede231bc088253df362c87e5. No real DeepSeek key was supplied; live baseline and live E2E acceptance remain blocked. No claimed accuracy, throughput, or measured improvement. Phase 01 may be merged into main as an offline-tested implementation snapshot; scientific acceptance and real-model baseline remain blocked.

```sh
git clone https://github.com/1998x-stack/agent-skill-routing-project.git
cd agent-skill-routing-project
git switch phase/01-routing-baseline
uv sync --extra dev
cp .env.example .env
uv run routing validate-catalog
uv run routing seed
uv run pytest -q
uv run ruff check src tests
```

A fresh environment generates uv.lock; lockfile not committed because dependency resolution is unavailable in the authoring environment. CI installs declared dependency ranges. Freeze resolved dependencies and runtime versions before Phase 02 benchmarking.

## DeepSeek configuration

DEEPSEEK_API_KEY is fake in .env.example; replace locally. Official endpoint https://api.deepseek.com, default deepseek-flash. Explicit thinking disabled, no hidden fallback or provider web search. Adapter uses official OpenAI-compatible chat completions SDK, preserves native tool IDs and includes response/model ID and usage in traces. Call/turn budget and output token limit; no automatic retries. Model alias may change; record returned model version, provider environment and dependency resolution. Docs: https://api-docs.deepseek.com/guides/tool_calls/ and https://api-docs.deepseek.com/quick_start/pricing/.

```sh
uv run routing run --live --identity operator --query '在当前会话展示10月订单汇总与明细'
uv run routing run --live --identity operator --db artifacts/demo.sqlite --query '取消 O-101，先预览等待确认'
uv run routing eval --live --limit 6 --repeat 1 --max-calls 80
uv run routing eval --live --repeat 3 --max-calls 1000
```

Actual API charges apply. Budgets bound calls/output tokens, not monetary cost or total input tokens. No fake API response is used in the CLI. Full eval may stop partially at budget; report coverage.

## Runtime mechanics

Model sees all identity-permitted names and discovery tools. Descriptions obtained via list/search/read before activate_skill; body and corresponding business tools exposed only after activation. Incompatible mixed activation/handoff batches are rejected. Each model turn uses genuine tool schemas and ordered native response IDs. No expected-route label in context. First route recorded separately from final completion. Phase 02 will add replay stop policy and frozen fixtures.

SQLite seed: 120 synthetic orders and one existing daily-ops plan; fixed UTC clock 2026-11-01T12:00:00. Filter dates inclusive start/exclusive end. Pagination and aggregate are independent. Exact IDs can be queried. Batch writes transactional, version-checked and idempotent. The local scheduler coalesces missed occurrences, supports daily HH:MM in three zones, skips nonexistent DST wall time and chooses fold=0. Tick executes stored authorized notification task deterministically; not a live model call. Fixed filter windows only; rolling windows not supported yet.

## Trusted confirmation

Operator identity alone does not authorize mutation. The tool returns CONFIRMATION_REQUIRED and exact args; approve via local JSON array of {tool, arguments}, e.g. examples/approval.example.json, then rerun with --approve. Include precise reviewed idempotency key and payload; changed arguments are denied. Handoff and update are separately approved and scope-bound. Rerunning may produce different model arguments; not a multi-turn production consent UI. Persistent --db allows inspecting state; default per-run in-memory. No real notification; outbox state queued only.

```sh
uv run routing tick --db artifacts/demo.sqlite --now 2026-11-02T09:00:00+00:00
```

## Evaluation

38 development / 26 validation authored cases; human review pending, no sealed holdout. Normal cases all use operator with zero approvals so all six skills compete. Viewer reserved for denied route and unit tests. Write-oriented cases may stop at confirmation preview. Scripted offline tests exercise actual business state changes. Baseline stores case/repeat, route status, first route, final status, usage, selection and catalog hashes, JSONL traces, table-count evidence, route accuracy and coverage. Table counts alone are not sufficient to prove all state unchanged; stronger case-level DB assertions and E2E answer review remain needed. No claim of full task success based on route.

## Acceptance evidence and limitations

- Core code, dataset, workflow tests and CI committed. See PR and CI jobs for actual results.
- Offline evidence: https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48737641283 (code commit 4d3d763a0b4c7669ede231bc088253df362c87e5).
- Live gate blocked: replace fake key locally; run and inspect real traces for all six workflows.
- Human label review, exact dependency lock, frozen model snapshot and richer state assertions pending.
- No automatic optimizer, replay, candidate search or memory until subsequent phases.
- No real external channels, customer data, orders, or scheduling service.
- Existing PDF binary upload remains pending (see docs/INTERVIEW.md).
