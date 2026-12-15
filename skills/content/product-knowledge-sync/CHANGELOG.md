# Changelog — product-knowledge-sync

## 1.1 — 2026-12-15

### Changed

- Adds compatible v2 impact and release-audit reports with change metadata and source identities, preserving v1 reports and verification semantics.

## 1.0 — 2026-10-01

### Added

- Adds `impact`, `audit`, and candidate-bound `verify` workflows for reconciling implemented product behavior with repository and external knowledge surfaces.
- Adds a profile contract for opt-in surface/release policy without creating a shadow product catalog.
- Adds deterministic validation, fingerprinting, stale-evidence detection, and release-blocking aggregation through a standard-library Python CLI.
- Defines optional Archivist evidence/handoffs, Evangelist handoffs, development impact-contract propagation, and explicit external/manual-review semantics.
