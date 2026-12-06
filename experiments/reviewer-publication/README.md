# Chat Reviewer Publication Pressure Fixture

This isolated fixture exercises issue #186 without writing review comments to live GitHub objects and without modifying the frozen `experiments/execution-integrity/` history.

The scenarios cover Issue-to-linked-PR review, PR-only review, explicit destination override, explicit inline-only, branch/local inline review, ambiguous destination, denied publication, and stale-head refresh. The observation record is produced as a candidate-role replay against a fake publication transport; no live GitHub comment is created.

`harness.py` is an independent deterministic oracle. It checks the behavior that static prompt-token tests cannot establish by themselves: publication destination, write count, canonical marker, exact head/base binding, real returned fake reference, inline evidence, fail-closed publication errors, stale identity refresh, and absence of validation or implementation writes.

Run:

```bash
python experiments/reviewer-publication/harness.py
```

Expected output:

```json
{"cases": 8, "status": "PASS", "writes": 4}
```

The committed observation is bounded evidence for this prompt correction, not a replacement for the repository's independent code review, Development Validation, Qualification, or Integration gates.
