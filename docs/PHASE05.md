# Phase 05 — Protected and paired regression

Status: offline-tested implementation; live acceptance blocked. Real model acceptance is blocked without a valid DeepSeek key and reviewed labels. No synthetic score is a live measurement.

## Protocol

```mermaid
flowchart TD
 A[Phase 02/03/04 artifacts] --> B[Reconstruct candidate and review]
 B --> C[Fresh frozen environment and unchanged parent]
 C --> D[Target plus all protected cases, paired 3 repeats]
 D -->|Complete and safe, positive target gain| E[Full development paired replay]
 D -->|Missing or failed gate| F[Retain rejection / blocked record]
 E --> G[Repairs, regressions, confusion, costs]
 G --> H[Champion eligibility or safe nonchampion]
 H --> I[Phase 06 pool; no deployment]
```

Verify historical replay, diagnosis and rewrite hashes, recompute evidence/directions, replay patch and validate exact semantic review. Only unique review-approved overlays are eligible. Source metadata/body hashes remain fixed; new code requires fresh snapshots and fresh control, not old scores. Current semantic runtime configuration, tools, rules, seed, baseline metadata and clock must match historical source; exact dependency versions and runtime code hashes are captured in the new snapshot. Model aliases may drift remotely.

For each candidate, run a matched small control and candidate on union of its historical target requests and every protected development request. Three repeats per request, strict majority; three different outcomes are incorrect. Missing/infra/budget observations block any gate. Critical protected cases must be unanimously correct (all three), even if the baseline fails; all protected cases must not regress at majority level. This intentionally conservative policy is stronger than merely blocking new critical majority failures. Require positive target net repair for small_pass. Survivors run a fresh full development candidate; a shared full control is evaluated once at the same snapshot/protocol and reused only within this experiment. Never reuse small-set scores as full-set scores. A full champion needs positive full and target net gain plus all protections; a safe nonchampion with repairs but no qualifying gain is a possible research-pool input, not an accepted champion. If any comparison is blocked or omitted, suppress global champion recommendation. No source file promotion or release.

## Commands

```sh
uv run routing regress --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --output artifacts/regression-plan
uv run routing regress --live --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --max-candidates 8 --max-calls 20000 --concurrency 8 --output artifacts/regression-v1
```

Plan-only makes zero calls; it still requires genuine reviewed source artifacts. Default budget is reserved conservatively per complete pair (3 repeats x case count x per-observation cap x 2); never start a pair that cannot be reserved. Full control is reused but its reservation is not recycled, which can underutilize the budget. Actual model calls are reported separately; budget is not a monetary or elapsed-time cap. No automatic retries. Results are write-once. Each replay is independently verified against its manifest and trace files. Report preserves per-repeat and per-case transitions, majority delta, target transitions, critical failures, protected regressions, excluded pairs, per-skill precision/recall, unanimity, consistency, directed confusion, calls/tokens/wall time. Delta is null for incomplete comparison. Same repeat index is a pairing unit, not a guarantee of same sampling randomness.

## Exact factorial ablation

```sh
uv run routing ablate --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --joint-arm arm-003 --output artifacts/ablation-plan
uv run routing ablate --live --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --joint-arm arm-003 --max-calls 10000 --output artifacts/ablation-v1
```

Choose the actual reviewed joint arm ID (arm-003 is illustrative). Must modify exactly order-query and notification. Derive D10 and D01 by projecting the exact replacement text of D11 onto the unchanged parent D00. Do not substitute independently generated single-arm text. Projected patches must have authorized single-skill directions, pass mechanical validation and get separate semantic review calls. If either fails, do not run the factorial. Reserve budget for all four arms plus two reviews. Same full development cases, snapshot, repeat and replay protocol. Report D10-D00, D01-D00, D11-D00, D11-D10-D01+D00, conditional effects and per-case interaction. All four arms must be complete for aggregate effects. Exploratory only, no automatic promotion. Independent model runs may vary; these are descriptive effects, not statistical causal proof. Report uncertainty from per-case variation; formal confidence intervals, repeated independent experiment seeds and equal-budget direct-rewrite comparison are further work.

## Outputs

regression.json, plan.json, full-snapshot.json, per-arm record.json, small-control and small-candidate replay bundles, small-pair.json; survivors have full-candidate bundle and full-pair.json, with shared full-control at root. Ablation writes exact metadata/overlays, projected reviews, four replay bundles and ablation.json. Keep raw data local.

## Limits

No actual API runs, measured repair rate or champion. Human label signoff, independent holdout, dependency lock, PDF binary upload and E2E live fidelity remain pending. No automatic selection on validation or holdout. Phase 06 will compare candidate strategies, not deploy an unvalidated description.

## Verified offline engineering evidence

- Source commit: `0daf96200071b84afa960934e0b3fa8424b50163`.
- [GitHub Actions run 48746049384](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48746049384): Python 3.11 passed 94 tests in 2.19s; Python 3.12 passed 94 tests in 3.22s. Ruff, regress and ablate CLI help and prior catalog/seed/freeze/preflight and fake-key checks passed. Previous 75 tests plus 19 new tests. Initial run 48745889597 passed 93 tests on both versions before additional projection pipeline coverage and replay identity verification.
- Tests cover paired repair/regression and incomplete cases, positive full gain, mandatory critical unanimity, protected regression, no target gain, report provenance and metadata tampering, exact factorial effects and partial comparisons, candidate reconstruction, shared full control, budget blocking, and projected review rejection / all-or-none factorial allocation. All synthetic reports and transport doubles remain pytest fixtures, not live evidence.
- Acceptance: offline implementation accepted for main. Real paired regression and ablation remain unexecuted; no champion promoted. The optional equal-budget direct-edit versus diagnosis-guided experiment and independent repeat seeds / uncertainty analysis remain open.
