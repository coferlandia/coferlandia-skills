# Generic Hermes Docker provisioning

This directory is the reusable Docker Compose lifecycle surface for Coferlandia Hermes installations.
The default stack starts only the supervisor for Human-supervised use; setting
`COMPOSE_PROFILES=controller` also starts the isolated developer and reviewer roles for
Controller-supervised mode. It is deliberately thin: Docker Compose owns service,
volume and network lifecycle, Hermes owns gateway/Kanban/profile behavior, and Coferlandia Skills
owns SDLC authority.

## Contract

- Use an exact versioned Hermes image pinned to the architecture-specific `sha256` manifest digest.
- Give every installation a distinct Compose project name. State volumes are project-scoped by Docker.
- Keep Coferlandia source and flattened runtime skills pinned, external to the mutable Hermes homes,
  and mounted read-only.
- Keep supervisor, developer and reviewer credentials in separate consumer-owned env files.
  Worker env files are mounted read-only at each Hermes profile's `.env`; they are not injected into
  the daemon process as a shared service environment.
- Never mount the Docker socket, host-admin credentials, or an unrestricted host filesystem.
- Developer gets its authorized workspace read-write. Supervisor and reviewer see candidate workspaces
  read-only; reviewer writes only its separate review-output path.
- `down` never removes volumes. Destructive reset is intentionally not part of this interface.

The supervisor intentionally keeps the official image entrypoint. Hermes v0.23.6 uses its root
stage-2 bootstrap to remap UID/GID, repair ownership and seed runtime files before supervised services
drop privileges. Workers bypass that bootstrap, run as an explicit non-root UID/GID, use a read-only
root filesystem, drop all Linux capabilities and set `no-new-privileges`. Local skills paths are
covered by an empty read-only project volume so supervisor/workers cannot create higher-precedence local
skills that shadow the pinned external Coferlandia skills. Only each native `.hub` metadata subdirectory
gets its own writable project-scoped volume; Hermes v0.23.6 excludes `.hub` from skill discovery, so the
writable Hub state does not become a skill-content shadowing path. The one-shot bootstrap pre-creates
that nested mountpoint inside the guard while the guard is writable and fixes ownership on each isolated
Hub volume before gateways start; runtime services then remount the parent local-skills trees read-only.
The bootstrap also owns the shared Kanban volume with the configured worker UID/GID before gateways start, so supervisor, developer and reviewer can use the same durable SQLite board without root-owned lock or WAL sidecars blocking non-root workers.

Developer and reviewer run Hermes' native gateway-embedded Kanban dispatcher, restricted by each
home's `kanban.dispatch_profiles`. The generic stack deliberately does not use the deprecated
`hermes kanban daemon --force` compatibility path. Workers pass `gateway run --no-supervise` because
Compose is their external process supervisor; container `restart: unless-stopped` owns crash restart.

## Declarative inputs

Copy `instance.env.example` outside the distributed tree and fill it with installation-specific
absolute paths plus the exact Coferlandia Skills source SHA. `init`, `up` and `restart` materialize that exact public checkout into `HERMES_SOURCE_DIR` with native Git, generate/verify the source-integrity manifest at `COFERLANDIA_MANIFEST_FILE`, then invoke the canonical `install_global_skills.py` into the dedicated `HERMES_SKILLS_DIR`. Existing partial/unverifiable source checkouts, source checkouts at another revision, dirty checkouts, non-canonical origins, missing/invalid manifests and flattened-skill set or byte drift fail closed. Secret env files are inputs, not distributable artifacts. The supervisor's
non-secret `config.yaml` is synchronized into its project-scoped Docker volume by the one-shot
`bootstrap` service before gateway startup. Worker root/profile configs and profile `.env` files remain read-only bind mounts. Worker configs
should keep `skills.project_discovery: false` and `skills.write_approval: true`; the read-only local
skills guard is the filesystem boundary, while those settings prevent additional dynamic discovery
and make Hermes-managed skill writes fail closed pending approval.

The generic layer does not select a model. A consumer config may point Hermes at any compatible
provider. For a model server running natively on Docker Desktop, Hermes v0.23.6 documents
`http://host.docker.internal:<port>/v1`; Ollama normally uses port `11434`. Linux hosts must make the
selected endpoint reachable from the Docker bridge or use an installation-specific network policy.

## Lifecycle

```text
python integrations/hermes/docker/runner.py \
  --project-name <instance> \
  --env-file <instance.env> \
  init|up|down|restart|status|logs|check
```

Run Hermes CLI commands in the supervisor container with:

```text
python integrations/hermes/docker/runner.py \
  --project-name <instance> \
  --env-file <instance.env> \
  cli profile list
```

`init`, `up`, `restart` and `check` first resolve the declared source revision and paths through Docker Compose's interpolation environment. Mutation-capable operations provision/verify the exact source, source-integrity manifest and dedicated flattened skills before container lifecycle; `check` verifies all three without mutation. Reexecution follows `PROVISIONING.md`: a complete same-SHA staged revision is reused without reinstall, while ambiguous partial revision trees are preserved for diagnosis and fail closed. They then ask Docker Compose to resolve the configuration and image
references. Every resolved image must be a versioned `@sha256:` pin; floating `latest`, `stable`,
`main` and `canary` tags fail closed. `init` runs only the idempotent bootstrap. `up` always runs that
bootstrap first and then reconciles the services. `restart` deliberately uses `compose up
--force-recreate` after bootstrap instead of `compose restart`, because Docker documents that plain
restart does not apply changed Compose environment/configuration.

## Dashboard boundary

The gateway dashboard listens on `0.0.0.0` **inside** its container because Docker port publication
cannot reach container loopback. Compose publishes the port only on host `127.0.0.1`. Hermes v0.23.6
also fails closed for a non-loopback dashboard listener without an authentication provider; the
consumer must provide one (basic auth is the simplest local option) through the supervisor secret
env file.

## Future CLI

The runner's operations are intentionally stable and free of interactive policy. A future centralized
Coferlandia CLI may call this runner or its functions; this integration does not implement that CLI.
