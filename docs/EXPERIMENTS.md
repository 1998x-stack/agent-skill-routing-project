# Research experiments and release

## Hypotheses and comparisons (not completed)

| ID | Control vs treatment | Main measure |
|---|---|---|
| E01 | direct classification vs real loop replay | first-route agreement with full mode |
| E02 | full vs first-route | wall time, token/call usage, coverage, prefix fidelity |
| E03 | direct edit vs diagnosis + direction | paired repairs, regressions, cost under equal budget |
| E04 | original, query-only, notification-only, both | individual/interaction effects |
| E05 | aggregate score only vs protected gate | critical regression rate, accepted quality |
| E06 | greedy vs complementary pool | best validation score under equal budget |
| E07 | memory off vs on | attempts/cost to accepted improvement, independent performance |
| E08 | unconstrained append vs replacement/length control | token count, narrowness and unseen performance |
| E09 | fixed catalog vs expanded catalog | routing performance and discovery cost (new environment) |
| E10 | first model vs second | transfer under separately frozen environment |

For E04 use interaction A11-A10-A01+A00. Report effects as descriptive unless adequate independent design. For stochastic comparisons use paired case IDs/repeats, independent repeated search seeds, same budget and model versions; predeclare selection and stopping rules. Equal cost is not guaranteed by equal candidate count; report both. Compare same request families, don't tune on holdout. Do not guarantee improvements; negative results are publishable.

## Release conditions

1. Review exact source diff; all offline gates and tests pass with logs.
2. Verify actual live evidence for claims requiring LLM. No key/budget -> blocked live gate; no automatic promotion.
3. Review model-visible inputs and catalog, permissions, no real network side effects from business tools, secret redaction.
4. Review protected cases, paired coverage, known limitations, human-reviewed evidence and actual artifact checksums.
5. For final release lock candidate before holdout and E2E; publish sanitized run summary, manifest, and rollback target. Do not expose raw private prompts or held-out questions in optimizer workspace.
6. Merge phase implementation PR to main only after recorded offline engineering acceptance, with blocked live criteria explicitly labeled if applicable. Experimental acceptance and optimized-candidate promotion still require all live gates. Keep previous phase branch and immutable candidate IDs. Rollback using reviewed revert or previous candidate deployment, not forced git history rewrite.

## Candidate data model

Candidate {id, parent_ids, catalog_hash, authorized_patch, direction_ref, review_ref, per_case_outcomes_ref, status, length, token_cost, created_at}. Status generated -> mechanically_valid -> reviewed -> small_pass -> full_pass -> research_pool/champion -> sealed -> accepted/rejected. Any change to text creates new ID; no inherited score. Invalid and unsafe candidates may inform diagnosis but cannot be selected as safe parents.

Memory schema: DiagnosticExperience {id, conflict_type, competing_skills, observations, hypothesis, evidence_refs, counterevidence_refs, environment_scope, status}; OptimizationExperience {id, diagnosis_id, edit_ref, strategy, applicability, evaluation_ref, repairs, regressions, limitations, supersedes, status}. Retrieval log includes query, retrieved IDs, included IDs, excluded reasons, token count. Invalidate or narrow experience when counterexample appears. Treat memory as hypothesis, not instructions.

## References and originality

Original workflow is from the supplied Chinese article on Skill routing optimization; source URL was not supplied. Its 91.18% (31/34), three repeats and 203/205-second candidate core phases are externally reported development numbers only. No private implementation or original traces available. Independent reproduction uses synthetic orders and new measured results. ProTeGi, GEPA, ToolRewrite and TextReg are inspirations, not fully reproduced training algorithms. See README for paper links.
