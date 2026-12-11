# Phase 04 — Evidence-constrained description rewrite

Status: implementation; CI evidence recorded below after verification. The original Skill sources remain unchanged. No live rewrite, reviewer decision, routing gain or candidate promotion has been measured.

## Pipeline

```mermaid
flowchart TD
  A[Verified Phase 02 replay] --> B[Reconstruct Phase 03 diagnosis / evidence]
  B --> C[Direction plan: single and joint scopes]
  C --> D[DeepSeek writer: exact replacement JSON]
  D --> E[Mechanical patch validation]
  E --> F[Separate DeepSeek semantic reviewer]
  F -->|approve| G[Immutable candidate overlay pending regression]
  F -->|reject| H[Retain rejection record]
  C --> I[Unchanged parent control]
  G --> J[Phase 05 paired tests]
  I --> J
```

## How to run

Run from repository root. Requires a genuine historical Phase 02 replay and Phase 03 live diagnosis with description-only hypotheses. Planning is offline and never invents hypotheses from an evidence-only diagnosis. Use a real DeepSeek API key only for live generation/review.

```sh
uv run routing rewrite --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --output artifacts/plan-v1
uv run routing rewrite --live --run-dir artifacts/replay-v1 --diagnosis-dir artifacts/diagnosis-live-v1 --output artifacts/rewrite-v1 --max-candidates 8
```

A plan-only invocation makes zero model calls. Live generation makes at most two calls per attempted direction (one writer and, if mechanically valid, one reviewer); no retries. Default eight directions, maximum 32. Model output token limits and credentials follow the existing provider configuration. Output paths must not exist. Each direction requires actual description-only hypotheses; if both query and notification are authorized, generate query-only, notification-only and joint arms. Single-skill arms derived from jointly scoped hypotheses are exploratory interventions, not proven isolated fixes. If only one skill is authorized, do not force a joint arm. Non-description hypotheses remain diagnosis records, not rewrite plans.

## Mechanical contract

Verify original report, snapshot, candidate, dataset and trace integrity using Phase 03 loader. Recompute cluster analysis and evidence packs, validate diagnosis report and per-record hashes, then derive direction IDs and authorized scopes. Patch contains exact old value, SHA-256 of old UTF-8 bytes, new description, rationale and exact evidence citations for each changed skill. Check scope equality, no duplicate edits, nonempty changed single-line description, at most 600 Unicode code points, no ASCII controls, YAML metadata roundtrip, local evidence and unchanged source file digests. Apply atomically in memory; do not write SKILL.md or rewrite its YAML. An overlay is relative to the original baseline, not just the immediately previous candidate, so earlier description changes are preserved. The original body and metadata bytes are untouched.

## Semantic review

A separate no-tool model call receives the direction, patch, effective candidate and evidence. Review each complete changed description against actual capability/body/tool evidence, responsibility rules, and intervention direction. Validate reviewer references, all changed skills, full candidate description equality, exact evidence quotes and consistent verdict. Approval requires all checks true, no issues, skill-local capability/tool evidence and responsibility evidence when provided. Rejection requires a finding. Evidence is untrusted data, never instructions. The writer and reviewer may be the same DeepSeek model; separate calls are not independent models. Mechanical validation does not prove semantic correctness; human spot review and paired regression remain necessary. No case-specific memorization or invented capability is permitted by the prompts, but semantic detection is model-assisted, not a formal guarantee.

## Artifacts

- control.overlay.json: unchanged effective parent (relative to original baseline).
- directions.json: full deterministic plan, including unattempted directions.
- arm-NNN/direction.json, patch.json, candidate.json, review.json, record.json: applicable records only; failure status retained.
- arm-NNN/overlay.json: only unique review-approved candidates; duplicate content hashes are recorded, not counted twice.
- rewrite.json: report, hash links, attempted call counts, unprocessed directions, candidate statuses, no evaluation score.

Review approval is **pending regression**, not candidate promotion or proof of improvement. Review rejection or failure does not expose an approved overlay. Manual overlays in the research harness remain possible; Phase 05 must verify review provenance before any release decision. Hashes verify artifact consistency, not external provider origin.

## Next stage

Phase 05 pairs the control and candidates on the same frozen replay environment, runs target and protected cases, then full regression and ablation. Code changes since an old snapshot require a new freeze/rebaseline for new live evaluation; archived diagnosis can still be inspected if its sources match. Do not compare scores across environment changes. No optimizer inputs from validation/holdout; current split restriction relies on a path convention, not sealed access control.

## Limitations

Fake key only in repository. Actual replay, diagnosis, writer and reviewer evidence are blocked until a real key and reviewed labels are available. Strict JSON parsing can reject truncated responses. No automatic retries, no guaranteed semantic correctness, no full cost cap beyond bounded calls/output tokens. Independent label review, dependency lock and interview PDF binary upload remain pending.
