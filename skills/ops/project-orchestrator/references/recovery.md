# Recovery

Every provider-side operation is reserved durably before execution. The STARTED record carries the
operation identity, work item, role, provider, model, timeout, and explicit unknown usage fields.
A hard interruption therefore preserves consumed attempt budget even when no terminal provider
result was written. Terminal provider outcomes reconcile that same record instead of appending a
second attempt.

Retries and fallbacks consume the same run-wide budgets. Provider waits and review/fix cycles are
finite, persistent, and scaled from the approved executable work graph. Malformed semantic results
consume both the provider-attempt budget and the dedicated malformed-result budget. Provider
wall-clock time and state transitions are cumulative as well.

Budget exhaustion is recoverable but never implicit. The controller persists WAITING_FOR_BUDGET,
the exhausted budget, used/limit values, and the exact semantic state that may resume. A later
resume/retry must supply an explicit positive --extend-budget NAME=AMOUNT. The extension is audited;
fallback, process restart, or ordinary resume cannot reset prior consumption.

WAITING_FOR_PROVIDER remains a bounded asynchronous state for temporary provider unavailability.
It returns only to the recorded semantic state and never synthesizes completion evidence. Provider
process failure cannot be accepted merely because output was printed.

WAITING_FOR_DEPENDENCY is a separate recoverable semantic wait. It is entered only from an
incomplete coding/completion result carrying a schema-valid `external_skill_recommendations`
entry with `level=required`; the controller records only exact provider/skill identities and the
semantic resume state. It never derives dependency identity from blocker prose or polls/install
providers. Explicit resume/retry archives the wait observation and re-enters the recorded state
without resetting provider attempts, time, transition, or other cumulative budgets.

The canonical source remains run-state.json. CURRENT-STATUS.md and INCIDENT.md are deterministic
projections and can be regenerated. Incident output separates controller-observed facts from
semantic/root-cause interpretation and preserves the implementation worktree and evidence paths.

A clean controller interruption terminates the owned provider child and removes the attempt PID
marker before propagating the interruption. If run-state.json still contains the matching STARTED
operation on a later resume and no owned PID marker survives, the controller reconciles that attempt
exactly once as INTERRUPTED, records elapsed/usage as unknown, preserves the already-consumed
attempt budget, clears the active operation, invalidates only the interrupted role session, and
continues from the same semantic state with fresh provider context. A surviving PID marker or
inconsistent active-operation/attempt identity is a manual-safety recovery blocker: the controller
does not delete it, infer process ownership, or start a duplicate provider.

Persisted `CODING_INCOMPLETE`, `FIXING`, and `HOLISTIC_FIXING` have explicit idempotent recovery
paths. A coding-incomplete result is applied once from its persisted transition event even if
transition-budget exhaustion temporarily moves the run through WAITING_FOR_BUDGET. Explicit
dependency retry moves the active wait observation into history atomically with the transition
attempt, preserving dependency identity even when the transition budget blocks. Fix recovery
reuses the already-consumed review/fix cycle and persisted review findings. Completion-verifier
interruption resumes `COMPLETION_VERIFYING`; it returns to coding only when current semantic or
deterministic evidence actually reports unresolved authorized implementation work.

Git side effects use the same canonical state rather than a second journal. Epic worktree creation
accepts only the expected managed branch still at the recorded base. Controller-owned
`.agent/work-items/**` projections are tolerated, while local contract projections must match the
content hashes persisted before worktree creation; any other product drift fails closed. Review worktree creation
accepts only the expected detached candidate. Commit preparation persists the intended product
paths before staging, so interruption between `git add` and `git commit` can restage the exact
same set safely. The staged index tree SHA is persisted before commit. Candidate, review-fix, and
holistic-fix commit recovery accepts only the expected direct child of the recorded pre-commit HEAD
with the exact controller-generated message, exact expected tree, and a clean worktree. Exact already-completed effects are recorded idempotently. Identity mismatch or
unrelated Git movement persists `BLOCKED_BY_GIT_STATE`.

Current deterministic validation evidence is reused only when the existing diff-hash validity
check says it still matches the implementation; stale or missing evidence is reacquired. An
unsupported or malformed active state still safe-stops visibly. Automatic deletion of an uncertain
stale controller lock or an arbitrary surviving PID after abrupt process/OS failure remains
unsupported because ownership cannot be proven safely.

## Integration-check recovery

Queued, requested, waiting, pending, and in-progress integration checks are recoverable asynchronous states. Persist `WAITING_FOR_INTEGRATION_CHECKS` and retry by re-reading the current PR/candidate; never reuse an older green SHA. A terminal required-gate failure persists `INTEGRATION_CHECKS_FAILED`; fix or legitimately rerun the failing gate, then re-evaluate the newest authoritative observation.

Transient GitHub/API observation errors fail closed and never become GREEN. Permanent authentication/scope failures transition through the integration wait boundary into `BLOCKED_BY_AUTHENTICATION`. Base movement remains `BLOCKED_BY_BASE_MOVED` and requires the existing reconciliation/fresh-review path. Claims are not released from any of these states.
