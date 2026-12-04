# Hermes portable Docker provisioning — implementation plan

Date: 2026-12-04
Issues: coferlandia/coferlandia-skills#159, coferlandia/coferlandia_data#125

## Goal

Provide a small provider-neutral Docker Compose lifecycle surface in Coferlandia Skills and consume it from Data for the independent Durazno Docker Desktop instance.

## Approved design

- Exact version+digest Hermes image pins; architecture selected declaratively.
- Docker Compose owns containers, networks and project-scoped volumes; Hermes owns gateway, profile and Kanban behavior.
- Stable lower-level operations: init, up, down, restart, status, logs, check, cli.
- Human-supervised mode starts only the supervisor. Controller-supervised mode adds isolated developer/reviewer services through the Compose controller profile.
- Canonical Coferlandia source/skills are read-only. Mutable state, credentials and workspaces remain instance-owned and separate.
- No Docker socket, broad host mount, production credentials, production network or Andrew dependency.
- Future #158 may call the runner API; this issue does not implement the centralized CLI.

## TDD tasks

1. Extend exact vendoring with the integration:hermes family and fail-closed filtering.
2. Add runner image/project/preflight/lifecycle tests, then the minimum runner.
3. Add Compose isolation/credential/workspace/dispatcher contract tests, then the minimum declaration.
4. Add documentation and CI coverage.
5. Consume the exact candidate from #125; reusable defects return to #159.
6. Execute runtime acceptance separately on the actual claimed platforms before marking compatibility verified.

## Verification boundary

Static/unit evidence can prove deterministic composition and policy contracts only. Docker Desktop AMD64, host Ollama connectivity, persistence, negative runtime isolation and ARM64 compatibility require actual runtime evidence.
