# Final engineering audit — release candidate readiness

Audited baseline: 4958e9fb9dd8ad5d31114577557cffaad8865f5c (Phase 07). Preserve seven phase branches as historical snapshots. Audit branch: audit/final-engineering. This is an engineering hardening pass, not a v1.0.0 release or live experiment.

## Architecture and boundaries

```mermaid
flowchart LR
 A[Catalog + runtime] --> B[Frozen replay]
 B --> C[Evidence / diagnosis]
 C --> D[Scoped patch + review]
 D --> E[Paired regression]
 E --> F[Search DAG]
 E --> M[Pending experience]
 M -->|human approval| C
 M -->|human approval| D
 F --> G[Seal exact execution identity]
 G --> H[Private holdout]
 H --> I[Full recorded execution]
 I --> J[Offline deterministic verification]
 J --> K[One-time human answer decision]
```

Runtime sees task messages, visible metadata, tools and approvals, not labels or optimizer memories. Offline optimizer receives labeled development evidence only. Validation chooses a candidate; no validation/holdout tuning. Acceptance is not deployment. Historical snapshots can be inspected but a new environment requires fresh control and candidate runs.

## Findings and remediation

| ID | Severity | Finding | Remediation |
|---|---|---|---|
| A01 | High | Finalize trusted derived summaries and could miss full-case coverage; self-hashes alone are not evidence reconstruction | Require original private dataset and manifest, rebuild route pairs from verified replay bundles, verify every full trace and rerun the real Agent loop offline with recorded responses, reconstruct deterministic tools and DB postconditions |
| A02 | High | Seal only matched semantic scope across development/validation/holdout, allowing runtime or dependency drift | Schema v2 seal binds execution hash of every frozen environment field except dataset selection; exact current snapshot verification in finalization |
| A03 | High | Answer review could be repeated after rejection into another directory | One local exclusive final-review decision per acceptance directory; fail closed after rejection |
| A04 | Medium | Holdout allowed routed tasks without business result assertions and duplicate required calls could be collapsed | Require a business result hash, all expected mutation results and no-route nonexecution; compare required call multisets |
| A05 | Medium | Frozen baseline metadata could be edited with a recomputed environment hash; overlay accepted inconsistent whitespace/control chars | Compare exact baseline metadata with loaded catalog; reject malformed overlay text |
| A06 | Medium | Historical replay did not cross-check system text, config, model-call counts and business tool leakage | Cross-check start and trace metadata against snapshot, reject business/activation result in first-route trace |
| A07 | Medium | Direct configuration accepted non-finite timeout / invalid integer budgets | Validate Config at construction |
| A08 | Medium | Duplicate rewrite arm paths were not rejected by reviewed-candidate loader | Enforce unique arm paths and direction IDs |
| A09 | Medium | Version ranges made documented locked install unreproducible | Exact runtime/dev package versions from Phase 07 Linux CI, pinned build tooling, enforce version verification and pip check |
| A10 | Medium | CLI ValueError could echo credential text | Redact configured API key at CLI boundary |

## Remaining limitations

- Hashes and local exclusive files detect drift/accidental edits; they are not signed attestations or a distributed, adversarial security boundary. A malicious operator able to rewrite all inputs and ledger can fabricate evidence. The verifier proves deterministic execution of recorded responses, not provider authenticity.
- Model aliases, stochastic sampling, cache effects, and actual invoice costs remain external variables. Token/cost/wall thresholds are dispatch limits, not absolute completion caps. Exact lock does not pin wheels by SHA-256 or every OS/runtime component.
- Memory OFF/ON uses prior development tasks; no cross-task transfer or improvement measured. Import/reconstruction require real source artifacts. Equal resource limits do not imply equal spend.
- Actual DeepSeek key and independent human-reviewed holdout are not available in repository. No scientific acceptance, improved candidate, external production experience or v1.0.0 release. Original PDF is available separately; binary upload remains blocked by local network/connector boundary.

## Release gates

1. Locked offline CI and integration tests, plus branch/diff review.
2. Real API smoke and matched first-route/full baseline; retain all errors, actual token use and outcomes.
3. Reconstruct Phase 03–05 diagnosis/review and paired regression; compare exact factorial arms when available.
4. Run equal-limit search and memory comparison; choose one validation-eligible candidate before opening independent holdout.
5. Independent reviewer prepares private manifest/data and answer review; consume ledger, verify full traces and roll back locally if required.
6. Record actual run IDs, scores, costs and limitations. Only then consider v1.0.0.

See RUNBOOK.md and INTERVIEW_EVIDENCE.md. No secret in CI or tracked files.

## Verified audit engineering evidence

- Code commit `bf63138da3cbb9e49664e287207b9f16f963b7d9`. [GitHub Actions run 48762299485](https://github.com/1998x-stack/agent-skill-routing-project/actions/runs/48762299485): Python 3.11 133 passed in 2.48s, Python 3.12 133 passed in 3.14s. Ruff, exact dependency versions, pip check, unified offline plan, earlier CLI and fake-key checks passed. Prior 124 + 9 new test instances. Earlier audit CI 48761577144 passed 132 on both versions; run 48762175534 failed import ordering in added integration test, fixed in the final code commit.
- New integration test exercises the actual development replay, full baseline, diagnosis, rewrite, paired regression, two-strategy search, pending memory ingestion and candidate seal across real temporary artifacts with only the provider replaced by an offline transport double. It is not live model evidence. Full deterministic tool/DB trace replay rejects rehashed tampered output. Other tests cover config, baseline metadata, overlay text, one-use review and execution identity. No real API experiment or private holdout was executed.
- The example offline experiment plan observed 38 dev / 26 validation cases and 93,672 worst-case reserved model calls (theoretical, not spend). Explicit price estimates and live opt-in required. Audit adds a unified bounded research runner, not an autonomous release workflow.
- Acceptance decision: offline audit eligible for main. Keep original phase branches immutable. Do not create v1.0.0 or promote an optimized candidate until actual scientific acceptance. PDF binary SHA-256 independently rechecked in local session; direct GitHub upload unavailable due to DNS/network and connector binary transfer limits. The PDF is not present in repository.
