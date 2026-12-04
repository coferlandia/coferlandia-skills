# State machine

States and allowed transitions are centrally defined in
`scripts/project_orchestrator_cli/state.py`. The v2 machine is Epic/task-oriented.

Main path:

```text
INITIALIZED
  -> CONFIG_VALIDATED
  -> CONTRACT_RESOLVED          # initial materialization already completed
  -> EPIC_WORKTREE_CREATING
  -> EPIC_WORKTREE_CREATED
  -> TASK_SELECTED
  -> CODING_RUNNING
  -> CODING_REPORTED
  -> COMPLETION_VERIFYING
  -> CANDIDATE_PREPARING
  -> CANDIDATE_COMMITTED
  -> REVIEW_WORKTREE_CREATING
  -> REVIEW_WORKTREE_CREATED
  -> REVIEW_RUNNING
  -> REVIEW_PASSED
  -> TASK_READY_FOR_MERGE
  -> ... next task ...
  -> HOLISTIC_REVIEW_WORKTREE_CREATING
  -> HOLISTIC_REVIEW_WORKTREE_CREATED
  -> HOLISTIC_REVIEW_RUNNING
  -> EPIC_READY_FOR_INTEGRATION
```

GitHub mode may then move to `PR_OPEN_AWAITING_MERGE_APPROVAL`; final delivery occurs only after an
explicit `integrate` command:

```text
EPIC_READY_FOR_INTEGRATION
  -> PR_OPEN_AWAITING_MERGE_APPROVAL   # GitHub mode
  -> INTEGRATING
  -> INTEGRATED
  -> ARCHIVING
  -> PROJECT_COMPLETED
```

## Claim guards

Claims are durable operation guards around the existing semantic states; they do not add parallel
state-machine branches.

- The Epic claim must be owned before `EPIC_WORKTREE_CREATING` can produce Git side effects.
- The selected task claim must be owned before `TASK_SELECTED` can invoke `coding-agent` through
  `CODING_RUNNING`.
- Claim ownership is revalidated on `resume` and `retry` before provider execution.
- `TASK_READY_FOR_MERGE`, review/fix states, provider waits, blocked states, and pending merge
  approval retain the claims.
- `PROJECT_COMPLETED` releases claims only after verified delivery and completion projection.
- `CANCELLED` releases claims through explicit cancellation cleanup; other terminal failures retain
  them until recovery or audited administrative release.

Claim acquisition and Project projection events are persisted in `run-state.json`, while the
authoritative active records live under `<git-common-dir>/project-orchestrator/claims/`.

Review changes use `FIXES_REQUIRED -> FIXING -> FIX_COMMIT_PREPARING -> CANDIDATE_COMMITTED`, then
create a fresh detached review worktree. Holistic findings use the corresponding
`HOLISTIC_FIX*` path. Fixes are additive commits; no v2 state implies `git commit --amend`.

## Interrupted-boundary recovery

Before the execution loop resumes semantic work, the controller reconciles any persisted active
provider operation. A matching STARTED attempt with no surviving owned PID marker becomes
INTERRUPTED exactly once and resumes its recorded semantic state without refunding provider budget
or reusing that role's interrupted session. A surviving PID marker or inconsistent operation
identity stops before any duplicate provider launch and is projected as an actionable recovery
blocker.

`CODING_INCOMPLETE`, `FIXING`, and `HOLISTIC_FIXING` are executable recovery states.
Coding-incomplete application is tied to its original persisted state-transition event so a
WAITING_FOR_BUDGET round trip cannot double-count an objective checkpoint. When the exhausted
budget is `state_transitions`, the blocker persists the exact rejected target/detail; an authorized
extension replays that transition instead of re-running the semantic work that preceded it. An
explicit dependency retry archives its wait observation atomically with that transition attempt, so
transition-budget exhaustion cannot lose dependency context or create a pre-transition crash gap.
Fix states invoke only the already-authorized semantic operation; entry budgets are not consumed twice.

Mechanical Git boundaries are also idempotent. `EPIC_WORKTREE_CREATING` reconciles only the exact
managed branch/worktree at its persisted base. Controller-owned `.agent/work-items/**` projections
are allowed, while any projected local contract must match its pre-creation persisted content hash;
other product drift fails closed. Task and holistic review-worktree creation accepts
only the exact detached candidate. Candidate/fix commit preparation persists its product paths and
expected index tree before commit, and recognizes only the expected direct-child commit of the
persisted pre-commit HEAD with that exact tree and controller message. Any unrelated branch,
worktree, HEAD, commit, or dirty-state movement fails closed through `BLOCKED_BY_GIT_STATE`.

Provider waits are durable, finite, and return to the recorded semantic state, including
`COMPLETION_VERIFYING`; provider recovery never synthesizes completion evidence or re-enters
`CODING_RUNNING` unless semantic completion actually reports incomplete work. An incomplete
coding/completion result with a validated required external-specialist identity may instead enter
`WAITING_FOR_DEPENDENCY`. This state preserves the exact dependencies and semantic resume state
until an explicit resume/retry rechecks the condition; no blocker-text parsing or automatic polling
is used. Cumulative provider
attempt, malformed-result, transition, provider-time, provider-wait, and review/fix budgets are
persisted in `run-state.json`. Exhaustion enters recoverable `WAITING_FOR_BUDGET`; ordinary resume
cannot reset consumption, and only an explicit audited budget extension authorizes more work.
Deterministic validation with no configured commands and no explicit not-applicable justification
transitions to `BLOCKED_BY_CONFIGURATION`.

Blocked/cancelled states, `WAITING_FOR_BUDGET`, and `WAITING_FOR_DEPENDENCY`
preserve the Epic implementation worktree/evidence by default. Coding no-progress is measured from
objective checkpoints over the actual worktree plus stable validation/requirement/dependency facts;
free-form wording and producer claims are not progress signals. Important blockers include invalid
specification/config/authentication, invalid contract identity/linkage during initialization,
claim conflicts, Git/base movement, merge conflicts, and no semantic progress. Later contract-body
drift is not a runtime state transition because the local snapshot is frozen before the run begins.

The controller persists state before external/Git side effects where needed so `status`, `resume`,
`retry`, and `integrate` can avoid duplicating completed operations. Provider attempts are reserved
as `STARTED` immediately before process execution, so interruption cannot erase consumed attempt
budget. Supported persisted semantic and Git-boundary states reconcile from their durable identity;
a malformed or unsupported active state safe-stops visibly instead of spinning. Invalid transitions
and provider execution without valid claim ownership are rejected.

## GitHub integration-check states

The GitHub integration path is:

```text
PR_OPEN_AWAITING_MERGE_APPROVAL
  -> WAITING_FOR_INTEGRATION_CHECKS
  -> INTEGRATION_CHECKS_FAILED
  -> INTEGRATING
  -> INTEGRATED
  -> ARCHIVING
  -> PROJECT_COMPLETED
```

`WAITING_FOR_INTEGRATION_CHECKS` represents pending or temporarily unavailable authoritative CI evidence and is separate from provider availability. `INTEGRATION_CHECKS_FAILED` represents a missing required gate or a terminal non-allowed conclusion. Both preserve claims and are re-evaluable by a later integration attempt. `INTEGRATING` means review identity, remote base, exact-candidate gates, and the second pre-merge revalidation have all passed and the controller is executing the merge side effect.
