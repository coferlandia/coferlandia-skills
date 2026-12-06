# Coferlandia Delivery Protocol

Ordinary development keeps three separate responsibilities:

```text
DEVELOPMENT          QUALIFICATION                  INTEGRATION
chat-coder           ci (GITHUB_NATIVE)             merge
   |                 or local-ci (LOCAL)               |
READY_FOR_CI  ->          READY_FOR_MERGE      ->   COMPLETE
```

Independent Review is an explicit orthogonal assessment surface over one exact pull-request or branch delta. `chat-reviewer` binds its verdict to exact head/base identity through `INDEPENDENT_REVIEW.md`; it does not create Qualification or Integration authority and is never inferred from another controller's internal review step.

Aggregate release is a separate lifecycle over one exact release candidate. Repository policy may keep that candidate live-bound to the source ref or materialize/freeze it at initialization; in the latter mode, later normal source-ref advancement does not replace the active candidate:

```text
RELEASE QUALIFICATION / PROMOTION
chat-release (GITHUB_NATIVE) | local-release (LOCAL)
                 |
         READY_FOR_RELEASE
                 |
 repository-approved release integration
                 |
 coferlandia-release-publisher when formal publication is required
                 |
              COMPLETE
```

Explicit emergency remediation is an orchestration lifecycle rather than an alternative implementation engine:

```text
hotfix #issue | hotfix: <report>
          |
 create/reuse primary Issue
          |
 PERMANENT | TEMPORARY_MITIGATION
          |
 durable HOTFIX contract
          |
 repository-approved Development / Qualification / Integration
          |
 formal publication when repository policy requires
          |
 coferlandia-deploy when production stabilization requires deployment
          |
 HOTFIX_STABILIZED
          |
 repository-defined post-deploy reconciliation/verification
          |
 HOTFIX_COMPLETE | HOTFIX_BLOCKED
```

For `TEMPORARY_MITIGATION`, a distinct permanent-fix Issue is mandatory before the emergency candidate becomes `HOTFIX_READY`; the hotfix may reach `HOTFIX_STABILIZED` and later complete while that structural follow-up remains open. `HOTFIX_STABILIZED` separates the MTTR-critical production-restoration boundary from repository-defined engineering closeout.

Development, Qualification and Integration are separate responsibilities. Qualification strategy is explicitly selected; `LOCAL` and `GITHUB_NATIVE` are equal alternatives, not fallback paths. Release controllers preserve that same strategy distinction. Deployment is also a separate responsibility: `coferlandia-deploy` delegates an immutable release to a repository-declared authority and normalizes terminal evidence without reproducing provider mechanics. `hotfix` is loaded only by explicit invocation and may orchestrate repository-approved owners without absorbing or weakening their contracts.

Durable state defaults to managed GitHub comments/records with exact candidate identity. Controllers re-read current repository/GitHub state on every invocation. Chat history, old local results and superseded checks are never authority.

Ordinary controller composition is left-to-right and exact. A controller verifies its own precondition and stops if it is not satisfied. No controller inserts a missing stage. The explicitly invoked `hotfix` controller is a declared higher-level orchestration surface and therefore owns only the emergency lifecycle described by `_protocol/delivery/HOTFIX.md`.

## Authorized control authority and execution modes

The framework is runtime-neutral. An **Authorized control authority** is the explicitly selected human
or controller that may make only the decisions granted by the current work contract, controller
contract, and repository policy. A controller identity or runtime status is evidence of identity/state,
not authorization by itself.

Development uses one explicit execution mode:

- **Human-supervised** — the human supervisor owns reserved approvals and may grant only the direct,
  current exceptions that a role contract explicitly permits.
- **Controller-supervised** — an authorized controller coordinates the work using only capabilities
  explicitly granted to it. Project Orchestrator is one bundled implementation; an external authorized
  controller does not need to reproduce Project Orchestrator state, worktree, provider, materialization,
  or recovery internals.

### Minimum Necessary Role Knowledge

An explicitly assigned SDLC role receives the minimum **sufficient** contract, context, capabilities,
and evidence needed to fulfill its own responsibility. Shared safety, scope, evidence, and repository
constraints remain available wherever they are necessary; minimization never means hiding information
that can materially affect correctness.

An operational worker returns its own complete, incomplete, blocked, or interrupted result and does
not select or coordinate unrelated lifecycle stages. The caller or authorized controller owns lifecycle
sequencing and next-stage routing, except where a Human-supervised role contract or an explicitly
preassigned native transport requires a specific handoff transport; that transport does not transfer
lifecycle authority. Prompt minimization is not a security boundary: tools, credentials, workspaces,
and Git authority remain constrained deterministically by the active runtime and repository policy.

The shared SDLC contract separates these capability boundaries:

- **plan or scope approval** — authorizes only the bounded implementation decision;
- **workspace assignment** — binds a role only when the authority explicitly assigns a workspace;
- **Git operations** — stage/commit/amend/rebase/reset/cherry-pick/push/merge remain separately
  authorized and never flow implicitly from controller selection;
- **candidate identity** — an exact candidate/base binding identifies what was validated or reviewed;
- **independent review** — the reviewer must remain distinct from the implementation actor and bound
  to the exact reviewed candidate;
- **Qualification evidence** — proves only the selected Qualification strategy for the exact candidate;
- **Integration authorization** — remains explicit and includes the applicable work-item closeout
  policy; readiness evidence alone never grants it.

Missing or ambiguous authority fails closed. The same applies when an assigned workspace does not match,
the reviewer is not independent, or the candidate or required evidence is stale. No execution mode may
silently widen another role's authority.

### Synthetic external-controller conformance example

A synthetic external controller may be authorized to approve the bounded plan, assign a workspace,
bind an exact candidate, and request independent review. Those capabilities alone do not grant commit, push, merge, close, or Integration authority. If Git or Integration authority is absent, the
controller must stop or hand off to the authority that owns that operation. Conversely, a controller
explicitly granted a Git operation may perform only that operation under the repository policy; its
workers do not inherit the capability merely from being controller-supervised.

This conformance model is intentionally capability-based rather than a universal controller schema.
Controllers consume the shared SDLC contracts; controller-specific mechanics stay in the controller,
and credentials, runners, queues, deployment policy, and other instance configuration stay in the
consuming repository.

## Immutable development closure rule

**Completed development work items close at verified Integration, before release or deployment. Never wait for release, deployment, or post-deployment validation to close a completed development issue or development Epic.** Required Development, review, Qualification and Integration evidence still applies.

`KEEP_OPEN` remains valid only for genuinely unfinished development scope in an explicitly authorized partial delivery. Release, deploy, post-deploy, operational acceptance, rollout observation, or later production verification are not development closeout authority. Track those obligations in independent operational work items. A later defect creates a new bug issue rather than reopening completed development solely to await or record operational evidence.

A work item whose own scope is operational closes when its own operational acceptance is complete; it is not a prerequisite for closing integrated development. Release/deployment evidence may annotate an already closed development issue without reopening it. Never claim unexecuted live evidence as PASS.

## Integration work-item closeout

`READY_FOR_MERGE` preserves ordinary completed-work behavior by defaulting to `Work-item closeout: CLOSE` when the optional field is absent. An explicitly authorized partial delivery may instead use `KEEP_OPEN` plus a durable closeout-authority reference for the same controlling work item. Qualification may transport that authority but never infer it from repository metadata. Integration revalidates it before merge, verifies the selected post-merge issue state idempotently, and keeps Project Done projection consistent with the disposition when that surface is supported. A `KEEP_OPEN` delivery never uses close/reopen as its normal mechanism.
