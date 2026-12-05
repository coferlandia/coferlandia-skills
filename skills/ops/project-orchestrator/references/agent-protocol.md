# Agent protocol

Every semantic attempt stores `request.json`, `instructions.md`, `agent-result.json`,
`agent-report.md`, execution metadata, and retained event evidence beneath the run directory.
JSON is authoritative; Markdown is a human-readable projection. Never request or persist
chain-of-thought.

In v2, the semantic execution identity is a **work item**, not a phase. Provider result schemas may
retain `phase_id` as a compatibility field during migration, but the controller fills it with the
current work-item ID and treats `work_item_id`/manifest task identity as authoritative runtime
semantics.

Worker instructions contain only bounded execution context:

- exact assigned implementation/review worktree;
- execution mode;
- local Epic contract path when present;
- exactly one assigned task/work-contract path;
- immutable candidate SHA for review;
- in-scope review findings for fix-agent;
- holistic-review marker when reviewing the integrated Epic.

Workers must not browse GitHub, perform Git lifecycle operations, or reconstruct the project plan. The supplied local Epic/analysis/task files are the frozen contract snapshot for the run; workers never check remote freshness.
Coding agents execute the supplied low-context contract; reviewers compare the exact immutable SHA
to that contract; fix agents address only approved in-scope findings.

Validate every result against the role schema before a state transition. Provider/model/session,
run/work-item/attempt identity, status, changed files, tests, blockers, deviations, findings, and
candidate/base SHAs remain durable controller evidence.

When canonical run state contains relevant durably reconciled INTERRUPTED provider attempts, worker
instructions may include a compact `Controller execution evidence` JSON projection. It is
controller-owned, read-only evidence: task roles receive only matching work-item facts, while
holistic review/fix may receive relevant facts across the run. The block is omitted when there is
no relevant interruption. Workers may use these facts when interpreting contract satisfaction but
must not invent, rewrite, or return them as agent-owned evidence. The controller never derives this
projection from blocker prose, model summaries, or worktree files.

Coding agents and completion verifiers may emit `required_dependencies` when a mandatory
non-specialist dependency is unavailable. Each entry contains `dependency_kind`
(`executable`, `service`, `tool`, or `data`), canonical machine-facing `dependency_id`, and
semantic `reason`. Schema validation owns structure; the model owns the contextual determination
that the dependency is mandatory and unavailable. The controller uses only kind+ID as stable
identity and never parses blocker/test prose to discover dependencies.

Workers may separately emit `external_skill_recommendations` entries containing `provider_id`,
`skill_id`, `level`, and `reason`. The controller keeps only the first non-optional
provider+skill recommendation in durable run state and removes duplicates from later attempt
results. A `required` external specialist on an incomplete coding/completion result supplies the
existing closed dependency identity for `WAITING_FOR_DEPENDENCY`; recommended/optional entries
remain advisory only. Neither dependency representation authorizes installation, Git operations,
scope changes, or fabricated completion.
