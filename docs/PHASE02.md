# Phase 02 — First-route Replay

## Goal and status

Implement the second stage of the seven-phase engineering plan: preserve the real DeepSeek Agent Loop but interrupt a valid initial Skill activation **after schema, visibility and discovery checks and before loading its body**. No per-request business Store is allocated in replay. Offline freeze/preflight may create a temporary seeded Store solely to fingerprint the full comparison environment.

No real API key has been supplied; live route accuracy, full-vs-replay agreement, latency and token savings are unmeasured. Offline tests are not model experiments. Phase 01 full-mode CLI remains available; Phase 02 report schema is version 2.

## Architecture

```mermaid
flowchart TD
    A[Cases + Config + Baseline Catalog] --> B[Freeze snapshot and hashes]
    B --> C[Offline preflight]
    C --> D[FrozenCatalog and optional description overlay]
    D --> E[Same DeepSeek Agent Loop]
    E --> F[Discovery list/search/read]
    F --> E
    E --> G[Validate first activate_skill]
    G --> H{Mode}
    H -->|first-route| I[Stop before body / no business DB]
    H -->|full| J[Load body and run SQLite tools]
    I --> K[Trace / manifest / report]
    J --> K
    K --> L[Matched-mode comparison]
```

## Reproduce locally

From the repository root, use the existing `uv sync --extra dev` and `cp .env.example .env`. The fake key remains a placeholder. All freeze/preflight commands below are offline. Set an actual DEEPSEEK_API_KEY only in local .env before the --live commands.

```sh
uv run routing freeze --snapshot artifacts/dev-v1.json
uv run routing preflight --snapshot artifacts/dev-v1.json
uv run routing preflight --snapshot artifacts/dev-v1.json --overlay examples/description-overlay.example.json
uv run routing replay --live --snapshot artifacts/dev-v1.json --repeat 3 --concurrency 8 --max-calls 2000 --output artifacts/replay-v1
uv run routing replay --live --snapshot artifacts/dev-v1.json --repeat 3 --concurrency 8 --max-calls 2000 --mode full --output artifacts/full-v1
uv run routing compare-modes --full artifacts/full-v1/report.json --replay artifacts/replay-v1/report.json --output artifacts/fidelity-v1.json
```

Use `--limit 6 --repeat 1` consistently on freeze, preflight and both evaluation commands for a smaller smoke run; create a new snapshot path. For a candidate experiment use the same frozen snapshot and pass --overlay to replay. Example overlay is illustrative only, not optimized/validated. Phase 04 will add authorized patch/evidence review. Outputs and snapshot paths are write-once; do not overwrite evidence.

## Freeze contract

environment_hash covers source fingerprint, selected installed dependency versions, Python/SQLite versions, provider config, baseline Skill file hashes and metadata, identity visibility, tool schemas, system template, UTC clock, deterministic seed SQL dump hash, discovery algorithm, dataset bytes and selected ordered cases (including hidden labels, approvals and history), repeat count. Secrets are excluded. Preflight recomputes the snapshot and fails on drift. Dataset bytes and selected cases are both hashed. Snapshot captures the original catalog; editing baseline Skill files requires re-freeze. Candidate hash is computed from effective metadata only; overlay is in memory and can only replace existing description strings of <=600 Unicode code points. Search uses effective description, not stale cached baseline. Candidate and environment hashes are separate.

Search is deterministic casefolded whitespace-token substring scoring, sorted by descending score then name; empty results are valid. This deliberately models Phase 01 discovery semantics, not an embedding search service. Unsupported new discovery operations require implementation and a new baseline; malformed requests are invalid arguments, not infrastructure errors. Preflight checks visible names, read/search behavior, label visibility and history shape. Does not validate actual model behavior or independently approve labels.

## Execution and failure taxonomy

- ROUTED: first valid activation, recorded at the checkpoint; replay stops without a tool response for activation because there is no further model turn.
- NO_ROUTE: normal direct reply without activation; only expected clarify/deny cases can score it correct.
- INVALID_ARGUMENTS: invalid activation or mixed activation batch; miss.
- STEP_LIMIT / INCOMPLETE_RESPONSE: no valid activation before limit or incomplete reply; miss.
- INFRA_ERROR: provider or harness failure; excluded from eligible coverage, never silently dropped.
- BUDGET_LIMIT / UNSTARTED: incomplete observation; explicitly excluded and counted.
- Full-mode final status is independent of first-route status; post-route body/tool/provider failures do not erase an observed valid route. Full task success is not a route metric.

Concurrency uses ThreadPoolExecutor, independent provider and Recorder for each observation, no shared writable DB. Total model call budget is reserved deterministically across planned case/repeat pairs, capped by per-run max_steps and max_calls. Unused quotas are not recycled; this avoids race-dependent eligibility and budget overshoot. May reduce utilization with a small budget. Model calls and per-call output tokens are bounded; monetary cost, total input tokens and service wall-time budgets are not enforced. Actual network calls may incur charges.

## Artifacts and comparisons

Each run records model requests, native call IDs and responses, discovery results, first_route checkpoint and replay_stop event. Manifest captures environment/candidate/protocol/case/repeat identifiers, route status, final status, usage, elapsed ms and trace checksum. A prefix array excludes provider call IDs/timing and post-activation content; exact prefix equality is a strict descriptive comparison, not a proof of causal equivalence. Report JSON includes planned/eligible counts, coverage, single-run and majority accuracy with conservative lower bounds, unanimity, consistency, per-skill single-label precision/recall, status counts and per-case outcomes. Three distinct outcomes fail majority. Incomplete cases have null majority score. Full reports also compare complete seeded database dumps for unchanged-state checks.

Comparison requires matching live reports, environment, candidate, dataset and budget/concurrency protocol hashes plus identical case/repeat sets. It returns route agreement, exact normalized prefix agreement, mismatches, excluded observations, calls, tokens and wall times. Provider stochasticity/alias drift may remain even with a frozen local environment; report this limitation. Compare only comparable live runs, no claims based on scripted tests. Use Phase 03 diagnosis only with real observed misses.

## Acceptance and limitations

- Offline tests exercise prefix parity, no body access, no business Store, overlay retrieval, drift, permission, failure taxonomy, majority ties, incomplete coverage, concurrency quota and report comparison.
- CI smoke tests offline freeze/preflight and rejects fake key without creating live results.
- Live fidelity, route accuracy, cost and latency experiments remain blocked on real credentials and reviewed labels. Independent holdout and fully pinned dependency lock remain pending; package versions are recorded, not a lockfile.
- No automatic optimization or semantic review yet. Example overlay is manual and illustrative. Original article's 91.18% and timing are not repository results.

## Verified offline engineering evidence

- Source commit: `f1d47f4ecd1218f1d07e33b0b69660ddae380be8`.
- [GitHub Actions run 48740019848](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48740019848): both jobs successful. Python 3.11: 34 passed in 1.05s; Python 3.12: 34 passed in 1.04s. Ruff, catalog validation, 120-order seed, freeze (six-case smoke), baseline and overlay preflight, fake-key rejection for full and replay all passed. First CI attempt failed on two import formatting checks; corrected and rerun.
- Tests include the previous 17 Phase 01 checks and 17 new Phase 02 checks. Scripted and transport-double results are local test fixtures, not DeepSeek observations. Test runtimes are not agent latency.
- Acceptance: offline implementation accepted for main; live experimental acceptance blocked. Do not promote overlay or claim measured routing improvement. PDF binary from the interview guide remains pending, unchanged from Phase 01.
