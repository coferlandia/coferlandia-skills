# Initial Contract Materialization

Initial Contract Materialization is the one-time controller operation that ensures the selected
GitHub-tracked initiative has both a GitHub contract representation and a bounded local execution
representation before the Epic worktree is created.

It is initialization, not contract synchronization. In particular, it does not establish continuous
or periodic reconciliation between GitHub and local files.

## Trigger

Run it only when the resolved `## Execution Strategy` contains:

```text
Tracking: GitHub
```

A configured GitHub Project is an operational projection and does not trigger or redefine contract
materialization. `Tracking: local fallback` never publishes Issues merely because a remote exists.

## GitHub to local

For `run --epic`, read the Epic body, the canonical marked Analyst analysis comment, linked task
Issues, and dependencies. Atomically create:

```text
.agent/work-items/epic-<issue>/
├── EPIC.md
├── ANALYSIS.md          # Analyst mode when canonical analysis exists
├── manifest.json
├── tasks/
│   └── TASK-<issue>.md
└── archive/
```

The manifest/frontmatter records repository and Issue identities plus passive snapshot provenance.
Workers use these files without GitHub access.

## Local to GitHub

For a complete local manifest whose resolved tracking is GitHub:

1. Validate the Epic, analysis, manifest, every task file, strategy, and DAG before any external write.
2. Resolve or create the Epic using a stable `coferlandia-contract-id` marker and classify it
   with fallback label `type:epic`; apply native GitHub Issue Type `Epic` when the repository
   exposes that capability.
3. Resolve or create task Issues using stable task markers. Children default to
   `work_item_type: task`; an explicit `work_item_type: bug` selects bug classification. Never
   infer bug from title/body text. Apply the deterministic `type:task` / `type:bug` fallback
   label and opportunistically the matching native `Task` / `Bug` Issue Type.
4. Treat unavailable native Issue Types as a non-fatal capability fallback. Authentication and
   permission failures remain hard dependency errors. Recovery reuses the same marked Issue and may
   apply a newly available native type without creating another Issue.
5. Establish native sub-Issue linkage when supported and retain `Parent Epic: #<number>` as the
   explicit readable/recoverable fallback.
6. Publish the complete current analysis in one Epic comment beginning with:

```html
<!-- coferlandia-analysis-contract -->
```

7. Add Issues to a configured GitHub Project only as an operational projection.
8. Atomically persist repository/Epic/task Issue identities into `manifest.json`.
9. Continue execution from the already validated local files.

Stable markers make interruption recovery idempotent. Titles are never sufficient identity.

## Existing dual representation

When both stores already exist, validate only:

- repository identity;
- Epic Issue identity;
- task ID to Issue mapping;
- parent Epic linkage;
- existence of referenced local paths.

Do not compare bodies, infer identity from titles, or merge divergent text. Ambiguous or conflicting
identity blocks before worktree creation.

## Frozen snapshot boundary

After initialization completes and the run begins:

- do not re-fetch Issue bodies before tasks;
- do not compare GitHub/local contract hashes for freshness;
- do not refresh or merge contract files automatically;
- do not propagate later contract-body edits in either direction;
- do continue Issue comments, Project status, commit linkage, final PR closure, delivery evidence,
  and archival.

A future explicit refresh workflow requires a separate design and is not implied by `resume` or
`retry`.

## Dry-run

Dry-run validates local contracts and reports that GitHub initialization is required, but performs
no external writes and invents no Issue numbers. `run --epic --dry-run` retains its existing
limitation because GitHub-to-local materialization itself writes the local snapshot.
