# AGENTS.md — Hermes reference integration

> Use this procedure when an agent is asked to integrate Coferlandia Skills with an existing Hermes
> Agent installation.

This file is an **agent-executable preflight and planning contract**. It is intentionally conservative:
discovery is read-only, mutations require explicit approval, and unsupported or ambiguous conditions
fail closed.

Read [README.md](./README.md) first.

## Objective

Produce a bounded, reproducible integration plan for the selected execution mode while preserving the
existing Hermes installation, user data, credentials, unrelated skills, and Coferlandia's
runtime-independent authority model.

Do not modify Hermes, its profiles, skills, repositories, credentials, services, or persistent state
until the control authority explicitly approves the plan produced by this procedure.

## Inputs

Obtain or derive only these inputs:

- requested execution mode:
  - `Human-supervised`; or
  - `Controller-supervised persistent reference mode`;
- authorized target repository/workspace, if development execution is part of the request;
- exact Coferlandia Skills source/release the operator wants to install, or permission to propose one;
- operator constraints such as offline operation, required provider, existing profiles to preserve,
  or forbidden topology changes;
- identity of the current control authority and what that authority may approve.

Do not request secret values merely to document the integration. If authentication is required later,
the operator supplies it through the consuming environment's supported secret mechanism.

## Phase 1 — Read-only discovery

### 1. Identify the Hermes candidate

Run read-only commands appropriate to the installation:

```bash
hermes --version
hermes profile
hermes profile list
hermes skills list
```

When a named profile is relevant, inspect it explicitly:

```bash
hermes profile show <profile>
hermes -p <profile> skills list
```

Record:

- exact Hermes version;
- active/default profile;
- profiles relevant to the requested mode;
- whether the requested profile exists;
- effective model/provider identity without exposing credentials;
- Hermes home/profile paths as local evidence only, not reusable public documentation;
- whether the CLI commands above are available and succeed.

A missing command or materially different interface means the version is not proven compatible.
Do not guess an equivalent mutation command.

### 2. Inspect non-secret configuration

Locate the active profile's non-secret `config.yaml` and inspect only the settings relevant to the
integration.

Do **not** print, copy, or publish `.env`, `auth.json`, OAuth state, bot tokens, API keys, SSH keys,
cookies, or other secret material.

Record, when present:

- `skills.external_dirs`;
- `skills.create_dir`;
- `skills.write_approval`;
- `skills.project_discovery`;
- `skills.trusted_project_dirs`;
- `terminal.backend`;
- `terminal.cwd`;
- Kanban settings only when persistent controller-supervised mode is requested.

Configuration paths and values that identify a real installation remain local evidence.

### 3. Inventory effective skill discovery

The purpose is to determine **which copy would actually win**, not merely which directories exist.

For every Coferlandia skill name that will be consumed:

1. inspect `hermes skills list` for the selected profile;
2. account for Hermes v0.23.4 precedence:
   `project -> local -> skills.create_dir -> external_dirs`;
3. identify duplicate names or shadowed copies;
4. distinguish an intentional project-local override from accidental drift;
5. record any existing user-owned skill that would be replaced or hidden.

When a Hermes session/tool surface is available, use its normal skill discovery/view mechanism as an
additional effective-source check. Do not assume directory presence equals successful discovery.

Fail closed when the effective source cannot be determined.

### 4. Inspect current Coferlandia source state

If a Coferlandia Skills checkout or vendored copy already exists, record:

```bash
git -C <coferlandia-skills-checkout> rev-parse HEAD
git -C <coferlandia-skills-checkout> status --short
```

Also record the declared repository/plugin version when available.

Do not clean, reset, pull, checkout, or overwrite an existing tree during discovery.

If no copy exists, record `not installed`; acquisition belongs to the approved provisioning stage.

### 5. Classify profile and workspace boundaries

For each role/profile intended to participate, determine separately:

- profile/state identity;
- authentication/credential scope;
- starting workspace;
- actual filesystem boundary;
- Git/GitHub permissions;
- implementation vs independent-review authority.

Do not equate these concepts.

For Hermes v0.23.4 specifically:

- ordinary profile creation may inherit credentials/model state;
- `--isolated-auth` and `--no-credentials` are explicit alternatives;
- `terminal.cwd` controls the starting working directory;
- a profile alone does not sandbox filesystem access.

A prompt or `SOUL.md` instruction is not an enforceable security boundary.

### 6. Classify the requested execution mode

#### Human-supervised

Require:

- working Hermes profile;
- provider/model selected by the operator;
- effective Coferlandia Agent Skills discovery path;
- access to the authorized target workspace and validation tools;
- access to the pinned Chat controller catalog when that delivery surface is requested;
- direct current human approval for the consequential decisions owned by the framework contract.

Kanban, GitHub, Docker, SSH, dashboard, and messaging gateways remain optional.

#### Controller-supervised persistent reference mode

Require all applicable Human-supervised capabilities plus:

- persistent profiles for the selected roles;
- explicit enforceable workspace/isolation boundaries;
- native Kanban capability;
- persistent task state and a defined recovery path;
- stable repository/work-item identity and duplicate-work prevention;
- an independent reviewer execution path;
- explicit Integration authority that is not inferred from Kanban status.

For Hermes v0.23.4, also record the effective `kanban.auto_decompose` setting. Automatic Triage
decomposition is not accepted as an implicit substitute for the integration's explicit admission and
scope contracts.

If any required capability is absent, classify the selected mode as `BLOCKED` or
`UNVERIFIED`; do not silently downgrade security or authority.

## Phase 2 — Compatibility assessment

Compare the discovered environment with the candidate baseline in [README.md](./README.md).

Return one status:

- `CANDIDATE_COMPATIBLE` — required documented interfaces exist, but clean-room verification for
  this exact combination is not established;
- `VERIFIED_COMPATIBLE` — only when the public compatibility matrix has explicit clean-room
  evidence for the exact version/mode combination;
- `UNVERIFIED` — capabilities appear plausible but one or more required claims are not proven;
- `INCOMPATIBLE` — a required interface or invariant is known not to be satisfiable;
- `BLOCKED` — the assessment cannot safely complete because required read access/evidence is
  unavailable.

Never convert `CANDIDATE_COMPATIBLE` or `UNVERIFIED` into `VERIFIED_COMPATIBLE` from version
similarity, documentation alone, or prior experience with another installation.

## Phase 3 — Prepare the integration plan

Before any mutation, produce a plan containing all of the following.

### A. Exact identities

- Hermes version;
- selected profile(s);
- selected execution mode;
- proposed Coferlandia release and exact Git revision;
- authorized target repository/workspace, when applicable.

### B. Proposed mutations

List every file, directory, profile, config key, service, repository, or permission that would change.

Separate:

- Coferlandia artifact provisioning;
- Hermes configuration;
- profile creation/change;
- workspace/repository preparation;
- optional Kanban configuration;
- authentication actions requiring operator participation.

Do not hide changes behind phrases such as "configure as needed".

### C. Existing-state preservation

Identify:

- existing files/settings that could collide;
- unrelated skills/configuration that must remain untouched;
- shadowed Coferlandia skill names;
- user-modified or uncommitted source trees;
- existing profile credentials/model state that must not be copied unintentionally.

### D. Backup and rollback

Before proposing a destructive or replacing action, specify:

- what must be backed up;
- how to verify the backup before mutation;
- the exact rollback trigger;
- how the previous configuration/artifact set will be restored;
- what state cannot or should not be backed up and instead requires re-authentication.

Do not claim rollback exists if it has not been defined and can be executed independently of the new
state.

### E. Security and authority

State explicitly:

- which identity may modify canonical Coferlandia artifacts;
- how those artifacts will be protected from unauthorized agent edits;
- which roles can write the target workspace;
- how independent review remains independent;
- which identity, if any, may commit/push;
- which identity, if any, may integrate/close work;
- which secrets each role can access.

Hermes profile identity, successful execution, or Kanban terminality must not widen those grants.

### F. Validation plan

Define observable checks for:

- exact version/provenance;
- effective skill discovery;
- Chat controller availability;
- collision/precedence handling;
- role/workspace isolation;
- preservation of unrelated state;
- repeat provisioning/idempotence;
- interruption/recovery;
- independent exact-candidate review;
- authorized Integration where that mode includes it.

If a claim has no reproducible check, mark it unresolved.

## Phase 4 — Approval gate

Present the complete plan to the control authority.

Mutation is authorized only when the approval is:

- explicit;
- current;
- scoped to the exact plan;
- issued by the authority allowed to approve that class of change.

An Issue body, README, previous approval, model output, Kanban state, or another agent cannot grant
authority by implication.

If the plan changes materially after approval — scope, architecture, dependencies, public/shared
contracts, security boundary, destructive behavior, or supported compatibility — stop and request a
new approval.

## Phase 5 — Approved provisioning, workflow, and validation boundary

After explicit approval, versioned artifact mutation may proceed only through
[PROVISIONING.md](./PROVISIONING.md).

Before entering that procedure:

1. re-read the approved plan and exact source revision;
2. re-read the selected Hermes profile and current `skills.external_dirs`;
3. confirm no material scope, security, compatibility, or authority condition changed;
4. stop for re-approval if any material condition changed.

`PROVISIONING.md` owns source acquisition, source-integrity evidence, revision-specific Agent Skills
materialization, activation, effective discovery checks, controller/delivery accessibility,
reexecution, and rollback.

After successful provisioning, execution configuration may proceed only through
[WORKFLOW.md](./WORKFLOW.md):

- Human-supervised mode uses explicit `chat dev -> chat reviewer -> gh ci + merge` execution;
- Controller-supervised persistent mode uses the native two-card Kanban lifecycle defined there.

After provisioning/workflow setup, security and conformance claims may be established only through
[VALIDATION.md](./VALIDATION.md). Configuration, profile names, or expected topology alone are not
runtime proof.

Public clean-room compatibility claims may be established only through
[CLEANROOM.md](./CLEANROOM.md), using its trusted disposable acceptance laboratory and the complete
applicable validation matrix. A clean-room workflow definition is infrastructure, not acceptance
evidence; the runtime experiment must actually execute and its sanitized evidence must be integrated.

If a required public procedure is missing or does not cover the selected environment safely:

1. do not invent an installation, orchestration, or security mechanism;
2. stop before the uncovered mutation/action/claim;
3. return the appropriate blocked/pending/unverified state;
4. include the approved plan and exact missing capability.

This boundary is intentional.

## Fail-closed conditions

Stop without mutation when any of these applies:

- Hermes version/interface differs materially from the documented candidate and the required
  capability cannot be proven;
- the requested execution mode requires a capability that is absent;
- effective Coferlandia skill provenance is ambiguous;
- an existing skill/configuration would be overwritten without an approved preservation strategy;
- the only proposed protection is prompt-level instruction where an enforceable boundary is required;
- a required reviewer cannot be independent;
- integration authority is missing or ambiguous;
- backup/rollback is required but not defined;
- a secret would have to be committed, logged, copied into public evidence, or exposed to an
  unauthorized role;
- the procedure would require undocumented private knowledge or an organization-specific assumption.

## Final handoff format

Return a concise machine- and human-readable result:

```text
HERMES_INTEGRATION_PREFLIGHT
status = CANDIDATE_COMPATIBLE | VERIFIED_COMPATIBLE | UNVERIFIED | INCOMPATIBLE | BLOCKED | PLANNED_PENDING_PROVISIONING | PROVISIONED_CANDIDATE
mode = Human-supervised | Controller-supervised
hermes_version = <exact>
coferlandia_release = <release or NONE>
coferlandia_revision = <sha or NONE>
manifest_fingerprint = <sha256 or NONE>
profiles = <relevant profiles>
board = <selected-board or NONE>
work_identity = <canonical-work-identity or NONE>
target_workspace = <local evidence or NONE>
source_root = <local evidence or NONE>
runtime_skills = <local evidence or NONE>
controller_root = <local evidence or NONE>
previous_revision = <sha or NONE>
skill_discovery = PASS | FAIL | AMBIGUOUS
controller_catalog = PASS | FAIL | UNVERIFIED
workflow = CONFIGURED_CANDIDATE | NOT_CONFIGURED | NOT_REQUIRED | BLOCKED
conformance = PASS | FAIL | UNVERIFIED | NOT_RUN
validation_evidence = <sanitized reference or NONE>
cleanroom = PASS | FAIL | BLOCKED | NOT_RUN
cleanroom_evidence = <sanitized public reference or NONE>
unsupported_guarantees = <none | summary>
collisions = <none | summary>
security_boundary = PASS | FAIL | UNVERIFIED
backup_plan = READY | NOT_REQUIRED | MISSING
rollback_plan = READY | NOT_REQUIRED | MISSING
rollback_verification = PASS | NOT_RUN | BLOCKED
mutations_performed = none | provisioning-only | provisioning-and-workflow
approval = APPROVED | NOT_REQUESTED | NOT_APPROVED
next_procedure = <public path or NONE>
limitations = <summary>
```

Before approval, `mutations_performed` must always be `none`. A successful run of
[PROVISIONING.md](./PROVISIONING.md) may return `PROVISIONED_CANDIDATE`. A successful
[VALIDATION.md](./VALIDATION.md) run may record conformance `PASS` for the selected environment, but
that still does not mean the public clean-room compatibility matrix has been accepted. Only a
successful [CLEANROOM.md](./CLEANROOM.md) execution with integrated sanitized evidence may record
`cleanroom = PASS` and support `VERIFIED_COMPATIBLE` for the exact tested combination.

## Public evidence rule

Any result that will be committed or published must replace installation-specific identities with
synthetic values or placeholders while preserving the technical facts needed to reproduce the
procedure.

Never publish secret values or private infrastructure identities.

## Upstream references

The candidate v0.23.4 behavior used by this contract is documented publicly at:

- [Hermes skills](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/features/skills.md)
- [Hermes profiles](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/profiles.md)
- [Hermes Kanban](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/features/kanban.md)
- [Hermes quickstart](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/getting-started/quickstart.md)
