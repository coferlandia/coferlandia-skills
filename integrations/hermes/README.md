# Hermes reference integration

This directory defines the optional public integration between **Coferlandia Skills** and a compatible
**Hermes Agent** installation.

Hermes is a consumer of Coferlandia's runtime-independent SDLC contracts. The integration does not
make Hermes a dependency of Coferlandia Skills and does not require any particular host, cloud,
container topology, messaging gateway, model provider, or organization-specific infrastructure.

## Status

This is the **candidate integration contract**.

The public Hermes interfaces documented for **Hermes Agent v0.23.4** have been reviewed for the
capabilities used here. Clean-room installation and end-to-end acceptance are still required before
this guide can call that combination verified.

| Component | Candidate baseline | Status |
|---|---|---|
| Coferlandia Skills | exact repository revision containing this guide; record it with `git rev-parse HEAD` | candidate |
| Hermes Agent | v0.23.4 | candidate; public interfaces reviewed |
| Hermes Agent Docker | v0.23.6 | separate Docker candidate; public Docker/gateway/Kanban interfaces reviewed, runtime acceptance pending |
| Other Hermes versions | capability-equivalent versions may work | unverified until tested |

Do not infer compatibility from a higher or lower version number alone. A version is supported only
when the required capabilities below exist and the corresponding validation has passed.

## What this integration owns

The integration defines how an operator or agent can:

1. inspect an existing Hermes environment without modifying it;
2. classify the intended execution mode;
3. verify that the required Hermes capabilities are present;
4. prepare a bounded integration plan, backup strategy, and rollback path;
5. request explicit approval before mutation;
6. provision pinned Coferlandia artifacts through the separately documented provisioning contract;
7. validate discovery, authority, isolation, recovery, and end-to-end delivery;
8. report the exact resulting versions, evidence, limitations, and maintenance procedure.

The integration is split into small public contracts:

- [AGENTS.md](./AGENTS.md) — read-only discovery, compatibility assessment, planning, approval, and
  fail-closed handoff;
- [PROVISIONING.md](./PROVISIONING.md) — approved immutable-revision staging, source integrity,
  Agent Skills activation, controller accessibility, reexecution, and rollback;
- [WORKFLOW.md](./WORKFLOW.md) — Human-supervised invocation and the persistent Controller-supervised
  native-Kanban workflow, including review, deduplication, recovery, Qualification, and Integration
  handoffs;
- [VALIDATION.md](./VALIDATION.md) — reproducible security/conformance probes, applicability,
  fail-closed criteria, safe evidence capture, and cleanup;
- [CLEANROOM.md](./CLEANROOM.md) — trusted disposable acceptance laboratory for executing the
  selected clean-room matrix and producing sanitized exact-version evidence;
- [docker/README.md](./docker/README.md) — portable Docker Compose provisioning and lifecycle surface for Human-supervised and Controller-supervised installations.

The clean-room laboratory must still execute successfully before this candidate can be called
verified. Final support/maintenance publication remains a separate later stage.

## Architectural boundary

Coferlandia Skills remains authoritative for:

- SDLC roles and responsibilities;
- planning and architecture gates;
- implementation scope and validation;
- exact-candidate independent review;
- Qualification and Integration evidence;
- Git and work-item closeout authority.

Hermes may provide:

- profiles and persistent agent state;
- Agent Skills discovery;
- terminal/workspace execution;
- optional Kanban coordination and recovery;
- provider/model execution;
- optional dashboard and messaging surfaces.

Runtime state never grants SDLC authority. A profile, Kanban status, successful run, or terminal task
does not by itself authorize commit, push, merge, release, deployment, or work-item closeout.

See the canonical framework contracts rather than duplicating them here:

- [Repository operating model](../../README.md)
- [Software-development contract](../../skills/engineering/software-development/SKILL.md)
- [Chat controller bootstrap](../../prompts/BOOTSTRAP.md)
- [Chat controller registry](../../prompts/registry.json)
- [Vendor integrity contract](../../_protocol/distribution/VENDORING.md)

## Integration modes

### Minimum: Human-supervised

Use this mode when a human directly controls planning approval and consequential Git/integration
decisions.

Required capabilities:

- a working Hermes CLI/profile;
- a configured model/provider selected by the operator;
- Agent Skills discovery compatible with the Coferlandia public skill layout;
- access to the authorized repository/workspace and its validation tools;
- pinned Coferlandia Skills and Chat controller artifacts reachable from the execution environment;
- explicit human authority under the existing Coferlandia contracts.

This mode does **not** require Kanban, GitHub, Docker, SSH, a dashboard, or a messaging gateway unless
the selected project workflow independently requires them.

### Persistent: Controller-supervised reference mode

Use this mode when Hermes provides persistent coordination for multiple bounded roles.

Required capabilities include everything from Human-supervised mode plus:

- distinct persistent profiles where role separation is required;
- an explicit workspace and isolation boundary appropriate to each role;
- native Kanban support with persistent/recoverable task state;
- stable work identity and duplicate-work prevention;
- an independent reviewer execution path;
- explicit Integration authority outside ordinary implementation/review task terminality.

This guide deliberately does not treat profiles as sandboxes. Hermes v0.23.4 documents profiles as
separate state homes; filesystem isolation is configured separately.

## Hermes capability notes for v0.23.4

The candidate baseline relies on the following public Hermes behavior.

### External Agent Skills directories

Hermes can scan shared Agent Skills directories through `skills.external_dirs`. Paths support home
and environment-variable expansion.

Important constraints:

- external directories are not a write-protection boundary;
- name resolution uses the documented precedence
  `project -> local -> skills.create_dir -> external_dirs`;
- a higher-precedence skill with the same name can shadow the intended pinned copy;
- a configured external directory that does not exist can be skipped without making discovery fail.

Therefore the integration must verify the **effective** skill source, not merely the presence of a
directory.

Tagged upstream reference:
[Hermes v0.23.4 skills documentation](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/features/skills.md).

### Skill mutation controls

Hermes v0.23.4 provides `skills.write_approval` for `skill_manage` writes and
`hermes curator lock <skill>` for per-skill locking.

The integration must not treat `skills.write_approval` alone as a filesystem security boundary:
the tagged documentation explicitly distinguishes it from direct generic file/terminal edits.
Provisioning and validation therefore need an explicit protection strategy for canonical versioned
artifacts.

### Profiles, workspaces, and isolation

Hermes profiles keep separate persistent state, but profile creation can inherit model/authentication
state. Hermes v0.23.4 provides `--isolated-auth` and `--no-credentials` choices during profile
creation.

A profile is not a sandbox. `terminal.cwd` controls the starting workspace, while filesystem
isolation is a separate terminal/sandbox concern.

Tagged upstream reference:
[Hermes v0.23.4 profiles documentation](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/profiles.md).

### Kanban orchestration

Kanban is required only for the persistent reference mode.

Hermes v0.23.4 defaults `kanban.auto_decompose` to `true` for Triage work. The controlled
reference workflow must not silently depend on automatic decomposition. The role/workflow contract
will define explicit admission and orchestration behavior before that mode is considered verified.

Tagged upstream reference:
[Hermes v0.23.4 Kanban documentation](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/features/kanban.md).

### Terminal backends

Hermes supports multiple execution topologies. Its v0.23.4 quickstart documents local operation and
sandbox-oriented Docker or SSH terminal backends.

The Coferlandia integration specifies required capabilities and security properties rather than
prescribing one topology.

Tagged upstream reference:
[Hermes v0.23.4 quickstart](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/getting-started/quickstart.md).

## Conditional components

The following are optional unless the selected execution mode or target repository requires them:

- GitHub;
- Hermes Kanban;
- Webapp/dashboard;
- Telegram or another messaging gateway;
- Docker;
- SSH;
- any particular model provider;
- any particular CI provider;
- any particular host or cloud platform.

## Public-data rule

All reusable documentation, examples, templates, tests, and acceptance evidence for this integration
must be safe for a public repository.

Use synthetic identities and placeholders. Never publish:

- real hostnames, domains, IP addresses, usernames, repository allowlists, or deployment paths from a
  private installation;
- API keys, OAuth material, bot tokens, SSH keys, cookies, or other credentials;
- private repository or issue data;
- organization-specific topology presented as a universal requirement.

Installation-specific state belongs to the consuming environment.

## Current implementation boundary

The public integration currently defines:

- compatibility discovery and approval through [AGENTS.md](./AGENTS.md);
- versioned source and Agent Skills provisioning through [PROVISIONING.md](./PROVISIONING.md);
- Human-supervised and persistent Controller-supervised execution through [WORKFLOW.md](./WORKFLOW.md);
- security/conformance verification through [VALIDATION.md](./VALIDATION.md);
- clean-room acceptance execution through [CLEANROOM.md](./CLEANROOM.md) and the trusted manual
  GitHub Actions laboratory it defines.

The provisioning contract uses immutable revision staging: exact public source checkout, source-byte
manifest verification, a dedicated flattened Agent Skills runtime directory, preservation of existing
Hermes external directories, explicit effective-discovery checks, and reference-based rollback.

The workflow contract uses explicit work admission, stable idempotency keys, bounded native Kanban
coordination, Development-only `chat dev`, distinct `chat reviewer`, and a dependent
`gh ci + merge` Delivery card. Kanban terminality never grants Git or work-item-closeout authority.

The validation contract defines reproducible positive/negative probes and requires unsupported or
unproven guarantees to remain `UNVERIFIED` rather than being inferred from configuration.

The clean-room procedure and trusted laboratory are now defined, but runtime acceptance evidence is
still required. Final public support status remains a separate later stage. Until a complete
clean-room run is integrated as durable evidence:

- treat v0.23.4 as a reviewed **candidate**, not a fully verified integration;
- treat successful provisioning/workflow/conformance configuration as candidate evidence, not proof
  that the clean-room runtime matrix passed;
- do not infer support for Human-supervised mode, another backend, another provider/model, or another
  Hermes version from the existence of the laboratory.

## Success criterion

The integration is ultimately successful when an agent with access only to public documentation and
operator-approved inputs can reproduce the selected integration mode, preserve existing state,
demonstrate the required security and SDLC invariants, recover safely from interruption, and report
inspectable evidence without requiring author-specific knowledge.
