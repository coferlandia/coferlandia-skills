# Changelog — project-orchestrator

## 2.21 — 2026-12-07

### Added

- Adds optional versioned supervisor-authorized write scope with explicit allowed paths and protected validation artifacts, bound to the task-start Git baseline and exact task identity.
- Accepts the same bounded contract from frozen task/spec Markdown through the `coferlandia-write-authorization:v1` JSON marker while preserving direct normalized manifest support.

### Changed

- Binds deterministic validation evidence to the current authorization identity and post-validation candidate diff; a passing validation command cannot authorize unauthorized writes or protected-artifact changes.
- Rejects validation commands that mutate the candidate while executing, rechecks authorization before task/review-fix/holistic-fix commits and review acceptance, and preserves legacy tasks without formal scope as explicitly unbounded compatibility.
- Keeps legitimate TDD available by authorizing test paths explicitly and documents the Git-observable boundary rather than claiming filesystem sandboxing or automatic Hermes coverage.

## 2.20 — 2026-12-06

### Changed

- Stops projecting reviewer-only holistic-review, candidate, and findings fields into `completion-verifier`; completion verification retains contract coverage, controller execution evidence, dependency reporting, and its existing result protocol.
- Aligns effective role prompts with the shared Minimum Necessary Role Knowledge boundary while preserving code-reviewer candidate/audit context, fix-agent findings, deterministic lifecycle, and reviewer independence.

## 2.19 — 2026-12-05

### Changed

- Projects reviewer-only candidate/audit context only to `code-reviewer` and supplied findings only to `fix-agent`, keeping coding workers on their bounded execution responsibility.
- Gives coding/fix workers an explicit convergence and terminal-return contract: choose simple reversible contract-consistent decisions, reconsider only on materially new evidence, return the existing result protocol, and terminate without coordinating review.
- Preserves shared execution integrity, contract coverage, responsibility-placement guidance, dependency reporting, exact reviewer identity binding, deterministic budgets, and existing lifecycle authority.

## 2.18 — 2026-12-05

### Added

- Projects compact controller-owned interruption evidence from canonical run state into semantic worker prompts when relevant to contract evaluation.
- Task roles receive only matching work-item interruption facts; holistic review/fix may receive relevant interrupted provider attempts across the Epic run.

### Changed

- Keeps the execution-evidence projection read-only, versioned, and absent from ordinary-success prompts when no relevant interruption exists.
- Preserves recovery, provider-attempt history, cumulative budgets, uncertain-PID fail-closed behavior, and agent-result ownership unchanged.

## 2.17 — 2026-12-05

### Added

- Adds schema-valid `required_dependencies` for coding/completion results so mandatory non-specialist executables, services, tools, and data dependencies can be reported with stable machine-facing identities.

### Changed

- Keeps generic dependency identity separate from external specialist recommendations: generic waits use `dependency_kind + dependency_id`; required external specialists retain `provider_id + skill_id`.
- Keeps free-form blocker/test/reason prose outside deterministic dependency discovery and objective progress hashing; only validated structured identities can enter `WAITING_FOR_DEPENDENCY`.
- Rejects completed coding/completion results that still declare a required generic dependency and preserves explicit resume plus existing cumulative budgets.
- Synchronizes the persisted runtime controller revision with public project-orchestrator version 2.17.

## 2.16 — 2026-12-05

### Fixed

- Makes provider-attempt reservation crash-consistent: provider-attempt budget consumption, the durable `STARTED` record, active operation, and `OPERATION_STARTED` event now commit together in one atomic run-state replacement.
- Prevents an interruption between budget accounting and attempt persistence from leaving a phantom consumed provider-attempt slot without the matching operation identity.
- Makes the focused post-fix interruption harness wait for a matching durable `STARTED` completion-verifier operation before simulating controller interruption, while leaving the frozen #119 historical harness unchanged.

### Changed

- Preserves the exact provider-attempt accounting invariant used by focused acceptance instead of weakening it around the previously exposed crash window.
- Records the synchronized provider operation identity in focused post-fix evidence for clearer recovery diagnostics.

## 2.15 — 2026-12-04

### Fixed

- Reconciles interrupted STARTED provider attempts exactly once, preserves consumed budgets, clears only the interrupted role session, and resumes the same semantic state without unnecessary coding re-entry.
- Makes persisted `CODING_INCOMPLETE`, task-fix, and holistic-fix recovery idempotent across interruption and budget-wait boundaries; a state-transition budget blocker now preserves and replays the exact rejected target/detail after an authorized extension.
- Persists the intended product paths before staging and reconciles exact already-created Epic/review worktrees and candidate/fix commits without duplication while failing closed on unrelated Git movement.

### Changed

- Clean provider interruption terminates the owned child and removes its PID marker; an uncertain surviving PID or inconsistent active operation becomes an actionable recovery blocker instead of a duplicate launch.
- Recovery reuses only current diff-bound deterministic evidence and reacquires missing/stale semantic evidence through the existing lifecycle.

## 2.14 — 2026-12-04

### Fixed

- Replaces free-form retry-result hashing with objective coding-progress checkpoints based on actual worktree identity, deterministic validation facts, stable requirement dispositions, and exact structured dependency identities.
- Treats recurrence anywhere in the bounded checkpoint history as no-progress, so paraphrases and A/B oscillation cannot indefinitely reset the local counter.
- Adds recoverable `WAITING_FOR_DEPENDENCY` for incomplete results that explicitly declare a required external specialist, preserving the semantic resume state, work, evidence, and cumulative #152 budgets.

### Changed

- Keeps free-form blocker wording, claimed changed files, volatile diagnostics, and semantic summaries out of deterministic progress control.
- Keeps controller-only required-dependency metadata out of persisted agent-result payloads while using it internally for execution control.

## 2.13 — 2026-12-04

### Added

- Persists finite cumulative execution budgets and per-operation STARTED/FINISHED provider records in the canonical run state.
- Projects compact current status and actionable incident/closeout reports deterministically from that state; structured provider token usage is captured when exposed, while unknown usage and all unverified costs remain null.
- Adds explicit audited budget extension on resume/retry after recoverable WAITING_FOR_BUDGET safe-stops.

### Changed

- Enforces finite provider-wait and review/fix cycles, bounds provider wall-clock execution by remaining run budget, and safe-stops active states without handlers instead of spinning.
- Scales run-level ceilings from the approved executable work graph while retaining role-specific per-operation timeouts.

## 2.12 — 2026-12-03

### Fixed

- Binds reviewer `candidate_commit` and `base_commit` from controller-owned Git state before schema and semantic validation, so exact review identity remains fail-closed without requiring the model to infer formal repository identity.
- Preserves reviewer semantic authority for findings, tests and scope deviations, with regression coverage for wrong or omitted model-supplied identity.

## 2.11 — 2026-12-02

### Added

- Classifies local-origin GitHub work items deterministically as Epic/Task/Bug with stable fallback labels and opportunistic native GitHub Issue Types, using explicit `work_item_type: bug` only when declared and defaulting children to task.
- Projects only the missing semantic execution evidence to GitHub with stable append-only markers: task start, accepted task validation, material deviation/escalation, and holistic Epic review results.

### Changed

- Reconciles classification on recovered materializations without duplicating Issues, keeps native sub-Issue linkage optional with textual parent fallback, and preserves authentication/permission failures as hard dependencies.

## 2.10 — 2026-12-02

### Changed

- Carries the canonical deterministic-control/semantic-delegation responsibility criterion into effective coding, verification, review and fix worker prompts because those orchestrated workers consume compact controller prompts rather than the public development skill body.
- Preserves controller-owned identity, retry, result-schema, Git and lifecycle semantics; this is worker guidance only and does not implement the separate #119 identity mismatch correction.

## 2.9 — 2026-12-02

### Changed

- Adapts Codex result delivery to current strict Structured Outputs by deriving a per-attempt transport schema while preserving the existing role-result schemas as the internal validation authority.
- Represents historically optional fields as nullable only at the Codex transport boundary, removes transport-only nulls before validation, supplies bounded item contracts for historically open result arrays, and leaves OpenCode behavior unchanged.

## 2.8 — 2026-12-01

### Changed

- Freezes Analyst mandatory requirement coverage into the existing execution manifest, reconciles exact per-task completion evidence, and exposes the same coverage to task and holistic review without adding a lifecycle gate or tracking store.
- Requires bounded coverage metadata for newly materialized Analyst work while retaining legacy revision-1 local snapshots and direct-plan compatibility.

## 2.7 — 2026-11-29

### Changed

- Fails closed when required provider/result evidence is missing, malformed, contradictory, stale, or bound to the wrong review candidate/base; completion-verifier outages now persist and resume the same verification operation.
- Makes deterministic validation explicit as PASSED, FAILED, justified NOT_APPLICABLE, or MISSING, rejects empty/skipped/failed required checks, and reruns validation after review fixes before approval.


## 2.6 — 2026-11-29

### Changed

- Delivers the canonical execution-integrity obligations to effective coding, verification, review, and fix worker prompts while preserving controller-owned Git/state semantics and external specialist recommendations.

## 2.5 — 2026-11-29

### Changed

- Adds durable controller-owned deduplication for missing external specialist recommendations so one provider/skill warning is surfaced once per orchestrated run while optional capabilities remain silent.

## 2.4 — 2026-09-03

### Changed

- Adds fail-closed exact-candidate GitHub CI gates, durable integration-check states, remote base validation, merge-group awareness, double revalidation, and head-conditional squash merge protection.

## 2.3 — 2026-07-31

### Added

- Added durable repository-wide Epic/task claims, duplicate-run exclusion, recovery controls, and GitHub Project lifecycle projection.

## 2.1 — 2026-07-30

### Changed

- Replaced ongoing contract synchronization with one-time bidirectional Initial Contract Materialization and frozen execution snapshots.

## 1.1 — 2026-07-15

### Added

- Added real provider execution, persisted recovery, deterministic review/fix/integration lifecycle, and doctor diagnostics.
