# Phase 07 — Experience memory and final acceptance

Status: offline-tested implementation; live acceptance blocked. No live model search, memory gain, independent holdout, or release has been measured. This completes the engineering pathway, not the scientific acceptance.

## Architecture

```mermaid
flowchart TD
 A[Verified development diagnosis + paired regression] --> D[Diagnosis experience: hypotheses]
 A --> O[Optimization experience: observed outcomes and counterexamples]
 D --> L[SQLite content IDs + lifecycle]
 O --> L
 L --> R[Freeze approved snapshot; structured scope filters]
 R --> H[Diagnosis / writer only]
 H --> C[Fresh review and replay]
 C --> M[Equal-limit memory OFF vs ON]
 M --> S[Reconstruct selected DAG + validation pair; seal]
 S --> T[One-use independently reviewed external holdout]
 T --> E[Full sandbox execution and exact tool/DB assertions]
 E --> F[Human answer review]
 F --> G[Release eligibility + local rollback drill]
```

### Memory

Records are SHA-256 content-addressed JSON in SQLite; diagnosis and optimization have distinct kind and outcome. Diagnosis carries qualitative confidence, supporting/opposing evidence, falsification and limitations; it remains hypothesis_only. Optimization imports complete paired results from verified Phase 05 full replay or negative small-screen results (never treat a small gain as full evidence). Retain regressions, critical failures and no-gain interventions. Exact duplicate imports deduplicate; imports are pending until a named local reviewer explicitly approves. Revoke with reason; supersession inserts a pending version and retires predecessor only when the new version is approved. No in-place content updates. SQLite lifecycle is local, not tamper-proof; hashes are consistency checks, not proof of external provider or reviewer authenticity.

Retrieve exact conflict triple, matching semantic environment scope, active approval and subset of authorized skills. Scope includes model config, capability/body/tool hashes, clock, system, identity visibility and fixture policy, not historical runtime code hash (new optimizer code may change); new replay snapshots capture exact packages/runtime. Negative evidence prioritized, contradictions flagged for identical intervention text, bounded to 3 items / 2400 serialized characters per call. Log included/rejected IDs and reasons. Memory is untrusted advisory context, not a source of current evidence IDs or edit authorization. Current evidence and semantic review remain mandatory. No memory in runtime router, merge reviewer, validation or holdout; no direct Skill edits. No automatic memory updates during ablation. Initial import covers Phase 03/05 artifacts; Phase 06/07 search results are retained as artifacts, not automatically ingested. More advanced semantic retrieval is future work.

## Commands

Run from repo root. Use verified real Phase 02–05 artifacts; fake key is intentionally unusable.

```sh
uv run routing memory-import --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --regression-dir artifacts/regression-v1 --memory-db artifacts/experience.sqlite
uv run routing memory-list --memory-db artifacts/experience.sqlite
uv run routing memory-decide --memory-db artifacts/experience.sqlite --id "$MEMORY_ID" --status approved --actor "$REVIEWER" --reason "Reviewed trace and scope"
# revoke by passing --status revoked with a reason
```

```sh
uv run routing memory-compare --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --regression-dir artifacts/regression-v1 --memory-db artifacts/experience.sqlite --output artifacts/memory-plan
```

Live: add --live, new output directory, explicit --input-per-million and --output-per-million, and appropriate resource limits. Both arms use same starting candidate and complementary search with no prior seed candidates; freeze memory snapshot, independent fresh root per arm, equal caps and same development/validation requests. OFF has no memory, ON retrieves diagnosis and optimization separately. Report first eligible improvement attempt, failure count, memory exposure, resource use, selected validation accuracy. If no retrieved memory is included, do not claim treatment effect. Uses historical development tasks, therefore within-task efficiency rather than independent cross-task transfer; equal limits, not guaranteed equal spend; token contribution of memory alone is not measured. No training or parameter update. Repeated independent trials still required.

## Final holdout protocol

An independent evaluator prepares private JSONL and manifest outside this public repo BEFORE selecting a candidate. There is intentionally no checked-in holdout or fabricated human signoff. Minimum 30 cases, >=12 independently reviewed fine-grained task families, six skill labels, viewer denial/operator clarification, critical protection, all three approved mutation tools, exact successful required tool arguments/results and expected final database SHA-256. Task-family IDs map all dev/validation/holdout cases; holdout families must be disjoint from dev/validation. Coarse family_id is not independence. Human reviewer must check labels, near-duplicates, scenario family grouping, exact approval and oracle outputs. Machine checks exact overlap but cannot prove semantic independence or reviewer identity. Hash raw UTF-8 dataset bytes and manifest; use trusted private ledger. See [HOLDOUT_PROTOCOL.md](HOLDOUT_PROTOCOL.md).

Seal selected validation-eligible arm (Phase 06 greedy/complementary, or Phase 07 off/on) BEFORE loading actual holdout. Selection is predeclared by the operator, not based on holdout. Rebuild source seed provenance, DAG, candidate patches, current evidence, reviews, paired reports, and validation gain. Root retention is not improvement and cannot be sealed for release. Example:

```sh
uv run routing seal-candidate --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --regression-dir artifacts/regression-v1 --search-arm artifacts/search-v1/complementary --holdout-manifest-sha256 "$MANIFEST_SHA256" --output artifacts/sealed.json
uv run routing accept-holdout --seal artifacts/sealed.json --manifest /private/holdout-manifest.json --holdout /private/holdout.jsonl --ledger /private/holdout-ledger --output artifacts/holdout-plan
```

Only trusted evaluator may execute plan or live holdout. Live adds --live and explicit price estimates, new output path. Requires worst-case call reservation (7 x cases x per-run cap), 3 route repeats each for root and candidate + 1 complete candidate full execution per case. The local ledger is consumed before first model call, even if aborted; no reuse of that dataset in same ledger. Do not reset or bypass ledger; it is not a distributed access-control guarantee. Holdout data and raw artifacts remain private. No tuning on results; any new selection needs new unseen holdout. A failed or incomplete gate prevents full execution or release. Require positive paired holdout majority gain, critical unanimity, no protected regression. Full mode uses same frozen metadata and original runtime with fresh seeded SQLite per request, checks terminal status (not just first activation), expected tool calls + exact result hashes, database postcondition, no extra successful mutation, no unapproved state change, nonempty final response. Full answer accuracy is separately reviewed by a human, not inferred from tool calls. One full execution per case is a bounded test, not a reliability guarantee.

```sh
routing finalize --acceptance-dir artifacts/holdout-v1 --review /private/answer-review.json --manifest /private/holdout-manifest.json --holdout /private/holdout.jsonl --output artifacts/release-v1
uv run routing rollback-drill --release artifacts/release-v1/release.json --output artifacts/rollback-v1
```

After the final engineering audit, finalize reloads the original independent holdout and revalidates complete paired replay plus deterministic full execution from recorded model turns, without new API calls. It binds the exact execution environment and consumes one final-review decision, including a rejection; all answers must pass. Release eligibility is local research status only. Rollback drill writes immutable candidate/root metadata pointer snapshots and verifies root hash; no production deployment or source edits. Real deployment is out of scope. No successful experimental release if any gate blocked.

## Limits and acceptance

Valid DeepSeek credentials, real upstream artifacts, independently reviewed private holdout, human answer review and repeated trials are prerequisites. No live success claims or auto-promotion. Public project is reproducible engineering with offline fixtures, not verified accuracy or original research replication. Existing PDF binary upload and dependency lock remain pending. The original article's reported accuracy is not a project metric.

## Verified offline engineering evidence

- Source commit: `51b9a58bd8f90ed2fc1ab3cfd076fc6ba3a1a55c`.
- [GitHub Actions run 48757240094](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48757240094): Python 3.11 passed 124 tests in 2.47s; Python 3.12 passed 124 tests in 3.58s. Ruff, memory and acceptance CLI help, SQLite memory-list smoke and earlier fake-key rejection passed. 109 prior tests plus 15 new Phase 07 tests.
- Initial CI 48757118302 failed two import-format checks, fixed in source commit above. Final full CI passed on both versions.
- Tests cover content-addressed deduplication, pending/approved/revoked/superseded lifecycle, frozen memory snapshots, structured retrieval filters, contradictory negative evidence, memory tampering, diagnostic/writer-only advisory context, exact E2E tool results and database postconditions, unexpected mutation, independent holdout contract checks, seal tamper, call reservation and one-use ledger, human answer gate and local rollback drill. Test data and transport doubles are not live provider observations. Full historical ingestion, search DAG reconstruction and external holdout execution remain live-artifact-dependent; tests exercise component contracts rather than certify an end-to-end live experiment.
- Acceptance: seven cumulative offline engineering phases eligible for main. No real API results, human-reviewed independent holdout, memory benefit, final candidate promotion or production deployment. PDF upload and dependency lock remain pending.
