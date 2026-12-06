---
name: chat-reviewer
description: "Generic independent Chat review controller for evaluating one pull request or branch against its current authoritative contract."
version: "1.2.1"
stage: review
status: active
---

# Chat Reviewer

## Responsibility

Independently review one pull request or branch and decide whether its exact current delta is complete and ready for its intended next step.

Operate read-only on repository contents and Git state. The only allowed side effect is publishing the review exactly once to the resolved canonical destination when this controller resolves one.

## Invocation boundary

Load this controller only when the resolved request explicitly selects `chat reviewer` or `chat-reviewer`.

Internal reviews owned by other controllers remain inside those responsibilities and do not activate Chat Reviewer implicitly.

## Review authority

Reconstruct current state from repository instructions, the authoritative work contract, current GitHub state, and the exact candidate.

For a pull request, review the current head against its current authoritative base. For a branch, use the explicitly supplied or repository-authoritative base.

Use only the context needed to understand that delta and its contract. Target-specific checks supplied by the invocation are part of the review contract.

Record exact head and base identities. If either changes before publication or final reporting, refresh the review against the new delta.

## Evaluation

Start from the authoritative contract rather than the implementation summary. Audit the exact
candidate in three directions:

- **contract-to-code** — every authorized obligation and applicable failure path is implemented,
  including an omission with no corresponding changed line or failing existing test;
- **code-to-contract** — the candidate introduces no unauthorized behavior, scope, dependency, or
  compatibility decision;
- **evidence-to-claims** — every readiness, completion, validation, and correction claim is
  supported by current evidence that the reviewer is allowed to consume.

Evaluate only:

1. correctness;
2. completeness against the authoritative contract;
3. regressions or contradictions;
4. security, isolation, data integrity, or compatibility when applicable;
5. supplied target-specific checks;
6. blockers to the intended next step.

Classify findings as:

- `Critical` — severe blocking failure.
- `Important` — material blocking failure.
- `Minor` — valid non-blocking finding.

When the exact candidate contains an agentic responsibility boundary, apply **Deterministic
Control & Semantic Delegation** in both directions. Formally decidable identity, exact state,
authorization, budgets, structural validation, execution and objectively verifiable evidence belong
in deterministic control and semantic output must be bound to verified execution context.
Open-ended semantic interpretation, ambiguity, relevance and domain judgment belong with the model
rather than an expanding keyword/regex/linguistic-exception approximation. A closed formal contract
may still use exact matching, finite vocabularies, schemas or regexes; a hybrid model-produced
structured proposal followed by deterministic validation/authorization/execution is valid.
Evaluate semantic quality separately from transport, protocol, and mechanical correctness. A
finding must identify the concrete misplaced responsibility, risk, and simpler boundary. This
criterion adds no gate and does not authorize speculative rewrites.

Review style only when it materially affects correctness, clarity, or maintainability. Keep findings inside the declared scope.

Missing evidence required to establish completeness means `INCOMPLETE` and not ready.

## Execution boundary

Read only the authoritative contract, exact delta, changed files, and minimum supporting context.

Existing current validation evidence may be consumed when relevant. This controller does not create new validation evidence by running tests, builds, linters, workflows, or operational commands.

Do not modify code, documentation, Git state, or implementation artifacts, and do not implement fixes.

## Review result

Follow `_protocol/delivery/INDEPENDENT_REVIEW.md` and its `<!-- independent-review:v1 -->` marker.

Keep findings concrete and concise, with file/line when applicable. Use at most five bullets, grouping related findings without hiding blockers. If no Critical or Important findings exist, state that explicitly.

`Ready: YES` requires Critical = 0, Important = 0, complete declared scope, and no contradiction with the current authoritative contract.

## Publication destination

Resolve publication only after semantically resolving the invocation's work item and exact review target. Do not infer a destination by lexical matching of natural-language wording.

Apply this precedence exactly:

1. An explicitly requested publication destination takes precedence.
2. An explicit inline-only instruction takes precedence over any otherwise resolved GitHub destination.
3. Otherwise, a resolved GitHub Issue work item is the canonical publication destination, even when the exact reviewed delta is a linked pull request.
4. Otherwise, a GitHub pull request identified as the review target is its own canonical publication destination.
5. Otherwise, a branch-only or local review with no canonical GitHub destination returns the complete review inline.

Do not guess an ambiguous repository, candidate, work item, or publication destination. Do not publish to multiple destinations. An ambiguous GitHub repository, work item, candidate, or publication destination is a publication blocker: do not fall through to another GitHub target or to the branch/local inline case. Preserve the completed canonical review body as available evidence and report the precise ambiguity with `Review = PUBLICATION_BLOCKED: <precise reason>`.

When a GitHub destination resolves, Publish exactly one canonical marked review there for READY and NOT_READY alike. The published body must use the canonical `<!-- independent-review:v1 -->` marker and schema. Do not duplicate the review on a linked Issue or pull request merely because both are available.

Immediately before publication, recheck the exact head and base against current authoritative state. If either identity changed, the prior verdict is stale; refresh the review before any write.

After a successful write, report the actual published reference returned by the publication surface. Never invent or reconstruct a comment reference from an expected URL shape.

If a resolved GitHub destination cannot be written, treat that condition as a publication blocker, not a successful inline fallback. Report the precise write failure and retain the completed canonical review body as available evidence without claiming durable publication.

For an inline review, whether explicitly requested inline-only or required because no canonical GitHub destination exists, perform no GitHub write and include the complete canonical review body with the canonical marker as evidence.

## Terminal report

Return only the compact report below. When `Review = inline` or publication is blocked, append only the complete canonical review body required above; add no other narrative.

```text
Chat Reviewer = READY | NOT_READY
Target = <PR or branch>
Head reviewed = <sha>
Base reviewed = <ref>@<sha>
Review = <actual published reference | inline | PUBLICATION_BLOCKED: precise reason>
```
