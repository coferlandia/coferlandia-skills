# Contract Coverage

Use this reference only for Analyst-decomposed execution. It refines the existing Traceability contract; it does not add a lifecycle gate, role, tracking store, or separate work artifact.

## Coverage catalog

Catalog every mandatory source obligation, including shared constraints and compatibility requirements, with one stable local `REQ-*` ID. Each catalog entry is either `assigned` to one or more task IDs or `not-applicable` with a non-empty reason explicitly authorized by the source contract or current control authority. Never infer not-applicability from missing code, absent tests, or a worker summary.

Canonical shape:

~~~json
{
  "version": 1,
  "requirements": [
    {
      "id": "REQ-001",
      "source": "Preserve the public compatibility invariant.",
      "disposition": "assigned",
      "tasks": ["TASK-123"]
    },
    {
      "id": "REQ-002",
      "source": "Migration verification.",
      "disposition": "not-applicable",
      "tasks": [],
      "reason": "The approved source contract explicitly states that no migration is involved."
    }
  ]
}
~~~

GitHub Analyst mode places exactly one JSON block after `<!-- coferlandia-contract-coverage:v1 -->` in the canonical analysis comment. Local Analyst mode stores the same object as top-level `contract_coverage` in the existing manifest and marks `source.contract_revision: 2`. Task `## Traceability` sections may list their assigned `REQ-*` IDs for human readability.

## Deterministic reconciliation

The controller validates unique requirement IDs, known task assignments, assigned requirements with at least one task, and explicit reasons for authorized not-applicable entries. It derives each task's expected requirement set from the frozen manifest rather than from coder or verifier summaries.

For a task with contract coverage, completion verification must report every assigned `REQ-*` exactly once with a satisfied status and non-empty evidence. Missing, duplicate, unknown, failed, unverified, or evidence-free mandatory requirements are incomplete. Result summaries cannot add, remove, or waive requirements.

## Review

Task review receives only the requirements assigned to that task and verifies cited evidence against the actual immutable candidate. Holistic review receives the complete frozen coverage, including cross-task mappings and authorized not-applicable dispositions, and audits omissions, unsupported claims, unauthorized scope, and shared constraints.

Direct-plan execution, legacy revision-1 local snapshots, and eligible Retouch work remain compatible and do not acquire synthetic requirement IDs.
