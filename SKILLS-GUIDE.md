# Coferlandia Skills Guide

A human-oriented guide for deciding which skill or delivery controller fits a task. It explains selection, ownership, and composition without duplicating lifecycle metadata.

Use [`skills/INDEX.md`](./skills/INDEX.md) as the canonical Agent Skill inventory. Use [`prompts/INDEX.md`](./prompts/INDEX.md) for the repository-addressable Chat delivery controllers.

## Selection principles

- Choose the narrowest skill or prompt that owns the required outcome.
- Compose controllers only when the task crosses responsibility boundaries.
- Planning defines work; development changes code; independent Review evaluates one exact delta; Qualification proves one exact candidate; Integration merges/closes ordinary delivery; Release qualifies and promotes an aggregate release candidate; publication gives one exact integrated commit a formal release identity.
- Explicit emergency remediation is separate from ordinary bug development: `hotfix` may orchestrate repository-approved owners but never bypass their safeguards.
- Shared SDLC authority is runtime-neutral: execution is Human-supervised or Controller-supervised, and an authorized controller receives only explicitly granted capabilities. Project Orchestrator is one bundled implementation, not a required controller schema.
- Durable project knowledge, product-knowledge coverage, operational work state, and cross-project architecture memory have different owners.
- Chat prompts and local Agent Skills are different execution surfaces even when they implement the same semantic stage.
- For development Qualification, `local-ci` is `LOCAL`, while resolved Chat `ci` is `GITHUB_NATIVE`; standalone `chat coder` resolves that GitHub-native stage through its declared default sequence.
- For release Qualification, `local-release` is `LOCAL`, while explicit `chat-release` is `GITHUB_NATIVE`.
- No LOCAL/GITHUB_NATIVE surface silently falls back to the other.

## Agile engineering responsibilities

Apply the framework through the existing contracts rather than introducing another lifecycle or mandatory agent hierarchy.

| Responsibility | Authoritative contract |
|---|---|
| Product intent, priorities, work refinement and tracking | [Coferlandia Project Manager](./skills/ops/coferlandia-project-manager/SKILL.md) |
| Material architecture decisions | [The Architect](./skills/engineering/the-architect/SKILL.md) |
| Technical analysis, implementation, test impact and review roles | [Software Development](./skills/engineering/software-development/SKILL.md) |
| Authorized control, validation evidence and delivery boundaries | [Delivery Protocol](./_protocol/delivery/DELIVERY_PROTOCOL.md) |
| Durable project knowledge | [Project Documentation Archivist](./skills/content/project-documentation-archivist/SKILL.md) |

Work-item acceptance criteria describe the requested outcome. Readiness to execute comes from the applicable approved work contract; Analyst decomposition is optional when the contract is already executable. The shared delivery contracts establish the quality, evidence, independent review and Integration obligations. Ordinary completed development closes at verified Integration; release, deployment and operational acceptance remain separately governed.

Choose the smallest sufficient increment and refine it proportionately. Use the selected tracking and execution surface to manage capacity and inspect outcomes; this guide does not prescribe additional board states, a scheduler, or an automated work-in-progress policy.

## Skill System

| Skill | Use when | Delivers | Boundary |
|---|---|---|---|
| [`using-project-skills`](./skills/meta/using-project-skills/) | Installed project skills may apply to the current task. | Correct skill discovery and invocation before work begins. | Routes the task; it does not perform the domain work. |
| [`skill-repository-versioning`](./skills/meta/skill-repository-versioning/) | A skill-repository change is being prepared for commit or release. | Reconciled index, skill versions, repository version, and release metadata. | Does not design or validate the skill's domain behavior. |
| [`project-skill-miner`](./skills/meta/project-skill-miner/) | A project contains recurring operational procedures worth preserving as local skills. | Evidence-based skill proposals and approved project-local skills. | Rejects speculative or obsolete procedures unsupported by current project evidence. |
| [`coferlandia-skill-toolsmith`](./skills/meta/coferlandia-skill-toolsmith/) | A skill should become more deterministic, economical, and automation-friendly. | One unified Python CLI plus a skill contract rewired around it. | Explicit invocation only; semantic judgment remains with the model. |
| [`coferlandia-config-toolsmith`](./skills/meta/coferlandia-config-toolsmith/) | A project's existing configuration should become safe and economical for agents and developers to operate through one standard interface. | A native or Python-fallback configuration CLI, static contract, adapters, candidate ledger, generated agent handbook, and conformance tests. | Explicit invocation only; it adapts existing native stores and never creates a shadow configuration source. |
| [`coferlandia-ci-adapter`](./skills/meta/coferlandia-ci-adapter/) | A repository must expose its real local/GitHub Qualification facts to Coferlandia's generic CI controllers. | One validated/fingerprinted `.coferlandia/ci/profile.json` shared by generic Chat and Local qualification/release controllers. | Adapts existing scripts/workflows; it does not run CI, merge, release, or copy generic controllers into the project. |

## Project Knowledge and Architecture

| Skill | Use when | Delivers | Boundary |
|---|---|---|---|
| [`project-documentation-archivist`](./skills/content/project-documentation-archivist/) | Project documentation is fragmented, stale, missing, or mixed with work history. | Canonical present-state documentation, agent constraints, decisions, runbooks, and source traceability. | GitHub owns active work state; the Architect owns cross-project architecture memory. |
| [`product-knowledge-sync`](./skills/content/product-knowledge-sync/) | Implemented product behavior must be reconciled with Help, support, operator, developer, commercial, or release knowledge; drift must be audited; or an opted-in release needs documentation readiness verification. | Agentic `impact`/`audit` evidence plus deterministic profile/report validation, candidate-bound fingerprints, stale-evidence rejection, and PASS/BLOCKED verification. | Owns reconciliation/coverage only: no shadow product truth, no automatic doc rewriting, no implicit Archivist dependency, and no release gate without repository opt-in. |
| [`the-architect`](./skills/engineering/the-architect/) | An initiative has material architectural risk, shared contracts, migrations, security, reliability, or reusable-component implications. | Architecture Preflight, a passed or blocked Architecture Gate, concise addenda, and durable architecture evidence. | Not for routine localized work, generic review, or in-project documentation maintenance. |

## Software Delivery

| Skill / controller | Use when | Delivers | Boundary |
|---|---|---|---|
| [`coferlandia-project-manager`](./skills/ops/coferlandia-project-manager/) | A rough idea, requirement, document, or bug cluster must become a coherent initiative. | Initiative WHAT/WHY, scope, acceptance criteria, execution strategy, optional Product Knowledge Impact handoff, and one authoritative Epic or local contract. | Does not perform technical decomposition, implementation, Product Knowledge reconciliation, review, or Git integration. |
| [`software-development`](./skills/engineering/software-development/) | Code work needs analysis, implementation, debugging, executable-plan execution, fixes, or independent review. | Bounded role execution through Analyst, Developer, Debugger, Coding Agent, Fix Agent, and Code Reviewer, preserving explicit Product Knowledge Impact when supplied. | Does not invent product-documentation semantics, portfolio planning, or controller-specific Git lifecycle operations. |
| [`project-orchestrator`](./skills/ops/project-orchestrator/) | An approved direct plan or Analyst task graph must run through a controlled local delivery lifecycle. | Contract materialization, claims, Git/worktrees, commits, reviews, traceability, final PR, explicit integration, and cleanup. | Executes approved contracts; it does not silently re-plan or redesign them. |
| [`local-ci`](./skills/engineering/local-ci/) | Development Qualification is executed through an Agent Skills/local surface for a durable READY_FOR_CI candidate. | LOCAL strategy READY_FOR_MERGE evidence for exact candidate/base/profile. | Invocation selects LOCAL; it never runs GitHub-native CI as fallback or merges. |
| [`local-release`](./skills/engineering/local-release/) | One exact release candidate must use the LOCAL release surface. | LOCAL READY_FOR_RELEASE evidence plus repository-approved release completion using the shared publisher. | Never falls back to GitHub-native release Qualification and never deploys. |
| [`chat-planner`](./prompts/chat-planner.md) | A user wants to explore an idea, source document, problem or existing work. | Collaborative design and approved canonical work contract, decision or blocker. | Read-only exploration; publication and execution require distinct authority; no implicit dispatch. |
| [`chat-coder`](./prompts/chat-coder.md) | Development is being driven from Chat. | Standalone `chat coder` completes Development -> GITHUB_NATIVE Qualification -> Integration; `chat dev` produces the Draft PR plus durable READY_FOR_CI only. | Stage authority remains separated; explicit `+` composition overrides the standalone default. |
| [`chat-reviewer`](./prompts/chat-reviewer.md) | One PR or branch needs a concise independent review against its authoritative contract. | Exact head/base-bound findings plus READY/NOT_READY, published once to the resolved canonical destination when one exists, otherwise returned canonically inline. | Read-only except review publication; does not run validation, implement fixes, or infer a next stage. |
| [`ci`](./prompts/ci.md) | GitHub-native development Qualification is resolved from Chat, either directly, by explicit composition, or by the standalone Chat Coder default. | GITHUB_NATIVE READY_FOR_MERGE evidence. | Does not run Local CI or merge. |
| [`merge`](./prompts/merge.md) | An already-qualified development candidate must be integrated from Chat. | Repository-approved Integration, explicit work-item closeout, and COMPLETE. | Never executes CI; stale qualification returns REQUALIFICATION_REQUIRED and failed post-merge Issue closure returns CLOSEOUT_BLOCKED. |
| [`chat-release`](./prompts/chat-release.md) | One exact release candidate must use GitHub-native release Qualification and promotion. | GITHUB_NATIVE READY_FOR_RELEASE, repository-approved release integration, and publication through the shared publisher. | Does not invoke `ci`, fall back to LOCAL, or deploy. |
| [`hotfix`](./prompts/hotfix.md) | An explicit urgent bug/incident should take the repository-approved emergency path from Issue/report through production stabilization. | Durable HOTFIX state, exact emergency candidate, and mandatory permanent-fix follow-up when the production correction is only temporary. | Explicit invocation only; delegates Development/Qualification/Integration/publication and fails closed instead of weakening safeguards. |
| [`coferlandia-release-publisher`](./skills/ops/coferlandia-release-publisher/) | An exact existing commit must become, dry-run, verify, or resolve as a formal product release. | Semantic-version plan, exact annotated tag, GitHub Release, optional artifacts/provenance, consistency verification, and a normalized machine-readable release contract. | Owns Commit -> Release only; it does not qualify a release candidate or deploy. |
| [`coferlandia-deploy`](./skills/ops/coferlandia-deploy/) | A published immutable release must reach a repository-declared environment through its approved deployment authority. | Exact release/SHA binding, idempotent HEALTHY re-entry, terminal deployment evidence, and fail-closed provider delegation. | Owns release -> deployment-authority handoff only; no publication, host command fallback, or provider-state duplication. |

## Configuration Operations

| Skill | Use when | Delivers | Boundary |
|---|---|---|---|
| [`coferlandia-config-devops`](./skills/ops/coferlandia-config-devops/) | A user describes a configuration outcome in natural language after Config Toolsmith has prepared the repository. | Config Operator Execute Mode for direct CLI operation and control-tower Guide Mode for exact remote instructions, with plans, hashes, validation, activation, and rollback. | Consumes the generated contract and CLI; it does not edit native files directly, invent fields, promote candidates, or change adapters. |

## Evidence and Critical Reasoning

| Skill | Use when | Delivers | Boundary |
|---|---|---|---|
| [`sagan-scientific-debunker`](./skills/content/sagan-scientific-debunker/) | A claim, article, report, or news item requires scientific scrutiny. | Evidence map, source-quality assessment, calibrated confidence, and traceable conclusions. | Does not manufacture certainty or advocate beyond the available evidence. |

## Common compositions

```text
Controlled delivery:       Project Manager -> optional Architect -> optional Product Knowledge Impact -> Analyst/direct plan -> authorized controller -> development roles
Product knowledge audit:   Product Knowledge Sync audit -> owner handoffs -> optional Archivist/Evangelist execution
Product release gate:      opted-in repository Qualification -> Product Knowledge Sync verify -> normal CI/release controller
Chat delivery:             chat coder (default -> chat-coder -> ci -> merge)
Independent Chat review:   exact PR/branch -> chat-reviewer -> READY | NOT_READY
Mixed local qualification: chat coder + local ci + merge
GitHub-native release:     exact release candidate -> chat-release -> Release Publisher internally
LOCAL release:             exact release candidate -> local-release -> Release Publisher internally
Emergency remediation:     hotfix -> repository-approved development/qualification/integration -> optional Release Publisher -> optional coferlandia-deploy -> HOTFIX_STABILIZED -> closeout
Direct publication:        exact integrated commit -> Release Publisher
Direct deployment:         immutable release + expected SHA -> coferlandia-deploy -> declared deployment authority
Knowledge recovery:        Archivist -> optional Project Skill Miner
Skill mechanization:       Existing skill -> Skill Toolsmith -> Skill Repository Versioning
Configuration tooling:     Config Toolsmith -> Config DevOps
CI repository adaptation:  CI Adapter -> one repo profile -> Chat/Local development or release Qualification
```

Explicit `+` delivery composition is exact and left-to-right for ordinary development/release surfaces. A single standalone alias may expand only through a sequence declared in the prompt registry; standalone `chat coder` uses that mechanism for Development -> GITHUB_NATIVE Qualification -> Integration, while `chat dev` remains Development-only. The explicitly invoked `hotfix` controller is a bounded orchestration surface: it may call repository-approved owners as part of its emergency lifecycle, but it does not absorb or weaken their contracts. Missing stages are never inferred from READY state, and `LOCAL`/`GITHUB_NATIVE` strategies never silently fall back to one another. `READY_FOR_CI`, `READY_FOR_MERGE`, `READY_FOR_RELEASE`, and HOTFIX state are evidence, not permission to invent an undeclared next surface.

For ordinary delivery, Integration completion is tied to the repository-approved target ref rather than to the repository default branch: after a verified merge to that target, `merge` explicitly closes and re-verifies the associated work item before returning `COMPLETE`.

## Canonical documents

- [`skills/INDEX.md`](./skills/INDEX.md) is the only Agent Skill inventory and status catalog.
- [`prompts/INDEX.md`](./prompts/INDEX.md) and [`prompts/registry.json`](./prompts/registry.json) own the Chat controller registry/aliases.
- Each skill's `SKILL.md` is its complete operational contract.
- `_protocol/delivery/` owns shared Independent Review / READY_FOR_CI / READY_FOR_MERGE / READY_FOR_RELEASE / HOTFIX / requalification semantics.
- This guide explains selection and composition; it does not redefine behavior.
- [`AGENTS.md`](./AGENTS.md) remains the entry point for agents maintaining or consuming the repository.