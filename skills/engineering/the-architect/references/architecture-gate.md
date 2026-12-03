# Architecture Gate

```md
## Architecture Gate

Mode: the-architect | none
Status: required | passed | blocked | not-required
Assessment reference: <stable reference or none>
Addendum updated: <ISO-8601 or none>
Blocker: <none or concise reason>
```

Use the gate for new/cross-cutting subsystems, shared contracts, persistence/migrations,
security/trust boundaries, reliability/concurrency/transactions/eventing, deployment topology,
reusable component selection/extraction, major modernization or material performance constraints.
For material security/trust-boundary decisions, read `security-proportionality.md` and record the
proportional decision in the normal Architect Addendum; do not add another gate or state.
Do not require it for Retouch Mode or ordinary localized work.

When mode is `the-architect`, only `passed` permits execution. Absent and explicit `not-required`
gates are backward compatible. The addendum stays inside the plan between stable managed markers;
do not create a duplicate architecture file.

## Managed Architect Addendum

Keep the `## Architect Addendum` inside the Epic/specification between the stable
`coferlandia-architect-addendum` markers. Any execution controller that materializes the contract
must preserve that complete managed addendum and must not create a second `ARCHITECTURE.md`
artifact. Project Orchestrator retains its existing materialization behavior as one bundled
implementation; external controllers are not required to reproduce that mechanism.
