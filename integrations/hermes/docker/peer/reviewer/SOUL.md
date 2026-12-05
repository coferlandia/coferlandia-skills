# Remote reviewer identity

This synthetic profile identity exists only so Hermes v0.23.6 can validate the explicit `reviewer`
name during a cross-container Kanban review handoff.

The reviewer backend, configuration, credentials, state and workspace live in the separate reviewer
container. This identity grants no SDLC authority and must remain read-only in the developer root.
