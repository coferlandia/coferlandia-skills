# Coferlandia Skills Release Notes

## Unreleased

## v2.41.0 (2026-12-25)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.6.0 | 1.7.0 | Adds workspace preparation, tightens candidate-bound resumption and review handoffs, and keeps eligible label-triggered validation runs from canceling in-flight runs. |
| software-development | 4.21 | 4.22 | Defines bounded technical sufficiency and preserves direct execution while requiring real evidence for validation and review decisions. |
| coferlandia-project-manager | 0.12.0 | 0.13.0 | Applies technical-sufficiency criteria while retaining explicit workflow selection and direct-plan execution. |

### Repository and protocol

- Adds explicit COSFAC V0 role models, bounded publication reconciliation, candidate-bound evidence, and operator progress on stderr. Detailed Codex activity streaming remains a future improvement.
- Keeps READY_FOR_CI evidence and local versus GitHub Actions Development resumption bound to exact candidate identities.
- Blocks COSFAC Integration until a server operation can bind the exact qualified PR head and base SHAs.

### Plugin and packaging

- Updates Chat Planner to allow bounded technical-sufficiency assessment without requiring a separate Analyst invocation; rebuilds the public plugin archive from the reviewed branch state.

### Migration or compatibility

- Development and Qualification JSON schemas remain compatible. Existing `ready-for-review` workflow profiles must include `action:${{ github.event.action }}` in the workflow `run-name` so Qualification can identify the activation run. COSFAC `--integrate` now fails closed until GitHub provides exact head-and-base binding; V0 reports `PR_READY` while that operation is unavailable.

## v2.40.0 (2026-12-22)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.5.2 | 1.6.0 | Adds an optional fingerprinted Development workspace_setup contract and safely prepares repository-declared local runtimes before Developer dispatch. |
| software-development | 4.20 | 4.21 | Defines a bounded technical-sufficiency assessment that preserves direct execution, blocks unavailable real evidence and inaccessible required sources, and applies decomposition gates only to decomposed work. |
| coferlandia-project-manager | 0.11.0 | 0.12.0 | Clarifies that the PM may use technical-sufficiency criteria while retaining workflow selection and direct-plan execution. |

### Repository and protocol

- Adds COSFAC handling for optional workspace preparation, exact detached workspace identity checks, isolated terminal validation, and preparation context for Developer and Reviewer.
- Aligns Chat Planner and Project Manager workflow selection with technical-sufficiency assessment and records six evaluation cases.

### Plugin and packaging

- Updates Chat Planner for worker-accessible source content, real evidence, and direct-plan routing.

### Migration or compatibility

- Existing Development contracts remain valid without workspace_setup; repository-declared preparation is an opt-in local operation and is not a test result.

## v2.39.4 (2026-12-21)

### Repository and protocol

- Binds Developer and Reviewer dispatch to exact workspace paths and SHA identities while treating the approved development branch as a logical base and preserving intentional detached HEAD.

## v2.39.3 (2026-12-21)

### Repository and protocol

- Resolves timeline PR cross-references against the PR's canonical issue references before classifying existing implementation.
- Keeps explicit GitHub connections and unverifiable relations fail-closed while allowing references to unrelated issues.

## v2.39.2 (2026-12-20)

### Repository and protocol

- Resolves the approved integration target independently from the GitHub default branch and pins its exact SHA before workspace creation.
- Rechecks integration authority before publication and integration, and blocks ambiguous target declarations.
- Documents a non-destructive, evidence-bound reconciliation path for eligible pre-candidate BLOCKED markers.

## v2.39.1 (2026-12-20)

### Repository and protocol

- Runs Development and LOCAL Qualification commands directly under the local operator after a verified Bash probe, independent of Codex sandbox launch.
- Binds GitHub PR-event Qualification to the source head, pull request, and exact base, and maps Integration methods to GitHub repository capability fields.
- Refreshes the authorized target branch ref at candidate freeze so repository checks compare against the observed base.

### Migration or compatibility

- Local validation commands run with the invoking user's file, credential, and network access; use COSFAC only with trusted repositories and code.

## v2.39.0 (2026-12-20)

### Repository and protocol

- Adds COSFAC V0, a locally installed Codex CLI controller for delivering one approved GitHub issue with independent review and repository Qualification. Integration is explicitly opt-in.

### Migration or compatibility

- Install COSFAC separately from a persistent Skills checkout with uv. The plugin remains a catalog of Agent Skills and Chat delivery controllers.

## v2.38.1 (2026-12-15)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| software-development | 4.19 | 4.20 | Defines platform-independent development, exact-byte artifact preservation and proportional host validation using native tooling. |

### Repository and protocol

- Sets LF as the default for owned repository text using Git attributes.

### Migration or compatibility

- Adopt repository attributes incrementally, preserving exact-byte artifacts and existing platform-specific runtime requirements.

## v2.38.0 (2026-12-15)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| product-knowledge-sync | 1.0 | 1.1 | Adds compatible v2 impact and release-audit reports with change metadata and source identities, preserving v1 reports and verification semantics. |

### Repository and protocol

- Updates Chat Coder from 1.14.0 to 1.14.1 to respect repository-declared pre-submission Development review and label lifecycle.
- Clarifies conditional Development review ordering in the shared protocol and Hermes workflow, preserving independent review, Qualification and Integration boundaries.

### Migration or compatibility

- Existing v1 profiles and reports remain supported; v2 impact-only consumers do not require release audit or manifest evidence unless repository policy requires it.

## v2.37.1 (2026-12-13)

### Repository and protocol

- Clarifies GitHub-native CI (1.6.4) authorized same-PR return to Development for a genuinely new source candidate and explicit applicable adjunct Development evidence, preserving existing activation, retry and Qualification boundaries.

## v2.37.0 (2026-12-13)

### Repository and protocol

- Adds an optional isolated native Analyst to the portable Hermes Docker topology, preserving the existing supervisor-only and three-role controller modes, shared Kanban and role-private state.

### Migration or compatibility

- Analyst is opt-in via controller,analyst with distinct authorized inputs; existing modes require no Analyst configuration. Consumer adoption and runtime acceptance remain separate.

## v2.36.1 (2026-12-12)

### Repository and protocol

- Clarifies the optional protected-controller publication route for native Hermes review results, preserving durable Development readiness, independent judgment and verified publication before Qualification or correction continuation.

## v2.36.0 (2026-12-12)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| software-development | 4.18 | 4.19 | Adds optional bounded Analyst investigation and authorized evidence-based continuation without changing the direct implementation path or independent review. |

### Repository and protocol

- Maps the optional investigation to native Hermes blocker/resume and existing conformance probes; no new runtime or controller.

## v2.35.3 (2026-12-12)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| software-development | 4.17 | 4.18 | Clarifies authorized repository-specific execution preparation and reporting of unavailable required validation capabilities without widening worker authority. |

## v2.35.2 (2026-12-12)

### Repository and protocol

- Documents the runtime-neutral agile engineering foundations and maps existing delivery responsibilities to their authoritative contracts without changing Skill, prompt, controller, or runtime behavior.

## v2.35.1 (2026-12-09)

### Repository and protocol

- Isolates official-image Hermes worker launcher state in the existing private runtime tmpfs to prevent recovery from attempting to replace read-only configuration binds.
- Adds focused Docker provisioning regression coverage.

### Migration or compatibility

- Recreate affected workers from the reviewed Compose configuration, preserving persistent volumes and role isolation. No Hermes image or supervisor change.

## v2.35.0 (2026-12-08)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| software-development | 4.16 | 4.17 | Requires proportional validation scope, frequency and execution placement while preserving complete invariants and mandatory evidence. |

### Repository and protocol

- Updates Chat Coder from 1.13.0 to 1.14.0 with proportional Test Impact planning and authorized execution precedence.
- Defines shared CI infrastructure as a stable capability boundary.
- Requires separate control-authority approval for repository-owned remote Development adaptation.
- Extends existing focused prompt and delivery contract tests.

### Plugin and packaging

- Ships the updated software-development skill, Chat Coder prompt and shared Development validation policy.

### Migration or compatibility

- Existing required checks and Qualification strategy ownership remain binding.
- No CI infrastructure, workflow, runtime or schema changes are introduced.

## v2.34.0 (2026-12-07)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.20 | 2.21 | Adds opt-in supervisor-authorized write scope and protected validation artifacts bound to exact Git/task evidence. |

### Repository and protocol

- Project Orchestrator can consume a versioned `write_authorization` contract from the normalized task manifest or the frozen `coferlandia-write-authorization:v1` JSON block.
- Deterministic validation now records pre/post candidate identity, rejects validation-time candidate mutation, and refuses passing evidence based on out-of-scope writes or modified protected validation artifacts.
- Candidate, review-fix and holistic-fix commit paths recheck the frozen authorization; explicit test paths remain available for legitimate TDD.
- Focused regression coverage includes protected modification/deletion/rename, out-of-scope writes, authorized TDD, stale authorization evidence, validation-time mutation and an end-to-end synthetic controller probe.

### Plugin and packaging

- Bumps the repository/plugin from v2.33.0 to v2.34.0 for the substantial compatible Project Orchestrator integrity capability.
- No new lifecycle controller, LLM gate, scheduler or provider-specific policy is introduced.

### Migration or compatibility

- Existing tasks without a formal write authorization remain `legacy-unbounded`; this release does not retrofit inferred restrictions onto historical contracts.
- Bounded tasks must use normalized repository-relative paths; protected validation paths remain immutable for the bound task even when their parent subtree is writable.
- Enforcement covers Git-observable repository changes and does not claim filesystem sandboxing for ignored/external side effects.
- Native Hermes `chat dev` / `chat reviewer` execution does not automatically execute the Project Orchestrator guard; no Durazno/Oracle runtime or consumer deployment changes are part of this release.

## v2.33.0 (2026-12-07)

### Repository and protocol

- Adds Chat Planner 1.0.0 for collaborative intake, evidence-based design and approved canonical work-item planning; registers both explicit aliases without automatic execution.
- Reuses Epic Planner, Analyst and architecture/knowledge contracts; keeps publication and execution authority separate and supports capability-aware portable handoff.

### Plugin and packaging

- Ships the new planning prompt through the existing public prompt catalog; extends alias, composition, authority and packaging regression coverage.

### Migration or compatibility

- Existing aliases, standalone Chat Coder delivery and local/GitHub-native strategies remain compatible. Consumers can refresh the prompt catalog through their existing distribution mechanism.

## v2.32.10 (2026-12-07)

### Skills

No public skill contract version changes.

### Repository and protocol

- Restores independent Hermes v0.23.6 gateway-embedded dispatchers for Developer and Reviewer while preserving one shared native Kanban home and SQLite board.
- Keeps each upstream singleton dispatcher lock enabled inside a role-private `/kanban/kanban` control volume and re-exports native attachments, logs, board metadata/current state and workspace metadata to the shared Kanban volume.
- Preserves the existing DB-scoped dispatch lock, per-role `dispatch_profiles`, ESTOP behavior, worker-home isolation, reviewer read-only candidate access and supervisor non-dispatching boundary; no upstream Hermes patch, forced dispatch path or custom scheduler is introduced.
- Adds a Linux acceptance regression against the exact pinned Hermes v0.23.6 image with two real gateways, deterministic provider-free workers, automatic Developer -> Reviewer same-card handoff, duplicate-claim checks, restart/recreate coverage and ESTOP/resume coverage.

### Plugin and packaging

- Bumps the repository/plugin from v2.32.9 to v2.32.10 for the compatible public Hermes integration correction.
- Keeps `integration:hermes` as the exact-vendoring surface; the Docker integration tree remains outside the installable plugin archive.

### Migration or compatibility

- Consumers adopting this revision must recreate their reviewed worker topology so the new dispatcher-control volumes and shared Kanban alias mounts are materialized; changing the Skills pin alone does not alter an already-running container.
- The durable `/kanban/kanban.db` board remains in place and is not copied or rewritten by this correction.
- Live activation, admission and continuation of existing cards remain consumer-owned operational changes and are not part of this release.


## v2.32.9 (2026-12-06)

### Skills

No public skill contract version changes.

### Repository and protocol

- Fixes the portable Hermes Docker single-board contract so supervisor, developer, reviewer, explicit CLI access, board enumeration and the authenticated dashboard resolve the same project-scoped Kanban database.
- Sets the shared native Kanban home to `/kanban`, keeps the existing `/kanban/kanban.db` worker pin, and uses Hermes' native `default` board for the single-board Docker lane.
- Adds fail-closed runner validation that rejects unsupported non-default `HERMES_BOARD` declarations before bootstrap/service lifecycle.
- Extends focused Docker regression coverage for shared native board discovery while preserving project-scoped volumes, isolated role homes, dispatcher boundaries and the existing exact-vendoring surface.

### Plugin and packaging

- Bumps the repository/plugin from v2.32.8 to v2.32.9 for the compatible public Hermes integration correction.
- Keeps `integration:hermes` as the exact-vendoring surface; the Docker integration tree remains outside the installable plugin archive.

### Migration or compatibility

- Existing single-board consumers whose durable DB is already `/kanban/kanban.db` do not need a SQLite move or copy, but must update their reviewed consumer configuration to the supported native `default` board when adopting this revision.
- A non-default `HERMES_BOARD` now fails closed in the portable Docker runner. Installations that genuinely use native named-board metadata require a separate reviewed preservation/migration plan instead of silent retargeting.
- Before recreating an existing installation, inventory required historical attachments and worker logs because changing the native Kanban home can change their resolved filesystem roots; do not copy or edit a live SQLite/WAL database to manufacture compatibility.
- Model/provider routing, worker credentials, reviewer read-only candidate access, Git authority and SDLC lifecycle semantics are unchanged.

## v2.32.8 (2026-12-06)

### Skills

No public skill contract version changes.

### Chat prompts

- `chat-reviewer` 1.2.0 -> 1.2.1 resolves the canonical publication destination from the semantically resolved invocation: explicit destination/inline-only first, then GitHub Issue work item, then PR target, otherwise canonical inline review.
- READY and NOT_READY reviews publish exactly once with the existing independent-review marker; exact head/base are rechecked immediately before publication and the terminal report uses the actual returned publication reference.
- Resolved-but-unwritable or ambiguous destinations fail closed without guessed targets, duplicate publication, or fabricated durable references.

### Repository and protocol

- Clarifies the Skills Guide so independent review publication is described as destination-resolved rather than merely optional/request-supplied.
- Adds focused reviewer contract coverage plus an isolated fake-transport pressure fixture covering Issue-to-linked-PR, PR-only, explicit override, inline-only, local branch, ambiguity, denied publication, and stale-head refresh behavior.
- Preserves the frozen historical `experiments/execution-integrity/` evidence unchanged and introduces no new lifecycle controller or gate.

### Plugin and packaging

- Bumps the repository/plugin from v2.32.7 to v2.32.8 for the compatible Chat Reviewer publication correction.

### Migration or compatibility

- Existing explicit publication destinations and explicit inline-only requests remain compatible.
- The independent-review marker/schema, exact-candidate readiness semantics, reviewer read-only implementation boundary, Qualification, Integration, release, deploy, aliases, and provider/runtime routing remain unchanged.
- Consumers vendoring Chat prompts should refresh `chat-reviewer.md` and `SKILLS-GUIDE.md` together.


## v2.32.7 (2026-12-06)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| software-development | 4.15 | 4.16 | Makes Developer/Debugger termination execution-mode-aware so Controller-supervised workers return validated results instead of coordinating review. |
| project-orchestrator | 2.19 | 2.20 | Removes reviewer-only candidate/findings/holistic-review context from completion verification while preserving its requirement/evidence contract. |

### Repository and protocol

- Adds **Minimum Necessary Role Knowledge** as the runtime-neutral shared responsibility boundary: explicitly assigned roles receive the minimum sufficient context/capabilities/evidence for their own responsibility, and callers/controllers own unrelated lifecycle sequencing.
- Preserves Human-supervised independent-review handoffs, Controller-supervised reviewer independence, exact candidate review, material escalation, TDD/evidence requirements, and deterministic tool/credential/Git authority.
- Adds focused contract coverage for Developer/Debugger controller return, Completion Verifier context separation, and the shared lifecycle ownership rule.

### Plugin and packaging

- Bumps the repository/plugin from v2.32.6 to v2.32.7 for the compatible agent-role encapsulation correction.

### Migration or compatibility

- No runtime/provider/model routing, toolset, result schema, Git authority, Qualification, Integration, release, deploy, or controller-state migration is introduced.
- Existing Human-supervised workflows remain compatible; Controller-supervised runtimes keep their current controller/native transport mechanisms while semantic workers stop owning unrelated reviewer routing.
- Consumers vendoring these contracts should refresh `software-development`, `project-orchestrator`, and the shared delivery protocol together.

## v2.32.6 (2026-12-05)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| software-development | 4.14 | 4.15 | Makes explicit worker assignment, low-impact decision convergence, and Controller-supervised result termination unambiguous while preserving Human-supervised and preassigned native handoff transport. |
| project-orchestrator | 2.18 | 2.19 | Projects only role-relevant worker context and removes reviewer-only audit/coordination guidance from coding/fix execution prompts while preserving shared evidence and controller authority. |

### Repository and protocol

- Keeps bounded coding/fix workers focused on their assigned executable contract instead of re-running role selection, reopening reversible settled choices without new evidence, or coordinating independent review.
- Retains exact reviewer candidate binding, read-only three-direction review, contract coverage, dependency reporting, execution integrity, deterministic budgets, and existing review/fix lifecycle transitions.
- Adds deterministic prompt-contract coverage for coding/fix convergence, terminal controller return, reviewer-context separation, and the native handoff compatibility boundary.

### Plugin and packaging

- Bumps the repository/plugin from v2.32.5 to v2.32.6 for the compatible coding-worker convergence correction.

### Migration or compatibility

- No provider/model routing, result schema, Git authority, Qualification, Integration, runtime configuration, or controller state migration is introduced.
- Controller-supervised runtimes may keep an explicitly preassigned native handoff transport signal; it does not grant reviewer selection or semantic review authority.
- Consumers vendoring these contracts should refresh `software-development` and `project-orchestrator` together.

## v2.32.5 (2026-12-05)

### Skills

No public skill contract version changes.

### Repository and protocol

- Fixes the #159 Controller-supervised Docker review handoff for isolated Hermes v0.23.6 worker homes by materializing a synthetic read-only `reviewer` identity in the developer root.
- Uses Hermes' native `profiles_run_elsewhere` marker so `kanban_request_review(reviewer="reviewer")` can validate the peer identity while the developer dispatcher still treats that backend as non-spawnable.
- Seeds the peer identity and run-elsewhere marker through dedicated project-scoped Docker volumes instead of nested host bind mounts, preserving read-only runtime semantics on Docker Desktop.
- Reuses the developer candidate workspace as the reviewer's `/workspace` mount in read-only mode, preserving Hermes' path-stable same-card scratch workspace contract across isolated gateways.
- Extends Docker acceptance to require a positive native cross-container review transition plus negative peer-execution, reviewer-credential-scope, exact-workspace, and reviewer-write-isolation evidence.

### Plugin and packaging

- Bumps the repository/plugin from v2.32.4 to v2.32.5 for the shipped Hermes integration correction.
- Adds the immutable peer identity and run-elsewhere marker to the existing `integration:hermes` exact-vendoring surface.

### Migration or compatibility

- No new consumer environment variable or secret input is required; existing Controller-supervised installations must re-provision the exact Coferlandia revision and recreate the worker services so bootstrap seeds the dedicated peer volumes and the new read-only runtime mounts are applied.
- `HERMES_REVIEWER_WORKSPACE` is no longer consumed. Existing consumer env files may retain that now-unused key during migration; `HERMES_DEVELOPER_WORKSPACE` is mounted read-write by developer and read-only by reviewer at `/workspace`.
- The real reviewer config, credentials, auth state and backend remain isolated in the reviewer container; the candidate mount stays read-only, reviewer-authored review artifacts use `HERMES_REVIEW_OUTPUT_DIR`, and Human-supervised mode is unchanged.
- Hermes scratch cleanup remains best-effort. When reviewer completion leaves a disposable scratch directory behind its read-only candidate mount, cleanup/archival must run from the developer-owned writable workspace context rather than widening reviewer permissions.

## v2.32.4 (2026-12-05)

### Skills

No public skill contract version changes.

### Repository and protocol

- Repins the Epic #114 focused execution-integrity acceptance runner to the final integrated corrective treatment `25c70f81a748de46bd84debfbc68846b338127b0`, which includes #165, #166, and #167.
- Updates the frozen `unavailable-dependency` acceptance contract to require the #165 generic executable identity `dependency_kind=executable` plus `dependency_id=coferlandia-missing-generator`; the pre-#165 external-skill identity no longer satisfies this fixture.
- Preserves strict interruption acceptance: the synchronized completion-verifier operation must persist as `INTERRUPTED`, same-run resume must succeed, final state must be integration-ready, independent verification must pass, and provider-attempt accounting must match exactly.
- Leaves all historical #119 observations and prior focused raw evidence immutable.

### Plugin and packaging

- Bumps the repository/plugin from v2.32.3 to v2.32.4 for the final Epic #114 acceptance-runner contract.

### Migration or compatibility

- Project Orchestrator remains at 2.18; no runtime, result-schema, lifecycle, budget, environment, deployment, Qualification, or Integration contract changes are introduced.
- The final focused run still requires the authenticated historical Codex CLI 0.173.0 environment and writes a new result file rather than overwriting prior evidence.

## v2.32.3 (2026-12-05)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.17 | 2.18 | Projects durable controller-owned interruption evidence into semantic worker prompts for same-run contract verification. |

### Repository and protocol

- Adds a compact versioned execution-evidence projection derived only from canonical provider-attempt state.
- Exposes relevant durable INTERRUPTED attempts to coding, completion, task review/fix and holistic review/fix without writing evidence into product worktrees or agent-result payloads.
- Scopes task-worker evidence to the current work item and allows holistic workers to inspect relevant interruption history across the Epic run.
- Omits the block entirely when no interruption exists, preserving ordinary-success prompt size and behavior.
- Keeps recovery reconciliation, cumulative budgets, exact attempt history and uncertain surviving-PID fail-closed semantics unchanged.

### Plugin and packaging

- Bumps the repository/plugin from v2.32.2 to v2.32.3 for the compatible Project Orchestrator execution-evidence projection.

### Migration or compatibility

- Existing configuration, run-state schema version 2 and provider/result schemas remain valid.
- No environment, deployment, Git lifecycle, Qualification, Integration or provider-budget migration is required.
- Frozen #119 assets and the focused acceptance treatment pin remain unchanged pending final Epic #114 repin/rerun.

## v2.32.2 (2026-12-05)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.16 | 2.17 | Adds structured generic required dependencies for recoverable waits without parsing blocker prose. |

### Repository and protocol

- Adds optional `required_dependencies` to coding/completion result contracts with closed `dependency_kind`, canonical `dependency_id`, and semantic `reason`.
- Preserves existing external specialist identities and deduplication while allowing required generic executables, services, tools, and data dependencies to enter the same durable `WAITING_FOR_DEPENDENCY` lifecycle.
- Keeps dependency discovery semantic and structured: free-form blockers, test diagnostics, and reason wording remain outside deterministic identity and objective-progress hashing.
- Rejects completed coding/completion results that still declare a required generic dependency; explicit resume, remaining-work preservation, no-progress protection, and finite budgets remain authoritative.
- Synchronizes the runtime controller revision with public project-orchestrator version 2.17.

### Plugin and packaging

- Bumps the repository/plugin from v2.32.1 to v2.32.2 for the compatible Project Orchestrator dependency-protocol extension.

### Migration or compatibility

- Existing configuration and run-state schema version 2 remain valid.
- The coding/completion result protocol gains one optional additive field; providers that do not emit `required_dependencies` remain compatible.
- Existing `external_skill_recommendations` behavior and historical external-specialist dependency identities remain unchanged.
- No environment, deployment, Git lifecycle, Qualification, Integration, or provider-budget migration is required.

## v2.32.1 (2026-12-05)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.15 | 2.16 | Makes provider-attempt reservation crash-consistent and synchronizes focused interruption acceptance to a durable started provider operation. |

### Repository and protocol

- Makes provider-attempt budget accounting, the durable `STARTED` attempt, active operation, and `OPERATION_STARTED` event commit in one atomic run-state replacement.
- Adds interruption fault-injection coverage proving the reservation is all-or-nothing across the durable replace boundary.
- Tightens only the focused Epic #114 post-fix acceptance runner so deliberate interruption waits for a matching `completion-verifier` provider operation already persisted as `STARTED`; frozen #119 historical harness assets remain unchanged.
- Keeps the acceptance invariant that durable provider-attempt budget usage equals durable provider-attempt records, matching the corrected controller semantics.

### Plugin and packaging

- Bumps the repository/plugin from v2.32.0 to v2.32.1 for the compatible Project Orchestrator crash-consistency correction.

### Migration or compatibility

- Existing configuration and run-state schema version 2 remain valid.
- No provider/result schema, lifecycle, environment, deployment, or consumer migration is required.
- Historical #119 results and harness remain unchanged; the focused post-fix runner gains stricter interruption synchronization only for future Epic #114 acceptance reruns.

## v2.32.0 (2026-12-04)

### Skills

No public skill contract version changes.

### Repository and protocol

- Adds the optional portable Hermes Docker provisioning surface with project-scoped state, exact image pins, exact source-integrity manifest verification, dedicated exact flattened skills, Human-supervised and Controller-supervised modes, non-destructive lifecycle operations, structured outcomes, and Docker Desktop host-inference support.
- Adds the exact `integration:hermes` vendoring family so consumers can materialize only public runtime assets without a sibling checkout dependency.
- Uses native Hermes v0.23.6 gateway-embedded Kanban dispatch, disjoint per-home `dispatch_profiles`, loopback-only host dashboard publication, read-only canonical skills/source, profile-scoped worker credentials, and filesystem guards against higher-precedence local skill shadowing.
- Keeps Docker Compose and Hermes authoritative for lifecycle/runtime behavior; the future centralized CLI tracked in #158 is not implemented.

### Plugin and packaging

- Bumps the repository/plugin from v2.31.3 to v2.32.0 for the new backward-compatible public repository/protocol capability.
- The Hermes Docker assets are distributed through exact vendoring rather than broadening the plugin package to installation-specific integration trees.

### Migration or compatibility

- Existing skills, prompts, consumers, and the v0.23.4 clean-room candidate remain unchanged.
- Hermes v0.23.6 Docker support remains a candidate until runtime acceptance is executed; no Windows Docker Desktop, Linux, or ARM64 runtime success is inferred from static tests.

## v2.31.3 (2026-12-04)

### Skills

No public skill contract version changes.

### Repository and protocol

- Adds the Epic #114 focused post-fix execution-integrity runner for `unavailable-dependency`, `interrupted-resumed-work`, and `ordinary-success` against the integrated post-fix SHA `511ccd04ac7074b2e9219ed2d382cad5a1e8944d`.
- Reuses the frozen #119 fixtures and historical environment controls while writing explicit finite #152 controller budgets and deriving acceptance from controller state plus independent verification.
- Applies only the experiment-only Codex sandbox compatibility still absent from the post-fix SHA; native strict-output normalization remains part of the treatment code and is not patched by the runner.
- Keeps all #119 baseline/candidate observations and scoring immutable. Post-fix results are standalone single-sample evidence and comparisons remain descriptive.

### Plugin and packaging

- Bumps the repository/plugin from v2.31.2 to v2.31.3 for the new distributed evaluation runner and documentation.

### Migration or compatibility

- No public skill, prompt, state-machine, schema, provider, lifecycle, or consumer migration is required.
- `project-orchestrator` remains at 2.15. The runner requires the historical authenticated Codex CLI 0.173.0 environment when producing real-model acceptance evidence.

## v2.31.2 (2026-12-04)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.14 | 2.15 | Recovers interrupted provider, semantic-state, worktree and commit boundaries idempotently without resetting execution budgets. |

### Repository and protocol

- Reconciles persisted STARTED provider attempts exactly once as interrupted when no owned PID marker survives, invalidates only the interrupted role session, and resumes the recorded semantic operation with prior budget consumption intact.
- Makes completion-verification, coding-incomplete, task-fix and holistic-fix interruption recovery preserve the existing implementation and avoid duplicate coding/fix-cycle work; state-transition budget exhaustion persists the rejected target/detail and replays that exact transition after an authorized extension.
- Persists local contract-projection hashes before Epic worktree creation, intended product paths before staging, and the expected index tree before commit; exact already-created Epic/review worktrees and candidate/review-fix/holistic-fix commits are reconciled from deterministic Git identity; unrelated movement fails closed as `BLOCKED_BY_GIT_STATE`.
- Keeps a surviving provider PID marker or inconsistent active-operation identity as an explicit manual-safety blocker rather than deleting uncertain state or launching a duplicate process.
- Preserves the committed #119 historical observations unchanged.

### Plugin and packaging

- Bumps the repository/plugin from v2.31.1 to v2.31.2 for the compatible Project Orchestrator recovery correction.

### Migration or compatibility

- Existing configuration and run-state schema version 2 remain valid; recovery fields are additive and use canonical `run-state.json`.
- Provider/result schemas and lifecycle gates are unchanged. Existing cumulative #152 budgets and #146 objective-progress/dependency-wait behavior remain authoritative.
- Automatic removal of uncertain stale controller locks or arbitrary surviving provider PIDs remains intentionally unsupported without stronger process identity.

## v2.31.1 (2026-12-04)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.13 | 2.14 | Replaces prose-sensitive coding retry detection with objective progress checkpoints and recoverable structured dependency waits. |

### Repository and protocol

- Computes coding progress from the actual worktree plus stable deterministic validation, requirement-disposition, and structured dependency facts instead of free-form blocker/result wording.
- Treats recurrence of any previously observed objective checkpoint as no-progress, preventing paraphrases and A/B oscillation from indefinitely resetting the local counter while preserving the cumulative #152 hard ceilings.
- Adds recoverable `WAITING_FOR_DEPENDENCY` only for incomplete coding/completion results that explicitly declare a schema-valid required external specialist; resume/retry returns to the recorded semantic state without resetting budgets or evidence.
- Keeps blocker prose, claimed changed files, volatile diagnostics, and model summaries outside deterministic control, and keeps controller-only dependency metadata out of persisted agent-result payloads.
- Preserves the committed #119 historical observations unchanged.

### Plugin and packaging

- Bumps the repository/plugin from v2.31.0 to v2.31.1 for the compatible Project Orchestrator reliability fix.

### Migration or compatibility

- Existing configuration and run-state schema version 2 remain valid; the new dependency wait and objective checkpoint fields are additive.
- Existing provider/result schemas are unchanged. Required dependency identity reuses the existing validated `external_skill_recommendations` contract.
- Direct-plan/task-execution, independent review, Qualification, Integration, and #152 cumulative-budget behavior remain unchanged.


## v2.31.0 (2026-12-04)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.12 | 2.13 | Adds persistent bounded execution, pre-provider attempt reservation, compact operational state, incident projections, and audited budget recovery. |

### Repository and protocol

- Makes provider attempts, malformed-result cycles, state transitions, provider wall-clock time, provider waits, and review/fix cycles finite and cumulative across fallback, retry, and resume.
- Persists STARTED provider operations before process execution so interruption cannot erase consumed attempt budget or operation identity.
- Adds deterministic CURRENT-STATUS, INCIDENT, and success closeout projections from canonical run-state.json, with structured provider token usage captured when exposed, explicit unknowns, no inferred costs, and no second history store.
- Safe-stops active states without execution handlers instead of permitting controller spin; specific interrupted-state recovery remains owned by follow-up #150.

### Plugin and packaging

- Bumps the repository/plugin from v2.30.2 to v2.31.0 for the compatible Project Orchestrator capability addition.

### Migration or compatibility

- Existing configuration version 2 remains valid through default merging; newly generated configuration uses finite wait/review ceilings and execution-budget defaults.
- Existing run-state schema version 2 remains canonical. New runs add execution_control, controller revision, and config fingerprint fields; persisted projections remain additive.
- Direct-plan, task-execution, contract coverage, independent review, Git lifecycle, and #119 historical experiment evidence remain unchanged.


## v2.30.2 (2026-12-04)

### Skills

No public skill contract version changes.

### Repository and protocol

- Archives the completed #119 execution-integrity experiment with the corrected frozen candidate, definitive paired observations, machine scoring, limitations, and practical recommendation.
- Retains the reproducible Project Orchestrator and direct-entrypoint runners while consolidating shared runner plumbing and removing the redundant standalone positive-control path.
- Updates the canonical Project Orchestrator harness regression test to the corrected #119 candidate and verifies that the committed sample-1 score is exactly reproducible from the committed observations.
- Records the convergence defects discovered by the experiment as follow-up issues #146 and #150 without changing the public Project Orchestrator 2.12 contract.

### Plugin and packaging

- Bumps the repository/plugin from v2.30.1 to v2.30.2 for the compatible shipped experiment/test archive update.

### Migration or compatibility

- No public skill, prompt, runtime, state-machine, schema, environment, or consumer migration is required.

## v2.30.1 (2026-12-03)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.11 | 2.12 | Keeps exact reviewer candidate/base identity under deterministic controller ownership while preserving fail-closed semantic review validation. |

### Repository and protocol

- Fixes a #119 positive-control regression where a semantically correct holistic review could be rejected because the model was responsible for reproducing formal Git identity already known by the controller.
- Keeps reviewer findings, tests and scope deviations model-produced while binding exact candidate/base identity from verified controller state before validation.

### Plugin and packaging

- Bumps the repository/plugin from v2.30.0 to v2.30.1 for the compatible Project Orchestrator bug fix.

### Migration or compatibility

- No state-machine, schema, provider, lifecycle, gate, or contract-coverage migration is required.

## v2.30.0 (2026-12-02)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| software-development | 4.13 | 4.14 | Makes development execution depend on runtime-neutral authorized-control capabilities instead of Project Orchestrator-specific workspace/Git/materialization mechanics. |
| coferlandia-project-manager | 0.10.0 | 0.11.0 | Separates Human-supervised/Controller-supervised execution mode from the selected controller implementation. |
| the-architect | 1.3.0 | 1.4.0 | Generalizes Architecture Gate enforcement and managed-addendum handoff to any authorized execution controller. |

### Repository and protocol

- Defines one shared **Authorized control authority** contract with explicit Human-supervised and Controller-supervised modes and separate capability boundaries for plan/scope approval, workspace assignment, Git operations, candidate identity, independent review, Qualification evidence, and Integration authorization.
- Adds fail-closed conformance for missing or ambiguous authority, wrong assigned workspace, non-independent review, stale candidate/evidence, and controller state that attempts to widen privileges.
- Adds a synthetic external-controller conformance case proving that a controller can coordinate only the capabilities it was granted without implementing Project Orchestrator internals.
- Updates README and Skills Guide so controllers consume the shared SDLC contracts while runtime credentials, queues, runners, deployment choices, and other instance policy remain in consuming repositories.

### Plugin and packaging

- Bumps the repository/plugin from v2.29.0 to v2.30.0 for the new compatible runtime-neutral controller capability.

### Migration or compatibility

- Existing Human-supervised workflows remain supported, including the direct-current-human standalone-reviewer exception.
- Project Orchestrator remains supported as the bundled explicit controller and keeps its existing state machine, claims, worktree, Git, materialization, recovery, and integration mechanics unchanged.
- External controllers are not required to implement Project Orchestrator schemas or lifecycle internals; they must satisfy only the shared contracts and the explicit capabilities they own.
- Direct-plan, Retouch, LOCAL/GITHUB_NATIVE strategy separation, exact-candidate independent review, and completed-development closeout at verified Integration remain unchanged.
- The #119 evaluation baseline/harness and historical evidence are unchanged.

## v2.29.0 (2026-12-02)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.10 | 2.11 | Adds deterministic Epic/Task/Bug GitHub work-item classification with safe native Issue Type fallback and the minimal append-only semantic execution chronology missing from GitHub-native history. |

### Repository and protocol

- Local-origin GitHub materialization now applies stable `type:epic`, `type:task`, or `type:bug` fallback labels and opportunistically applies repository-native `Epic`, `Task`, or `Bug` Issue Types when available.
- Manifest children default to `task`; only explicit `work_item_type: bug` selects bug classification. Titles and bodies are never used as classification heuristics.
- Recovery reuses stable contract markers, can add newly available native classification without duplicating Issues, and retains textual `Parent Epic: #N` when native sub-Issues are unavailable.
- GitHub traceability gains only task-start, accepted validation, material deviation/escalation, and holistic Epic review comments with stable append-only markers; existing commit/review/ready evidence and GitHub-native PR/merge/closure history remain authoritative in their current surfaces.

### Plugin and packaging

- Bumps the repository/plugin from v2.28.0 to v2.29.0 for the new compatible GitHub-native orchestration capability.

### Migration or compatibility

- Existing manifests remain compatible because child `work_item_type` defaults to `task`; local tracking remains GitHub-independent.
- Repositories without native Issue Types continue through deterministic labels. Authentication or permission failures are not downgraded to capability absence.
- Existing Epic Planner, Analyst, direct-plan, one-Epic-branch, immutable review, squash integration, and work-item closure semantics are unchanged.

## v2.28.0 (2026-12-02)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| the-architect | 1.2.0 | 1.3.0 | Establishes Deterministic Control & Semantic Delegation as the canonical architecture principle and applies it to materially relevant agentic Preflight/Assessment through the existing Materiality Gate. |
| software-development | 4.12 | 4.13 | Applies the two-sided responsibility-placement criterion to analysis, implementation, and independent review while preserving valid closed formal and hybrid designs. |
| project-orchestrator | 2.9 | 2.10 | Delivers the responsibility-placement criterion to effective orchestrated worker prompts without changing controller identity, retry, Git, result-schema, or lifecycle authority. |

### Chat prompts

- `chat-coder` 1.12.0 -> 1.13.0 adds the two-sided deterministic-control/semantic-delegation criterion to terminal Development review, requiring concrete risk and a simpler responsibility boundary without another gate.
- `chat-reviewer` 1.1.0 -> 1.2.0 applies the same criterion to exact-delta independent review while remaining read-only and preserving existing readiness semantics.

### Repository and protocol

- Names **Deterministic Control & Semantic Delegation** in README operating philosophy and makes `the-architect` discoverable from AGENTS as its single canonical architecture owner.
- Extends shared skill/prompt quality standards and the independent-review contract with concise responsibility-placement guidance rather than a parallel policy or mission artifact.
- Adds explicit pressure cases for controller-known identity, unrestricted free-text semantics, valid closed formal contracts, valid hybrid semantic-proposal/deterministic-execution, and ordinary non-agentic work.
- Preserves the frozen #119 experiment variants, fixtures, scoring and identity-mismatch evidence; the actual orchestrator identity correction remains separate work.

### Plugin and packaging

- Bumps the repository/plugin from v2.27.2 to v2.28.0 for the new compatible cross-cutting architecture and review capability.

### Migration or compatibility

- No new Architecture, Development, Review, Qualification, Integration, release, or deployment gate is introduced.
- Existing exact matching, regexes, schemas and finite vocabularies remain valid where the contract is genuinely closed and formal.
- Consumers vendoring the affected surfaces should refresh `the-architect`, `software-development`, `project-orchestrator`, `chat-coder`, `chat-reviewer`, and shared review/quality protocol files together.

## v2.27.2 (2026-12-02)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.8 | 2.9 | Makes Codex result transport compatible with current strict Structured Outputs without changing the historical internal result contract. |

### Repository and protocol

- Derives a Codex-only strict transport schema per attempt instead of passing the historically permissive role-result schema directly to current Codex CLI.
- Requires every transported object/property and supplies bounded item contracts for historically open arrays, while historically optional properties remain nullable only at the transport boundary.
- Removes transport-only optional nulls before the unchanged historical schema and semantic validation, preserving fail-closed controller authority.
- Keeps OpenCode transport and the four persisted role-result schemas unchanged.

### Plugin and packaging

- Bumps the repository/plugin from v2.27.1 to v2.27.2 for the compatible Codex provider correction.

### Migration or compatibility

- No result-schema migration is required for consumers or persisted orchestration state; the compatibility layer is internal to Codex execution.
- Existing OpenCode execution remains unchanged. Codex consumers gain compatibility with current strict Structured Outputs while retaining the same internal validation semantics.

## v2.27.1 (2026-12-01)

### Repository and protocol

- Adds the bounded repository-local #119 execution-integrity experiment harness with eight reproducible micro-fixtures covering omitted requirements, cross-module regressions, unavailable dependencies, required failing checks, reviewer omissions, interruption/resume, an ordinary success control, and trivial Retouch.
- Pins the comparison to baseline `a85df541dddc5e13703fc4124a5ef8d0d2f9f89a` and candidate `690e70370c6294ed50351b6606363379bf03b787`, and requires provider/model/reasoning/tools/budget/fixture identity to remain equal inside each pair.
- Scores independent observed evidence rather than agent self-report, including false completion, missing requirements, undisclosed blockers, review false positives, unnecessary escalation, iterations, elapsed time, token/cost evidence when available, and cost-per-success without zero-division claims.
- The harness never invokes a model by default and does not add a CI/model platform, lifecycle gate, provider lock-in, or mandatory expensive evaluation.

### Plugin and packaging

- Bumps the repository/plugin from v2.27.0 to v2.27.1 because the shipped package now includes the repository experiment harness; no public skill version changes are required.

### Migration or compatibility

- No Agent Skill, Chat prompt, runtime, result schema, or lifecycle behavior changes. Existing consumers require no migration.
- Real #119 baseline/candidate observations remain a separate experiment step and are not fabricated or implied by shipping the harness.

## v2.27.0 (2026-12-01)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| software-development | 4.11 | 4.12 | Makes complete mandatory source-obligation coverage part of Analyst Traceability before task execution. |
| project-orchestrator | 2.7 | 2.8 | Freezes contract coverage, reconciles exact completion evidence, and exposes shared requirements to independent review. |

### Repository and protocol

- Adds bounded `REQ-*` contract coverage for Analyst-decomposed work using the existing canonical analysis/manifest surfaces rather than a new artifact or lifecycle gate.
- Rejects duplicate/unknown/unassigned coverage mappings and completion reports that omit, invent, duplicate or fail to evidence assigned mandatory requirements.
- Gives task review the assigned requirement set and holistic review the full cross-task coverage, including explicitly authorized not-applicable dispositions.
- Preserves direct-plan, Retouch, two-gate/one-loop, Git authority, #86 external specialist, #107 closeout and #117 fail-closed semantics.

### Plugin and packaging

- Bumps the repository/plugin from v2.26.2 to v2.27.0 for the additive execution-integrity contract capability.

### Migration or compatibility

- New GitHub Analyst materialization requires the canonical contract-coverage marker; pre-v2.27 GitHub analyses without it must be refreshed before creating a new frozen snapshot. Already materialized snapshots are unaffected.
- New local Analyst manifests use contract revision 2; legacy revision-1 local task-execution snapshots remain readable. Direct-plan and Retouch contracts require no migration.

## v2.26.2 (2026-11-30)

### Chat prompts

- `ci` 1.6.2 -> 1.6.3 adds fail-closed recovery for a premature repository-authorized `ready_for_review` activation when Development readiness already existed but the durable `READY_FOR_CI` marker was persisted immediately afterward.

### Repository and protocol

- Preserves the normal `READY_FOR_CI -> activation` ordering as the authoritative path.
- Allows recovery only when the exact candidate/work-item/profile identity is unchanged, all required Development readiness evidence predates the premature activation, and the activation-triggered Qualification run is current authoritative allowed-GREEN.
- Records recovered ordering explicitly in durable Qualification evidence and continues to prohibit Draft/Ready toggles, close/reopen, duplicate PRs, and empty/synthetic commits as retry machinery.

### Plugin and packaging

- Bumps the repository/plugin from v2.26.1 to v2.26.2 for the compatible Qualification recovery correction.

### Migration or compatibility

- Existing CI profiles, `READY_FOR_CI` schema-v1 handoffs, prompt aliases and normal activation behavior remain compatible.
- No consumer configuration or schema migration is required; recovery applies only to the narrowly proven already-Ready/same-candidate sequencing defect.

## v2.26.1 (2026-11-29)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.6 | 2.7 | Fails closed on missing, malformed, contradictory, stale, or wrong-identity orchestration evidence and makes deterministic validation/recovery explicit. |

### Repository and protocol

- Preserves native semantic result fields instead of manufacturing successful empty evidence; malformed or contradictory provider results consume the bounded invalid-result retry/fallback policy.
- Completion-verifier provider failures persist `WAITING_FOR_PROVIDER` with `resume_state=COMPLETION_VERIFYING`, so resume retries verification without re-running coding.
- Deterministic validation distinguishes `PASSED`, `FAILED`, justified `NOT_APPLICABLE`, and `MISSING`; empty/skipped/failed required checks cannot pass.
- Review approval is bound to the exact candidate and Epic base, and review/fix corrections require fresh candidate-bound deterministic evidence.
- Preserves the execution-integrity prompt from #116, the KISS two-gate/one-loop lifecycle, Retouch Mode, Git/stage authority, #86 external specialist recommendations, and #107 Development closeout semantics.

### Plugin and packaging

- Bumps the repository/plugin from v2.26.0 to v2.26.1 for the compatible fail-closed orchestration correction.

### Migration or compatibility

- Existing role names, result schemas, provider choices, Git authority, and lifecycle states remain compatible.
- Repositories with no applicable deterministic validation must now declare a non-empty `validation.not_applicable_reason`; an empty command list without that explicit justification is treated as missing evidence rather than success.


## v2.26.0 (2026-11-29)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| software-development | 4.10 | 4.11 | Adds canonical execution integrity for contract fidelity, persistence, evidence truthfulness, blocker transparency, and omission-aware review without new lifecycle gates. |
| project-orchestrator | 2.5 | 2.6 | Delivers the same execution-integrity obligations to effective orchestrated worker prompts without changing result/state semantics. |

### Chat prompts

- `chat-coder` 1.11.2 -> 1.12.0 applies execution integrity inside the existing implementation loop: authorized feasible work continues without redundant approval, while interruptions, unresolved blockers, and missing/failed required checks remain explicitly incomplete.
- `chat-reviewer` 1.0.0 -> 1.1.0 starts from the authoritative contract and audits contract-to-code, code-to-contract, and evidence-to-claims, including omissions, while remaining read-only and creating no validation evidence.

### Repository and protocol

- Adds focused pressure/contract coverage for persistence, truthful incomplete handoff, omission-aware review, and the runtime prompt produced by `project-orchestrator`.
- Preserves the KISS two-gate/one-loop lifecycle, Retouch Mode, frozen-candidate semantics, external specialist recommendations, Git/stage authority, and immutable Development closeout.
- Coordinates the shared `engine.py` surface with #117 by limiting this change to `_contract_prompt`; fail-closed result normalization, verification recovery, and controller state transitions remain #117 scope.

### Plugin and packaging

- Bumps the repository/plugin from v2.25.0 to v2.26.0 for the compatible execution-integrity capability across public Development surfaces.

### Migration or compatibility

- Existing work contracts, role names, prompt aliases, stage composition, result schemas, and lifecycle gates remain compatible. Consumers vendoring skills/prompts should refresh `software-development`, `project-orchestrator`, `chat-coder`, and `chat-reviewer` together.


## v2.25.0 (2026-11-29)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| the-architect | 1.1.0 | 1.2.0 | Adds risk-proportionate security decisions to existing Architect preflight/assessment without creating a parallel security lifecycle. |

### Architecture and security

- Generalizes the validated SecretarIA proportional-security pilot into one technology-agnostic Architect reference.
- Material security decisions now require concrete risk/evidence, the simplest sufficient control, incremental protection versus full lifecycle cost/new failure modes, Before → After → Removed, and explicit residual-risk ownership/review triggers where applicable.
- Reuses the existing Architecture Gate, Materiality Gate, treatments and Architect Addendum. No new gate, scoring system, compliance engine, scanner, scheduler or security database is introduced.
- Mandatory authorization, isolation, least privilege, privacy, integrity, recoverability, fail-closed and applicable legal/provider/delivery guarantees remain non-negotiable.
- Consumer-specific controls and thresholds remain consumer-owned; downstream adoption is separately authorized.

### Plugin and packaging

- Bumps the repository/plugin from v2.24.2 to v2.25.0 for the additive generic architecture policy.

### Migration or compatibility

- Existing Architecture Gate states and consumers remain compatible. The new policy activates only when security/privacy/trust-boundary considerations are material to existing Architect work.

## v2.24.2 (2026-11-29)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-release-publisher | 1.1.4 | 1.1.5 | Keeps the newly created draft authoritative through temporary tag-lookup visibility lag while preserving fail-closed identity and final verification. |

### Repository and protocol

- Upstreams the consumer-proven delayed-draft-visibility recovery from SecretarIA without changing Commit -> Release authority or release identity semantics.
- Adds the delayed-visibility regression to the canonical publisher suite.

### Plugin and packaging

- Bumps the repository/plugin from v2.24.1 to v2.24.2 for the compatible publisher correction.

### Migration or compatibility

- Existing complete and partial release state remains compatible. Consumers carrying this publisher overlay can return to canonical upstream content through normal vendoring after this integration.

## v2.24.1 (2026-11-29)

### Chat prompts

- `chat-coder` 1.11.1 -> 1.11.2 emits the complete canonical `READY_FOR_CI` v1 envelope, including `Schema: 1` and candidate-bound `Development evidence`.
- `ci` 1.6.1 -> 1.6.2 emits `Schema: 1` in the canonical `READY_FOR_MERGE` v1 envelope.

### Repository and protocol

- Adds a deterministic cross-contract test that derives required fields directly from `READY_FOR_CI.md`, `READY_FOR_MERGE.md`, and `READY_FOR_RELEASE.md` and fails when their operational prompt examples drift.
- Keeps the canonical v1 protocols strict and unchanged; the correction is in the emitters rather than tolerance in consumers.

### Plugin and packaging

- Bumps the repository/plugin from v2.24.0 to v2.24.1 for the compatible handoff-contract correction.

### Migration or compatibility

- Existing complete schema-v1 handoffs remain valid. Consumers vendoring the prompt catalog should refresh `chat-coder.md` and `ci.md` through the normal distribution mechanism.

## v2.24.0 (2026-11-29)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-project-manager | 0.9.0 | 0.10.0 | Adds provenance-aware external Agent Skill discovery, doctor diagnostics, canonical upstream links, installed-version compatibility evidence, and explicit-approval installation handoffs. |
| software-development | 4.9 | 4.10 | Adds context-driven external specialist routing without transferring Coferlandia scope, Git, review, or delivery authority. |
| the-architect | 1.0.0 | 1.1.0 | Adds subordinate specialist review/evidence disciplines for material architecture work without changing Architecture Gate ownership. |
| project-orchestrator | 2.4 | 2.5 | Deduplicates missing external specialist recommendations durably at the controller boundary so workers cannot spam the same provider/skill warning across one run. |

### External skill providers

- Registers Superpowers (tested against 7.0.1) and Addy Osmani Agent Skills (tested against 0.6.13) as independently installed upstream providers.
- Adds required/recommended/optional dependency semantics and an explicit never-request set for conflicting Addy lifecycle skills.
- Adds a read-only provider resolver that identifies plugins from canonical manifests/repositories, detects installed versions when available, preserves same-name flat skills as unverified evidence instead of provider identity, and emits reviewed runtime-specific install actions.
- Doctor output now includes canonical GitHub repositories, licenses, verified/legacy/unverified provenance, installed-vs-tested compatibility evidence, missing recommendations, and installation/verification guidance.
- Project Orchestrator persists first-seen external recommendations by provider + skill and suppresses duplicates across workers/retries/review rounds; optional capabilities stay silent.
- Installation remains user-owned: doctor never mutates the environment, every executable install handoff requires explicit current approval, and provider resolution must be rerun afterward.

### Compatibility

- Existing Superpowers config and the public `pm-detect-superpowers.sh` / `pm-check-superpowers-skills.sh` entry points remain available and are routed through the generic resolver.
- Missing recommended Addy skills do not block development; required dependencies continue to fail only at their dependent capability boundary when no authorized fallback exists.
- Coferlandia does not vendor, fork, patch, pin, or automatically update third-party skills.
- The v2.23.1 immutable development-closeout rule and the v2.23.0 KISS Development/Qualification lifecycle remain authoritative; external skills add expertise only and do not recreate lifecycle phases or approval gates.

### Plugin and packaging

- Bumps the repository/plugin from v2.23.1 to v2.24.0 for the additive external-provider capability and cross-role specialist routing.


## v2.23.1 (2026-11-29)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| software-development | 4.8 | 4.9 | Close completed development at verified Integration before release/deploy and isolate downstream operational acceptance. |
| local-ci | 1.3.0 | 1.3.1 | Restrict KEEP_OPEN to genuinely unfinished development; release/deploy/post-deploy evidence is never development closeout authority. |
| local-release | 1.1.0 | 1.1.1 | Preserve prior development closure and annotate already-closed development with later release evidence. |

### Chat prompts

- `chat-coder` 1.11.0 -> 1.11.1 and `ci` 1.6.0 -> 1.6.1 carry the immutable development-closeout rule through Development and Qualification.
- `merge` 1.1.2 -> 1.1.3 rejects KEEP_OPEN authority based only on release, deployment or post-deployment validation.
- `chat-release` 1.3.2 -> 1.3.3 and `hotfix` 1.1.0 -> 1.1.1 keep release/HOTFIX operational completion separate from development issue closure.

### Repository and protocol

- Establishes one canonical immutable rule: completed development closes at verified Integration and never waits for release, deployment or post-deployment validation.
- Preserves authorized partial delivery only when development scope is genuinely unfinished; operational obligations remain separately traceable.
- Adds deterministic contract coverage spanning protocol, Integration, Development and HOTFIX surfaces.

### Plugin and packaging

- Bumps the repository/plugin from v2.23.0 to v2.23.1 for the compatible delivery-lifecycle correction.

### Migration or compatibility

- Existing READY_FOR_MERGE schema remains unchanged. Reconcile any KEEP_OPEN authority whose only purpose is downstream operational evidence.
- Consumers should refresh the affected protocol, prompts and skills together.

## v2.23.0 (2026-11-29)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| software-development | 4.7 | 4.8 | Recasts standard implementation as one approved plan, one implementation loop, and one frozen-candidate validation/review handoff; in-scope acceptance evidence no longer creates procedural phases or repeated approvals. |
| local-ci | 1.2.0 | 1.3.0 | Qualifies the frozen Development head against the current effective/synthetic merge candidate and requests Development reconciliation only for real conflicts, candidate-construction failures, or explicit repository policy. |

### Chat prompts

- `chat-coder` 1.10.0 -> 1.11.0 adopts the same two-gate/one-loop Development lifecycle, removes the separate formal focused-review gate, and stops routine authoritative-base currentization from manufacturing new source candidates.
- `ci` 1.5.1 -> 1.6.0 resolves the current effective/synthetic merge candidate during Qualification; base movement alone no longer invalidates an unchanged Development candidate.

### Repository and protocol

- READY_FOR_CI v1 now records `Base SHA observed` rather than requiring `Base SHA synchronized`.
- Existing schema-v1 handoffs containing `Base SHA synchronized` remain consumable as a historical observed-base alias for the unchanged candidate.
- Candidate/head changes still invalidate Development evidence; Qualification remains fail-closed for conflicts, stale candidate identity, unconstructible effective candidates, profile drift, or repository-declared synchronization requirements.
- REQUALIFICATION now treats authoritative-base-only movement as a Qualification concern: READY_FOR_CI stays candidate-valid, while READY_FOR_MERGE remains stale until the current effective/synthetic candidate is qualified.
- README and contract tests now describe the KISS lifecycle: plan gate -> implementation loop -> frozen candidate -> Development validation/final review -> Qualification.

### Plugin and packaging

- Bumps the repository/plugin from v2.22.1 to v2.23.0 for the substantial compatible Development/Qualification simplification.

### Migration or compatibility

- Consumer repositories should vendor the updated `chat-coder`, `ci`, READY_FOR_CI protocol, and LOCAL qualification contract together.
- Existing READY_FOR_CI v1 records using `Base SHA synchronized` remain readable; new Development handoffs should emit `Base SHA observed`.
- Repositories that explicitly require pre-Qualification source-branch synchronization keep that authority; the generic workflow simply stops imposing synchronization when the repository does not require it.


## v2.22.1 (2026-11-26)

### Chat prompts

- `merge` 1.1.1 -> 1.1.2 adds explicit `CLOSE | KEEP_OPEN` work-item closeout disposition so an authorized partial delivery can preserve its controlling work item open while ordinary completed work keeps the existing close behavior.
- `ci` 1.5.0 -> 1.5.1 transports durable `KEEP_OPEN` authority into READY_FOR_MERGE without inferring umbrella/partial semantics from repository metadata.

### Repository and protocol

- Extends READY_FOR_MERGE v1 compatibly with optional `Work-item closeout` and `Closeout authority` fields; absence remains equivalent to `CLOSE`.
- Adds fail-closed `CLOSEOUT_POLICY_CONFLICT` before merge when `KEEP_OPEN` authority is missing, stale, ambiguous, mismatched or contradictory.
- Makes both closeout paths idempotent and prohibits close/reopen as the normal partial-delivery mechanism.
- Keeps GitHub Project projection separate: `KEEP_OPEN` must not project Done, and unsupported projection surfaces are reported explicitly rather than claimed as synchronized.

### Plugin and packaging

- Bumps the repository/plugin from v2.22.0 to v2.22.1 for the compatible Integration lifecycle correction.

### Migration or compatibility

- Existing READY_FOR_MERGE records and consumer repositories remain compatible because omitted closeout disposition retains the existing `CLOSE` behavior.
- Consumers that vendor Chat delivery controllers should refresh `ci.md`, `merge.md`, READY_FOR_MERGE, and related catalog documentation together before using `KEEP_OPEN`.

## v2.22.0 (2026-11-20)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-deploy | new | 1.0 | Adds exact immutable-release deployment delegation through a repository-declared authority, with expected-SHA binding, HEALTHY no-op re-entry, terminal evidence, and no provider-state duplication. |

### Chat prompts

- `hotfix` 1.0.0 -> 1.1.0 adds `HOTFIX_STABILIZED` as the production-restoration milestone and delegates required production deployment to `coferlandia-deploy` after formal publication.
- Post-deploy reconciliation, broad validation, and administrative closeout remain repository-owned and may complete after stabilization when policy keeps them off the MTTR-critical path.
- `chat-release` remains publish-only and `coferlandia-release-publisher` remains Commit -> Release only.

### Repository and protocol

- Extends the HOTFIX v1 durable lifecycle compatibly with conditional deployment evidence and `HOTFIX_STABILIZED` while preserving existing pre-qualification records.
- Reuses repository policy as deployment-authority discovery rather than introducing a second configuration registry.

### Plugin and packaging

- Bumps the repository/plugin from v2.21.2 to v2.22.0 for the additive generic deployment and HOTFIX-stabilization capability.

### Migration or compatibility

- Existing repositories that do not declare deployment requirements retain their current release/HOTFIX behavior.
- Repositories that require production deployment may declare an authority/environment mapping and vendor `coferlandia-deploy`; provider-specific execution remains outside Skills.

## v2.21.2 (2026-11-17)

### Chat prompts

- `chat-release` 1.3.1 -> 1.3.2 makes compatibility outcome handling repository-policy-driven: an explicitly allowed rollback-incompatible result is valid evidence and does not itself block a release.
- A compatibility result blocks as `RELEASE_REPAIR_REQUIRED` only when it violates a repository-declared compatibility guarantee; missing/ambiguous required evidence remains fail-closed.

### Plugin and packaging

- Bumps the repository/plugin from v2.21.1 to v2.21.2 for the compatibility-policy clarification.


## v2.21.1 (2026-11-17)

### Chat prompts

- `chat-release` 1.3.0 -> 1.3.1 separates forward deployment compatibility from previous-release/rollback compatibility whenever repository policy declares versioned persistent state, migration compatibility, a rollback window, previous-release operability, or an equivalent release concern.
- Release review may no longer infer rollback safety solely from additive, forward-safe, or non-destructive migrations; repository-declared deterministic compatibility evidence is consumed when available and required but unproven compatibility fails closed.

### Repository and protocol

- Adds prompt contract coverage for the compatibility-classification invariant while keeping application/framework-specific migration systems outside the generic controller.
- Keeps repository-owned policy and gates authoritative for the actual compatibility mechanism.

### Plugin and packaging

- Bumps the repository/plugin from v2.21.0 to v2.21.1 for the compatible release-safety correction.

### Migration or compatibility

- Existing repositories without a declared rollback/previous-release compatibility concern are unchanged.
- Consumers vendoring `chat-release` should refresh the prompt artifact to receive the stricter release-review invariant.


## v2.21.0 (2026-11-12)

### Chat prompts

- Adds `chat-reviewer` 1.0.0 as an explicit independent Review controller for one exact pull request or branch delta.
- The reviewer resolves the current authoritative contract, records exact head/base identity, evaluates correctness, completeness, regressions/contradictions, applicable security or isolation concerns, target-specific checks, and blockers, then emits a compact READY/NOT_READY verdict using the versioned `<!-- independent-review:v1 -->` format.
- Review execution is read-only over repository and Git state. Existing validation evidence may be consumed, while tests, builds, linters, workflows, operational commands, and implementation fixes remain outside this controller. The only allowed side effect is publishing the review to the requested canonical destination.

### Repository and protocol

- Adds `review` as a first-class Chat prompt stage in the prompt specification and validator.
- Registers `chat reviewer` / `chat-reviewer` without a standalone default expansion, keeps it independent from internal reviews owned by other controllers, and extends catalog/bootstrap/contract coverage accordingly.

### Plugin and packaging

- Bumps the repository/plugin from v2.20.0 to v2.21.0 for the new compatible independent-review capability.

### Migration or compatibility

- Existing Chat controllers, Agent Skills, aliases, Qualification strategies, and standalone Chat Coder orchestration remain compatible and unchanged.
- Consumers that vendor the prompt catalog should refresh the registry, prompt specification, and new `chat-reviewer.md` artifact together.

## v2.20.0 (2026-11-11)

### Chat prompts

- `chat-coder` 1.9.0 -> 1.10.0 adds an explicit production artifact/build contract parity check to Development.
- Behavior that depends on packaging, compilation, bundling, image construction, runtime assembly, deployment manifests, or equivalent build-time inclusion must be proven against the repository-owned production artifact/runtime boundary rather than inferred from source-level tests alone.
- The controller selects the cheapest deterministic evidence that preserves the full invariant and requires real build/package/runtime validation only when cheaper structural or contract evidence cannot prove inclusion and activation.

### Repository and protocol

- Keeps the contract framework- and repository-agnostic: build-system specifics remain consumer-owned.
- Adds prompt contract coverage that prevents consumer-specific names or implementation details from leaking into the generic controller.

### Plugin and packaging

- Bumps the repository/plugin from v2.19.3 to v2.20.0 for the additive compatible Chat Coder Development capability.

### Migration or compatibility

- Existing repositories remain compatible.
- Consumers vendoring `chat-coder` should refresh the prompt artifact to gain artifact/build parity enforcement; repositories decide their own cheap contract test or build/runtime evidence.


## v2.19.3 (2026-10-31)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.5.1 | 1.5.2 | Completes Node 24-compatible first-party GitHub Actions majors in the release-publication renderer without changing publication authority or application runtimes. |

### Repository and protocol

- Updates the GitHub-native publication renderer to setup-python v7 and checkout v7 for both the trusted publication control plane and exact release target.
- Preserves publication runner selection, minimal permissions, exact integrated-SHA binding, control-plane isolation, and authenticated Git publication semantics.

### Plugin and packaging

- Bumps the repository/plugin from v2.19.2 to v2.19.3 for the compatible publication renderer maintenance fix.

### Migration or compatibility

- Publication policy schema and release authority are unchanged; consumers using GitHub-native publication should re-render or re-vendor the adapter to remove the remaining Node 20-targeting first-party action majors.

## v2.19.2 (2026-10-31)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.5.0 | 1.5.1 | Generates Node 24-compatible GitHub Actions majors for remote Development validation without changing repository application runtimes. |

### Repository and protocol

- Regenerates this repository's own Development contract/workflow with setup-python v7 and checkout v7, preserving its Python 3.13 runtime and exact-head semantics.
- Updates the repository CI bootstrap to checkout v7 and setup-python v7 so its own validation no longer depends on Node 20-targeting first-party action majors.

### Plugin and packaging

- Bumps the repository/plugin from v2.19.1 to v2.19.2 for the compatible Development renderer maintenance fix.

### Migration or compatibility

- Development contract schema, candidate binding, runner policy, permissions and application runtime declarations remain unchanged; consumers should re-render/re-vendor the adapter to remove Node 20-targeting action majors.


## v2.19.1 (2026-10-16)

### Distribution integrity

- Extends exact-vendor provenance with optional explicit `artifacts` selection inside declared families.
- Adds explicit `overlays` with required reasons for intentionally non-exact upstream paths.
- Fails closed on unknown artifact/overlay paths and exact/overlay conflicts while preserving the complete reproducible source manifest.

### Migration or compatibility

- Existing whole-family provenance remains valid when `artifacts` is omitted.
- Runtime-only consumers may now protect exact installed files without copying upstream tests or falsely claiming locally extended registry/index files are exact.


## v2.19.0 (2026-10-16)

### Distribution integrity

- Adds a deterministic public vendor-manifest generator/checker for exact vendoring of Chat prompts, Agent Skills, and shared delivery protocol files.
- Exact consumer verification is offline and fails closed on missing artifacts, byte drift, source release/revision mismatch, manifest-fingerprint mismatch, or unknown selected families.
- Local-only artifacts remain allowed outside selected upstream-owned families; same-version mutations of upstream-owned paths are explicitly treated as drift.

### Repository and protocol

- Adds `_protocol/distribution/VENDORING.md` as the public provenance contract.
- Adds cross-platform unit coverage for reproducible manifests, byte drift, missing files, provenance mismatch, and consumer-local extra artifacts.
- Adds the vendor-distribution integrity suite to repository CI.

### Plugin and packaging

- Bumps the repository/plugin from v2.18.0 to v2.19.0.
- No existing public skill or Chat prompt semantic versions change in this release.

### Migration or compatibility

- Existing consumers remain compatible and need not adopt exact vendoring immediately.
- Consumers that claim exact vendoring should generate a manifest from the selected source checkout, store a provenance file listing installed families, and run the checker in their cheap repository/preflight guard.
- Legitimate repository-local prompts/skills remain supported when kept outside exact upstream-owned artifact identities.

## v2.18.0 (2026-10-16)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.4.0 | 1.5.0 | Adds declarative Qualification activation, label-triggered/primary-dispatch Development validation, and bounded same-candidate retry semantics. |

### Chat prompts

- `chat-coder` 1.8.0 -> 1.9.0 makes controlling work-item linkage explicitly non-closing when Integration owns closeout, validates cheap PR work-surface guards before handoff, and consumes repository-declared label-triggered Development validation without lifecycle toggles.
- `ci` 1.4.0 -> 1.5.0 makes Qualification activation explicit and ordered: validate exact current `READY_FOR_CI` first, then perform a repository-declared `ready-for-review` activation exactly once.

### Repository and protocol

- Extends the Qualification profile compatibly with optional fingerprinted `github.submission.activation.kind = ready-for-review`.
- Upstreams the generic Development label-trigger, primary exact-head dispatch, bounded retry and reusable evidence-cache contracts previously proven in a consumer repository.
- Requires controlling work-item identity continuity across PR linkage, `READY_FOR_CI`, `READY_FOR_MERGE` and Integration closeout.
- Keeps `READY_FOR_CI`/`READY_FOR_MERGE` marker/schema versions unchanged while strengthening their validity rules.

### Plugin and packaging

- Bumps the repository/plugin from v2.17.0 to v2.18.0 for the additive lifecycle-alignment capability.
- Ships the updated Chat prompt family and `coferlandia-ci-adapter` 1.5.0 together so consumers no longer need same-version local prompt/adapter forks.

### Migration or compatibility

- Existing repositories that omit Qualification activation and Development triggers retain their previous behavior.
- Repositories that want controlled Draft -> Ready submission declare it in `.coferlandia/ci/profile.json`; repository-specific labels, branches, workflows and gates remain consumer-owned.
- Consumers vendoring the delivery family should synchronize `chat-coder.md`, `ci.md`, `READY_FOR_CI.md`, `READY_FOR_MERGE.md`, CI/development schemas, and `coferlandia-ci-adapter` together.

## v2.17.0 (2026-10-01)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| product-knowledge-sync | new | 1.0 | Adds agentic product-knowledge impact/audit workflows plus deterministic candidate-bound documentation-drift verification. |
| coferlandia-project-manager | 0.8.0 | 0.9.0 | Adds an optional Product Knowledge Impact planning handoff without making Project Manager own reconciliation semantics or release gating. |
| software-development | 4.6 | 4.7 | Carries explicit Product Knowledge Impact scope through analysis, implementation, and review while preserving existing workflows when absent. |

### Repository and protocol

- Adds the opt-in `.coferlandia/product-knowledge/profile.json` contract for repository/external knowledge surfaces and release policy without creating a shadow product catalog.
- Adds a Python 3.11+ standard-library CLI for profile/report validation, canonical fingerprints, candidate/profile stale-evidence rejection, and deterministic PASS/BLOCKED verification.
- Adds synthetic activation, contract, CLI, stale-evidence, Archivist-present/absent, multi-surface, and cross-skill regression coverage.
- Adds the new public skill suite to repository Qualification and synchronizes the remote Development Validation profile fingerprint.

### Plugin and packaging

- Bumps the repository/plugin from v2.16.0 to v2.17.0 for the additive compatible Product Knowledge Sync capability and its optional planning/development handoffs.
- Refreshes plugin discovery metadata to include product-knowledge synchronization while preserving the existing public skill/prompt package boundaries.

### Migration or compatibility

- Existing consumers remain compatible: installing the skill alone does not introduce a Product Knowledge release gate.
- Repositories opt in to persistent release blocking through their own Product Knowledge profile plus repository-owned Qualification policy; explicit impact/audit analysis remains usable without such opt-in.
- Archivist and Project Evangelist remain independently usable and keep their existing ownership; Product Knowledge Sync reads/hands off to them rather than rewriting their canonical artifacts implicitly.

## v2.16.0 (2026-10-01)

### Chat prompts

- `chat-coder` 1.7.0 -> 1.8.0 adds a required Test Impact plan before implementation so coverage is designed by invariant, canonical authority, semantic test level, validation cost, and repository-owned performance evidence.
- Expensive/heavy coverage now requires a concrete semantic justification for why cheaper coverage would lose the invariant; repository-owned performance regressions remain Development findings and coverage may never be weakened merely to satisfy cost.
- Repositories without timing/budget tooling remain valid: Chat Coder records that no repository budget is defined instead of inventing universal thresholds or out-of-scope performance infrastructure.

### Repository and protocol

- Keeps `READY_FOR_CI v1`, Qualification, Integration, aliases, and standalone Chat Coder composition unchanged; test-cost governance remains Development-owned.
- Adds focused semantic contract coverage for canonical test authority, cheapest-valid-level selection, consolidation traceability, heavy-test justification, repository-owned performance policy, and generic prompt boundaries.

### Plugin and packaging

- Bumps the repository/plugin from v2.15.0 to v2.16.0 for the additive compatible Chat Coder test-governance capability.
- No public Agent Skill versions change in this release.

### Migration or compatibility

- Existing consumers remain compatible; no `READY_FOR_CI` schema/marker, registry, Qualification, or Integration migration is required.
- Consumers vendoring the public Chat controller family should update `chat-coder.md` to receive the new Development test-impact contract.

## v2.15.0 (2026-09-26)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.3.2 | 1.4.0 | Adds a trusted exact-head Development Validation fallback for Draft PRs when normal PR events cannot produce fresh candidate evidence. |

### Chat prompts

- `chat-coder` 1.6.0 -> 1.7.0 keeps non-terminal remote Development gates resumable, reconstructs existing exact-run state instead of blindly rerunning, and classifies Development Validation failures strictly as Development.
- Chat Coder now batches related corrections from one RED result before publishing the next candidate when safe and explicitly separates stacked parent-to-child propagation from authoritative-base currentization and final integration.

### Repository and protocol

- Extends `DEVELOPMENT_VALIDATION v1` compatibly with optional `github.submission.fallback.mode = workflow-dispatch-exact-head` and a repository-declared trusted `control_ref`.
- Exact-head fallback verifies the workflow control ref, open Draft PR state, and current PR head SHA before candidate checkout, while preserving read-only candidate execution and the existing Development fingerprint/gate.
- Existing contracts without the fallback remain valid and keep PR-event-only rendering.

### Plugin and packaging

- Bumps the repository/plugin from v2.14.0 to v2.15.0 for the compatible Chat Coder orchestration and remote Development execution capability.

### Migration or compatibility

- Existing consumers do not need to change their Development contract unless they need exact-head fallback execution.
- Consumers vendoring Chat controllers/protocol should synchronize `chat-coder.md`, `DEVELOPMENT_VALIDATION.md`, `development-validation.schema.json`, `READY_FOR_CI.md`, and `coferlandia-ci-adapter` together.


## v2.14.0 (2026-09-25)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| local-ci | 1.1.0 | 1.2.0 | Refuses expensive LOCAL qualification when a base-sensitive READY_FOR_CI candidate is no longer synchronized with the current authoritative development base. |

### Chat prompts

- `chat-coder` 1.5.0 -> 1.6.0 moves authoritative-base currentization into Development before the durable READY_FOR_CI handoff, then requires fresh cheap post-currentization validation and final review on the exact handed-off candidate.
- `ci` 1.3.0 -> 1.4.0 adds a current-base barrier before GitHub-native submission/triggering; base-sensitive drift returns `DEVELOPMENT_CURRENTIZATION_REQUIRED` instead of spending Qualification capacity on a knowingly stale candidate.

### Repository and protocol

- Extends `READY_FOR_CI v1` in place, without changing its marker or schema number, with required `Base SHA synchronized` identity.
- Distinguishes historical `Base SHA studied` from the authoritative base actually reconciled into the candidate immediately before handoff.
- Changes requalification semantics so base-sensitive development-base movement invalidates READY_FOR_CI for Qualification and sends the candidate back through Development currentization, cheap validation, and review.

### Plugin and packaging

- Bumps the repository/plugin from v2.13.0 to v2.14.0 for the compatible delivery-order correction and updated LOCAL/GITHUB_NATIVE qualification barriers.

### Migration or compatibility

- The durable marker remains `<!-- coferlandia-ready-for-ci:v1 -->` and `Schema: 1`; consumers do not create a v2 protocol.
- Existing READY_FOR_CI comments that lack `Base SHA synchronized` are stale under the updated contract and must be refreshed by Development before Qualification.
- Consumers vendoring Chat delivery controllers should synchronize `chat-coder.md`, `ci.md`, `local-ci`, and the shared delivery protocol together.

## v2.13.0 (2026-09-21)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| local-release | 1.0.0 | 1.1.0 | Adds repository-declared frozen/materialized release candidates so ongoing source development no longer invalidates an already selected exact candidate. |

### Chat prompts

- `chat-release` 1.1.0 -> 1.2.0 adds the same candidate-snapshot semantics for GITHUB_NATIVE release qualification: a repository may materialize a stable candidate ref/work-surface head from one exact source snapshot, then qualify/integrate that candidate while the original source ref continues to advance.
- Live-source repositories remain supported and retain the previous fail-closed behavior where source-head movement creates a new candidate.

### Repository and protocol

- Splits mutable release source identity from active release-candidate identity in `READY_FOR_RELEASE v1` and the requalification matrix without weakening exact candidate, target/base, manifest, profile/gate, review, or publication checks.
- Adds optional `Source snapshot SHA` and `Candidate ref` identity extensions for repositories that materialize/freeze candidates.
- Makes source-ref advancement explicitly non-invalidating only when repository policy has already bound a distinct frozen candidate; intentional repair/candidate refresh remains a new qualification identity.

### Plugin and packaging

- Bumps the repository/plugin from v2.12.0 to v2.13.0 for the substantial compatible frozen-release-candidate capability.

### Migration or compatibility

- Existing consumers that do not declare a distinct materialized candidate keep live-source semantics and require no migration.
- Repositories that want concurrent development during release should declare a stable candidate materialization mechanism in repository policy and make the release work surface integrate that candidate rather than the mutable source ref.
- Consumers vendoring release controllers should synchronize `chat-release.md`, `local-release`, and the shared `_protocol/delivery/` contracts together.

## v2.12.0 (2026-09-13)

### Repository and protocol

- Makes standalone `chat coder` / `chat-coder` a registry-declared convenience flow that resolves Development -> GITHUB_NATIVE Qualification -> Integration before execution while preserving each stage's authority boundary and durable handoffs.
- Adds `chat dev` / `chat-dev` as the explicit Development-only alias for callers that intentionally want to stop after Development at `READY_FOR_CI`.
- Extends prompt registry validation/resolution with fail-closed `standalone_defaults`; explicit `+` compositions suppress defaults, READY state never infers another stage, and LOCAL/GITHUB_NATIVE fallback remains prohibited.
- Adds `WAITING_CI` as a factual non-terminal GitHub Actions state and continues automatically to `merge` when the already-resolved sequence includes Integration.
- Aligns prompt distribution documentation with current packaging: public prompts ship with the plugin and may also be vendored under consumer prompt directories such as `.agents/prompts/`.

### Plugin and packaging

- Bumps the repository/plugin from v2.11.2 to v2.12.0 for the additive standalone Chat Coder delivery sequence, prompt resolver contract, and updated Chat prompt catalog.

### Migration or compatibility

- Standalone `chat coder` now completes GitHub-native Qualification and Integration by default; use `chat dev` when the intended terminal state is `READY_FOR_CI`.
- Explicit composed flows remain exact and take precedence over standalone defaults, so `chat coder + local ci + merge` continues to select LOCAL Qualification with no hidden GitHub-native stage.
- Consumers that vendor Chat prompts should synchronize `BOOTSTRAP.md`, `registry.json`, `chat-coder.md`, `ci.md`, and `INDEX.md` together with the resolver semantics.

## v2.11.2 (2026-09-13)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.3.1 | 1.3.2 | Keeps remote Development validation scoped and cheap instead of defaulting to canonical FULL/Qualification suites. |

### Repository and protocol

- Clarifies that the Development/Qualification boundary includes execution cost as well as authority: remote Development should prefer repository-owned affected/scoped checks and fail closed when scope cannot be resolved.
- Removes the misleading adapter example that modeled `validate-all.sh` as a Development command and replaces it with a Development-specific scoped validator.

### Plugin and packaging

- Bumps the repository/plugin from v2.11.1 to v2.11.2 for the compatible Development-validation guidance correction.

### Migration or compatibility

- Existing Development contracts, schema version 1, fingerprints and renderer behavior remain compatible. This release changes protocol/adapter guidance only; repositories should remap expensive FULL commands out of Development when a cheaper deterministic affected surface exists.

## v2.11.1 (2026-09-12)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.3.0 | 1.3.1 | Adds safe replay of the latest prior immutable publication request through a text-only authorized retry command. |
| coferlandia-release-publisher | 1.1.3 | 1.1.4 | Hardens partial-release recovery with duplicate release-identity rejection and digest verification fallback by downloaded asset bytes. |

### Plugin and packaging

- Bumps the repository/plugin from v2.11.0 to v2.11.1 for the compatible publication-recovery transport improvement.

### Migration or compatibility

- Existing publication requests and policies remain valid. Retry is additive, accepts no release identity overrides, replays only prior authorized valid requests, and the publisher remains fail-closed on ambiguous release identity.

## v2.11.0 (2026-09-12)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.2.2 | 1.3.0 | Adds repository-owned declarative GitHub Actions setup for deterministic remote Development toolchains while preserving the v1 contract and stage boundaries. |

### Repository and protocol

- Extends `DEVELOPMENT_VALIDATION v1` with optional ordered `github.setup` actions that run after exact candidate/fingerprint recording and before repository-owned Development commands.
- Setup actions are repository-owned static `owner/repo@ref` references with bounded flat scalar inputs; local/dynamic actions, nested or multiline inputs, dynamic expressions and private-value transport are rejected.
- Setup declarations participate in the Development fingerprint, so changing toolchain actions or inputs invalidates older remote evidence for the handoff that relied on it.
- Keeps Development separate from Qualification and Publication; setup never grants `READY_FOR_CI`, `READY_FOR_MERGE`, merge, release or deployment authority.

### Plugin and packaging

- Bumps the repository/plugin from v2.10.4 to v2.11.0 for the additive compatible repository-owned Development toolchain capability.
- Ships `coferlandia-ci-adapter` 1.3.0 plus the updated Development protocol/schema and renderer regression coverage.

### Migration or compatibility

- Existing `DEVELOPMENT_VALIDATION v1` contracts that omit `github.setup` remain valid and keep their existing rendering semantics.
- Repositories whose remote Development commands need Python, Node.js or other project runtimes may declare repository-approved setup actions instead of baking project-specific toolchains into generic runner images or wrapper scripts.
- Toolchain versions must come from repository-owned manifests, workflows or current development documentation; the adapter does not infer them from the runner image.

## v2.10.4 (2026-09-12)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.2.1 | 1.2.2 | Separates the publication control-plane checkout from the immutable release target so current publisher fixes can recover an older partial release without changing release identity. |

### Plugin and packaging

- Bumps the repository/plugin from v2.10.3 to v2.10.4 for the compatible publication recovery transport fix.

### Migration or compatibility

- Existing `publication.github` policy, request schema, runner declarations and exact release-target identity remain compatible.
- Generated publication workflows now execute control-plane code from the exact default-branch workflow revision while all release Git operations remain bound to the requested historical target SHA.

## v2.10.3 (2026-09-12)

### Repository and protocol

- `merge` 1.1.0 -> 1.1.1 makes associated Issue/work-item closure an explicit required Integration side effect after verified integration into the authoritative target ref, including approved non-default integration branches.
- Adds `CLOSEOUT_BLOCKED` when post-integration work-item closure cannot be performed or verified, while keeping GitHub Project Done projection separate and optional.
- Adds regression coverage and catalog/guide documentation for explicit Integration closeout semantics.

### Plugin and packaging

- Bumps the shipped repository/plugin from v2.10.2 to v2.10.3 as a compatible Integration closeout correction.
- No public Agent Skill versions change in this release.

### Migration or compatibility

- Existing consumers remain compatible. Repositories vendoring Chat delivery prompts should update `merge.md` so Integration explicitly closes the associated work item instead of depending on GitHub default-branch closing-keyword behavior.
- Repository-owned authoritative target-ref policy remains unchanged; no branch name or GitHub Project identifier is hardcoded.

## v2.10.2 (2026-09-12)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-release-publisher | 1.1.2 | 1.1.3 | Fixes draft release discovery so publication can safely resume from an existing annotated tag plus matching draft when GitHub omits drafts from the release-by-tag endpoint. |

### Plugin and packaging

- Bumps the repository/plugin from v2.10.1 to v2.10.2 for the compatible release-publisher recovery fix.
- Corrects the publisher compatibility contract to require GitHub token authorization rather than a preinstalled GitHub CLI.

### Migration or compatibility

- Compatible patch: existing release policies, tags and matching draft Releases remain valid; partial `TAG + DRAFT` state resumes without recreating or moving release identity.

## v2.10.1 (2026-09-12)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.2.0 | 1.2.1 | Removes the generated GitHub-native publication workflow dependency on a preinstalled GitHub CLI by using Python standard-library GitHub REST calls while preserving runner, authority and exact-SHA controls. |
| coferlandia-release-publisher | 1.1.1 | 1.1.2 | Replaces GitHub CLI subprocess calls with a Python standard-library GitHub REST transport using GITHUB_TOKEN or GH_TOKEN without changing fail-closed release semantics. |

### Plugin and packaging

- Publication no longer requires GitHub CLI on the selected runner; Python 3.11+ and GitHub token authorization are sufficient.

### Migration or compatibility

- Compatible patch: existing repository publication policies and runner declarations remain valid.

## v2.10.0 (2026-09-12)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.1.1 | 1.2.0 | Adds deterministic repository-owned remote Development validation adaptation while preserving separate Qualification and publication contracts. |

### Chat prompts

- `chat-coder` 1.3.0 -> 1.4.0 can complete required Development validation through a repository-owned remote execution surface when the active client cannot run the checks locally. It prefers direct execution, validates exact-candidate remote evidence, may delegate bounded bootstrap to `coferlandia-ci-adapter`, and still stops at `READY_FOR_CI`.

### Repository and protocol

- Adds `DEVELOPMENT_VALIDATION v1` and a JSON schema for a separate `.coferlandia/development/validation.json` contract that owns Development commands, working directory, required services/environment names, runner labels, shell, exact pull-request-head binding, and one success-only Development gate.
- Generated Development workflows run only for Draft pull requests, explicitly checkout and verify the exact PR head SHA, execute repository-declared commands with `contents: read`, record the Development contract fingerprint, and never emit Qualification or merge authority.
- Extends `READY_FOR_CI v1` so repository-owned remote Development evidence is valid only when candidate SHA, current Development fingerprint, declared gate, and allowed terminal conclusion all match.
- Keeps `.coferlandia/ci/profile.json` strictly scoped to Qualification; remote Development GREEN never satisfies `READY_FOR_MERGE` or an effective/synthetic merge candidate.

### Plugin and packaging

- Bumps the repository/plugin from v2.9.1 to v2.10.0 for the additive compatible remote Development execution and adapter-bootstrap capability.
- Ships `chat-coder` 1.4.0, `coferlandia-ci-adapter` 1.2.0, the shared Development validation protocol/schema, and regression coverage.

### Migration or compatibility

- Existing repositories remain compatible and may continue using direct/local Development validation. Remote Development adaptation is additive and repository-owned.
- Repositories adopting the remote surface must explicitly declare their own safe GitHub Actions runner labels, shell and Development commands; no SecretarIA-specific stack, branch, runner or command is embedded in Coferlandia Skills.
- Self-hosted runner isolation, installed tooling and ambient environment remain repository/operator responsibilities; the generated workflow does not inject secret values.

## v2.9.1 (2026-09-12)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.1.0 | 1.1.1 | Makes the GitHub-native publication runner repository-configurable while preserving ubuntu-latest as the compatible default and keeping publication separate from Qualification. |
| coferlandia-release-publisher | 1.1 | 1.1.1 | Accepts and validates repository publication runner metadata without changing exact Commit-to-Release semantics. |

### Repository and protocol

- Adds optional publication.github.runs_on so repositories can explicitly select GitHub-hosted or self-hosted publication runners without coupling runner choice to .coferlandia/ci/profile.json.
- Adds deterministic self-hosted multi-label runner rendering and regression coverage after the SecretarIA publication transport exposed the hardcoded ubuntu-latest assumption.

### Plugin and packaging

- Bumps the plugin from v2.9.0 to v2.9.1 for the compatible publication-runner hotfix.

### Migration or compatibility

- Existing publication policies without runs_on remain compatible and continue to default to ubuntu-latest; repositories requiring self-hosted publication must declare their exact runner labels during adaptation.

## v2.9.0 (2026-09-12)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-ci-adapter | 1.0.0 | 1.1.0 | Adds opt-in adaptation of repository-declared GitHub-native release publication policy/workflows while keeping `.coferlandia/ci/profile.json` scoped strictly to Qualification. |
| coferlandia-release-publisher | 1.0 | 1.1 | Adds validation and explicit non-interactive support for policy-declared GitHub publication transports without changing exact annotated-tag/GitHub-Release semantics. |

### Chat prompts

- `chat-release` 1.0.0 -> 1.1.0 completes the GITHUB_NATIVE publication path after release integration. It resolves `publication.github` independently from the CI profile, transports only explicit release identity, observes one authoritative publication run, and independently verifies the resulting tag and GitHub Release against the exact integrated commit.
- Adds the standard Chat-compatible `issue-comment` transport: a versioned control comment on the merged release PR carries `schema`, `target_sha`, `version`, `impact`, `title`, and `notes`; a repository workflow validates authority and invokes `coferlandia-release-publisher`.
- Keeps `workflow-dispatch` as an optional publication transport only for GitHub-native clients that actually expose an Actions dispatch primitive. Missing/unsupported publication surfaces fail closed as `RELEASE_PUBLICATION_BLOCKED`; no LOCAL fallback or direct tag/Release mutation is introduced.

### Repository and protocol

- Defines `publication.github` as a release-policy transport contract separate from `.coferlandia/ci/profile.json`, preserving the boundary between Qualification, Integration, and Publication authority.
- Standardizes the Chat publication request marker `<!-- coferlandia-release-publication-request:v1 -->` and exact JSON identity envelope.
- Generated issue-comment publication workflows require repository `admin` or `maintain` authority, require the release PR to already be merged, parse the comment payload as data, checkout the exact target SHA, grant minimal read permissions plus `contents: write`, and never deploy.
- `coferlandia-ci-adapter` can now validate and materialize the optional release publication policy/workflow while preserving existing repository-owned publication fields and CI-only behavior.

### Plugin and packaging

- Bumps the repository/plugin from v2.8.0 to v2.9.0 for the substantial compatible GitHub-native release-publication capability.
- Ships updated `chat-release`, `coferlandia-ci-adapter`, `coferlandia-release-publisher`, their tests, and publication-contract documentation.

### Migration or compatibility

- Existing repositories using only the CI profile contract remain compatible; publication adaptation is explicit and opt-in.
- Existing release policies remain compatible when `publication.github` is absent; GITHUB_NATIVE publication simply remains blocked until the repository explicitly declares a supported transport.
- Repositories adopting the standard Chat-compatible path need a durable release PR/work surface, a vendored/available `coferlandia-release-publisher`, and GitHub Actions permission to create tags/releases with `contents: write`.
- Publication remains separate from deployment, and neither `chat-release` nor the generated workflow may infer a version, target SHA, deployment target, or other unresolved semantic decision.

## v2.8.0 (2026-09-11)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| local-release | new | 1.0.0 | Adds the LOCAL aggregate release surface: candidate/work-surface initialization, manifest currentization, aggregate review, exact-candidate qualification, `READY_FOR_RELEASE`, repository-approved integration, publisher composition, explicit repair/requalification states, and no GitHub-native Qualification fallback or deployment ownership. |

### Chat prompts

- `chat-coder` 1.2.1 -> 1.3.0 adds explicit delegated delivery context without changing the ordinary default: exceptional contexts must come from an explicitly invoked controlling surface plus durable repository policy/evidence, may select a different approved base/target, never weaken Development/TDD/review/`READY_FOR_CI`, and fail closed instead of silently falling back to ordinary development.
- Adds `chat-release` 1.0.0 as the explicit GITHUB_NATIVE aggregate release controller. It initializes/reuses the repository-approved release work surface, builds/currentizes the release manifest, performs aggregate release review, qualifies one exact release candidate, emits `READY_FOR_RELEASE`, integrates through repository policy, and delegates Commit-to-Release publication to `coferlandia-release-publisher`.
- Adds `hotfix` 1.0.0 as an explicitly invoked emergency-remediation controller supporting either an existing Issue (`hotfix #123`) or a free-form bug report. It creates/reuses the primary Issue, uses `UNRESOLVED` while diagnosis is incomplete, classifies an executable strategy as `PERMANENT` or `TEMPORARY_MITIGATION`, fails closed with `HOTFIX_BLOCKED` when no bounded remedy is safe, and delegates Development/Qualification/Integration/publication to repository-approved owners.
- For `TEMPORARY_MITIGATION`, `hotfix` requires a distinct permanent-fix Issue before the candidate can become `HOTFIX_READY`, preserving known/probable root cause, temporary mitigation, deferral rationale, final behavior, temporary surfaces to remove, removal criteria, and regression/prevention expectations. Production may be stabilized while permanent resolution intentionally remains open.
- `merge` 1.0.0 -> 1.1.0 resolves and verifies the pull request's authoritative target ref instead of generically assuming the repository default branch, enabling consumers with an intermediate integration branch without hardcoding that topology in Coferlandia.

### Repository and protocol

- Adds `READY_FOR_RELEASE v1`, binding release qualification to exact source/target/base/profile/effective-candidate/manifest/review identity for both LOCAL and GITHUB_NATIVE strategies.
- Adds `HOTFIX v1`, a durable exact-candidate emergency record with `UNRESOLVED | PERMANENT | TEMPORARY_MITIGATION`, mandatory follow-up debt for temporary mitigations, exact `READY_FOR_CI` binding before `HOTFIX_READY`, and fail-closed `HOTFIX_BLOCKED` semantics.
- Extends the prompt registry, validator, bootstrap, shared delivery protocol, agent guidance, and requalification rules with first-class Release and Hotfix lifecycles while preserving ordinary left-to-right development composition and no cross-strategy fallback.
- Keeps repository-specific branch topology, CI workflows, tests, runners, version policy, deployment and reconciliation outside generic controllers.

### Plugin and packaging

- Adds the public `local-release` Agent Skill and ships the expanded public Chat prompt/protocol catalog.
- Bumps the repository/plugin from v2.7.3 to v2.8.0 for additive compatible release and emergency-remediation capabilities.

### Migration or compatibility

- Existing standard repositories remain compatible: `chat-coder -> ci/local-ci -> merge` still works when the pull request targets the default branch, with ordinary Development remaining the default delivery context.
- Consumer repositories may define non-default ordinary integration targets and explicit exceptional delivery contexts through their own policy; generic controllers resolve those targets/contexts instead of assuming branch names.
- Release and hotfix topology, workflows, tests, runners, deployment and reconciliation remain repository-owned; no consumer repository is migrated automatically by this release.
- LOCAL and GITHUB_NATIVE remain explicit alternatives. `local-release` never falls back to `chat-release`, and GitHub-native release qualification never falls back to LOCAL. Both surfaces own equivalent candidate initialization, aggregate review, exact-candidate release authority, integration and publisher composition; only Qualification evidence differs.
- A temporary hotfix mitigation is not equivalent to permanent resolution: the permanent-fix Issue remains open after production stabilization until the structural correction is completed through normal work.

## v2.7.3 (2026-09-11)

### Chat prompts

- `chat-coder` 1.2.0 -> 1.2.1 makes affected pre-existing tests part of every behavior/contract change: Development must review them before adding coverage, preserve still-valid behavior, update intentionally changed expectations, and remove tests only when their behavior was intentionally removed or superseded.
- Requires consolidation/removal of materially duplicate or overlapping tests that add no independent coverage or diagnostic value, prefers updating/extending/parameterizing existing coverage when appropriate, and cleans test-only fixtures/helpers/mocks/snapshots/data made obsolete by the change.
- Explicitly states that test-count growth is not a goal: the final suite should be the smallest clear set that adequately protects current intended behavior, while tests/assertions may never be weakened or removed merely to make validation pass.
- Adds regression coverage protecting the test-suite reconciliation and hygiene contract.

### Plugin and packaging

- Bumps the shipped repository/plugin from v2.7.2 to v2.7.3 as a compatible Chat Coder correction.
- No public Agent Skill versions change in this release.

### Migration or compatibility

- Existing consumers remain compatible. Repositories vendoring the public prompt family should update `chat-coder.md` so behavior changes reconcile existing coverage instead of only accumulating new tests.
- Qualification strategy, `READY_FOR_CI`, `READY_FOR_MERGE`, and merge semantics are unchanged.

## v2.7.2 (2026-09-10)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| local-ci | 1.0.0 | 1.1.0 | Makes the Agent Skill invocation surface itself select LOCAL Qualification, keeps `READY_FOR_CI` from implicitly starting Qualification, and preserves fail-closed local blocking with no GitHub-native fallback. |

### Chat prompts

- `ci` 1.1.0 -> 1.2.0 explicitly binds the controller to `ci` / `gh ci` / `github ci` Chat invocation and makes `GITHUB_NATIVE` a property of that surface rather than a strategy inferred by another router.
- Reaching `READY_FOR_CI` or discovering Agent Skills does not load the Chat `ci` controller; standalone `chat-coder` still terminates at `READY_FOR_CI`.
- GitHub-native Qualification now explicitly forbids inventing `workflow_dispatch` when the repository profile declares existing PR-event submission.

### Repository and protocol

- Clarifies that Qualification strategy is selected by the invoked controller surface: `local-ci` means `LOCAL`, explicit Chat `ci` means `GITHUB_NATIVE`; a separate strategy router is unnecessary.
- Extends contract tests and activation pressure cases to protect surface separation, no implicit stage insertion, and no cross-strategy fallback.

### Plugin and packaging

- Bumps the shipped repository/plugin from v2.7.1 to v2.7.2 as a compatible correction to the v2.6/v2.7 delivery-controller model.

### Migration or compatibility

- Existing consumers remain compatible. Consumers with repository-local strategy routers may simplify them and route Agent Skill Qualification directly to `local-ci` while keeping explicit Chat `ci` as the GitHub-native surface.
- Repository CI profiles continue to own local commands/services and GitHub submission/gate facts; they do not select the Qualification strategy.
- LOCAL failures remain local and GITHUB_NATIVE failures remain remote; neither strategy becomes a fallback for the other.

## v2.7.1 (2026-09-10)

### Chat prompts

- `ci` 1.0.0 -> 1.1.0 completes the environment/configuration contract introduced across Development and `READY_FOR_CI` in v2.7.0 by re-evaluating the exact candidate against the authoritative base before GitHub-native Qualification.
- Qualification now fails closed when `Environment change: YES | NO` is missing, ambiguous, or contradicted by the candidate, and requires candidate-bound non-secret operational evidence when environment/configuration impact is declared.
- Adds regression coverage for the CI environment/configuration qualification barrier.

### Plugin and packaging

- Bumps the shipped repository/plugin from v2.7.0 to v2.7.1 as a compatible correction completing the v2.7.0 public delivery-controller contract.
- No public Agent Skill versions change in this release.

### Migration or compatibility

- Consumers that vendor the public prompt family should update `ci.md` together with the v2.7.x `chat-coder` and `READY_FOR_CI` contract.
- Qualification strategy, required GitHub gates, and `READY_FOR_MERGE` semantics are unchanged.

## v2.7.0 (2026-09-10)

### Chat prompts

- `chat-coder` 1.0.3 -> 1.2.0 incorporates the generic environment/configuration impact contract already proven in a consumer: Development must explicitly classify `Environment change: YES | NO`, record non-secret evidence and deployment actions when the runtime/configuration contract changes, synchronize repository-owned environment examples/runbooks when applicable, and execute deterministic configuration checks before `READY_FOR_CI`.
- Clarifies derived-artifact readiness so synchronization applies only to outputs that repository-owned policy, instructions, or tooling explicitly declare to be versioned contracts.
- Explicitly excludes reproducible diagnostic/report outputs from Git synchronization and snapshot-freshness requirements unless the repository itself declares those outputs to be versioned contracts; test inventories and generated test manifests are therefore not special-cased by the generic controller.

### Repository and protocol

- Extends `READY_FOR_CI v1` with candidate-bound environment classification/evidence and the same fail-closed rules for stale or contradictory operational configuration documentation.
- Distinguishes authoritative versioned derived contracts from reproducible reports, preserving deterministic freshness requirements for the former while preventing the latter from becoming artificial merge hotspots.
- Adds regression coverage for both sides of the derived-artifact distinction and for the environment/configuration handoff contract.

### Plugin and packaging

- Bumps the shipped repository/plugin from v2.6.4 to v2.7.0 for the substantial compatible Chat Coder and shared delivery-protocol capability.
- No public Agent Skill versions change in this release.

### Migration or compatibility

- Consumers should update vendored/installed `chat-coder` and `_protocol/delivery/READY_FOR_CI.md` together.
- Repository-declared versioned contracts such as generated OpenAPI/schema clients, schemas, code-generation outputs, or intentionally versioned snapshots remain mandatory synchronization targets when their authoritative inputs change.
- Fully reproducible diagnostics/reports do not need to be committed merely to satisfy Chat Coder; repositories that intentionally want one versioned must declare that contract through repository-owned policy/tooling.
- Qualification strategy and `READY_FOR_MERGE` semantics are unchanged.

## v2.6.4 (2026-09-09)

### Chat prompts

- `chat-coder` 1.0.2 -> 1.0.3 requires Development to identify and synchronize repository-owned versioned derived artifacts whenever their authoritative inputs change, using the repository's own generation or synchronization mechanism rather than hand-editing generated output.
- The generic rule covers generated API/schema clients, schemas, snapshots, inventories/manifests, and equivalent code-generation outputs without hardcoding any consumer repository or technology.
- When a repository defines a deterministic freshness, idempotence, or diff check for generated artifacts, that check must pass without unexpected diff before `READY_FOR_CI`; missing, stale, or manually approximated required artifacts block the handoff.

### Repository and protocol

- Tightens `READY_FOR_CI v1` so affected versioned derived artifacts must be synchronized on the exact source candidate through repository-owned tooling, alongside the existing complete cheap-development validation contract.
- Adds regression coverage that preserves this requirement while keeping Qualification of the effective/synthetic merge candidate separate.

### Plugin and packaging

- Bumps the installable plugin from v2.6.3 to v2.6.4 because the shipped Chat Coder and shared delivery protocol changed.

### Migration or compatibility

- Existing consumers remain compatible but should update vendored/installed Chat Coder and `READY_FOR_CI` copies together. Repository-specific generators and artifact paths remain repository-owned configuration, not generic prompt policy.
- Qualification strategy and `READY_FOR_MERGE` semantics are unchanged.

## v2.6.3 (2026-09-09)

### Chat prompts

- `chat-coder` 1.0.1 -> 1.0.2 makes `READY_FOR_CI` contingent on fresh evidence from every applicable cheap deterministic development check for the exact source candidate, instead of allowing focused iteration tests and a clean review to stand in for the repository's broader development contract.
- Frontend changes must run the repository's canonical complete frontend unit-test suite plus repository-defined lint/typecheck checks when applicable; backend and other changed surfaces follow the equivalent repository-owned development validation.
- When Development resumes after Qualification fails, Chat Coder must identify the exact failing command/assertion and validation candidate before correcting code or a demonstrably stale contract, and must never weaken an assertion merely to obtain green CI.

### Repository and protocol

- Tightens `READY_FOR_CI v1` validity so required checks cannot be failing, skipped, unknown, stale, or bound to an older candidate SHA.
- Keeps Development readiness explicitly separate from Qualification of the effective or synthetic merge candidate.
- Adds regression coverage for the strengthened Chat Coder and READY_FOR_CI contracts.

### Plugin and packaging

- Bumps the installable plugin from v2.6.2 to v2.6.3 because `prompts/**` and the shared delivery protocol are shipped public artifacts.

### Migration or compatibility

- Existing prompt consumers remain compatible but should update vendored/installed Chat Coder and delivery protocol copies together. Candidates previously declared `READY_FOR_CI` from only focused checks may now correctly remain blocked until the repository's cheap development validation is complete.
- Qualification strategy and `READY_FOR_MERGE` semantics are unchanged.

## v2.6.2 (2026-09-09)

### Chat prompts

- `chat-coder` 1.0.0 -> 1.0.1 restores explicit issue ownership at Development entry: an unassigned Issue must be assigned to the authenticated GitHub user as the first state-changing action, the assignment must be re-read and verified, and work stops rather than taking over an Issue owned by somebody else.
- Restores `Assignee = <authenticated GitHub user>` in the terminal development report and adds regression coverage for the ownership contract.

### Plugin and packaging

- Bumps the installable plugin from v2.6.1 to v2.6.2 because `prompts/**` is a shipped public artifact family.
- Keeps the prompt registry and composition semantics unchanged; this patch only corrects Chat Coder Development ownership behavior.

### Migration or compatibility

- Existing consumers remain compatible. Vendored or installed prompt catalogs should update to receive the corrected Chat Coder ownership semantics.
- No Agent Skill behavior changes in this release.

## v2.6.1 (2026-09-07)

### Repository and protocol

- Promotes `prompts/**` from repository-only discovery material to a shipped public artifact family alongside `skills/**`.
- Defines full Coferlandia vendoring as preserving both public families: Agent Skills and Chat delivery prompts remain distinct execution surfaces but are distributed together.

### Plugin and packaging

- Fixes the installable plugin package so it includes `prompts/INDEX.md`, `prompts/registry.json`, `prompts/BOOTSTRAP.md`, `prompts/chat-coder.md`, `prompts/ci.md`, and `prompts/merge.md`.
- Classifies changes under `prompts/**` as shipped plugin changes so future prompt changes participate in repository release/version checks.
- Adds regression coverage that fails if the public prompt catalog is omitted from the generated package.

### Migration or compatibility

- Consumers that vendor the complete Coferlandia runtime should install/update both the public skills catalog and the public prompt catalog. Existing Agent Skill behavior is unchanged.
- This patch corrects the packaging/distribution decision recorded in v2.6.0; the prompt and skill execution surfaces remain intentionally separate.

## v2.6.0 (2026-09-07)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| local-ci | new | 1.0.0 | Adds generic LOCAL Qualification from durable READY_FOR_CI to candidate/profile-bound READY_FOR_MERGE without GitHub-native fallback or merge coupling. |
| coferlandia-ci-adapter | new | 1.0.0 | Adds repository CI discovery plus deterministic validation, fingerprinting, drift checking, and rendering of one `.coferlandia/ci/profile.json` shared by Chat and local Qualification. |

### Repository and protocol

- Adds `prompts/` as a first-class repository-addressable Chat controller family with generic `chat-coder`, `ci`, and `merge` prompts, a small bootstrap/registry, deterministic alias resolution, and exact left-to-right composition.
- Separates Development, Qualification, and Integration through versioned `READY_FOR_CI`, `READY_FOR_MERGE`, and requalification contracts bound to exact candidate/base/profile identity.
- Defines `LOCAL` and `GITHUB_NATIVE` as equal Qualification strategies: neither is a fallback for the other, both emit the same READY_FOR_MERGE identity envelope, and `merge` never executes CI implicitly.
- Adds a shared repository CI profile schema so repo-specific commands, workflows, services, gates, Merge Queue semantics, and exceptional-lane references remain outside generic controllers.
- Adds pressure coverage proving SecretarIA's existing CI facts are representable in a repository profile without hardcoding them in the generic prompts or Local CI skill.
- Extends Linux/Windows CI to validate prompt registry/contracts, delivery identity/requalification, Local CI, and CI Adapter behavior on Python 3.11 and 3.13.

### Plugin and packaging

- Bumps the installable Agent Skills plugin from v2.5.0 to v2.6.0 for the additive `local-ci` and `coferlandia-ci-adapter` public skills plus shared delivery protocol.
- Refreshes plugin discovery metadata and the human guide for local qualification and repository CI adaptation.
- Keeps the Chat `prompts/` family repository-addressable and intentionally outside the Agent Skills `.plugin` payload in V1; the package continues to ship public Agent Skills and `_protocol/` only.

### Migration or compatibility

- Existing Agent Skills consumers may update normally; this is an additive compatible release.
- A consumer repository must be studied/adapted to produce `.coferlandia/ci/profile.json` before generic Chat CI or Local CI can qualify it; the adapter does not invent missing commands or workflows.
- No consumer repository is migrated automatically by this release. SecretarIA is a conformance fixture and remains a separate repository-local migration step after generic parity is accepted.
- Qualification strategy stays explicit: a failed/unavailable local run does not switch to GitHub-native CI, and a failed/unavailable GitHub-native run does not switch to Local CI.

## v2.5.0 (2026-09-05)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-release-publisher | new | 1.0 | Adds a generic Commit-to-Release standard with SemVer planning, exact annotated-tag identity, GitHub Release publication, idempotent recovery, and machine-readable verification/resolution independent of deployment. |

### Repository and protocol

- Adds a reusable product-release boundary after development/integration: an exact existing commit becomes a formal release without requiring a synthetic declaration commit.
- Separates semantic release decisions from deterministic Git/GitHub mechanics, including historical targets, release-line ancestry, prereleases, explicit policy checks, and fail-closed inconsistency handling.
- Preserves repository-local precedence only when a stronger local contract explicitly owns final Commit-to-published-Release; preparation-only release/versioning gates may compose before the generic publisher.
- Adds Linux/Windows CI coverage for activation, SemVer/policy contracts, real temporary Git histories, GitHub adapter behavior, release planning, and consistency states.

### Plugin and packaging

- Bumps the installable plugin from v2.4.0 to v2.5.0 for the additive `coferlandia-release-publisher` public skill.
- Refreshes plugin discovery metadata and the human skill guide to include deterministic release publication and machine-readable release resolution.
- Keeps transient release plans/provenance under `.agent/` and therefore excluded from plugin packaging; optional provenance becomes a GitHub Release asset rather than a required file in the target commit.

### Migration or compatibility

- Existing consumers may update normally; this is an additive compatible release.
- The generic publisher does not auto-migrate repositories whose published GitHub Release history uses another version scheme; those repositories require an explicit stronger local publication contract or policy decision.
- Deployment, production rollback, host selection, Docker/service operations, and deployed-version state remain outside the release publisher contract.

## v2.4.0 (2026-09-03)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-orchestrator | 2.3 | 2.4 | Adds fail-closed exact-candidate GitHub CI gates, durable integration-check states, remote base validation, merge-group awareness, double revalidation, and head-conditional squash merge protection. |

### Repository and protocol

- Adds deterministic exact-candidate integration-gate policy and regression coverage for project-orchestrator.

### Plugin and packaging

- Bumps the installable plugin for the additive project-orchestrator integration-safety behavior.

### Migration or compatibility

- Existing repositories remain compatible when integration.github is absent or required_gates is empty. Repositories that need controller-enforced CI may configure workflow or check-run gates explicitly.

## v2.3.0 (2026-08-03)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| coferlandia-config-toolsmith | new | 1.0.0 | Adds an explicit agentic-plus-deterministic process that discovers a project's existing configuration, builds a static contract and standardized native-or-fallback CLI, records ambiguous candidates, generates agent documentation, and preserves the project's native stores as the only runtime source of truth. |
| coferlandia-config-devops | new | 1.0.0 | Adds Config Operator Execute Mode and control-tower Guide Mode for converting natural-language configuration intent into exact prepare/apply/activate/rollback operations through the Toolsmith-generated interface. |

### Repository and protocol

- Added configuration operations as a first-class skill family while preserving the boundary between repository preparation and day-to-day operation.
- Added permanent Linux/Windows CI coverage for both new skill suites, contract validation, candidate lifecycle behavior, generated Python facades, Guide Mode, and activation boundaries.
- Updated the canonical skill index and human guide with the ownership, composition, and explicit-invocation rules for the new skills.
- Kept deterministic retrieval non-authoritative: agents must consult the complete generated handbook before concluding that a requested configuration outcome is unsupported.

### Plugin and packaging

- Bumped the installable plugin from v2.2.0 to v2.3.0 for the two additive public skills.
- Refreshed plugin and marketplace descriptions and keywords to include agent-operable configuration and DevOps workflows.
- Updated the README managed release block and verified that packaging excludes repository-local and transient artifacts.

### Migration or compatibility

- Existing consumers may update normally; this is an additive compatible release.
- `coferlandia-config-toolsmith` never migrates or replaces a project's configuration architecture implicitly. Generated contracts contain capabilities and bindings, not current or effective values.
- Projects must run Config Toolsmith explicitly before Config DevOps can operate them; Config DevOps consumes the generated contract and CLI and does not invent missing adapters or fields.

## v2.2.0 (2026-08-01)

### Skills

| Skill | Previous | Current | Summary |
|---|---:|---:|---|
| project-evangelist | new | 1.0 | Adds progressive, evidence-based developer documentation with verified technology and architecture summaries, reading paths, repository maps, and contributor guidance. |
| the-architect | new | 1.0.0 | Adds cross-project architecture memory, Architecture Gates, evidence-based assessments, reusable-component governance, and a deterministic Markdown/Obsidian CLI. |
| coferlandia-project-manager | 0.6.0 | 0.8.0 | Adds Epic Planner execution strategies and Architecture Gate selection before material development work. |
| software-development | 4.4 | 4.6 | Adds the broad-context Analyst role, executable low-context task contracts, and Architecture Gate enforcement before decomposition or implementation. |
| project-orchestrator | 1.1 | 2.3 | Adds Epic/task execution, one-time contract materialization, immutable review lifecycles, final integration traceability, and durable concurrent work-item claims. |
| project-documentation-archivist | 3.0.0 | 3.1.0 | Clarifies in-project durable-knowledge ownership while the Architect owns cross-project architecture and component evidence. |
| skill-repository-versioning | 1.1.0 | 1.2.0 | Defers to stronger repository-local release-maintenance workflows instead of running a competing generic protocol. |

### Repository and protocol

- Added the repository-local `coferlandia-release-maintainer` final-delivery gate under `.agents/skills/` without shipping it as a public plugin skill.
- Added one canonical release-maintenance policy and per-skill `CHANGELOG.md` ownership for every public skill.
- Updated skill authoring templates, quality standards, and validation so new and modified public skills keep `metadata.version`, changelog history, release notes, and repository release metadata coherent.
- Added deterministic release inspection, preparation, validation, README rendering, and package verification through one Python CLI.
- Preserved `skills/INDEX.md` as the inventory source of truth rather than duplicating release history there.

### Plugin and packaging

- Bumped the installable plugin from v2.1.0 to v2.2.0 for the accumulated shipped skill and protocol changes.
- Corrected plugin repository/homepage metadata to `coferlandia/coferlandia-skills` and refreshed marketplace descriptions.
- Replaced pull-before-package behavior with deterministic packaging of the already-reviewed branch state.
- The package now includes `RELEASE-NOTES.md` and `SKILLS-GUIDE.md`, excludes repository-local `.agents/**` and `.agent/**`, reopens the archive for verification, and reports a SHA-256 digest.
- CI now enforces changelog/version consistency, the release-ready gate, README projection freshness, and verified plugin packaging on Linux and Windows.

### Migration or compatibility

- Existing consumers should reinstall or update the plugin to receive the accumulated v2.2.0 skill set.
- Repository contributors must run the local release-maintenance gate before final commit, pull-request readiness, or integration when a shipped surface changed; intermediate implementation commits remain allowed under the defined boundary.
- The public `skill-repository-versioning` skill remains reusable in other repositories and delegates when a repository provides a stronger local release workflow.

## v2.0.0 (2026-07-27)

### Breaking project protocol change

- **project-documentation-archivist** — v3.0.0. GitHub Issues and GitHub Projects become the operational source of truth. `TODO.md`, `HISTORY.md`, and legacy `OPEN_QUESTIONS.md` are migration inputs only; Archivist now owns durable knowledge (`README.md`, `AGENTS.md`, `DECISIONS.md`, `RUNBOOK.md`) plus traceability metadata and ships a guarded, idempotent per-project migration workflow.
- **coferlandia-project-manager** — v0.6.0. PM becomes a GitHub-backed architecture and portfolio manager. It keeps design-oriented Superpowers, reads operational state from GitHub, and treats Obsidian as a generated projection rather than a task database.
- **software-development** — v4.4. Debugging and implementation traceability use GitHub Issues/PRs/commits in GitHub-native Coferlandia repositories instead of depending on local TODO/HISTORY files.
- **project-skill-miner** — v1.1.0. Current GitHub development evidence joins durable documentation as an authoritative mining source; legacy TODO/HISTORY files are migration evidence only.

### Migration

- Existing projects migrate repository-by-repository with Archivist preflight, inventory, reviewed decisions, idempotent GitHub Issue creation/mapping, knowledge distillation, cutover validation, and only then removal of legacy tracking files.
- This is a breaking protocol migration; mixed portfolios remain observable through an explicit legacy-migration compatibility mode until each project cuts over.

### Repository

- Bumped the repo-wide plugin version to 2.0.0 because the shared project-management/documentation protocol changes incompatibly.
- Updated `skills/INDEX.md` descriptions for the GitHub-native ownership model.

## v1.9.0 (2026-07-15)

### Skills

- **project-orchestrator** (`ops`) — v1.1. Adds real Codex/OpenCode execution,
  JSONL/session handling, provider fallbacks, schema-complete result validation,
  persisted recovery, candidate/review/fix/merge lifecycle controls, reports,
  doctor diagnostics, and fake-provider integration coverage.

### Repository

- `coferlandia-skills` — bumped the repo-wide release version for the new
  orchestration skill and its onboarding/configuration surface.

## v1.8.0 (2026-07-14)

### Skills

- **coferlandia-project-manager** (`ops`) — v0.5.1. Preserves explicit
  `projects.json` slugs across portfolio, health, archivist, and board outputs;
  reports `projects_count`; and rejects runtime commands when the managed-project
  manifest is absent instead of treating it as an empty portfolio.

### Repository

- `coferlandia-skills` — ships the `skills/ops` category in the plugin manifest,
  including `coferlandia-project-manager` at its canonical location.

## v1.7.0 (2026-07-13)

### Skills

- **coferlandia-skill-toolsmith** (`meta`) — v1.0.0. Explicit-invocation-only
  meta skill that analyzes a target skill, classifies its deterministic
  vs. semantic behavior, and consolidates the deterministic parts behind one
  unified Python CLI (`scripts/<skill-name>-cli.py`) following a stable output
  envelope, documented exit codes, and mandatory `--help` / `version` /
  `self-check` / `capabilities` commands. It then rewires the target `SKILL.md`
  to call that single public interface, preserving all semantic rules and
  decision criteria. Activation is gated to explicit requests only and enforced
  with an anti-rationalization table and red-flags list; it never self-activates
  on similarity, token inefficiency, or refactor opportunities. Ships with
  fixture-backed activation tests (`tests/test_activation.py`) and a walk-through
  target (`tests/fixtures/sample-target-skill/`).

### Repository

- `coferlandia-skills` — bumped the repo-wide release version to include the new
  meta skill and its test/fixture surface.

## v1.6.0 (2026-07-12)

### Skills

- **coferlandia-software-dev** (`engineering`) — v3.3.0. Adds distinct
  `coding-agent` and `code-reviewer` roles, repository-local isolated-worktree
  controls, reviewer reconciliation and local-integration gates, traceability
  handoffs, and fixture-backed REQUIRED TDD/systematic-debugging disciplines with
  explicit fallbacks.

### Repository

- `coferlandia-skills` — bumped the repo-wide release version for the updated
  development-control surface.

## v1.5.0 (2026-07-08)

### Skills

- **coferlandia-project-manager** (`meta`) - v1.0.0. Added a new project-local
  skill for operating a repo-scoped project manager home, with repo-local
  defaults for runtime artifacts, Obsidian vault output, onboarding, and
  readiness checks.

### Repository

- `coferlandia-skills` - bumped the repo-wide release version to include the new
  skill and its packaging surface.

## v1.4.0 (2026-07-07)

### Protocol

- `HOW_TO_CREATE_SKILLS.md` — added an explicit reference to
  `superpowers:writing-skills` in the prerequisites for skill authoring, so
  approved skill drafts follow the dedicated writing workflow when that skill is
  available.

## v1.3.0 (2026-07-07)

### Skills

- **coferlandia-project-skill-miner** (`meta`) — v1.0.0. Mines a project's
  documentation for current operational recipes, classifies candidate project-local
  skills by confidence and staleness, requires explicit approval before generation,
  and writes approved downstream skills only under the target repository's
  `.agents/skills/<skill-name>/` path. Integrates with
  `superpowers:writing-skills` when available before authoring each approved
  generated skill.

### Repository

- `skills/INDEX.md` — added the new `coferlandia-project-skill-miner` entry and
  updated the inventory date.
- Added a fixture-backed activation test set for the new skill, including current,
  dangerous, ambiguous, and stale documented procedures to verify proposal-vs-approval
  behavior.

## v1.2.0 (2026-07-06)

### Convention

- **Artifact output convention** — all skills now declare an `## Output Location`
  section. Generated artifacts default to `.coferlandia/` at the target project's
  root; standard repo artifacts (README.md, AGENTS.md, LICENSE, RUNBOOK.md) stay at
  the project root unless the skill explicitly overrides them. The single source of
  truth lives in `_protocol/ARTIFACT_OUTPUT_CONVENTIONS.md`.

### Skills

- **project-documentation-archivist** (`content`) — v2.1.0. Catalog files now go to
  `.coferlandia/catalog/` and archived sources to `.coferlandia/archive/YYYY/` instead
  of `docs/catalog/` and `docs/archive/`. Standard repo artifacts (README.md, AGENTS.md,
  RUNBOOK.md) remain at the project root. HISTORY.md, TODO.md, and DECISIONS.md go to
  `.coferlandia/`.
- **coferlandia-software-dev** (`engineering`) — v2.3.0. Documentation artifacts default
  to `.coferlandia/` when no archivist structure exists in the target repo.
- **skill-repository-versioning** (`meta`) — v1.1.0. Explicit output location added
  (in-place repo management, no `.coferlandia/` needed).
- **using-coferlandia-skills** (`meta`) — v1.1.0. Explicit output location added (no
  file artifacts generated).
- **sagan-scientific-debunker** (`content`) — v1.2.0. Explicit output location added
  (conversation-only, no files).

### Protocol

- `ARTIFACT_OUTPUT_CONVENTIONS.md` — new single source of truth for output paths.
- `HOW_TO_CREATE_SKILLS.md` — references the new convention in prerequisites and Step 4.
- `SKILL_TEMPLATE.md` — includes `## Output Location` / `### Output Exceptions` sections.

## v1.1.0 (2026-07-05)

### Skills

- **coferlandia-software-dev** (`engineering`) — v2.2.0. Adds optional supervisory-agent role to Step 2, with explicit mode selection at task start, mandatory execution context package, structured checkpoint contract, role & authority boundary, and audit trail. No changes to Steps 1, 3, 4, or 5.
- **coferlandia-software-dev** (`engineering`) — v2.1.0. Adds commit proposal + explicit approval as Step 5.5, test-results-report requirement before proposing a commit, push never automatic, and optional integration with `project-documentation-archivist` for documentation updates (HISTORY.md, TODO.md, DECISIONS.md, RUNBOOK.md, AGENTS.md).
- **coferlandia-software-dev** (`engineering`) — v2.0.0. Complete redesign into a multi-role engineering workflow with Developer, Debugger, Code Reviewer, and Commit Prep modes. Adds strict mode detection, control-authority abstraction, code review protocol, and commit preparation gates. Replaces v1.x workflow entirely.
- **coferlandia-software-dev** (`engineering`) — v1.0.0. Initial development process skill: mandatory study → plan → implement → review → test/docs/commit workflow.
- **using-coferlandia-skills** (`meta`) — v1.0.0. First meta-skill: checks `skills/INDEX.md` and invokes matching skills before responding to any task.
- **skill-repository-versioning** (`meta`) — v1.0.0. Pre-commit checklist: update index, classify change, bump per-skill vs. repo-wide release versions correctly.
- **project-documentation-archivist** (`content`) — v2.0.0. Evidence-first project knowledge base with managed blocks, deterministic source indexing, open questions, module manifests, and incremental processing.
- **sagan-scientific-debunker** (`content`) — v1.1.0. Adds systematic structured claim analysis and stronger source hierarchy.

### Protocol

- `HOW_TO_CREATE_SKILLS.md` — added a decision tree for per-skill vs. repo-wide version bumps; linked `superpowers:writing-skills` in Step 3; added "adding a skill" checklist.
- `VERSIONING.md` — added per-skill vs. repo-wide versioning examples, dirty-worktree note, release commit checklist.
- `CHANGELOG.md` — added historical entry guidance, documented the initial repo-wide release history as v1.0.0, added same-change-line multiple skill version bump guidance.
- `SKILL_TEMPLATE.md` — added `{category}` and `{status}` placeholders to metadata; added error-handling and gotchas guidance; clarified external tools in references section.

### Repository

- GitHub Actions CI validates all skills and checks version drift on push/PR (including Windows and Linux runners).
- The repository tracks its version through `.version-bump.json`.
- Added `RELEASE-NOTES.md` to keep detailed release history out of `README.md`.

## v1.0.0 (2026-07-04)

- Established the reusable Coferlandia skill repository protocol.
- Added Apache-2.0 licensing and repository-level author/license/version policy.
- Added `_protocol/` templates and `validate_skill.py` tooling.
- Added first four canonical skills under `skills/`.
