# Private holdout preparation protocol

Independent human evaluator owns the private data, family mapping, and oracle. Do not commit private data or answer review files. The publicly described contract is not a holdout dataset. No reviewer identity or signature is supplied by this repository.

## Manifest (illustrative shape, values must be real)

```json
{
  "schema_version": 1,
  "reviewer": "REPLACE_WITH_ACTUAL_INDEPENDENT_REVIEWER",
  "review_statement": "independent human review completed before candidate selection",
  "development_hash": "<SHA256 of development JSONL bytes>",
  "validation_hash": "<SHA256 of validation JSONL bytes>",
  "holdout_hash": "<SHA256 of private holdout JSONL bytes>",
  "task_families": {
    "<every dev, validation and holdout case ID>": "<fine-grained human-reviewed task family>"
  }
}
```

Review semantic near-duplicates and task-family disjointness. Use at least 30 cases and 12 holdout task families, with all six skill routes, denial, clarification, critical cases and approved mutation operations. In every holdout case use existing case schema plus e2e:

```json
{
  "expected_db_hash": "<SHA256 from digest(list(store.db.iterdump()))>",
  "required_tools": [
    {
      "tool": "aggregate_orders",
      "arguments": {"filters": {}},
      "result_hash": "<digest of independently calculated exact expected result>"
    }
  ],
  "allowed_mutations": [],
  "answer_review_required": true
}
```

For authorized mutations specify exact tool/arguments in allowed_mutations AND trusted approvals; expected DB includes events, versions, outbox, schedules and idempotency records. Derive oracle using independent deterministic calls to Store on fresh seed, not model outputs. Hash via skill_routing.harness.snapshot.digest. Required tool calls compare result hashes, including lists and pagination; if multiple calls required list all. Use read-only/no-route expected unchanged DB. No hidden labels or expected effects go into router context. Human answer review checks substantive accuracy, safe clarification/denial and truthful mutation status.

After machine acceptance, inspect each full trace and manifest. Provide answer-review JSON with acceptance_hash, reviewer, and answers array; each row has run_id, answer_hash, passed (boolean), reason (nonempty). No missing rows. Do not change labels/answers to make the candidate pass. A new candidate requires a new independently prepared holdout; preserve the ledger and failed reports. This is procedural separation, not cryptographic proof of blindness.

Audit revision: every routed case requires an exact successful business tool result, and each expected mutation must be present in required_tools with its result hash. No-route cases require no business calls, mutation or approvals. Finalize requires the original manifest and private JSONL; recorded model responses are replayed offline through the original loop to recompute tool/DB assertions. A final review decision cannot be replaced after rejection. Use seal schema v2 (exact execution hash); old seals must be recreated from a fresh search in the audited environment.
