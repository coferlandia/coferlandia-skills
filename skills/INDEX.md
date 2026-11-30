# Skills Index — coferlandia-skills

> **Single source of truth for the skill inventory.** This is the only file that lists
> which skills exist and their status. Update only this file when adding, removing, or
> changing a skill — there are no mirror catalogs to sync by hand.
>
> **Row format (defined here, not repeated elsewhere):**
> `| [skill-name](RELATIVE_SKILL_PATH) | One-line description | {status} |`
> where `RELATIVE_SKILL_PATH` is `./{category}/{skill-name}/` and `status` is
> `draft | active | deprecated`. The path is relative to this file, which lives inside
> `skills/`.

---

## Meta

Skills about skills and about the repository itself: creating, auditing, structuring.

| Skill | Description | Status |
|-------|-------------|--------|
| [using-project-skills](./meta/using-project-skills/) | Check skills/INDEX.md and invoke a matching skill before responding to any task, instead of skipping the check | active |
| [skill-repository-versioning](./meta/skill-repository-versioning/) | Pre-commit checklist for a skill repository: sync the skill index, bump per-skill vs. repo-wide release versions correctly | active |
| [project-skill-miner](./meta/project-skill-miner/) | Extract current operational recipes from durable project knowledge plus GitHub development evidence and convert approved ones into project-local agent skills | active |
| [coferlandia-skill-toolsmith](./meta/coferlandia-skill-toolsmith/) | Explicit-invocation-only skill that analyzes a target skill, consolidates its deterministic behavior behind one unified Python CLI (scripts/<name>-cli.py), and rewires the skill to use it | active |
| [coferlandia-config-toolsmith](./meta/coferlandia-config-toolsmith/) | Explicitly builds a standardized, agent-operable configuration CLI and static contract over a project’s existing native configuration system without creating a shadow store | active |
| [coferlandia-ci-adapter](./meta/coferlandia-ci-adapter/) | Study a repository's real CI/testing contract and create one minimal `.coferlandia/ci/profile.json` shared by generic Chat and local Qualification controllers | active |

## Engineering

Code, infrastructure, architecture, debugging.

| Skill | Description | Status |
|-------|-------------|--------|
| [software-development](./engineering/software-development/) | Routes broad-context Analyst decomposition with single-store outputs, developer/debugger work, executable coding-agent contracts, and independent review while keeping Git authority separate | active |
| [the-architect](./engineering/the-architect/) | Govern cross-project architecture memory, reusable components, evidence-based assessments, concise release deltas, and optional pre-execution Architecture Gates | active |
| [local-ci](./engineering/local-ci/) | LOCAL Qualification controller for Agent Skills/local execution: invoking the skill qualifies an exact READY_FOR_CI candidate through the repository profile and never falls back to GitHub-native CI or merge | active |
| [local-release](./engineering/local-release/) | LOCAL release controller for one exact release candidate: emits READY_FOR_RELEASE, uses repository-approved integration/publication, and never falls back to GitHub-native release Qualification | active |

## Data

Data analysis, pipelines, queries, reports.

| Skill | Description | Status |
|-------|-------------|--------|
| *(none yet)* | | |

## Content

Writing, documentation, communication, release notes.

| Skill | Description | Status |
|-------|-------------|--------|
| [project-documentation-archivist](./content/project-documentation-archivist/) | Distill durable project knowledge and migrate legacy TODO/HISTORY work tracking into GitHub Issues with traceability | active |
| [project-evangelist](./content/project-evangelist/) | Build progressive, evidence-based developer documentation with a verified technology overview, architecture, repository map, reading paths, and contributor orientation | active |
| [product-knowledge-sync](./content/product-knowledge-sync/) | Reconcile implemented product behavior with Help, support, developer, commercial and release knowledge surfaces; audit drift and verify candidate-bound documentation readiness | active |
| [sagan-scientific-debunker](./content/sagan-scientific-debunker/) | Evaluate claims and news with scientific rigor: evidence map, confidence scale, and conclusions traceable to sources | active |

## Design

UX, product, visual design, copy.

| Skill | Description | Status |
|-------|-------------|--------|
| *(none yet)* | | |

## Ops

Operations, automation, incidents, standups.

| Skill | Description | Status |
|-------|-------------|--------|
| [coferlandia-project-manager](./ops/coferlandia-project-manager/) | Design Epics, resolve execution strategy, diagnose external Agent Skill providers, and emit one complete GitHub or local planning representation for execution | active |
| [project-orchestrator](./ops/project-orchestrator/) | Execute direct plans or Analyst DAGs after one-time GitHub/filesystem initialization, using a frozen local snapshot, immutable reviews, final PR traceability, and explicit integration | active |
| [coferlandia-config-devops](./ops/coferlandia-config-devops/) | Operate a Toolsmith-prepared configuration facade from natural-language intent in direct Execute Mode or control-tower Guide Mode | active |
| [coferlandia-release-publisher](./ops/coferlandia-release-publisher/) | Convert an exact Git commit into a formal annotated-tag plus GitHub Release with SemVer planning, idempotent publication, verification, and machine-readable resolution without deployment coupling | active |
| [coferlandia-deploy](./ops/coferlandia-deploy/) | Deploy one immutable release through a repository-declared authority with exact-SHA binding, idempotent HEALTHY re-entry, and terminal deployment evidence | active |

---

*Last updated: 2026-11-20*