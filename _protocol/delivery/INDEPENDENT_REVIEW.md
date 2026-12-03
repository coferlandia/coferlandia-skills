# Independent Review Contract

Independent Chat reviews use this durable marker:

```html
<!-- independent-review:v1 -->
```

A review is bound to one exact target delta and must record:

```text
Target: PR #NNN | branch <name>
Head reviewed: <sha>
Base reviewed: <ref>@<sha>
Critical: <count>
Important: <count>
Minor: <count>
Completeness: COMPLETE | INCOMPLETE
Ready: YES | NO

Findings:

- <concrete finding with file/line when applicable>
```

Applicable responsibility-placement criterion:

- For agentic boundaries, review both directions of **Deterministic Control & Semantic Delegation**.
  Formally decidable identity, exact state, authorization, budgets, structural validation, execution,
  and objectively verifiable evidence stay deterministic; semantic outputs are bound to verified
  execution context.
- Open-ended interpretation, ambiguity, relevance, omissions, and domain judgment stay semantic
  rather than being approximated by growing keyword, regex, or linguistic-exception lists.
- Closed formal contracts may validly use exact matching, finite vocabularies, schemas, or regexes.
  A model-produced structured proposal followed by deterministic validation/authorization/execution
  is also a valid hybrid boundary. Evaluate semantic quality separately from transport, protocol,
  and mechanical correctness.
- Findings name the concrete misplaced responsibility, resulting risk, and simpler boundary. This
  criterion is applicable only when the reviewed delta contains such a boundary and creates no new
  review gate.

Semantics:

- `Critical` and `Important` are blocking severities.
- `Minor` is non-blocking.
- `Completeness: COMPLETE` means the declared target scope is fully satisfied by the reviewed delta and available evidence.
- `Ready: YES` requires Critical = 0, Important = 0, complete scope, and no contradiction with the current authoritative contract.
- Missing evidence required to establish completeness produces `INCOMPLETE` and `Ready: NO`.
- A head or base identity change makes the prior verdict stale for the new delta.
- Published reviews are evidence only; they do not grant Git, Qualification, Integration, release, or deployment authority.
