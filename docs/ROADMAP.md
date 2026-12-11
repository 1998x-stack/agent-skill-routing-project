# Seven-phase implementation roadmap

Phases 01–07 have offline-tested implementation branches; live acceptance remains separate. This document is the cumulative roadmap, not seven completed experimental releases. Each phase must independently run from its own checkout. Preserve cumulative ancestry and immutable evidence. Use one PR per phase or multiple scoped PRs on the phase branch before final integration; retain phase branches permanently.

```mermaid
flowchart LR
  D[Design baseline] --> P1[01 Baseline] --> P2[02 Replay] --> P3[03 Diagnosis] --> P4[04 Rewrite] --> P5[05 Regression] --> P6[06 Search] --> P7[07 Memory]
  P7 --> M[main latest offline-tested implementation]
```

## Phase 01 — Problem discovery and runnable baseline
Branch: phase/01-routing-baseline. Start from design baseline main.
- Implement seeded SQLite order database and local tools, actual skill-body activation and full Agent Loop with provider SDK. Implement 6 Skills from contracts; deliberately overlapping but truthful initial descriptions, not intentionally broken runtime. Keep original descriptions frozen as baseline-v0.
- Dataset v1: human-reviewed route labels from task states, not model outputs. Proposed 36 development cases, 24 validation cases, 30 independent holdout cases; balanced families plus ambiguous/no-route and permission scenarios. Counts are targets, not measured. Include at least 2 positive and 2 near-miss cases per skill. Annotate allowed entry set, reason, protection, expected effects and required clarification.
- CLI seed/run/catalog; record actual tool call/return and final business-state assertions. Run a small full-mode live baseline and show real misroutes if observed; no guaranteed error or score.
- Gate: reproducible seed, six executable workflows, real SDK call, full-path tests for each Skill, denied writes, schedule ticks, outbox never contacts network, recorded baseline manifest. If model unavailable, offline-tested only; live milestone blocked.
- Interview evidence: overlapping operations vs different final deliverables; actual observed trace, not manufactured misroute.

## Phase 02 — First-route replay
Branch: phase/02-first-route-replay. Parent: reviewed Phase 01 implementation; required live evidence must exist before reporting dependent experimental results.
- Extract stop policy from same loop; record and stop at first valid skill activation (invalid calls terminal per protocol). Freeze catalog, system prompt, identity, history, clock, tools, fixture behavior, dataset, provider configuration and repeat protocol.
- Implement preflight, deterministic discovery fixtures, snapshot and candidate hashes, JSONL recorder, replay CLI. Explicit infrastructure taxonomy, unsupported-query tests, parallel-call handling and redaction.
- Compare matched full/replay first activation and runtime prefix; time both under same conditions; report replay coverage, errors, calls and token usage. Do not claim equivalence from identical scripted tests.
- Gate: replay has zero body/business side effects; prefix parity with scripted response; live matched runs and baseline report, discrepancy analysis, reproducible config. Changed simulator requires new frozen baseline.
- Interview evidence: real model + simulated pre-route tools, first activation cutoff.

## Phase 03 — Error diagnosis
Branch: phase/03-error-diagnosis. Parent: reviewed Phase 02 implementation; required live evidence must exist before reporting dependent experimental results.
- Generate directed expected-to-actual confusion matrix and group actual miss traces by goal/state/input/scope. Preserve disagreement and no-route cases. Rank conflicts by counts plus protected severity.
- Extract exact description/body/tool evidence references, hashes, and responsible-rule IDs. Diagnostic LLM gets observable trace and known labels offline, outputs structured hypotheses (support, opposing evidence, competitors, proposed intervention, confidence-as-qualitative).
- Validate IDs and cited text spans mechanically. Distinguish observation from hypothesis. Include alternative causes (discovery visibility, state misread, ambiguous label, tool-protocol failure). Not every error is fixable by description.
- Gate: trace-linked diagnosis for at least one observed conflict if any; schema and negative tests, human spot review. No hidden chain of thought or causal claim without interventions.
- Interview evidence: diagnosis -> direction separated from edit.

## Phase 04 — Description rewriting and evidence review
Branch: phase/04-description-rewrite. Parent: reviewed Phase 03 implementation; required live evidence must exist before reporting dependent experimental results.
- Direction record includes affected skills, targeted conflict, scope, forbidden changes and desired behavioral delta. Generate structured exact replacements tied to parent hash and evidence. Preserve unaffected metadata and all bodies byte-for-byte. Enforce <=600 Unicode code points per description; replace/merge/delete before adding.
- Mechanical patch validation: expected text occurs exactly once, authorized path, valid YAML roundtrip, no extra files, hash and length. Semantic reviewer checks every new claim and exclusion against capability and responsibility contracts; record reviewer model/config, independent call (not independent model if same).
- Generate query-only, notification-only and joint candidates if conflict observed. Keep unchanged control. Candidate immutable content hash and diff.
- Gate: accept/reject examples, no unsupported capability, no unrelated edits, rejected malformed/unsafe candidates, human spot review; candidate is not promoted merely for passing review.
- Interview evidence: semantic interface vs implementation.

## Phase 05 — Protected and paired regression
Branch: phase/05-regression-evaluation. Parent: reviewed Phase 04 implementation; required live evidence must exist before reporting dependent experimental results.
- Evaluate target and protected cases first, reject mandatory regression; then full paired development replay for survivors. Use repeat=3, matching case/repeat IDs, manifest-level compatibility. Add majority, single-run, unanimity, per-skill precision/recall, confusion, repair/regression, coverage and cost.
- Four-arm ablation (D00, D10, D01, D11) of query vs notification description, same budget and environment, report per-case results and uncertainty. Compare direct rewrite vs diagnosis-driven under matched budget when possible.
- Gate: infra errors invalidate affected comparisons; no missing critical pairs; no critical regressions; evidence of net improvement required for champion promotion, otherwise baseline remains. Report actual numbers even if negative. Keep all paired observations, do not overwrite prior reports.
- Interview evidence: protection gates, paired comparison, no guarantee of improved score.

## Phase 06 — Complementary candidate search
Branch: phase/06-candidate-search. Parent: reviewed Phase 05 implementation; required live evidence must exist before reporting dependent experimental results.
- Store immutable candidate DAG (parent IDs, hash, direction, diff, review, per-case scores, cost). Keep champion and safe nondominated/unique-coverage candidates. Explicit budget: max candidates, model calls, tokens, wall time, cost ceiling; deterministic selection/tie break.
- Select parent by per-instance coverage and conflict relevance, generate bounded mutation or merge. Merging creates a new hash; re-review and replay. Candidate union is theoretical upper coverage, not measured merged score.
- Compare greedy champion-only against complementary search at equal budgets; use validation for final selection, never holdout.
- Gate: tests for dominance, tie break, no unsafe parent reuse, budget abort, merge invalidation, reproducible seed and live search evidence if available.
- Interview evidence: GEPA-inspired search, not full GEPA reproduction.

## Phase 07 — Experience memory and final acceptance
Branch: phase/07-experience-memory. Parent: reviewed Phase 06 implementation; required live evidence must exist before reporting dependent experimental results.
- SQLite diagnosis and optimization memories separately: conflict type, evidence, intervention, outcome refs, applicable conditions, environment/model, counterexamples, confidence/status, supersedes. Deduplicate, version, invalidate and retain rejected strategies.
- Retrieval uses structured conflict and scope filters first, optional lexical/embedding rank second. Log retrieved IDs, included IDs, rejected IDs/reasons and token cost. Memory only influences optimizer, not runtime router or protected/holdout labels. Validate retrieval freshness and conflicting evidence.
- Compare memory off/on under equal starting candidate, dataset, model, and budgets; measure attempts to accepted improvement, failures, cost and performance. Seal candidate before final holdout; use independent human labels and task families, then run full E2E and permission checks. No tuning on holdout; any follow-on tuning requires a new unseen holdout.
- Gate: memory lifecycle/retrieval tests, actual ablation report, holdout report with limitations, full sandbox task verification, rollback drill, sanitized evidence and final README. If results fail, report failure and keep last accepted baseline.
- Interview evidence: non-parametric learning hypothesis, not proof of open-ended autonomy.

## Git operating model

```sh
git switch main
git pull --ff-only
git switch -c phase/01-routing-baseline
# implement, test, record evidence
git push -u origin phase/01-routing-baseline
# review PR; merge offline-tested implementation with explicit live-blocked status if applicable
# retain phase branch; next phase branches from latest reviewed main implementation
```

Prefer merge commits for preserved ancestry. After a merge, main and phase may have different commit SHA but must have identical source tree at that moment (no concurrent unrelated changes). Verify git diff --exit-code main phase/NN-name and git merge-base --is-ancestor phase/NN-name main. No branch deletion, history rewrite, fabricated dates or forced progress. Future phase branches created at their real start rather than identical empty placeholders. A failed offline gate remains on phase branch. A blocked live gate may accompany an explicitly labeled offline-tested implementation merge, but remains blocked for scientific acceptance and candidate promotion.

## Common phase evidence template

- Goal / parent commit / phase branch / exact diff scope
- Implementation status and actual commands (exit codes, environment)
- Offline tests; live configuration and run IDs if executed; no secrets
- Dataset/snapshot/candidate hashes and paired coverage
- Results, failure examples, counterexamples and unresolved blockers
- Acceptance decision, reviewer, PR link, accepted SHA and rollback target

## Post-phase final engineering audit

The `audit/final-engineering` branch follows Phase 07 without rewriting the seven historical phase branches. It hardens execution identity, full evidence reconstruction, final-review lifecycle, exact dependency version lock and bounded research entry point. See FINAL_AUDIT.md, RUNBOOK.md and INTERVIEW_EVIDENCE.md. Audit implementation acceptance remains distinct from blocked live scientific acceptance; no v1.0.0 tag or candidate promotion.
