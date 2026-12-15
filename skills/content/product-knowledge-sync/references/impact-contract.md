# Impact contract

Read this reference for one bounded product change.

## Minimum report

```json
{
  "schema_version": 2,
  "mode": "impact",
  "subject": {"type": "issue", "reference": "#123"},
  "candidate": "optional-exact-candidate-binding",
  "profile_fingerprint": "0123456789abcdef0123456789abcdef0123456789abcdef0123456789abcdef",
  "user_facing": true,
  "rationale": "Why the change is or is not user-facing",
  "behaviors": [
    {
      "id": "schedule-edit",
      "summary": "Users can edit a scheduled appointment",
      "evidence": ["#123"],
      "change_kind": "added",
      "area": "Scheduling",
      "release_visibility": "public",
      "help_slugs": ["edit-appointment"]
    }
  ],
  "surfaces": [
    {"id": "end-user-help", "disposition": "updated", "references": ["docs/help/feature.md"], "reason": null}
  ],
  "handoffs": []
}
```

`candidate` is optional for impact analysis but mandatory when the report participates in candidate-bound `verify`.

## Report version and behavior metadata

Create new impact reports with schema v2. Schema v1 remains accepted with the original
`id`, `summary`, and `evidence` behavior fields; v2 adds the following required metadata:

- `change_kind`: `added`, `changed`, `fixed`, `removed`, `breaking`, or `operational`.
- `area`: nonempty human-readable product area, at most 120 characters.
- `release_visibility`: `public`, `internal`, or `none`.
- `help_slugs`: list of unique lowercase kebab-case Help slugs; use an empty list when none apply.
  Slug order is normalized for fingerprints. Behavior IDs must remain unique within the report.

Use evidence to choose these values; they describe product changes, not automatic publication
authority. A non-user-facing report may have empty behaviors and surfaces. For candidate-bound
verification, supply the exact current profile fingerprint as well as the candidate.

## Dispositions

- `updated`: the surface was changed and has evidence/reference where available.
- `verified-no-change`: semantic review found no update necessary; `reason` is required.
- `not-applicable`: the behavior does not apply to this surface; `reason` is required.
- `manual-review-required`: the surface remains visible but requires an owner/human/manual decision.
- `blocked`: required work cannot currently be completed.

Every configured surface must have exactly one entry for a user-facing impact. A non-user-facing report may carry zero surface entries but must explain the decision.

## Handoffs

Each handoff contains `owner`, `type`, `summary`, and `blocking`. Handoffs do not grant authority to mutate the destination. Examples include `durable-knowledge-gap`, `developer-doc-gap`, and `commercial-review`.

## Semantic rule

The CLI validates structure and declared coverage only. It does not decide whether the rationale, behavior list, or documentation prose is semantically correct.
