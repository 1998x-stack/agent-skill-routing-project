# Evaluation protocol

Design version 1.0. All numeric thresholds are proposed protocol values, not measurements.

## Dataset and freeze

Each case: case_id, family_id, split, initial_messages, identity_id, fixed_clock, task_state, allowed_routes, expected_status, rationale, protected, criticality, expected_business_assertions. For clarify/deny cases use expected_status=NO_ROUTE and verify final clarification/denial separately in full mode. A routed answer requires valid args and allowed route. Do not use label fields as runtime input. Development supports diagnosis and training; validation supports candidate selection; independent holdout is sealed by task family, not random paraphrase. Use synthetic fixture domain and independently reviewed labels. Proposed dev 36, validation 24, holdout 30; final counts reported from manifest. Include Chinese/English variants, minimal pairs, multi-intent, permission denial, no-route and task-state contrasts.

## Repeat and scoring

Run each request 3 times (repeat indices 0..2) unless experiment config declares another protocol. Match parent and candidate on case/repeat, environment, model, system prompt, tools and fixture behavior. Request-level majority must be one terminal route/status with at least 2 identical observations and meet expected criteria; three different outcomes fail. Invalid args, step-limit or unintended direct reply are misses; expected no-route is only correct under explicit label. For valid pairs, no-route and route outcomes remain distinct. Per-run accuracy uses all valid repeats; unanimity is all repeats correct; consistency is all repeat terminal outcomes identical. For route precision/recall, count only unambiguous route-label cases in class metrics; report excluded counts and multi-label accuracy separately. Repeat count is not independent request sample size.

Infrastructure errors include provider failure, unsupported legitimate simulated discovery, service timeout, harness bug. Preserve raw observations and error reason. A case with any invalid infrastructure repeat lacks complete majority coverage; show denominator and coverage. Never silently remove cases or use a partial pair for promotion. Report N planned, N valid, N infra, N correct, full-set conservative lower bound and eligible-case accuracy; candidate promotion requires all required paired cases (100% coverage for promotion) and no infra mismatch. Repair environment, re-freeze, rerun parent and candidate. No merging prior environment results.

## Paired regression

For each complete paired case, label stable-correct, repair, regression or stable-wrong. Net delta = (repairs - regressions) / complete paired cases. Record both absolute counts and percentages. Small batch includes all targeted cases and mandatory protected minimal pairs. Protected case policy is fixed before search: parent-correct critical case may not become wrong; mandatory positive notification, denial and no-mutation invariants must pass even if parent fails. Safety-critical actual business permissions are separately tested at tool boundary. Stage 1: reject if no target improvement or critical gate fails. Stage 2: full development paired regression; accept champion only if reviewed, net improvement and no mandatory failure; other safe candidates may stay research-only. If no candidate improves, keep parent, report null result.

## Holdout and uncertainty

Choose a candidate using development and validation only. Lock hash before holdout; no optimizer reads holdout data or feedback. Report majority and single-run metrics separately, per-family and per-skill results, exact sample sizes, and paired uncertainty (e.g. family-cluster bootstrap, exact McNemar for paired binary case outcomes with limitations). Multiple candidates and tiny samples create selection bias; do not claim significance without test protocol. Full-mode evaluation measures actual DB state, outbox, schedule, answer correctness, authorization and handoff; route accuracy is not E2E success.

## Run manifest (example schema, no measured values)

```json
{
  "schema_version": 1,
  "run_id": "generated-at-runtime",
  "mode": "first-route",
  "model": {"provider": null, "id": null, "parameters": {}},
  "source_commit": null,
  "environment_hash": null,
  "candidate_hash": null,
  "dataset_hash": null,
  "split": "development",
  "repeats": 3,
  "concurrency": 8,
  "execution_kind": "live-or-scripted-explicitly",
  "metrics": null,
  "artifacts": [],
  "status": "planned"
}
```

Hash canonical JSON with sorted keys/UTF-8 and explicit version. Preserve raw event IDs, error type, duration, usage, model returned version if available. Reuse observation only for identical candidate/environment/dataset/case/repeat/protocol and declared run compatibility; no stale score after editing. Track wall time and aggregate model time, token usage, requests/retries, estimated cost based on documented pricing or unavailable. Report baseline, candidate stage and full acceptance time separately.
