# Phase 06 — Complementary candidate search

Status: implemented; offline CI evidence recorded separately. No real API search or candidate performance has been measured. GEPA-inspired per-instance selection, not a full GEPA implementation.

## Algorithm

```mermaid
flowchart TD
 A[Verify Phase 05 source, patch, review and small/full gates] --> B[Fresh root and same seed order per strategy]
 B --> C[Greedy champion-only mutation]
 B --> D[Complementary safe per-case frontier]
 D --> E[Compatible merge or mutation]
 C --> F[New evidence / direction / rewrite / review]
 E --> F
 F --> G[Fresh full development replay and protections]
 G --> H[Immutable candidate DAG]
 H --> C
 H --> D
 H --> I[Seal development champion]
 I --> J[Validation against fresh root]
 J --> K[Research selection only]
```

Candidate ID is SHA-256 of effective full description metadata. Frozen Node stores parent hashes, immutable metadata and majority-correct case IDs, safety status, evidence path and observed attempted calls. Each strategy uses one new development snapshot and independently reruns its root and every admitted seed. Historical Phase 05 scores are never reused. Seed loader reconstructs Phase 04 reviews and Phase 05 small/full reports, exact paired transitions and gates. Only full champion-eligible or safe-nonchampion seeds enter. If no seeds pass, baseline mutation remains possible. Root may be unsafe as an explicit control, not a safe pool member.

Per-case dominance uses strict coverage-set inclusion, not aggregate accuracy alone. Equal coverage retains lowest attempted-call cost then lexical content hash. Frontier excludes unsafe nodes. Champion must beat root in full dev score and pass safety. Complementary mutation picks frontier parent with greatest unique coverage beyond champion, then score and hash. Greedy mutates only current champion. Each parent gets at most one mutation attempt per strategy; merges attempted once per pair. Candidate cap includes failed, duplicate and seed attempts. Stop when no eligible proposal or budget is left. A failed mutation may terminate greedy earlier; equal limits do not imply equal realized compute.

Mutation loads parent's fresh verified replay bundle, chooses highest-ranked actual conflict, generates competing hypotheses, derives a narrow authorized direction and uses Phase 04 writer and separate reviewer. Merge uses exact compatible description replacements relative to common root; reject incompatible edits of the same skill. Choose mutually complementary frontier pairs by theoretical union size then hashes. Merge produces new content hash, never inherits coverage. Mechanical patch and new semantic review check the combined descriptions against actual body, tools and responsibility rules. No model receives validation labels during mutation. Only candidates with fresh full replay, complete paired outcomes, critical unanimous correctness, no root or parent protected-majority regression may enter safe pool. Unlike Phase 05, new search candidates skip a small gate and use full replay directly; this trades cost for simpler matched coverage. Nonchampion safe candidates may remain for coverage. No source file changes.

## Run

```sh
uv run routing search --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --regression-dir artifacts/regression-v1 --output artifacts/search-plan
```

For live run, add --live, select new output folder and provide --input-per-million and --output-per-million with verified price estimates in USD. Defaults in plan-only (0.2 and 0.8) are illustrative placeholders, NOT current DeepSeek prices. Example shell:

```sh
uv run routing search --live --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --rewrite-dir artifacts/rewrite-v1 --regression-dir artifacts/regression-v1 --max-candidates 8 --max-calls 30000 --max-tokens 2000000 --max-seconds 1800 --max-cost-usd 20 --input-per-million "$INPUT_RATE" --output-per-million "$OUTPUT_RATE" --output artifacts/search-v1
```

Limits apply **per strategy**, not across both. Hard call cap is synchronized across all provider calls (router, diagnosis, writer, reviewer). Reserve worst-case replay calls, 3 proposal calls and two validation replays before starting each attempt. No SDK retries. Token count, estimated cost and elapsed wall thresholds are checked before dispatch; in-flight responses may overshoot, and cost is an estimate without cache discounts or invoice verification. Missing usage or failed provider response stops further dispatch rather than treating unknown cost as zero. Report attempted calls, returned tokens, estimated cost and wall time; no hard dollar or network completion deadline is promised. A blocked replay is not a valid score. Price assumptions are user-supplied, not fetched or asserted current. Both strategies get equal caps, same seed order, snapshots, repeat=3 and concurrency; they may spend different amounts. Sequential independent runs can be affected by provider time variation.

## Selection and split discipline

Write dag.json with seal hash before validation. Compare the sealed dev champion to root on the 26 validation requests (no validation-guided mutation). Require complete paired validation, critical unanimity, no protected regression and positive validation majority delta; otherwise retain root, or block selection on incomplete pairs. No final release, no automatic promotion. Both strategy results include selected validation accuracy and resource usage; delta is descriptive, not statistical superiority. Current family_id means coarse skill class, shared across splits. Check distinct IDs and exact normalized request history; this is not an independent task-family holdout. No holdout is loaded. Phase 07 must arrange independent task families and human-reviewed labels. Validation is not a test set after selection.

## Artifacts

search.json, plan.json, development-snapshot.json, validation-snapshot.json; greedy/ and complementary/ each with root replay, attempt-NNN/ (proposal evidence, patch, review, replay, paired results as applicable, attempt record), dag.json, validation-root/ and optional validation-candidate/ and validation-pair.json, strategy.json. Output is write-once; candidate content and evidence are locally traceable. A union of correct cases across frontier is a theoretical oracle coverage, never a merged score. Hashes establish consistency, not external provider authenticity.

## Limitations

Real replay, search and validation selection await genuine credentials and actual Phase 05 artifacts. No measured improvements or deployed descriptions. Formal independent search seeds, equal actual spend comparisons, broader mutation strategies, conflicting-text merge, strict token/currency hard limits, crash resume, independent holdout, label review, dependency lock and PDF binary upload remain open. A fresh snapshot is required when code changes. Do not infer model training or parameter updates.

## Verified offline acceptance

- [CI run 48755687977](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48755687977), commit `16d031d97a6b3a0f0ad4a61dd205065d3c255b7b`: Python 3.11: 109 passed in 3.03s; Python 3.12: 109 passed in 2.22s. Ruff and CLI smoke checks passed. 15 new tests over Phase 05. Initial fixture import error corrected, then 107 tests passed before two additional tests.
- Validation requests `validation-deny` and `validation-clarify` were exact duplicates of development requests; replaced only their request text, retaining labels and protection attributes. Validation hash changes; previous validation results cannot be reused. Coarse classes overlap; independent holdout not established.
- Offline engineering accepted; live search, cost comparison and selection remain unmeasured. No candidate deployed.
