# Audited research execution

## 1. Locked environment

Linux Python 3.11 or 3.12; use README's exact requirements-ci.lock install. Check pip check, scripts/verify_lock.py, Ruff and pytest before every experiment. Copy .env.example to .env locally and set a genuine DeepSeek key; never commit or paste it into logs. Plan mode does not call the provider.

```sh
cp configs/experiment.example.json configs/experiment.local.json
routing experiment --config configs/experiment.local.json --output artifacts/audit-plan
```

Review the plan, model configuration, dataset hashes, and worst-case reservations. Example config contains illustrative resource limits, no price claims; fill in real input/output token price estimates and choose an affordable call/token/cost/time budget. The global call cap is hard; token, estimated USD and time are dispatch thresholds that can be overshot by in-flight responses. Limits for search are per strategy within the global meter. No automatic retries.

```sh
routing experiment --live --config configs/experiment.local.json --output artifacts/experiment-v1
```

The runner performs a fresh matched full/first-route baseline, diagnosis, rewrite/review, target/protected/full paired regression, optional exact factorial ablation if a reviewed joint exists, two search strategies, then imports pending memory. It records stage status, content hashes, resources, and partial outputs. It stops instead of fabricating candidates when no valid hypotheses or reviewed patches exist. A reservation may be blocked even if some actual quota remains. Every output directory is write-once. Never delete unfavorable artifacts. This is a research runner, not automated deployment or proof of improvement.

## 2. Human checkpoints

Review real artifacts and approve only applicable memories. Use Phase 07 CLI for memory OFF/ON with separately explicit budgets. Do not auto-approve. Select one validation-eligible arm using a predeclared policy. Have an independent evaluator prepare private holdout and manifest before selection, then run seal-candidate with the manifest hash. The runner never accesses holdout. Use docs/HOLDOUT_PROTOCOL.md and docs/PHASE07.md for accept-holdout/finalize; finalization now requires original private manifest and JSONL. A rejected final-review decision is permanent within that acceptance directory.

## 3. Evidence and release

Collect actual trace IDs, matched-case coverage, resource use and failures. Keep all raw artifacts private; export only reviewed sanitized evidence. See INTERVIEW_EVIDENCE.md. No release tag without genuine scientific acceptance. On any gate failure retain root, report the failure and do not tune on holdout. A new evaluation needs new private holdout if prior data was revealed.

## 4. Artifact map

- plan.json, config.json, snapshot.json: immutable initial configuration.
- replay/, full-baseline/, mode-comparison.json: paired baseline and fidelity evidence.
- diagnosis/, rewrite/, regression/, ablation/ (if available): intervention evidence.
- search/: equal-limit strategy evidence.
- experience.sqlite: pending history only.
- stage-NN.json, experiment.json: run ledger and failure status.

The example is intentionally not a promise that a model will produce improvements. All actual metrics depend on the run.
