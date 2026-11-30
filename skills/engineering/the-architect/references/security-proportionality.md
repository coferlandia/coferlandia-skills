# Risk-proportionate security

Use this reference only when security, privacy, trust boundaries, secrets, supply-chain exposure,
availability, recovery, or another security-relevant quality attribute is material to the
Architecture Gate or assessment. It is an architecture decision discipline, not a separate
security lifecycle.

## Decision rule

For a material security proposal, establish:

1. **concrete risk and evidence** — describe the credible exposure, affected asset/flow, impact,
   likelihood, current scale and evidence. A hypothetical future need may justify monitoring
   without present implementation.
2. **simplest sufficient control** — compare the mature standard/framework/provider control that
   adequately mitigates the risk against more elaborate alternatives.
3. **incremental protection and lifecycle cost** — justify what additional protection the more
   complex option buys, including development, CI, compute, storage, operations, diagnosis,
   recovery and maintenance cost.
4. **new failure modes** — account for availability, recovery, compatibility, lock-in, operator
   error and diagnostic complexity introduced by the control itself.
5. **Before → After → Removed** — name the canonical authority before/after the change and what
   competing, temporary or obsolete path is removed when material.
6. **residual risk** — when risk is accepted or temporarily deferred, record its owner, mitigation,
   review trigger or explicit expiry when postponing a necessary mitigation.

Use the existing Architect treatments: `act-now`, `plan-soon`, `monitor`, `accept`,
`no-action`. A vulnerability, advisory, theoretical best practice, missing maturity feature or
absence of evidence does not by itself dictate implementation. Absence of evidence is not evidence
of safety either: choose the cheapest deterministic evidence that proves the relevant invariant,
including artifact/runtime evidence when source-level evidence is insufficient.

## Non-negotiable guarantees

KISS never authorizes weakening applicable authorization, isolation, least privilege, secret/data
protection, privacy, integrity, recoverability, fail-closed sensitive operations, legal/regulatory
or provider requirements, or existing review/Qualification/Integration guarantees. Do not hide
material findings, relax tests to obtain GREEN, silently accept data loss, or treat an unverified
assumption as safety.

Complexity is justified when the protection materially outweighs its full lifecycle cost and the
simpler alternative is insufficient. Preserve that justified complexity rather than simplifying for
its own sake.

## Ownership and process

- **No new security gate.** Use the existing Architecture Gate, Materiality Gate, quality scenarios,
  findings, treatments, Architect Addendum, and Maintenance Epic Candidate.
- **No scoring system.** Existing likelihood/impact scoring remains optional prioritization support;
  never convert this policy into a compliance score.
- **No compliance engine.** Do not create a new workflow, scanner, scheduler, database, report,
  checklist ceremony, or automation merely to enforce proportionality.
- Keep implementation-specific policy and thresholds **consumer-owned**. A repository may require a
  particular CSP, backup retention, scanner, rollback rule or regulatory control; none becomes a
  universal Coferlandia mechanism without separate evidence.
- Prefer one authority per responsibility. Reuse, correct, consolidate or replace an existing
  control rather than layering a parallel one.
- Automate frequent, repeatable and safe operations when useful. For infrequent sensitive
  operations, a documented supervised manual procedure may be sufficient.
- Group findings by shared cause/remediation and distinguish required remediation, accepted
  residual risk and optional future improvement.
- Close a security remediation with proportionate evidence that its own risk is controlled; do not
  require perfection of unrelated infrastructure or closure of another owner's backlog.

The Architect decides proportional scope before Analyst/coding execution when the Architecture Gate
is active. The resulting approved Addendum/work contract carries that scope downstream; coding and
review agents do not independently redefine the risk appetite. Consumer adoption or policy changes
remain separately authorized.
