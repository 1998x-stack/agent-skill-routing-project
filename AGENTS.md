# AGENTS.md — Engineering contract

## Scope and truthfulness

This repository independently reconstructs a published skill-routing optimization workflow. The original 31/34 score and candidate timings are reference-only. Never invent a trace, result, benchmark improvement, production experience, test pass, or completed phase. Use explicit states: planned, implemented, offline-tested, live-tested, accepted. Synthetic business records are allowed and must be labeled. Scripted model responses are test fixtures, not live evidence.

## Before editing

1. Read README, docs/ARCHITECTURE.md, ROADMAP.md, EVALUATION.md, EXPERIMENTS.md and relevant skill contracts. Inspect current branch and git status; preserve user changes.
2. Work on the next phase from the most recent offline-tested main implementation. Keep scope within phase. No rewriting old accepted phase branches; no force pushes.
3. Update relevant documentation and evidence manifest with actual commands, exit codes, model configuration, limitations and artifact paths.
4. Run offline tests, inspect real trace samples when available, and review diff. If no API credentials or budget, mark live gate blocked. Do not fabricate or substitute scripted results.

## Runtime rules

- Python 3.11+; exact CI dependency version lock (Linux/Python 3.11–3.12); typed dataclasses or Pydantic at boundaries; pytest. SQLite transactions and per-run temporary databases.
- Use a real provider SDK tool-call protocol in the live adapter. Keep provider-specific messages, tool call IDs, ordering and errors intact. Model must select from discovery metadata; expected labels are evaluator-only.
- No heuristic router disguised as LLM. No hidden expected-route injections, no fixed answers in fixtures, no editing fixtures to favor a candidate.
- The same runtime loop supports full and first-route modes. First-route intercepts valid activation before any Skill body/business execution; no external side effects.
- Skill frontmatter has name and description; bodies and resources loaded only on activation. Runtime catalog is generated from disk, sorted deterministically. Enforce unique skill names and path containment.
- Execute only registered tools with validated arguments, scoped identity, idempotency keys and authorization. Model text is never authority. No real outbound channels, real payments, real orders or shell execution by default.
- Read-only discovery tools are deterministic; legitimate unsupported discovery calls are infrastructure failures, not routing errors. Freeze a new environment and rerun baseline when simulator changes.
- Optimize only authorized description values (600 Unicode code points maximum). Never modify body, tool schema, runtime, permissions, labels, fixtures, or system prompt within the candidate experiment. Patch application is atomic and checks preimage hash.
- Redact API keys and personal information from persisted traces. Keep raw artifacts local unless explicitly sanitized and approved. Do not commit .env, databases, secrets or raw provider logs.

## Evaluation rules

Use request IDs and task families, frozen snapshots and matching repeat indices. Retain infra errors; no dropping unfavorable runs. Three-repeat majority score, individual correctness, unanimity, consistency, coverage and per-skill metrics. If no majority, fail under the default protocol. Mandatory protected-case failures and missing paired coverage prevent automatic promotion. Same score is not enough to establish causality. Never use holdout or its feedback in optimizer context or memory. If viewed and used for tuning, retire it.

## Branch / release

Phase names are listed in ROADMAP. Branch each phase from the latest reviewed main implementation. PR into main; prefer merge commit to preserve ancestry; do not delete phase branches. Main tracks the latest offline-tested phase implementation, not an unvalidated optimized candidate. An implementation merge with blocked live evidence is allowed only when explicitly recorded as offline-tested and live-blocked; it is not experimental acceptance. Archive snapshot SHA and evidence manifest. Do not claim live acceptance or promote any optimizer candidate without its live evidence. A phase with blocked live criteria can be reviewed on its branch but cannot be called live-validated. Do not force main to match an experimental branch. At Phase 07 completion compare tree equality and ancestry. If branch rules block merge, report rather than bypass.

## Target checks (introduced by phases)

```sh
python -m pip install -r requirements-ci.lock
python -m pip install --no-deps --no-build-isolation -e .
python -m pip check
python scripts/verify_lock.py
ruff check src tests scripts
pytest -q
routing validate-catalog
routing freeze --snapshot artifacts/audit-preflight.json
routing preflight --snapshot artifacts/audit-preflight.json
```

The audit lock is exact-version pinned, not hash-pinned; Linux Python 3.11/3.12 are the tested target. Do not use uv sync to silently resolve new versions during a locked experiment. CI runs offline checks without secrets; real-model evaluation is a separate opt-in run with a call/token/cost cap. Tests must cover invalid args, timeout, parallel calls, partial failure, prompt injection, authorization, fixture drift, zero side effects in replay and idempotency. Every phase PR includes scope, design tradeoffs, actual test evidence and remaining limitations.
