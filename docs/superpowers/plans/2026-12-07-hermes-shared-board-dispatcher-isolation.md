# Hermes shared-board dispatcher isolation plan

Date: 2026-12-07
Issue: coferlandia/coferlandia-skills#193
Base: d4b8e272d70d4be37d51d75806dae09e6d387a55

## Intent

Restore one native embedded Hermes dispatcher per restricted worker role while keeping one shared native Kanban board. The fix stays declarative and does not modify Hermes upstream, disable locks, force dispatch, add a scheduler, change models, or touch a live runtime.

## Root cause

Hermes v0.23.6 computes the embedded gateway singleton lock as `HERMES_KANBAN_HOME/kanban/.dispatcher.lock`. Both worker gateways now share `HERMES_KANBAN_HOME=/kanban`, so they compete for the same process-lifetime lock and only one dispatcher boots.

## Approaches considered

1. **Private `HERMES_KANBAN_HOME` per role plus explicit DB/workspace pins.** Rejected: worker logs and native board metadata/current-board paths have no complete independent pin set, so this fragments native board surfaces.
2. **Private mount for all of `/kanban/kanban` without re-exporting nested paths.** Rejected: it also isolates attachments, logs, boards metadata, current-board state and legacy workspaces.
3. **Role-private control directory with shared native subpaths re-exported.** Selected. Keep `/kanban` as the shared native home/DB mount, overlay a role-private named volume at `/kanban/kanban`, mount the same shared Kanban volume at an internal alias, and make only the native shared subpaths inside the private control directory point back to that alias. The lock remains private; DB, attachments, logs, board metadata/current state and workspace namespace remain shared.

## Implementation

1. Extend the Docker bootstrap to create the shared native Kanban subdirectories and idempotently prepare private dispatcher-control volumes for Developer and Reviewer.
2. Mount a distinct dispatcher-control volume at `/kanban/kanban` for each worker and mount the shared Kanban volume at `/kanban-shared`.
3. Re-export `attachments`, `logs`, `boards`, `workspaces` and `current` from each private control directory to `/kanban-shared/kanban/*`. Do not alter `HERMES_KANBAN_HOME`, `HERMES_KANBAN_DB`, role allowlists, worker homes, candidate permissions or supervisor dispatch policy.
4. Add structural tests that prove only the dispatcher-control namespace is private and all native shared paths remain shared.
5. Add an isolated Docker regression using the exact pinned Hermes v0.23.6 image. Run two real gateways on one shared DB with deterministic test-only worker clients: Developer requests review; Reviewer completes. Assert:
   - both gateways hold their own singleton lock;
   - a second process inside each scope observes that same lock as contended;
   - both gateways resolve the same DB and native board identity;
   - Developer claims only Developer work and Reviewer only Reviewer review work;
   - one card traverses ready -> running -> review -> running -> done automatically;
   - exactly one Developer run and one Reviewer run exist, with no duplicate claims;
   - attachments/logs/board paths resolve to the shared volume;
   - recreate/restart preserves the topology;
   - ESTOP prevents new automatic dispatch until resumed.
6. Wire the real-gateway regression into Ubuntu Qualification without LLM/provider credentials.
7. Update Docker documentation with the mount contract and operational limits.
8. Run the repository release-maintenance gate and publish the required patch release metadata.

## Test impact

- Existing `integrations.hermes.docker.tests.test_runner` remains green.
- New structural regression fails on the current topology before production changes.
- New real-gateway Docker regression is Linux-only and must run against the pinned v0.23.6 image.
- Full repository CI, release readiness and package verification remain required.

## Safety invariants

No live runtime mutations. No Docker socket exposure. Developer candidate workspace remains RW; Reviewer sees the same candidate RO plus bounded review-output RW. Credentials/config homes remain per-role. Supervisor remains non-dispatching. Hermes's singleton and DB tick locks remain enabled and authoritative.
