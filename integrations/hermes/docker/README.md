# Generic Hermes Docker provisioning

This directory is the reusable Docker Compose lifecycle surface for Coferlandia Hermes installations.
The default stack starts only the supervisor for Human-supervised use; setting
`COMPOSE_PROFILES=controller` also starts the isolated developer and reviewer roles for
Controller-supervised mode. It is deliberately thin: Docker Compose owns service,
volume and network lifecycle, Hermes owns gateway/Kanban/profile behavior, and Coferlandia Skills
owns SDLC authority.

### Optional bounded Analyst

For controller-supervised installations, `COMPOSE_PROFILES=controller,analyst` enables an
additional isolated native Analyst worker. Supply all four absolute `HERMES_ANALYST_*` paths
shown in `instance.env.example`, including a distinct role env file and an authorized
read-only workspace. The root configuration restricts `kanban.dispatch_profiles` to
`[analyst]`; the named profile has role-owned authentication and the consumer's bounded
analysis tool policy. The Analyst receives no developer toolchain or publication authority.
The ordinary `controller` and supervisor-only modes need no Analyst inputs and start no
Analyst gateway. Bootstrap prepares the optional private volumes using the existing shared
board and skills guard; inactive volumes do not grant execution authority. Disable a deployed
Analyst only through an authorized settled maintenance operation: run `down` while its
profile is still enabled, then remove the profile and start the selected mode. Preserve its
volumes and backup coverage. The runner checks enabled Analyst inputs during `init`, `up`, `restart` and `check` preflight. This is optional capacity, not a mandatory SDLC stage or evidence of runtime
conformance.

## Contract

- Use an exact versioned Hermes image pinned to the architecture-specific `sha256` manifest digest.
- Give every installation a distinct Compose project name. State volumes are project-scoped by Docker.
- Keep Coferlandia source and flattened runtime skills pinned, external to the mutable Hermes homes,
  and mounted read-only.
- Keep supervisor, developer and reviewer credentials in separate consumer-owned env files.
  Worker env files are mounted read-only at each Hermes profile's `.env`; they are not injected into
  the daemon process as a shared service environment.
- Never mount the Docker socket, host-admin credentials, or an unrestricted host filesystem.
- Developer gets its authorized candidate workspace read-write. Reviewer sees that exact developer
  candidate workspace at the same `/workspace` path read-only and writes only its separate review-output
  path. Supervisor remains read-only on its configured workspace.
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

The workers keep launcher-owned dependency publication state in the existing private writable
`/tmp/hermes-runtime` tmpfs (`HERMES_INSTALL_STATE_DIR=/tmp/hermes-runtime/install-state`).
This isolates official-image launcher recovery from persistent role homes and read-only configuration
bind mounts. Apply the configuration by recreating the affected workers while preserving volumes;
retain existing home journals and do not run package-manager repair against mounted configuration.
The supervisor retains its existing install-state behavior.

The portable Docker lane is intentionally a **single native board per Compose project**. The shared
Kanban volume is also the native Kanban home (`HERMES_KANBAN_HOME=/kanban`), and the supported board
slug is Hermes' native `default`; the existing `HERMES_KANBAN_DB=/kanban/kanban.db` pin remains in
place for dispatched/fenced worker resolution. This makes implicit worker access, explicit CLI access,
board enumeration and the authenticated dashboard resolve the same project-scoped database instead of
falling back to a role-local Hermes home. The runner rejects a non-default `HERMES_BOARD` before
bootstrap/service lifecycle. Separate installations remain isolated by their Compose project and
project-scoped volume, not by inventing a named slug inside that volume.

Developer and Reviewer intentionally do **not** share the gateway singleton dispatcher lock file.
Each worker overlays a role-private project-scoped volume at `/kanban/kanban`, while the same shared
Kanban volume is also mounted at `/kanban-shared`. Bootstrap re-exports Hermes-native shared
`attachments`, `logs`, `boards`, `workspaces` and `current` paths from each private control directory
back to `/kanban-shared/kanban/*`. Consequently `/kanban/kanban/.dispatcher.lock` remains an enabled
upstream singleton lock but is private per worker gateway, whereas `/kanban/kanban.db` and every native
board surface remain shared. Hermes still owns both the process-lifetime singleton lock and the
DB-scoped per-tick dispatch lock; the integration adds no scheduler, forced dispatch path or upstream
patch.

Existing consumers that declared a non-default board must not be recreated blindly after updating this
integration. First inventory the current shared DB, native board metadata, referenced attachments and
worker logs, and record rollback inputs. If the existing DB is already the legacy/default
`/kanban/kanban.db`, no SQLite move or copy is required; update the declared board only through the
consumer's reviewed activation change. Any installation that actually uses native named-board metadata
or stores required historical artifacts under a role-local Kanban home needs a separate reviewed
preservation/migration plan. Never copy or edit a live SQLite/WAL database to manufacture compatibility.

Developer and reviewer run Hermes' native gateway-embedded Kanban dispatcher, restricted by each
home's `kanban.dispatch_profiles`. The generic stack deliberately does not use the deprecated
`hermes kanban daemon --force` compatibility path. Workers pass `gateway run --no-supervise` because
Compose is their external process supervisor; container `restart: unless-stopped` owns crash restart.

For first-class review across the isolated worker homes, the developer root also receives a synthetic
read-only `reviewer` identity plus a read-only
`profiles_run_elsewhere/reviewer.json` marker. Bootstrap copies those two versioned peer artifacts
into dedicated project-scoped Docker volumes, and the developer mounts those volumes read-only at the
native Hermes paths. This avoids nested host bind mounts inside the mutable developer-home volume while
keeping the runtime peer metadata immutable. This uses Hermes v0.23.6's native split between
`profile_exists()` and `profile_exists_here()`: `kanban_request_review(reviewer="reviewer")` can
validate that the reviewer identity exists, while the developer dispatcher still treats that peer as
non-spawnable because its backend runs elsewhere. The same marker makes Hermes refuse local execution
for that peer and suppresses loading peer `.env`/secret sources and profile-owned commands. The
developer container receives no reviewer config, credential file, auth state or writable reviewer
profile. The real reviewer backend and credentials remain only in the reviewer container.

Same-card review keeps Hermes' persisted workspace path stable across those isolated backends. The
reviewer mounts the developer candidate workspace at the same `/workspace` container path, read-only,
so a scratch task handed off from developer can be resolved without creating a second workspace or
making the candidate writable. Reviewer-authored review artifacts use `/review-output`; Hermes' own
profile state and the shared Kanban database retain their dedicated writable mounts. Hermes treats
scratch cleanup as best-effort; because the reviewer candidate mount is intentionally read-only, any
post-review disposable scratch cleanup that remains must run from the developer-owned writable
workspace context rather than widening reviewer authority.

## Declarative inputs

Copy `instance.env.example` outside the distributed tree and fill it with installation-specific
absolute paths plus the exact Coferlandia Skills source SHA. `HERMES_DEVELOPER_WORKSPACE` is the
candidate workspace source: developer mounts it read-write and reviewer mounts the same path read-only.
`init`, `up` and `restart` materialize that exact public checkout into `HERMES_SOURCE_DIR` with native Git, generate/verify the source-integrity manifest at `COFERLANDIA_MANIFEST_FILE`, then invoke the canonical `install_global_skills.py` into the dedicated `HERMES_SKILLS_DIR`. Existing partial/unverifiable source checkouts, source checkouts at another revision, dirty checkouts, non-canonical origins, missing/invalid manifests and flattened-skill set or byte drift fail closed. Secret env files are inputs, not distributable artifacts. The supervisor's
non-secret `config.yaml` is synchronized into its project-scoped Docker volume by the one-shot
`bootstrap` service before gateway startup. Worker root/profile configs and profile `.env` files remain read-only bind mounts. Worker configs
should keep `skills.project_discovery: false` and `skills.write_approval: true`; the read-only local
skills guard is the filesystem boundary, while those settings prevent additional dynamic discovery
and make Hermes-managed skill writes fail closed pending approval.

For Hermes v0.23.6 Controller-supervised consumers, both
`HERMES_DEVELOPER_PROFILE_CONFIG` and `HERMES_REVIEWER_PROFILE_CONFIG` must merge the native
[`specialized-worker-toolsets.yaml`](./specialized-worker-toolsets.yaml) fragment. Its
`platform_toolsets.cli` value enables only `terminal`, `file`, and `skills`; `no_mcp` adds
no schema and suppresses implicit MCP-server inheritance. The Supervisor config is intentionally
unchanged. Do not add `kanban` to the persisted specialized list: dispatcher-owned workers marked
with `HERMES_KANBAN_TASK` receive Hermes' native lifecycle toolset automatically.

Because plugin-provided toolsets may still alter the effective surface, declarative equality is not
runtime acceptance. Inspect `hermes -p <profile> tools --summary` on fresh Developer/Reviewer
profiles and follow the tool-surface gate in `../VALIDATION.md`; any unexpected dynamic capability
blocks acceptance until explicitly justified or removed.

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

## Cross-container review acceptance

Controller-supervised Docker acceptance must prove the peer identity is routing metadata rather than
a second runnable reviewer backend in the developer container. From the developer container, use the
exact installed Hermes candidate to verify:

```python
from hermes_cli.profiles import get_profile_dir, profile_exists
from hermes_cli.profiles_run_elsewhere import (
    ProfileRunsElsewhere,
    profile_exists_here,
    require_home_runs_here,
)

assert profile_exists("reviewer")
assert not profile_exists_here("reviewer")

try:
    require_home_runs_here(get_profile_dir("reviewer"))
except ProfileRunsElsewhere:
    pass
else:
    raise AssertionError("reviewer must not run in the developer Hermes root")
```

Also verify presence-only that the developer peer tree contains no reviewer `.env`, `auth.json`,
`config.yaml` or `state.db`, and that the reviewer credential bind exists only in the reviewer
service. Do not print secret values.

The positive runtime proof is a bounded disposable Development card whose worker calls native
`kanban_request_review(..., reviewer="reviewer")`. The handoff must succeed, the developer dispatcher
must not spawn the reviewer assignment, and the sibling reviewer gateway must claim the same card.
For a same-card scratch task, the reviewer must resolve the persisted `/workspace/<task-id>` path from
the exact developer candidate tree, must be unable to write there, and must complete the review through
the reviewer gateway. A static Compose check is not a substitute for this runtime evidence.

## Dashboard boundary

The gateway dashboard listens on `0.0.0.0` **inside** its container because Docker port publication
cannot reach container loopback. Compose publishes the port only on host `127.0.0.1`. Hermes v0.23.6
also fails closed for a non-loopback dashboard listener without an authentication provider; the
consumer must provide one (basic auth is the simplest local option) through the supervisor secret
env file.

## Future CLI

The runner's operations are intentionally stable and free of interactive policy. A future centralized
Coferlandia CLI may call this runner or its functions; this integration does not implement that CLI.
