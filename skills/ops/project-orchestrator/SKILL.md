---
name: project-orchestrator
description: >
  Use ONLY when the user explicitly requests project-orchestrator or explicitly asks to execute an
  approved development contract through it. Supports a direct detailed plan or an Analyst-produced
  Epic/task graph. Explicit invocation only.
license: Apache-2.0
compatibility: >
  Requires Python 3.11+ and Git with worktree support. Execution providers require configured Codex
  and/or OpenCode CLIs. GitHub-backed Epic execution additionally requires authenticated GitHub CLI
  (`gh`); local `--spec` and `--manifest` execution do not.
metadata:
  author: coferlandia
  version: "2.21"
  category: ops
  status: active
  tested: "2026-12-07 - supervisor-authorized write scope, protected validation artifacts, validation-time mutation rejection, legacy compatibility, recovery paths, and existing orchestration regression suite covered by repository CI."
---

## Context

`project-orchestrator` is an explicit-invocation-only deterministic controller. It owns Git,
worktrees, commits, durable run state, provider retries, GitHub operational traceability, final integration,
and cleanup. Semantic models provide coding, completion verification, review, and in-scope fixes;
they never own controller state or Git lifecycle.

Reuse `software-development` role contracts rather than duplicating their semantic responsibilities.

### Deterministic control and semantic delegation

Effective worker prompts carry a concise operational projection of the canonical
`the-architect` principle because orchestrated workers do not load the public development skill
body directly. The controller keeps formally decidable identity, state, authorization, structural
validation, execution and objective evidence deterministic and binds semantic results to verified
execution context; workers retain contextual interpretation and judgment. Closed formal contracts
remain deterministic, while unrestricted semantics must not be approximated by accumulating
lexical heuristics. This guidance changes no controller identity, retry, result-schema, Git, or
lifecycle authority.

Role-specific prompt projection follows the shared Minimum Necessary Role Knowledge boundary:
completion verification receives its authoritative requirement/execution context, code review receives
the exact candidate and review context, and fix execution receives the supplied findings needed for the
authorized correction. Unrelated lifecycle/reviewer context is not projected into another semantic role.

### Bounded execution and operational state

Each run persists one execution-control ledger inside canonical run-state.json. Finite cumulative
budgets cover provider attempts, malformed semantic results, controller transitions, provider
wall-clock time, provider waits, and review/fix cycles. Limits scale from the approved executable
work graph where appropriate and never reset across fallback, retry, or resume.

Immediately before a provider process starts, the controller atomically persists the provider-attempt
budget consumption, STARTED attempt, active operation, and OPERATION_STARTED event in one durable
state replacement. A crash cannot consume an attempt budget slot without the matching STARTED
record. Terminal outcomes reconcile that same record. Clean controller interruption terminates
the owned child process and removes its attempt PID marker. On resume, a matching STARTED attempt
with no surviving PID marker is reconciled exactly once as INTERRUPTED, keeps unknown usage
explicit, preserves consumed budget, invalidates only the interrupted role session, and re-enters
the same semantic state. A surviving PID marker or inconsistent operation identity produces a
visible recovery blocker instead of launching a duplicate process.

Budget exhaustion enters WAITING_FOR_BUDGET and preserves work/evidence. Resume/retry requires an
explicit positive --extend-budget NAME=AMOUNT; the extension is audited in the same event history.
CURRENT-STATUS.md, INCIDENT.md, and successful closeout output are deterministic projections of
run-state.json, not secondary state. Structured provider token counters are captured from native
events when present; unknown usage and monetary cost remain null rather than estimated. Persisted
coding-incomplete, fix, and holistic-fix states resume idempotently from their durable boundary;
malformed or unsupported active state remains an explicit safe-stop rather than a spin.

### Interrupted execution recovery

Recovery preserves the canonical run, implementation worktree, accepted evidence, and cumulative
budgets. Epic implementation worktree creation, detached review-worktree creation, and
candidate/review-fix commit boundaries persist enough deterministic identity to recognize an exact
already-completed side effect without repeating it. Recovery accepts only the expected branch,
base/candidate SHA, detached state, pre-commit HEAD, persisted product-path selection, expected tree
SHA, and direct-child commit message; mismatches fail closed as Git-state blockers.

Completion verification resumes verification rather than recoding merely because its provider
attempt was interrupted. Task and holistic fix states resume the already-authorized fix operation
without consuming another review/fix-cycle budget. When durable INTERRUPTED provider attempts exist,
the controller projects a compact, versioned, read-only execution-evidence JSON block into semantic
worker prompts. Task-scoped workers receive only relevant work-item interruption facts; holistic
review/fix may receive relevant interruption facts across the Epic run. The projection is derived
from canonical run state, never from agent prose, and is omitted when no relevant interruption
exists so ordinary-success prompts remain light. Workers may interpret this evidence against the
contract but cannot invent, overwrite, or persist controller-owned facts.

Current deterministic validation evidence is reused only through the existing diff-hash validity
rule; missing or stale semantic/review evidence is reacquired normally. Automatic deletion of an
uncertain stale controller lock or arbitrary surviving provider PID is intentionally outside this
recovery contract because process ownership cannot be proven safely from those artifacts alone.

### Supervisor-authorized write scope and validation artifacts

An execution unit may carry a version-1 `write_authorization` object in the normalized manifest or
the same object in its frozen contract immediately after
`<!-- coferlandia-write-authorization:v1 -->`. The object declares repository-relative
`allowed_paths` and `protected_validation_paths`; a trailing slash denotes a subtree. The
controller normalizes the paths mechanically and rejects absolute paths or traversal. Semantic scope
selection belongs to the Analyst/Supervisor contract, not to filename heuristics in the controller.

At `TASK_SELECTED`, the controller binds that authorization to the exact task identity and task-start
HEAD. Deterministic validation records the authorization identity plus pre/post candidate diff
identity, rejects unauthorized or protected-artifact changes even when the configured validation
command exits zero, and rejects validation commands that mutate the candidate while they run.
Candidate, review-fix, holistic-fix and resume paths reuse the frozen binding and recheck it before
controller-owned commits and before accepting candidate-bound review evidence. Holistic fixes use
the union of bounded task authorizations only when every task is bounded; otherwise legacy
compatibility remains unbounded rather than inventing restrictions.

Explicitly authorized test paths remain writable for legitimate TDD. A path listed under
`protected_validation_paths` remains immutable for that bound task even when its parent subtree is
otherwise writable. Tasks without a formal authorization preserve the historical
`legacy-unbounded` behavior. This enforcement is Git-based evidence and scope control, not a
filesystem sandbox: ignored files, external paths and side effects that Git cannot observe remain
outside the guarantee. Native Hermes `chat dev` / `chat reviewer` execution does not
automatically execute this Project Orchestrator guard; runtime-specific enforcement requires its own
explicitly reviewed integration point.

### Objective progress and dependency waits

Coding retries are governed by deterministic checkpoints, not by similarity of agent prose. A
checkpoint combines the actual implementation diff identity with stable deterministic validation
facts, requirement dispositions, and exact structured required-dependency identities. Free-form
blockers, summaries, claimed changed files, diagnostics, and wording do not reset no-progress.
Previously observed checkpoint identities remain no-progress even when the run oscillates between
them; genuinely new objective state may reset the local counter while the cumulative execution
budgets remain absolute.

An incomplete coding/completion result may declare a missing mandatory non-specialist dependency
through the validated `required_dependencies` contract. Each entry uses a closed
`dependency_kind` (`executable`, `service`, `tool`, or `data`), a canonical machine-facing
`dependency_id`, and semantic `reason`; only kind+ID form the controller identity. Missing
external specialists remain separate under `external_skill_recommendations` with
`level=required` and retain their provider+skill identity.

For either structured required-dependency family, the controller persists
`WAITING_FOR_DEPENDENCY`, exact identity, remaining work, source role, work item, and semantic
resume state. It never derives dependency identity from blocker/test prose, polls arbitrary
dependencies, installs providers, or manufactures completion. Resume/retry is an explicit request
to recheck after the external condition may have changed and preserves all prior run budgets and
evidence.

### Provider result transport

Codex execution derives a strict Structured Outputs transport schema from the existing role-result
contract for each attempt. The transport closes every object, requires every transported property,
provides bounded item contracts for historically open result arrays, and represents historically
optional properties as nullable. Transport-only nulls are removed before the unchanged historical
schema and semantic validators run, so the persisted result contract remains the validation
authority. OpenCode keeps its native result transport. Unknown open Codex arrays fail closed until
the controller defines their bounded transport shape.

### Contract coverage

For Analyst-decomposed execution, the frozen manifest may carry `contract_coverage.version=1`.
The controller treats it as deterministic traceability metadata, not a new lifecycle gate: it
validates unique `REQ-*` IDs, known task assignments and authorized not-applicable reasons; derives
the expected requirement set for each task; requires completion verification to report every
assigned requirement exactly once with non-empty evidence; and exposes the same frozen coverage to
independent task/holistic review. Workers cannot add, remove or waive requirements through their
result summaries.

New GitHub Analyst materialization requires the bounded
`<!-- coferlandia-contract-coverage:v1 -->` block in the canonical analysis. New local Analyst
manifests use contract revision 2 with the same top-level object. Legacy revision-1 local snapshots
remain readable for compatibility. Direct-plan and Retouch flows remain unchanged.

### External specialist recommendation ownership

Workers may report a missing `required` or `recommended` external specialist through the
structured agent-result field `external_skill_recommendations`. The controller owns notification
deduplication for an orchestrated run: it persists the first `provider_id + skill_id` occurrence in
durable run state and suppresses later notification repeats from other workers, retries, or review
rounds. `optional` recommendations are discarded from user-facing notification state.

A `required` recommendation on an incomplete coding/completion result also provides the closed
structured identity for the recoverable dependency wait described above. Recommended/optional
entries do not control execution. No recommendation installs, updates, invokes, or grants authority
to an external provider; installation remains a separate explicit current-user action through the
owning external-provider/doctor contract.

The controller supports two first-class execution modes:

- **`direct-plan`** — one sufficiently detailed plan/specification is one undecomposed execution
  unit for a capable coding agent.
- **`task-execution`** — an Analyst-produced DAG of Atomic + Self-contained + Low-context tasks is
  executed serially in dependency order, typically by narrower/basic coding agents.

The orchestrator executes the selected execution graph. It must not re-plan, repartition, or
silently change the Epic/task contracts.

## Architecture Gate

During source/contract validation, before creating the Epic branch or worktree, validate the optional
`## Architecture Gate`. Absent gates and `Mode: none` / `Status: not-required` remain compatible.
When `Mode: the-architect`, only `Status: passed` may continue; `required` or `blocked` returns a
deterministic contract-validation blocker before materialization or Git side effects.

The controller never invokes `the-architect` automatically. The complete Epic body, including the
managed Architect Addendum, remains inside `EPIC.md` through one-time Initial Contract
Materialization. Do not create `ARCHITECTURE.md` or add contract synchronization.

Read `references/architecture-gate.md` when resolving any source contract that contains the gate.

## Contract sources

The public CLI accepts exactly one source:

```text
--spec <path>      local detailed plan; normalized to one DIRECT-PLAN unit
--epic <reference> GitHub Epic Issue; materialized to local contracts before workers run
--manifest <path>  local v2 execution manifest/task graph
```

GitHub mode is controller-facing. Coding/review/fix agents receive bounded local files and do not
need `gh`, GitHub API credentials, Project access, Issue browsing, or the original planning chat.

Before creating the Epic branch/worktree, the controller performs **Initial Contract
Materialization** exactly once:

- GitHub-only Epic/analysis/task contracts become the standard local execution tree;
- complete local contracts whose resolved strategy is `Tracking: GitHub` become marked, linked
  GitHub Epic/task Issues plus the canonical marked analysis comment;
- when both representations already exist, only repository/Epic/task identity and parent linkage
  are validated; bodies are not compared or merged;
- local-fallback tracking never publishes Issues merely because a remote exists.

The local tree is:

```text
.agent/work-items/epic-<issue>/
├── EPIC.md
├── ANALYSIS.md          # Analyst mode
├── manifest.json
├── tasks/
│   └── TASK-<issue>.md
└── archive/
```

Stable contract markers make interrupted local-to-GitHub initialization retry-safe and prevent
Issue duplication. Local-origin GitHub materialization classifies the Epic as `epic` and each child
as `task` by default or `bug` only when its manifest explicitly declares
`work_item_type: bug`. The controller always applies the corresponding `type:epic`,
`type:task`, or `type:bug` fallback label and opportunistically applies the repository's native
GitHub `Epic`, `Task`, or `Bug` Issue Type when that capability is available. It never infers a
bug classification from title/body text. Capability absence is non-fatal; authentication or
permission failure remains a dependency error.

Source hashes, timestamps, and revisions remain passive provenance. After initialization, the local
tree is the frozen contract snapshot for that run: the controller does not re-fetch, compare,
refresh, merge, or propagate later contract-body changes. Issue comments, Project status, commit
linkage, the final PR, closure, and archival remain active operational traceability; they are
operational evidence, not contract synchronization.

## Execution lifecycle

1. Resolve and validate the v2 manifest/Execution Strategy, then complete one-time Initial Contract Materialization.
2. Atomically acquire the repository-wide Epic claim before creating the Epic branch or worktree.
3. Create **one Epic branch and one implementation worktree for the whole run**.
4. Select the next dependency-ready execution unit, atomically acquire its task claim, and project
   the GitHub Epic/task to `In Progress` when a Project is configured.
5. Invoke `coding-agent` only after claim ownership is verified and only in the assigned Epic
   worktree with the bounded Epic/task contract.
6. Invoke completion verification and deterministic controller checks.
7. Stage only allowed product changes; GitHub projection files under `.agent/work-items/**` are not
   included in GitHub-mode candidate commits.
8. Create an additive task candidate commit. In GitHub mode its metadata references task Issue and
   parent Epic without closing keywords.
9. Create a detached review worktree from the exact immutable SHA and invoke a distinct
   `code-reviewer`.
10. If review requires changes, run `fix-agent` in the Epic implementation worktree, create an
   **additive review-fix commit**, and review the new immutable HEAD again. Never amend a reviewed
   commit.
11. A passing task becomes `ready_for_merge`; it stays on the Epic branch, remains claimed and
   remains `In Progress`, and is not merged to `main`.
12. Repeat for all dependency-ready tasks.
13. Run one holistic Epic review over the final integrated branch HEAD. Holistic corrections are
   also additive and require a fresh holistic review.
14. Stop at `EPIC_READY_FOR_INTEGRATION` when the final SHA is approved.
15. In GitHub mode, record traceability, push the Epic branch, and open **one final PR**. The PR owns
   `Closes` references for delivered tasks/Epic. Stop at `PR_OPEN_AWAITING_MERGE_APPROVAL`.
16. Merge only through a separate explicit `integrate <run-id>` action. GitHub mode uses the final
   PR squash integration; local fallback performs a verified local squash and never pretends a PR
   exists.
17. After verified delivery to `main`, mark tasks and Epic `done`, synchronize Project/Issue
   completion evidence, release task/Epic claims, move local task files from `tasks/` to `archive/`,
   and clean run-owned worktrees/branches safely.

## Commit and Issue traceability

For GitHub task execution the relationship must be reconstructible in both directions:

```text
Epic Issue
   ↕
Task/Sub-Issue
   ↕
Candidate + review-fix commits
   ↕
Final Epic PR
   ↕
Final squash/merge SHA on main
```

Task commit example:

```text
feat: implement task outcome

Issue: #27
Epic: #8
```

Review correction example:

```text
fix: preserve existing behavior

Issue: #27
Epic: #8
Review: round 1
```

Task commits never use `Closes`, `Fixes`, or `Resolves`. The final PR owns delivery closure.
Machine-generated Issue comments use stable markers so retry/resume does not duplicate evidence.
The custom append-only audit trail records only semantic execution evidence that GitHub's native
timeline cannot reconstruct: task claim/start, the deterministic validation result used to accept a
task candidate, material deviation/escalation evidence when present, and every holistic Epic review
result. Commit/review/ready evidence remains on its existing markers, while PR creation, merge and
Issue closure remain GitHub-native history rather than duplicated ceremonial comments.

## Durable claims

The local claim store is the authoritative exclusion mechanism. It lives under the Git common
directory, outside all worktrees, and blocks duplicate Epic/task execution across runs sharing that
Git repository. GitHub Project statuses, labels, and comments are not locks.

Claims are acquired atomically from fully written records, are idempotent for the owning run, and
fail closed on malformed state. They survive process termination, provider waits, blocked states,
`resume`, `retry`, review/fix cycles, PR creation, and worktree cleanup. There is no automatic
expiration or claim stealing.

Claims are released only after verified delivery to `main`, explicit cancellation, or audited
administrative release. Read `references/claims.md` before changing claim identity, persistence,
recovery, release, or Project projection behavior.

## GitHub Projects

When `github_project` is configured, Project membership/status is an operational projection only.
It must never redefine the Epic/task body contract or replace the local claim. Resolve
Project/item/field/option IDs structurally through `gh project` commands. Requested Project
mutations that fail must fail visibly; do not claim a status change that was not applied.
Issue-based execution remains usable when no Project is configured.

The controller projects active Epic/task Issues to the configured `in_progress` status before
provider execution, keeps them there through review and pending merge approval, and projects them to
`done` only after verified integration. Cancellation restores the previous Project status only when
it has not been changed externally.

## Direct-plan compatibility

A user can still provide a detailed plan exactly as before:

```bash
python scripts/project-orchestrator-cli.py run --spec plan.md --json
```

The plan becomes one `DIRECT-PLAN` execution unit regardless of Markdown headings. Analyst
involvement is not mandatory. The same Epic-scoped claim/commit/review/holistic-review/integration
gates apply.

## Core commands

```text
doctor
init-config
validate-config
providers list|probe
run --spec|--epic|--manifest
status [run-id]
resume <run-id>
retry <run-id>
cancel <run-id>
integrate <run-id>
cleanup <run-id>
claims list
claims inspect <claim-key-or-digest>
claims release <claim-key-or-digest> --reason <text> --force
validate-result
```

Use `run ... --dry-run` for local `--spec`/`--manifest` planning. When their resolved tracking is GitHub, dry-run validates and reports that initialization is required without creating Issues or inventing Issue numbers. GitHub `--epic` materialization is itself a local write; materialize first and preview its manifest when a mutation-free preview is required.

## Provider and workspace rules

- The controller assigns one Epic implementation worktree and detached immutable review worktrees.
- Coding/fix agents use only the Epic implementation worktree.
- Reviewers use only their exact detached candidate worktree and remain read-only.
- Only the controller creates claims, Project projections, commits, branches/worktrees, remote
  operational traceability, PRs, integration, archival, and cleanup.
- Provider retry/fallback remains deterministic and durable. Temporary provider capacity failures
  are not semantic approval/blocker decisions and do not release claims.
- A blocked/cancelled run preserves implementation worktree, commits, and evidence by default;
  cancellation releases claims explicitly after recording the terminal state.

## Safety invariants

- Do not activate merely because a plan, Issue, phase, or project-management concept is mentioned;
  require explicit project-orchestrator invocation.
- Direct plans are not heuristically decomposed.
- Initial Contract Materialization occurs before the worktree is created and never becomes continuous synchronization.
- Later GitHub/local contract-body drift does not mutate the frozen execution snapshot automatically.
- A provider must never run without valid Epic and current-task claim ownership.
- Never treat Project status, Issue comments, or labels as an atomic/distributed lock.
- Claims coordinate one Git common directory; they do not claim distributed exclusion across
  independent clones or machines.
- Analyst task dependencies must form a valid deterministic DAG.
- Never amend after independent review starts.
- Never merge a task independently to `main` in task-execution mode.
- Every post-review change invalidates the prior approval and requires a fresh immutable review.
- Final integration is never implied by review approval or PR creation; `integrate` is explicit.
- Refuse integration if the final reviewed SHA changed, the base advanced, or tracked base changes
  make integration unsafe.
- Never include GitHub operational projection files in product candidate commits.
- Development subroles never push or manage claims/Projects; controller-owned GitHub execution may
  push the reviewed Epic branch only when preparing the final PR.

## Expected output

```text
Run: {run-id}
State: {state}
Mode: {direct-plan | task-execution}
Current task: {id | none}
Epic branch/worktree: {branch} / {path}
Epic/task claim: {active | missing | conflict | released}
GitHub Project projection: {In Progress | skipped | failed | Done}
Candidate / final reviewed SHA: {sha | none}
Final PR: {number/url | none}
Next action or blocker: {detail}
Reports: {git-common-dir}/project-orchestrator/runs/{run-id}/
```

## Output Location

Durable runtime evidence lives under the target Git common directory at:

```text
project-orchestrator/runs/<run-id>/
project-orchestrator/claims/<claim-digest>.json
```

This is an operational exception to `_protocol/ARTIFACT_OUTPUT_CONVENTIONS.md`. Local execution
contracts/materializations use `.agent/work-items/` in the implementation workspace.

## Scripts Available

- `scripts/project-orchestrator-cli.py` — sole public tool interface.

## References

- `references/architecture.md` — controller/worker/source boundaries.
- `references/initial-contract-materialization.md` — one-time GitHub/filesystem initialization contract.
- `references/configuration.md` — v2 config, providers, optional GitHub Project mapping.
- `references/agent-protocol.md` — bounded worker requests/results.
- `references/state-machine.md` — durable Epic/task states.
- `references/candidate-commit-lifecycle.md` — additive immutable task/Epic review lifecycle.
- `references/claims.md` — authoritative local claims, Project projection, recovery, and administration.
- failure/recovery/troubleshooting references — provider and operational failure handling.

## GitHub integration gates

For GitHub-backed final integration, repository configuration may declare deterministic required gates under `integration.github.required_gates`. The controller evaluates only authoritative observations for the exact current integration candidate: normally the current PR head SHA, or the current merge-group SHA when a valid Merge Queue candidate exists. A green older SHA, comment, local test, or human assertion never satisfies the gate.

Missing required gates and disallowed terminal conclusions fail closed. Pending states use `WAITING_FOR_INTEGRATION_CHECKS`; terminal gate failures use `INTEGRATION_CHECKS_FAILED`. `neutral` and `skipped` count only when that gate explicitly lists them in `allowed_conclusions`. Transient observation errors never imply GREEN. Claims and Project `Done` projection remain active/incomplete until verified `PROJECT_COMPLETED`.

Immediately before merge, re-read PR head, remote base, candidate identity, and all configured gates. Only an unchanged GREEN candidate may enter `INTEGRATING`. The squash merge itself must carry the expected PR head SHA so GitHub atomically rejects a race-window head change. Remote base movement preserves the existing base-reconciliation/review requirement. Read `references/configuration.md`, `references/state-machine.md`, and `references/recovery.md` before changing these semantics.
