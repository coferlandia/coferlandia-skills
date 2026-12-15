# Audit workflow

Read this reference for historical/current documentation drift discovery across a release range, milestone, product area, or repository.

## Sequence

1. Lock the audit subject/range and collect implementation/release/Issue/PR evidence.
2. Reconstruct actual current or range-specific behavior before reading documentation conclusions.
3. Evaluate every configured/run surface independently.
4. For each material behavior, inspect the semantic dimensions that actually apply: purpose, setup/configuration, usage, roles/permissions, restrictions/preconditions, adjacent interactions, failure behavior, troubleshooting/recovery, time/location/data semantics, and migration/deprecation.
5. Classify each surface with evidence and reason.
6. Emit owner handoffs for gaps outside Product Knowledge Sync authorship authority.
7. Validate the report mechanically with the CLI.

## Audit statuses

- `covered`
- `partial`
- `missing`
- `stale`
- `contradictory`
- `not-applicable`
- `manual-review-required`

Presence is not coverage. A page containing the feature name can still be `partial`, `stale`, or `contradictory`.

## Release audit report shape

```json
{
  "schema_version": 2,
  "mode": "audit",
  "subject": {"type": "range", "reference": "v1.4.0..v1.5.0"},
  "candidate": "optional-exact-candidate-binding",
  "surfaces": [
    {
      "id": "end-user-help",
      "status": "partial",
      "references": ["docs/help/feature.md"],
      "reason": "Usage is current but recovery behavior is absent"
    }
  ],
  "handoffs": [],
  "changes": [
    {
      "id": "schedule-edit",
      "summary": "Users can edit a scheduled appointment",
      "evidence": ["#123"],
      "change_kind": "added",
      "area": "Scheduling",
      "release_visibility": "public",
      "help_slugs": ["edit-appointment"],
      "source_prs": [42],
      "source_issues": [123]
    }
  ]
}
```

Create new release audits using schema v2. The `changes` list is required and may be empty;
change IDs must be unique. Each change has the v2 behavior metadata defined in
[the impact contract](impact-contract.md), plus required `source_prs` and `source_issues` lists
of unique positive integer identifiers, normalized in ascending order; use empty lists when
no corresponding source exists. Audit schema v1 remains accepted with its original fields.

`candidate` and the current `profile_fingerprint` become mandatory when the report participates
in `verify`. A release audit is not an additional requirement for an ordinary impact-only
Development contract.
