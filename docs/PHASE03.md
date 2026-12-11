# Phase 03 — Evidence-linked Error Diagnosis

Status: implemented; offline acceptance evidence recorded below after CI. Real DeepSeek hypotheses and observed live misses require a valid key and Phase 02 bundle. No fabricated scores or traces. No description changes in this phase.

## Pipeline

```mermaid
flowchart TD
  A[Phase 02 report + snapshot + candidate + traces] --> B[Verify hashes, identity, labels, repeats]
  B --> C[Repeat / majority confusion matrix]
  C --> D[Directed conflict clusters]
  D --> E[Trace + description + capability + responsibility evidence]
  E --> F[Offline evidence pack]
  F --> G[Optional DeepSeek hypotheses]
  G --> H[Schema / citation / scope validation]
  H --> I[Unverified diagnosis and intervention directions]
  I --> J[Phase 04 candidate generation]
```

## CLI

Run from repository root. Existing Phase 02 bundle must contain report.json, snapshot.json, candidate.json, runs/<run_id>/trace.jsonl and manifest.json. Only development cases may enter optimization. Do not rename validation/holdout datasets to evade this gate. If no real report exists, first run Phase 02 with a real key. Phase 03 can analyze a historical Phase 02 bundle without requiring the current runtime hash to equal the old hash; do not use old snapshots for new replay after source changes.

```sh
uv run routing diagnose --run-dir artifacts/replay-v1 --output artifacts/diagnosis-v1
uv run routing diagnose --live --run-dir artifacts/replay-v1 --output artifacts/diagnosis-live-v1 --max-clusters 8 --max-misses 3 --max-controls 2
```

Offline command requires no API key, but does require genuine live-source artifacts. It computes evidence and marks hypotheses pending. The live command requests up to one DeepSeek response per selected cluster, no tools, no automatic retries; model output capped by configured max tokens. No real API key is stored. Provider failure or invalid JSON is recorded as failure, not repaired by guessing. No automatic cost claim. If no observed misses, no hypothesis call is made. Output directory write-once.

## Integrity and classification

Verify report schema, candidate metadata hash, baseline Skill file hash, dataset bytes and selected cases, repeat/quota protocol hash, recomputed metrics, per-observation provenance, unique safe run IDs, trace hashes, manifest and trace boundaries, request identity and first activation. The snapshot is historical; checksums ensure consistency, not cryptographic proof of provider origin. Independently inspect provider records before making live claims. Raw traces remain local.

Repeat confusion counts individual eligible observations; majority confusion counts complete requests, including NO_MAJORITY. Multi-label expected set is preserved as one label. Infrastructure/budget/unstarted observations are excluded explicitly; incomplete case misses can inform exploratory diagnosis but not candidate promotion. Rank directed clusters by distinct critical protected cases, distinct case count, then repeat miss count. A structural boundary hint (delivery_goal, object_state, task_stage, analysis_scope, etc.) is a taxonomy, not an inferred cause. Same query may have both correct and incorrect repeats; instability remains visible.

## Evidence and hypotheses

Evidence entries have deterministic ID, source locator, exact bounded text, source-text hash and truncation indicator. Sources: candidate descriptions, hash-verified original Skill bodies, frozen business tool schemas, versioned responsibility rules, labeled request, observable calls/results/terminal events. Rule IDs R-DELIVERY, R-OBJECT, R-STAGE, R-SCOPE, R-DENIAL encode existing responsibility matrix; they are authored contract summaries, not measured observations. Select up to 3 miss traces and 2 successful controls by default, prioritize critical and majority misses, prefer distinct requests before repeats. Successful repeats and similar successful tasks are observational controls, not causal counterfactuals. Evidence may be truncated; inspect original source before edits.

Live hypothesis schema requires 2–4 distinct types, claim, support and counterevidence IDs/quotes, limitations, qualitative confidence, intervention kind/scope/direction, predicted observation and falsification. At least one non-description alternative is required. Mechanical review checks exact quotes and miss evidence, requires description evidence for description-only directions and prohibits targeting outside implicated skills. Citation existence does not establish semantic relevance or causation; human review and intervention tests remain required. No hidden reasoning requested, no tools exposed, no description patch allowed in the structured schema. Evidence text is untrusted data; model output is advisory.

Outputs: cluster-NNN.evidence.json, cluster-NNN.diagnosis.json, diagnosis.json (source hashes, clusters, exclusions, unstable cases, records, unprocessed clusters, diagnosis hash). Source report hashes and evidence pack hashes bind the diagnosis to its input. A valid hypothesis is marked pending_intervention, not verified. Phase 04 will produce authorized patches and review them; Phase 05 will test competing hypotheses by ablation.

## Limitations

- No live API evidence yet. Tests use clearly marked scripted trajectories and transport doubles only.
- Static cluster taxonomy and bounded samples do not capture every error; semantic review remains manual.
- Model JSON parsing is strict; truncation can cause failed records. No repair/retry in this phase.
- Dataset split gate relies on development path convention, not a sealed holdout access-control system. Do not expose private data or holdout.
- Existing dependency lock, human label signoff, live fidelity experiment and PDF upload remain pending.

## Verified offline engineering evidence

- Code commit: `ec87625072ec4aa3322a644120d9b426467a0153`.
- [GitHub Actions run 48741863243](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48741863243): Python 3.11 passed 49 tests in 1.20s; Python 3.12 passed 49 tests in 1.70s. Ruff, diagnose CLI help, prior catalog/seed/freeze/preflight/overlay and fake-key smoke checks passed in both jobs. 34 prior checks plus 15 new diagnosis checks.
- New test evidence covers marked scripted fixture bundle, conflict counts, distinct-case and majority disagreement, successful control sampling, rejection of test fixtures by production diagnosis, trace/metric/candidate tampering, evidence quote/ID verification, competing hypotheses and scope enforcement, no tools in hypothesis requests, pack hash and development-only gate. No real provider response was used.
- Acceptance: offline implementation accepted for main, retaining Phase 03 branch. Live replay and hypothesis generation remain blocked by missing real DeepSeek credentials. No causal attribution, measured accuracy, optimization effect or candidate promotion is claimed.
