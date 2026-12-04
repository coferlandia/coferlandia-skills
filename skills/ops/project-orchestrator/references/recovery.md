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

Until dedicated interrupted-operation reconciliation handles an active STARTED operation, an
unhandled persisted active state fails visibly instead of spinning. Recovery improvements for
specific interrupted semantic states must reuse this same state and budget ledger.

## Integration-check recovery

Queued, requested, waiting, pending, and in-progress integration checks are recoverable asynchronous states. Persist `WAITING_FOR_INTEGRATION_CHECKS` and retry by re-reading the current PR/candidate; never reuse an older green SHA. A terminal required-gate failure persists `INTEGRATION_CHECKS_FAILED`; fix or legitimately rerun the failing gate, then re-evaluate the newest authoritative observation.

Transient GitHub/API observation errors fail closed and never become GREEN. Permanent authentication/scope failures transition through the integration wait boundary into `BLOCKED_BY_AUTHENTICATION`. Base movement remains `BLOCKED_BY_BASE_MOVED` and requires the existing reconciliation/fresh-review path. Claims are not released from any of these states.
