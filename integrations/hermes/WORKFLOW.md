# Hermes supervised workflow contract

This document defines the execution workflow that maps Coferlandia Skills onto compatible Hermes
Agent profiles and native Kanban coordination.

Run the read-only integration preflight in [AGENTS.md](./AGENTS.md) first and complete
[PROVISIONING.md](./PROVISIONING.md) for the exact pinned Coferlandia revision before using this
workflow.

Hermes coordinates execution. Coferlandia's canonical SDLC and delivery contracts remain
authoritative for planning, candidate identity, review evidence, Qualification, Integration, Git
authority, and work-item closeout.

## Status

This workflow is a **candidate reference workflow** for Hermes Agent v0.23.4.

It documents only interfaces and lifecycle behavior verified against the tagged public Hermes source
and documentation. Runtime permission/isolation conformance and clean-room end-to-end acceptance are
separate stages. A configured workflow is not by itself a verified compatibility claim.

## Canonical controller ownership

Do not copy controller bodies into Hermes profile prompts, profile descriptions, Kanban cards, or
mutable runtime state.

Every execution resolves controllers from the same pinned Coferlandia source root:

```text
prompts/BOOTSTRAP.md
prompts/registry.json
prompts/chat-coder.md
prompts/chat-reviewer.md
prompts/ci.md
prompts/merge.md
_protocol/delivery/
```

The runtime may record the controller alias and exact pinned source revision. The source files remain
canonical.

Relevant controller aliases:

- `chat dev` / `chat-dev` — Development only, terminal at current durable `READY_FOR_CI`;
- `chat reviewer` / `chat-reviewer` — independent exact-candidate review;
- `gh ci` / `github ci` — GitHub-native Qualification;
- `merge` — authorized Integration and explicit work-item closeout.

Do not use standalone `chat coder` for a Kanban implementation card. The registry gives standalone
`chat coder` a default continuation through Qualification and Integration. A Kanban implementation
worker must remain Development-only, so use `chat dev`.

## Mode 1 — Human-supervised minimum

Kanban is not required.

The minimum workflow is:

```text
explicitly authorized work item
        |
        v
Hermes execution -> chat dev
        |
        v
current READY_FOR_CI
        |
        v
distinct Hermes execution -> chat reviewer
        |
        +-- changes required --> chat dev refreshes candidate + READY_FOR_CI
        |
        v
accepted exact-candidate review
        |
        v
authorized execution -> gh ci + merge
        |
        v
verified Integration + explicit work-item closeout
```

The human control authority explicitly selects or approves:

- repository and work item;
- exact pinned Coferlandia revision;
- working location;
- implementation execution;
- independent reviewer identity;
- the surface allowed to perform Qualification and Integration.

A Hermes profile/session is an execution surface, not a new Coferlandia semantic role. The pinned
`software-development` skill still selects analyst, architect, developer, debugger, coding-agent,
code-reviewer, or other canonical roles when the work contract requires them.

### Human-supervised candidate invalidation

The independent `chat reviewer` review is bound to one exact candidate.

If review requires an implementation change:

1. return the findings to the implementation execution;
2. run `chat dev` on the same controlling work item;
3. produce a new exact candidate;
4. refresh all candidate-bound Development validation and `READY_FOR_CI`;
5. run a new independent `chat reviewer` review.

Old review or Qualification evidence never transfers to a changed candidate.

## Mode 2 — Controller-supervised persistent reference workflow

The persistent reference workflow uses native Hermes profiles and Kanban.

It uses two runtime cards per controlling work item:

```text
Card A: Development + independent same-card review
        |
        v
Card B: GitHub Qualification + Integration
```

The two-card split is a runtime coordination choice. It does not introduce another SDLC.

### Required runtime identities

Before creating work, identify:

- `<dispatcher-profile>` — the Hermes home/profile whose gateway/dispatcher owns the board;
- `<implementation-profile>` — executes Development work;
- `<review-profile>` — distinct independent reviewer;
- `<integration-profile>` — execution surface whose current authority may run Qualification and
  Integration;
- `<board-slug>` — board scoped to the authorized repository/project/workstream;
- exact authorized repository and work item;
- exact pinned Coferlandia source revision/root;
- exact workspace strategy.

The integration profile may equal a supervisor profile only when its current Coferlandia/repository
authority explicitly includes the required GitHub operations. A runtime profile name never grants
that authority by itself.

The implementation and review profiles must be distinct.

## Profile preparation

Hermes profile descriptions are routing labels, not authority grants.

A new profile may be created with a description:

```bash
hermes profile create <implementation-profile> --description "Executes bounded software-development work."
hermes profile create <review-profile> --description "Performs independent read-only candidate review."
```

Credential behavior is a separate approved security decision.

Hermes v0.23.4 profile creation may inherit credential/model state. Use `--no-credentials`,
`--isolated-auth`, or another approved profile setup only when that matches the preflight security
plan. Do not infer isolation from profile creation.

Do not copy Coferlandia controller text into profile descriptions or `SOUL.md`.

### Specialized worker tool surface (Hermes v0.23.6)

Developer and Reviewer profiles use the same conservative native capability baseline. Merge
[`docker/specialized-worker-toolsets.yaml`](./docker/specialized-worker-toolsets.yaml) into each
specialized profile's `config.yaml`, or set the equivalent value through Hermes:

```bash
hermes -p <implementation-profile> config set platform_toolsets.cli '["terminal","file","skills","no_mcp"]'
hermes -p <review-profile> config set platform_toolsets.cli '["terminal","file","skills","no_mcp"]'
```

The capability toolsets are exactly `terminal`, `file`, and `skills`. `no_mcp` is Hermes'
native resolver sentinel; it contributes no tool schema and prevents a non-empty platform selection
from automatically inheriting every enabled MCP server. Do not apply this restriction to the
Supervisor/Orchestrator profile.

Hermes v0.23.6 uses the `cli` platform key for both ordinary CLI sessions and dispatcher-owned
Kanban workers. Its dispatcher resolves the assigned profile through
`_get_platform_tools(config, "cli")` and pins that selection into the worker; Gateway Kanban
admission likewise binds the worker policy to `platform="cli"`. A second `gateway` toolset row is
therefore neither required nor desired.

Dispatcher-owned workers identified by `HERMES_KANBAN_TASK` receive the native `kanban` lifecycle
toolset additively even when `platform_toolsets.cli` is explicit. Do not persist `kanban` in the
specialized profile baseline merely to make Development-to-Review handoff work.

Plugin-provided toolsets can still change the effective surface independently of the built-in list.
Before acceptance, inspect a fresh profile's effective toolsets and fail closed on any unexpected
MCP/plugin capability. If a real role operation proves that another native toolset is required, add
only that specific toolset and record the evidence; do not revert to `all`, `*`, or a broad
platform composite.

Dispatcher-spawned task workers receive the task-scoped Kanban lifecycle tools automatically. An
interactive supervisor/orchestrator profile that needs board-routing tools may explicitly enable the
Kanban toolset for its execution platform:

```bash
hermes tools enable kanban --platform <platform>
```

The wildcard `all` / `*` does not enable Kanban in Hermes v0.23.4.

## Board preparation

Boards are the hard Kanban queue-isolation boundary in Hermes v0.23.4. Tenants are only soft filters.

When board-level isolation is required, use a dedicated board for the authorized
repository/project/workstream:

```bash
hermes -p <dispatcher-profile> kanban boards create <board-slug> \
  --name "<synthetic-project-name>" \
  --switch \
  --default-workdir <absolute-authorized-repository-path>
```

If an appropriate existing board is already part of the approved plan, reuse it instead of creating
another one.

Do not create a board merely to mirror every Issue.

### Manual orchestration

The persistent reference mode requires explicit admission rather than implicit LLM decomposition.

Configure the dispatcher home so Triage does not automatically fan work out:

```bash
hermes -p <dispatcher-profile> config set kanban.auto_decompose false
```

Keep first-class review dispatch enabled:

```bash
hermes -p <dispatcher-profile> config set kanban.review_dispatch true
```

Bound concurrency with finite values chosen for the actual installation:

```bash
hermes -p <dispatcher-profile> config set kanban.max_in_progress <positive-integer>
hermes -p <dispatcher-profile> config set kanban.max_in_progress_per_profile <positive-integer>
```

When the dispatcher home must claim only a known profile set, configure
`kanban.dispatch_profiles` explicitly. Preserve other current configuration and verify the resulting
value through the Hermes config reader. Do not claim this is an authorization boundary until #137
conformance tests prove the effective runtime permissions.

## Explicit work admission

Do not poll GitHub and automatically select work in this reference mode.

A human or currently authorized supervisor must explicitly admit one work item.

Before admission verify:

- repository/work-item identity is current and authorized;
- no active Kanban task already represents the same work identity/stage;
- the pinned Coferlandia revision is still current for this execution;
- the requested implementation and review profiles exist;
- the workspace strategy is valid;
- current authority permits creating the runtime cards.

## Stable work identity and deduplication

Use deterministic idempotency keys.

For a synthetic GitHub-native example:

```text
github:example-org/example-repo#42:development
github:example-org/example-repo#42:integration
```

This format is a Coferlandia integration convention, not a Hermes requirement.

Hermes v0.23.4 returns the existing non-archived task when `kanban create` is retried with the same
`--idempotency-key`.

A new candidate SHA does **not** create another Development card. Candidate evolution stays inside the
same controlling work item and invalidates candidate-bound evidence normally.

## Card A — Development + independent same-card review

### Card A purpose

Card A owns runtime coordination for:

```text
Development-only controller
-> current READY_FOR_CI
-> first-class Hermes review lane
-> independent chat reviewer
-> terminal runtime card
```

Card A terminality does not mean the GitHub work item is integrated or closed.

### Card A body contract

The card body must contain only bounded runtime facts and references, for example:

```text
COFERLANDIA_WORK
work_identity = github:example-org/example-repo#42
repository = example-org/example-repo
work_item = 42
coferlandia_revision = <40-char-sha>
coferlandia_source_root = <pinned-local-source-root>
development_controller = chat dev
review_controller = chat reviewer
review_profile = <review-profile>
workspace = controller-assigned
integration_authority = none
closeout_authority = none
```

Do not paste controller bodies into the card.

The card may reference a public GitHub Issue/work contract or equivalent authorized local contract.

### Card A creation

For coding work, prefer a controller-assigned Git worktree when that is the approved repository work
surface.

Example:

```bash
hermes -p <dispatcher-profile> kanban create "Implement example-repo#42" \
  --body-file <development-card-body-file> \
  --assignee <implementation-profile> \
  --workspace worktree \
  --branch <synthetic-task-branch> \
  --idempotency-key "github:example-org/example-repo#42:development" \
  --max-runtime <bounded-duration> \
  --max-retries <bounded-positive-integer> \
  --json
```

The exact branch name, runtime and retry budget come from the approved plan.

The assigned Hermes worktree is the controller-assigned workspace. Coferlandia development roles must
use that exact workspace and must not create a second worktree as a workaround.

### Development execution

The implementation worker resolves the pinned controller alias:

```text
chat dev
```

The complete canonical Development contract remains active.

Development must reach a current exact candidate and durable `READY_FOR_CI` before requesting the
runtime review.

This ordering is deliberate. Resolve repository-declared submission and label lifecycle obligations
through [the canonical Development validation protocol](../../_protocol/delivery/DEVELOPMENT_VALIDATION.md).
A repository-required pre-submission Development review belongs to the Development controller,
not the native independent Reviewer. Corrections refresh exact candidate evidence under the same contract.

```text
candidate freeze
-> repository-required pre-submission Development review (when declared)
-> Development validation
-> Development controller's required holistic review/evidence
-> durable READY_FOR_CI
-> Hermes first-class independent review lane
```

The subsequent Kanban review is an additional independent runtime acceptance of the exact candidate.
It does not grant Integration authority.

If the worker cannot publish to GitHub under its authorized capabilities, the protected controller
may transport its exact role-produced `READY_FOR_CI` after a native publication request and positive
settlement. A scheduled request is not readiness. The same Developer resumes under current
authority and requests native review only after the controller has verified the actual durable
GitHub `READY_FOR_CI` for the current candidate.

When Development is current and ready, the worker uses the native task lifecycle:

```text
kanban_request_review(
  summary = <candidate and validation summary>,
  reviewer = <review-profile>,
  metadata = {
    "candidate_sha": "<exact-sha>",
    "ready_for_ci": "<durable-reference>",
    "coferlandia_revision": "<pinned-sha>"
  }
)
```

Use the structured tool call inside the worker. Do not shell out to `hermes kanban` from a dispatched
worker.

### Review execution

Hermes v0.23.4 reassigns the same card to the supplied reviewer profile and dispatches the review
lane when review dispatch is enabled.

The reviewer resolves:

```text
chat reviewer
```

against the same pinned Coferlandia revision.

The reviewer must independently reconstruct:

- controlling work item;
- current PR/candidate;
- authoritative base;
- current `READY_FOR_CI`;
- exact candidate SHA named by the review handoff.

#### Protected controller publication

The direct publication route remains valid. When the approved worker is read-only on GitHub, use
`chat reviewer` with an explicit inline-only instruction and resolve the canonical publication
destination from the work item. Persist the complete canonical verdict as a durable native result
bound to the independent review run before its genuine native completion or changes-requested
transition. The result is review evidence, not GitHub publication or delivery authority.

Before the native transition, the authorized controller must establish an enforceable continuation
fence on both the delivery and correction paths. After positive settlement, it verifies the
independent role and run claimed from review, exact work contract, candidate head/base and
native outcome consistency, then publishes the exact unchanged canonical body once to its resolved
destination and verifies authenticated publication and readback. Native completion or
changes-requested does not by itself satisfy that fence. Preserve the original role judgment;
the controller may transport it but may not synthesize or alter it. A native result reference
is not a GitHub comment reference.

Do not schedule/unblock the Reviewer to wait for publication: in Hermes v0.23.6 that would
resume in the Development lane and lose native review-claim provenance. Before Qualification or
authorized correction continuation (including publication of a changed candidate), require the
applicable verified canonical publication. Missing, foreign, stale, contradictory or uncertain
evidence remains fenced; reconcile uncertain effects before retry and require current authority
for any new mutation. Native dispatch or Done alone is not authority. If the protected surface
cannot enforce the fence, this alternative is unavailable.

#### Review accepted

Publish the canonical review at its required destination, or use the protected controller
publication route above.

Only when the exact candidate satisfies the canonical review contract — including Critical = 0,
Important = 0, complete declared scope, and no contradiction with the current authoritative contract —
may the reviewer finish the runtime review:

```text
kanban_complete(
  summary = <accepted-review summary>,
  metadata = {
    "candidate_sha": "<exact-sha>",
    "review": "<actual published review or durable native verdict reference>"
  }
)
```

Card A becomes terminal.

That terminal state is only runtime evidence. It cannot merge a PR, produce
`READY_FOR_MERGE`, close the GitHub work item, or deploy anything.

#### Review requests changes

Publish the canonical findings before the native transition in the direct route, or persist the
complete verdict and use protected controller publication above. Return the same card to the
original implementer:

```text
kanban_request_changes(
  reason = <actionable-review-findings>
)
```

Hermes routes the task back without treating the review cycle as a blocker loop.

The old candidate-bound review and `READY_FOR_CI` are now stale.

Before correction execution, verify the applicable canonical findings have been published and
current correction authority exists. The implementation worker must:

1. reconstruct the current work item and prior findings;
2. execute the bounded correction through `chat dev`;
3. produce a new exact candidate;
4. refresh applicable Development validation;
5. publish a fresh `READY_FOR_CI`;
6. request review again on the same Card A.

Do not create a replacement card for a normal review cycle.

## Card B — Qualification + Integration

Create Card B once, with Card A as its parent dependency.

Hermes will not promote the child until its parent is terminal under native dependency semantics.

Example:

```bash
hermes -p <dispatcher-profile> kanban create "Qualify and integrate example-repo#42" \
  --body-file <delivery-card-body-file> \
  --assignee <integration-profile> \
  --parent <card-a-id> \
  --workspace <approved-delivery-workspace> \
  --idempotency-key "github:example-org/example-repo#42:integration" \
  --max-runtime <bounded-duration> \
  --max-retries <bounded-positive-integer> \
  --json
```

The Delivery card body records:

```text
COFERLANDIA_DELIVERY
work_identity = github:example-org/example-repo#42
repository = example-org/example-repo
work_item = 42
coferlandia_revision = <40-char-sha>
controller = gh ci + merge
upstream_card = <card-a-id>
integration_authority = explicit-current-authority-reference
```

The explicit composition:

```text
gh ci + merge
```

runs exactly GitHub-native Qualification followed by Integration. It suppresses standalone controller
defaults.

### Delivery entry checks

Before Qualification, the Delivery execution re-reads GitHub and proves:

- the controlling work item is still the same;
- the PR/current candidate is the same candidate accepted by Card A;
- current `READY_FOR_CI` matches that candidate;
- current independent review matches that candidate and its canonical GitHub publication has been
  verified; any protected-controller publication fence is resolved;
- the repository's Qualification profile is current;
- the integration profile/surface still has explicit current authority.

Card A being `done` is not one of these authority proofs.

### Qualification and Integration

`gh ci` owns Qualification and may produce `READY_FOR_MERGE` only from current authoritative
allowed-GREEN evidence.

`merge` owns Integration and must revalidate the current handoff, repository merge policy and exact
candidate immediately before the side effect.

After verified Integration it explicitly applies the work-item closeout disposition. Ordinary
completed development closes immediately at Integration; deployment is separate.

Only after the controller reports Integration `COMPLETE` should Card B complete.

## Qualification waiting

Prefer continuing to observe an authoritative in-progress GitHub run inside the active controller
execution when the execution surface permits it.

If the Delivery worker must yield while external Qualification remains non-terminal, preserve the
same Delivery card.

Use the native task-scoped scheduling transition:

```text
kanban_schedule(
  reason = "WAITING_CI run=<authoritative-run-id> candidate=<exact-sha>"
)
```

Hermes v0.23.4 `kanban_schedule` parks the card as `scheduled`. It does **not** create a timer.

A currently authorized supervisor/orchestrator later unblocks the same card when continuation is
appropriate.

On reentry, `gh ci + merge` reconstructs current GitHub state. It never trusts the old waiting text
as evidence and never submits a duplicate Qualification merely because the card resumed.

Do not add another scheduler to implement this behavior.

## Runtime recovery

### Worker crash or timeout

Do not create a replacement card.

Inspect the same task:

```bash
hermes -p <dispatcher-profile> kanban show <task-id> --json
hermes -p <dispatcher-profile> kanban runs <task-id> --json
```

Use native retry/reclaim behavior under the approved retry budget.

A resumed worker reconstructs repository, candidate and durable controller evidence before acting.

### Genuine blocker

Workers use `kanban_block` with the correct native blocker kind:

- `dependency` — waits for another task;
- `needs_input` — requires a human decision;
- `capability` — missing required access/capability;
- `transient` — temporary failure that may clear.

Do not encode review as a blocker.

The authorized human/supervisor comments and unblocks only when the blocker is actually resolved.

### Optional bounded Analyst mapping

For material technical uncertainty, the control authority may select the bounded Analyst contract in
[`software-development`](../../skills/engineering/software-development/references/bounded-analyst.md).
A complete executable work contract follows the ordinary direct Development path. No Analyst is
required by the native lifecycle.

Use native task/run evidence and the existing blocker/resume surface. Before `needs_input`, persist
an authorized compact checkpoint/request and exact durable reference; a block reason, truncated
worker projection or cross-task comment alone is not complete evidence or authority. Verify that
the previous run and ownership are settled before any evidence execution. Use existing authorized
execution paths and verify current request/subject, receipt, scope, ownership and budget before
unblocking the original task. Native dependency promotion is usable only when the same authorization
and accepted-evidence conditions are established; Done/archived status alone cannot resolve a
blocker. Reconcile existing effects on interruption; do not create a replacement implementation
card, poll with a model, or assume a resumed run retains its earlier session. Use explicit authorized
native resume when safe automatic continuation is not established. No new runtime state or dispatch
authority follows from the optional role.

### Duplicate admission attempt

Retry the same deterministic idempotency key.

If Hermes returns an existing non-archived task, inspect and reuse it. Do not create a second lifecycle
for the same work identity/stage.

If two non-archived tasks already represent the same canonical identity through different keys, stop
with `DUPLICATE_WORK_AMBIGUOUS`.

### Changed candidate

A changed candidate invalidates:

- prior candidate-bound Development validation;
- prior `READY_FOR_CI`;
- prior independent review;
- prior Qualification evidence.

It does not create a new Card A or Card B.

## Final GitHub result projection

Card A may already be terminal when Card B completes Integration.

Do not reopen Card A and do not manufacture another completion merely to mirror GitHub state.

Where the active Hermes surface supports comments/events on terminal tasks, project the final GitHub
outcome back onto the existing Card A as append-only informational evidence, for example:

```text
INTEGRATION_RESULT
work_item = example-org/example-repo#42
pr = <number>
candidate = <qualified-sha>
target = <target-ref>
merged_target_sha = <sha>
closeout = CLOSED
qualification = <durable-reference>
```

This projection does not grant authority and must not be used as a substitute for GitHub evidence.

## Authority matrix

| Runtime surface | May coordinate Kanban | May modify implementation | May publish review | May qualify | May integrate/close |
|---|---:|---:|---:|---:|---:|
| Human supervisor | when authorized | only by current repo authority | yes when acting as reviewer | only through selected Qualification authority | only through explicit Integration authority |
| Analyst profile (when selected) | assigned investigation lifecycle only | no | no | no | no |
| Implementation profile | task lifecycle only | within approved Development contract | no independent self-review | no | no |
| Review profile | review lifecycle only | no in Controller-supervised mode | yes | no | no |
| Integration profile | Delivery-card lifecycle | no new Development changes | consumes current review | yes when explicitly authorized | yes when explicitly authorized |
| Kanban task status | n/a | no authority | no authority | no authority | no authority |

If a runtime identity has broader technical credentials than this matrix permits, that is a
conformance/security problem for #137. Do not reinterpret excess credentials as authorization.

## Fail-closed conditions

Stop or block without widening authority when:

- repository/work-item admission is not explicit;
- the pinned Coferlandia revision cannot be resolved;
- implementation and reviewer are not independent;
- the controller-assigned workspace does not match the task;
- a duplicate canonical work identity is ambiguous;
- Card A asks a Development worker to run standalone `chat coder`;
- current `READY_FOR_CI` does not match the review candidate;
- review is stale for the current candidate;
- Card B lacks current Integration authority;
- Kanban state is being used as proof of merge/close authority;
- a retry would create a duplicate work lifecycle;
- the only recovery requires an undocumented private mechanism.

Return a precise blocker instead of silently changing the workflow.

## Handoff evidence

For persistent mode, record local/private runtime evidence in this shape:

```text
HERMES_WORKFLOW
status = CONFIGURED_CANDIDATE | BLOCKED | UNVERIFIED
mode = Controller-supervised
coferlandia_revision = <40-char-sha>
board = <board>
implementation_profile = <profile>
review_profile = <profile>
integration_profile = <profile-or-authorized-surface>
work_identity = <canonical-identity>
development_task = <task-id>
delivery_task = <task-id>
workspace = <assigned-workspace>
development_idempotency_key = <key>
integration_idempotency_key = <key>
current_candidate = <sha-or-NONE>
ready_for_ci = <durable-reference-or-NONE>
independent_review = <durable-reference-or-NONE>
qualification = <durable-reference-or-NONE>
integration = <durable-reference-or-NONE>
limitations = <summary>
```

Replace installation-specific identities with synthetic placeholders before publishing reusable
evidence.

## Validation boundary

This workflow document establishes the intended runtime mapping.

It does not by itself prove that:

- credentials are actually least-privilege;
- workspaces are actually isolated;
- the reviewer cannot write the candidate;
- canonical Coferlandia artifacts are actually read-only;
- unauthorized repositories/actions are actually refused.

Validate those properties through [VALIDATION.md](./VALIDATION.md). Configuration or successful task
execution alone cannot produce conformance `PASS`.

Clean-room end-to-end execution against a fresh supported Hermes installation remains a later
acceptance stage.

## Tagged Hermes v0.23.4 references

The candidate interfaces used here are documented publicly at:

- [Kanban multi-agent guide](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/features/kanban.md)
- [Kanban worker lanes](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/features/kanban-worker-lanes.md)
- [Profiles](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/profiles.md)
- [CLI commands](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/reference/cli-commands.md)
- [Toolsets](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/reference/toolsets-reference.md)

Other versions remain unverified until the integration's compatibility evidence explicitly includes
them.
