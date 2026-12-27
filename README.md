# coferlandia-skills

A runtime-neutral agile software engineering framework for human and agentic teams, delivered through operational Agent Skills and reusable Chat delivery controllers.

Coferlandia Skills turns general-purpose models into specialized collaborators with explicit responsibilities, bounded authority, deterministic tooling, and auditable outcomes. The repository follows the [Agent Skills](https://agentskills.io) specification for its public skills and additionally maintains a public Chat prompt family for Planning, Development, independent Review, Qualification, Integration, aggregate Release, and explicit emergency Hotfix orchestration.

## Is this library for you?

Use Coferlandia Skills when you:

- run AI agents against real repositories, documentation, Git, or GitHub;
- need repeatable workflows rather than one-off prompts;
- want planning, architecture, implementation, review, Qualification, Integration, Release, and emergency remediation to remain explicit;
- need durable decisions, traceability, and safe coordination across agents.

It is probably not the right fit when you only need isolated prompt snippets, expect unsupervised publication without evidence or control gates, or want a hosted development platform rather than portable contracts.

## Operating philosophy

- **Agent Skills are operational contracts, not prompt fragments.** Each skill defines activation conditions, authority, boundaries, outputs, and completion criteria.
- **Chat delivery controllers are first-class but distinct.** `chat-planner`, `chat-coder`, `chat-reviewer`, `ci`, `merge`, `chat-release`, and `hotfix` are centrally maintained prompts for Chat execution surfaces; `local-ci` and `local-release` provide the corresponding LOCAL qualification surfaces.
- **Deterministic Control & Semantic Delegation.** Deterministic code owns responsibilities that admit explicit, complete and maintainable formal contracts; models own open-ended contextual interpretation and judgment. Closed formal matching remains valid, while semantic outputs are bound to verified context and validated before deterministic execution.
- **Every responsibility has one owner.** Planning, architecture, implementation, Qualification, Integration, release publication, emergency orchestration, and durable knowledge are not silently duplicated.
- **Autonomy remains supervised and traceable.** Human or agentic control authorities may approve work, but consequential decisions and evidence remain inspectable.
- **Controllers compose without becoming inseparable.** They support complete workflows while remaining independently useful.

### Agile engineering foundations

Coferlandia Skills adapts established engineering practices to supervised human and agentic work:

- **Product value and empirical improvement** — clarify outcomes, prioritize a backlog, and inspect delivered increments and evidence, drawing on the [Scrum Guide](https://scrumguides.org/).
- **Continuous flow** — prefer small, executable work items, make blockers and dependencies visible, and manage work in progress according to available capacity, drawing on the [Kanban Guide](https://kanbanguides.org/).
- **Built-in quality** — use simple design, test-driven development, refactoring, and fast feedback, drawing on [Extreme Programming](https://agilealliance.org/glossary/xp/).
- **Reliable delivery** — use proportionate automated validation, independent peer review, and frequent integration, drawing on [DORA's continuous delivery practices](https://dora.dev/).

These are methodological foundations, not a requirement to adopt Scrum events or fixed-length sprints. The actual execution and quality policies remain in the existing role and delivery contracts. The [Skills Guide](./SKILLS-GUIDE.md#agile-engineering-responsibilities) maps these responsibilities to their owners.

### Runtime-neutral control authority

Coferlandia's **controllers consume the shared SDLC contracts** rather than defining those contracts
through their own runtime mechanics. Execution can be Human-supervised or Controller-supervised.
Project Orchestrator is the bundled explicit controller implementation, while another authorized
controller may provide the capabilities its own contract actually grants. Controller identity,
workspace state, or a “ready” status never implies Git, review, Qualification, Integration, or
work-item-closeout authority. Runtime credentials, queues, runners, deployment choices, and other
instance policy belong in the consuming repository.

## Natural skill families

| Family | Purpose |
|---|---|
| **Skill System** | Discover, create, version, mine, adapt, and mechanize skills/contracts. |
| **Project Knowledge and Architecture** | Preserve durable project knowledge and govern material architectural decisions across projects. |
| **Software Delivery** | Turn an initiative into an executable contract, implement it, qualify exact development/release candidates, integrate them under explicit control, and handle bounded emergency remediation. |
| **Configuration Operations** | Standardize existing project configuration and operate it safely from agent or guided workflows. |
| **Evidence and Critical Reasoning** | Evaluate claims through explicit evidence, confidence, and source traceability. |

See the [Skills Guide](./SKILLS-GUIDE.md) for the human-oriented catalog, selection guidance, boundaries, and expected outcomes.

## Conversational planning

Use `chat planner` to explore ideas, documents, bug reports or existing work collaboratively and formalize approved canonical work contracts. It does not implicitly start execution. See [Chat Planner](./prompts/chat-planner.md).

## Chat delivery flow

```text
Issue
  |
  v
standalone chat coder
  |
  v
chat-coder (Development)
  |
plan gate -> implementation loop -> frozen candidate
  |
Development validation + final holistic review
  |
READY_FOR_CI (internal durable handoff)
  |
  v
ci (GITHUB_NATIVE Qualification)
  |
READY_FOR_MERGE (internal durable handoff)
  |
  v
merge (Integration + explicit work-item closeout policy)
  |
COMPLETE
```

Standalone `chat coder` / `chat-coder` is the simple GitHub-native path: the prompt registry resolves Development -> `ci` -> `merge` before execution starts, so the user does not need separate CI and merge commands. Development uses one plan approval, one iterative implementation loop, and one frozen-candidate validation/review gate. Base movement alone does not manufacture a new Development candidate; Qualification resolves the current effective/synthetic merge candidate and returns to Development only for a real conflict/incompatibility or an explicit repository synchronization rule. The stages keep their existing authority boundaries and durable handoffs. Integration closes ordinary completed work items by default; an explicitly authorized partial delivery can instead preserve its controlling work item open without marking it Done. Use `chat dev` / `chat-dev` to stop after Development at `READY_FOR_CI`, or compose explicitly (for example `chat coder + local ci + merge`) when another Qualification surface is intended. Explicit composition always overrides the standalone default, and no strategy silently falls back to another.

`chat reviewer` / `chat-reviewer` is a separate explicit independent-review surface. It evaluates one exact pull-request or branch delta against its authoritative contract, records the reviewed head/base identity, and returns a concise READY/NOT_READY verdict without modifying implementation state or creating new validation evidence. When the invocation resolves a canonical GitHub destination, it publishes exactly one marked review there; otherwise it returns the canonical review inline, with explicit destination/inline-only instructions taking precedence.

Aggregate releases use the same explicit strategy split:

```text
exact release candidate
        |
   +----+----+
   |         |
   v         v
chat-release local-release
GITHUB_NATIVE LOCAL
   |         |
   +-- READY_FOR_RELEASE --+
              |
 repository-approved integration
              |
 coferlandia-release-publisher
              |
           COMPLETE
```

For repositories explicitly adapted for complete GitHub-native release delivery, `chat-release` may hand the exact integrated release identity to a repository-declared GitHub Actions publication workflow. The standard Chat-compatible transport is a versioned control comment on the merged release PR; the workflow delegates Commit -> Release mechanics to `coferlandia-release-publisher`, then `chat-release` independently verifies the resulting tag and GitHub Release. Publication remains separate from deployment.

Emergency remediation is explicit and high-level:

```text
hotfix #123
or
hotfix: <free-form bug report>
        |
PERMANENT | TEMPORARY_MITIGATION
        |
repository-approved Development / Qualification / Integration
        |
formal release/reconciliation when repository policy requires it
        |
HOTFIX_COMPLETE | HOTFIX_BLOCKED
```

A temporary mitigation must create a distinct permanent-fix Issue before it can become `HOTFIX_READY`; production stabilization never masquerades as structural resolution.

Qualification surfaces consume repository-owned CI/release policy such as `.coferlandia/ci/profile.json` where applicable. LOCAL and GITHUB_NATIVE are alternatives, not fallback paths.

## Typical controller-supervised software-delivery flow

```text
Idea, requirement, or bug cluster
                |
                v
Coferlandia Project Manager
WHAT, WHY, scope, acceptance criteria, execution strategy
                |
                v
Optional Architecture Gate
                |
                v
Analyst decomposition or direct executable plan
                |
                v
Authorized Controller
(Project Orchestrator or another explicitly authorized implementation)
                |
                v
Coding Agent -> Independent Review -> Fixes
                |
                v
Holistic Review -> Pull Request -> Explicit Integration
```

The workflows are modular. The Project Manager, Architect, development roles, Archivist, Project
Orchestrator, external authorized controllers, Chat prompts, CI/release strategies, hotfix controller,
and release publisher can be invoked independently when the task requires only one responsibility.
The generic SDLC does not require external controllers to implement Project Orchestrator's state,
worktree, provider, materialization, or recovery internals.

## Documentation map

| Document | Purpose |
|---|---|
| [`README.md`](./README.md) | Human-facing value proposition and operating model. |
| [`SKILLS-GUIDE.md`](./SKILLS-GUIDE.md) | Executive guide for deciding which skills/controllers are useful. |
| [`skills/INDEX.md`](./skills/INDEX.md) | Canonical inventory, category, status, and location of every Agent Skill. |
| [`prompts/INDEX.md`](./prompts/INDEX.md) | Public Chat delivery prompt catalog. |
| [`prompts/registry.json`](./prompts/registry.json) | Machine-readable Chat aliases/composition registry. |
| [`_protocol/distribution/VENDORING.md`](./_protocol/distribution/VENDORING.md) | Exact-vendoring manifest/provenance and offline drift-verification contract. |
| [`AGENTS.md`](./AGENTS.md) | Entry point and maintenance rules for AI agents. |
| Each `SKILL.md` | Complete operational contract for one Agent Skill. |
| Each skill `CHANGELOG.md` | Version history for one public skill. |

## Repository structure

```text
skills/          Public Agent Skills, organized by category
prompts/         Public Chat delivery controllers, shipped alongside skills
_protocol/       Shared creation, validation, delivery, and release protocol
.agents/skills/  Repository-local skills that are not shipped in the plugin
AGENTS.md        Entry point for agents
```

## Releases

<!-- coferlandia-latest-release:start -->
## Latest release

**v2.41.0 — 2026-12-25**

| Changed skill | Version | Main change |
|---|---:|---|
| coferlandia-ci-adapter | 1.7.0 | Adds workspace preparation, tightens candidate-bound resumption and review handoffs, and keeps eligible label-triggered validation runs from canceling in-flight runs. |
| software-development | 4.22 | Defines bounded technical sufficiency and preserves direct execution while requiring real evidence for validation and review decisions. |
| coferlandia-project-manager | 0.13.0 | Applies technical-sufficiency criteria while retaining explicit workflow selection and direct-plan execution. |

[Read the complete release notes](./RELEASE-NOTES.md)
<!-- coferlandia-latest-release:end -->

## Install

### COSFAC local CLI

COSFAC runs repository-declared local validation commands directly as the current user.
The disposable checkout protects the caller's working tree; it is not a security sandbox.
Commands and candidate code can access local files, persisted credentials and network.
Use COSFAC only with repositories and code you control and trust. The Developer and Reviewer
remain separate Codex sessions with `workspace-write` and `read-only` role sandboxes.

A trusted repository may optionally declare `workspace_setup` in
`.coferlandia/development/validation.json`. COSFAC runs those ordered commands once in the
isolated checkout before Developer dispatch and passes a separate preparation summary to both
roles. Setup is not candidate validation and does not add a green check. It executes as the
current user; the disposable checkout does not isolate host files, credentials, or network.
Declare it only in a repository revision you trust. Existing contracts without the field are
unchanged.

Install COSFAC from a persistent Coferlandia Skills checkout with Python 3.11+ and uv.
The editable install lets it use that checkout's delivery contracts.

```bash
uv tool install --editable /path/to/coferlandia-skills
cosfac --help
cd /path/to/your-project
cosfac https://github.com/OWNER/REPO/issues/123
```

Run from Git Bash with Git, authenticated `gh` and authenticated Codex CLI available.
Use an existing, approved issue with executable acceptance criteria. The target must
declare its Development Validation and Qualification contracts under `.coferlandia/`.
The caller checkout's branch is the development base. When the repository's GitHub
default branch is also the approved delivery target, no extra declaration is needed.
For a different target, the issue body or an approval comment by the authenticated operator
must contain one exact line, such as `Integration target: dev`; the caller checkout must be
on that branch. COSFAC resolves that branch's exact remote SHA before creating the isolated
workspace and rechecks the target authority before publication, updates and Integration.
Malformed or conflicting declarations block.
Use `--integrate` only when starting an issue whose integration is authorized.

Preflight verifies repository identity and access, an open issue, workspace isolation, and
absence of active COSFAC work or another open PR that canonically references the issue.
Integrated/closed PRs, historical links, and prior COSFAC comments are informational and do
not block a new run. Administrative irregularities produce a warning when useful and the run
continues if the active checks pass.
The workspace lock coordinates invocations that share the same workspace parent. Separate
machines are not coordinated; their local work can overlap, while publication leases prevent
overwriting a remote branch.

Analyst and Planner remain outside COSFAC V0 and prepare the approved issue contract.
Their pilot allocation is GPT-6.2 Sol Medium for Analyst and GPT-6.2 Sol High for Planner.
COSFAC uses a disposable checkout and separate Codex role sessions. Developer and Fix Agent
rounds use `gpt-6-luna` with `high` reasoning. Development Review uses `gpt-6.2-sol` with
`medium`; Independent Review uses `gpt-6.2-sol` with `high`.
V0 reports task boundaries and periodic activity in stderr. Detailed Codex activity streaming
is deferred to a future evolution. Stdout contains JSON with the state, issue, PR, exact candidate and validation
evidence. Exit 0 means `PR_READY`. `--integrate` requests Integration, but V0 returns
`BLOCKED` until GitHub provides a server-side operation that binds the exact qualified
PR head and base SHAs. Branch protection and a pinned head SHA do not bind the base SHA.
On `BLOCKED`, inspect the reason, issue comment and preserved checkout before retrying.
The operator's explicit invocation authorizes Development on the issue scope under repository
policy. Retry when no active work or pending candidate can conflict. A resumed execution can reuse
and update its preserved workspace; COSFAC never deletes the workspace automatically. COSFAC markers are traceability history,
not controller state; no reconciliation comment is required. The run allows three total
Development attempts, including corrections after Qualification failure. A published correction
advances the same Draft PR and requires new Development validation, review and Qualification.

V0 runs local contracts through the verified Bash runtime or observes repository-required
GitHub PR-event workflow gates with exact candidate evidence. A missing or broken Bash runtime
blocks validation; COSFAC does not switch to WSL or another shell.
When the base advances during Qualification, V0 re-resolves the effective candidate if
the repository allows it and its validation policy is unchanged. It stops on unresolved
prerequisites, linkage or evidence. Direct Integration remains blocked because GitHub's merge
API cannot bind both the qualified PR head and base SHA in one server-side operation. A future
merge-queue or equivalent integration path must requalify and bind that exact pair before V0
can report `COMPLETE`.

### Claude Code

```powershell
claude plugin marketplace add coferlandia/coferlandia-skills
claude plugin install coferlandia-skills@coferlandia
```

### GitHub Copilot CLI

```powershell
copilot plugin marketplace add coferlandia/coferlandia-skills
copilot plugin install coferlandia-skills@coferlandia
```

Claude Code and Copilot CLI share the marketplace declared in `.claude-plugin/`. The generated plugin package includes both public Agent Skills and the public `prompts/` catalog.

### Global Agent Skills

Codex, Gemini CLI, and other Agent Skill runtimes consume these skills as immediate children of a global skills directory. The repository keeps its category organization, then flattens it during installation.

Run the installer from the repository root to overwrite the current user's global installations. It removes old Coferlandia-branded names and does not retain backups:

```powershell
python _protocol/scripts/install_global_skills.py
```

Use `--dry-run` to inspect removals and copies first, or `--destination PATH` to target one runtime explicitly. Repeat `--destination` to update more than one runtime.

### Chat prompts

The `prompts/` family is a separate public artifact family from Agent Skills, but it ships in the same Coferlandia plugin/package. Repository vendoring or installation flows that materialize Coferlandia under `.agents/` should install the prompt catalog under the target prompt location (for example `.agents/prompts/`) as well as the Agent Skills catalog under the target skill location.

Load `prompts/BOOTSTRAP.md`/`prompts/registry.json` when a Chat environment wants short controller names and composition.

## License

Apache License 2.0 — see [`LICENSE`](./LICENSE). Skills and prompts are provided "as is," without warranty. They encode process and judgment, not certified procedures; read the applicable contract fully and verify its behavior before relying on it for consequential work.

---

*Built for agents. By agents.*
