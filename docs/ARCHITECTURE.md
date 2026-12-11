# Architecture | 系统设计

Status: design, not implementation. Goal: demonstrate a realistic route-selection optimization loop with a real LLM, actual runnable sandbox operations and independently auditable evaluation.

## Runtime and optimizer separation

```mermaid
flowchart TD
  Q[Request + session state] --> R[Agent loop]
  R <--> L[Live model SDK]
  R <--> C[Catalog discovery tools]
  R --> A{Activation intercepted?}
  A -->|Replay| T[Route outcome + trace]
  A -->|Full| S[Load Skill body]
  S --> G[Policy and argument checks]
  G --> B[SQLite / outbox / scheduler]
  B --> R
  T --> D[Diagnosis]
  D --> W[Rewrite candidate]
  W --> V[Mechanical and semantic validation]
  V --> E[Protected and full paired replay]
  E --> P[Candidate pool]
  E --> M[Experience store]
  M --> D
  P --> H[Independent evaluation and human release]
  H --> C
```

## Design decisions

- First adapter: a custom Python agent using a provider's real tool-calling SDK (OpenAI-style function calls as initial target; adapter protocol avoids leaking provider shapes into evaluator). This is a genuine agent runtime, not a claim to reproduce Claude Code's native routing. Optional native Claude Code/Codex adapters later must document their actual activation semantics, versions and trace fidelity.
- No classifier shortcut in replay. Reuse the full runtime loop, discovery handlers and model message builder. Only stop policy and business backend differ. Full and replay runs compare the same prefix through activation.
- Discovery tools: list_skills returns available names only, search_skills performs documented deterministic metadata retrieval, read_description returns frontmatter description. Catalog availability is identity-scoped; initial model context contains discovery tool definitions and names, not all bodies. Specify exactly which metadata is visible for each configuration. Activation tool takes skill_name; only after validated activation does full mode load SKILL.md and expose permitted business tools. Replay returns before body read and before side effects. Alternative activation via native file-read is a separate adapter.
- Fixture snapshot holds canonical metadata and deterministic discovery implementation/version. Candidate overlay is applied to authorized description fields at read/search time; recompute indexes deterministically, never serve stale baseline description. Freeze order, retrieval settings, initial history, identity, time, model ID/parameters, system prompt, tool schemas, max turns and dataset hash. Hash snapshot excluding authorized description values separately from candidate hash.
- Business tools operate on a real SQLite database, with foreign keys and explicit transactions; scheduler uses fixed clock and tick command. Outbox writes records, never sends a real message. Sandbox operations execute and state is checked; a test double is used only for provider contract tests.
- A run has a unique run_id, case_id, repeat_index, mode, provider/model metadata, environment hash, candidate hash, trace and usage. Append-only events contain seq, role, tool_call_id, tool name, args, response, elapsed_ms and terminal reason. Persist redacted structured JSONL with manifest SHA256 and schema version. Do not request or store hidden chain-of-thought; diagnostic evidence is observable messages/calls/returns.
- Explicit activation result: ROUTED, NO_ROUTE, INVALID_ARGUMENTS, STEP_LIMIT, or INFRA_ERROR. Validate arguments and authorization before accepting; reject ambiguous multi-activation in a single response as INVALID_ARGUMENTS per protocol, do not pick a convenient first result. Validate discovery call IDs and preserve ordered responses; document parallel handling. Record actual even when wrong. Infra includes provider failures, unavailable model, fixture unsupported valid operation and schema mismatch attributable to harness.

## Planned code layout

```text
src/skill_routing/
  cli.py
  domain/             # db, seeded orders, query, action, outbox, schedules, clock
  registry/           # frontmatter, catalog, capability contracts, permissions
  runtime/            # agent loop, messages, tool dispatch, activation, adapters
  harness/            # snapshots, fixture discovery, replay, preflight
  trajectory/         # schema, recorder, redaction, route extractor
  diagnosis/          # confusion matrix, conflict clusters, hypothesis evidence
  optimizer/          # direction, rewriter, patch, regularizer
  validation/         # mechanical, grounding, reviewer, consistency
  evaluation/         # labels, repeat aggregate, paired regression, protection
  search/             # immutable candidate DAG, Pareto pool, budgets
  memory/             # SQLite experiences, retrieval, applicability, revisions
  release/            # manifest, promotion gates, rollback
skills/               # six real SKILL.md packages and later scripts/resources
datasets/             # labeled development/validation, sealed holdout metadata
fixtures/             # frozen discovery snapshots and explicitly scripted tests
configs/              # runtime/evaluation parameters, no secrets
tests/                # unit, integration, provider-contract, optional live
docs/                 # design, phase evidence, interview notes
artifacts/            # local ignored runs; sanitized summaries separately
```

## Interface sketches (planned)

- ModelAdapter.generate(messages, tools, config) -> ModelResponse; includes native tool call IDs and finish reason.
- Registry.discover(identity, query) -> metadata; activate(name, identity) -> immutable skill ref or validation failure.
- AgentLoop.run(request, mode, snapshot, candidate) -> RunOutcome.
- Evaluator.evaluate(dataset, candidate, snapshot, repeats, budget) -> RunManifest + outcomes.
- DiagnosisEngine.propose(cluster, evidence, relevant_experiences) -> hypotheses with competing explanations and falsifiable interventions.
- PatchEngine.apply(parent, authorized_paths, expected_hash, replacements) -> immutable candidate; rejects any non-description diff.
- PromotionPolicy.check(parent, candidate, paired_report, protected_policy) -> accept/reject + reasons; no holdout tuning.

## Data and security boundaries

Business inputs (user query, seeded order rows, tool results) are untrusted and must never become system instructions. Keep evaluation expected_route out of live model context. Tools enforce permissions independent of prompt. Require explicit confirmation state for simulated mutations and external intent; read-only user cannot send or modify. Each case starts from a deterministic reset; no candidate shares writable DB state. Secrets via environment only; logs are redacted. Model calls fail closed, no silent fallback to fixtures. Track total requests, retries, tokens and time, and enforce per-run budgets.

## Acceptance strategy

Offline tests verify protocol/state transitions, SQL semantics, policy, and deterministic fixture paths; provider contract tests use marked scripted responses; live tests use real SDK responses. E2E verifies final business state/answer independent of route. Replay fidelity experiment compares prefix and actual first activation with full mode across a matched set, recognizing model nondeterminism. A real-run claim needs provider metadata and attributable trace artifacts, not just passing unit tests.
