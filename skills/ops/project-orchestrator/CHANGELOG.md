# Changelog — project-orchestrator

## 2.7 — 2026-11-29

### Changed

- Fails closed when required provider/result evidence is missing, malformed, contradictory, stale, or bound to the wrong review candidate/base; completion-verifier outages now persist and resume the same verification operation.
- Makes deterministic validation explicit as PASSED, FAILED, justified NOT_APPLICABLE, or MISSING, rejects empty/skipped/failed required checks, and reruns validation after review fixes before approval.


## 2.6 — 2026-11-29

### Changed

- Delivers the canonical execution-integrity obligations to effective coding, verification, review, and fix worker prompts while preserving controller-owned Git/state semantics and external specialist recommendations.

## 2.5 — 2026-11-29

### Changed

- Adds durable controller-owned deduplication for missing external specialist recommendations so one provider/skill warning is surfaced once per orchestrated run while optional capabilities remain silent.

## 2.4 — 2026-09-03

### Changed

- Adds fail-closed exact-candidate GitHub CI gates, durable integration-check states, remote base validation, merge-group awareness, double revalidation, and head-conditional squash merge protection.

## 2.3 — 2026-07-31

### Added

- Added durable repository-wide Epic/task claims, duplicate-run exclusion, recovery controls, and GitHub Project lifecycle projection.

## 2.1 — 2026-07-30

### Changed

- Replaced ongoing contract synchronization with one-time bidirectional Initial Contract Materialization and frozen execution snapshots.

## 1.1 — 2026-07-15

### Added

- Added real provider execution, persisted recovery, deterministic review/fix/integration lifecycle, and doctor diagnostics.
