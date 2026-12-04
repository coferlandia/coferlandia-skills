# Hermes provisioning contract

This procedure provisions one exact Coferlandia Skills revision for a compatible Hermes Agent
installation.

It is the only mutation procedure defined by the Hermes integration at this stage. Run the
read-only preflight in [AGENTS.md](./AGENTS.md) first. Do not provision anything until the control
authority explicitly approves the resulting plan.

The procedure is intentionally conservative:

- each Coferlandia revision is staged into a new immutable directory;
- the existing global skill installer is reused only against that new dedicated destination;
- Chat delivery prompts and shared delivery contracts remain in the same exact source checkout;
- activation changes only the selected Hermes profile's Coferlandia external-skill reference;
- previous revisions remain intact until the new revision is proven usable;
- rollback changes the reference back instead of repairing files in place.

Runtime conformance and clean-room acceptance are separate validation stages. Completing this
procedure establishes a provisioned **candidate**, not universal Hermes compatibility.

## Required inputs

Have these values before mutation:

- `<install-root>`: an operator-owned directory dedicated to Coferlandia revisions;
- `<source-sha>`: a full lowercase 40-character Git commit SHA from the public
  `coferlandia/coferlandia-skills` repository;
- `<profile>`: the Hermes profile selected by the approved preflight;
- the approved execution mode and security boundary;
- the previous effective Coferlandia revision, if one is already active.

Use absolute paths in the final configuration.

The examples below use a POSIX-compatible shell. Equivalent platform-native commands are valid when
they preserve the same checks and evidence.

## Directory model

For one revision:

```text
<install-root>/
  source/
    <source-sha>/                 exact detached public source checkout
  runtime/
    <source-sha>/
      skills/                     flattened Agent Skills for Hermes external_dirs
  manifests/
    <source-sha>.json             source-integrity manifest
```

The source checkout is the canonical root for:

- `prompts/BOOTSTRAP.md`;
- `prompts/registry.json`;
- all prompt controller bodies resolved by the registry;
- `_protocol/delivery/`;
- the public distribution/integrity tools.

The runtime `skills/` directory contains only the flattened Agent Skills view required by Hermes.

Do not put secrets, profile state, repository credentials, or user-owned skills under this tree.

## 1. Pre-mutation checks

Re-read the approved preflight immediately before mutation.

Confirm:

- the requested Hermes profile still exists;
- the exact requested Coferlandia SHA has not changed;
- the selected install root is still the approved root;
- the currently effective `skills.external_dirs` value has not changed unexpectedly;
- no new collision or higher-precedence Coferlandia skill has appeared;
- the control authority and approved mutation scope are still current.

Capture the existing external directory list:

```bash
hermes -p <profile> config get skills.external_dirs --json
```

Keep that exact JSON value as rollback evidence.

Also capture a pre-mutation backup of the non-secret configuration state that owns this setting:

- for a file-backed profile, preserve the profile's non-secret `config.yaml` through an
  operator-controlled backup path only after confirming the copy will not expose inline credentials;
- never copy `.env`, `auth.json`, OAuth state, tokens, cookies, or other secret stores into the
  Coferlandia installation tree;
- when the active config backend is not safely file-backed, use its supported snapshot/export
  mechanism when available and retain the exact previous `skills.external_dirs` JSON as the minimum
  key-level rollback record.

This procedure mutates only `skills.external_dirs`; rollback should normally restore that exact
previous value rather than replacing unrelated configuration from a broad backup.

If the active config backend cannot be read or safely restored, stop with `BLOCKED`.

## 2. Stage the exact public source revision

Define revision-specific paths locally:

```bash
INSTALL_ROOT=<absolute-operator-owned-path>
SOURCE_SHA=<40-character-sha>
SOURCE_DIR="$INSTALL_ROOT/source/$SOURCE_SHA"
RUNTIME_SKILLS="$INSTALL_ROOT/runtime/$SOURCE_SHA/skills"
MANIFEST="$INSTALL_ROOT/manifests/$SOURCE_SHA.json"
```

The first staging attempt for a revision requires both revision destinations to be absent:

```bash
test ! -e "$SOURCE_DIR"
test ! -e "$RUNTIME_SKILLS"
```

If either exists, do not overwrite it. Follow [Reexecution and drift](#reexecution-and-drift).

Create the parent directories and clone the public repository:

```bash
mkdir -p "$INSTALL_ROOT/source" "$INSTALL_ROOT/runtime/$SOURCE_SHA" "$INSTALL_ROOT/manifests"
git clone https://github.com/coferlandia/coferlandia-skills.git "$SOURCE_DIR"
git -C "$SOURCE_DIR" checkout --detach "$SOURCE_SHA"
```

Verify source identity:

```bash
git -C "$SOURCE_DIR" rev-parse HEAD
git -C "$SOURCE_DIR" status --short
git -C "$SOURCE_DIR" remote get-url origin
```

Required result:

- `rev-parse HEAD` equals the requested full SHA exactly;
- `status --short` is empty;
- origin is the public Coferlandia Skills repository.

A release/version label is descriptive metadata. The Git SHA is the revision identity.

## 3. Verify source integrity

Read the repository release metadata from that checkout without modifying it:

```bash
python -c 'import json,sys; print(json.load(open(sys.argv[1], encoding="utf-8"))["version"])' "$SOURCE_DIR/.claude-plugin/plugin.json"
```

Use the printed value as `<release-version>` below.

Generate a manifest from the exact checkout:

```bash
python "$SOURCE_DIR/_protocol/distribution/vendor_manifest.py" generate \
  --root "$SOURCE_DIR" \
  --release-version <release-version> \
  --source-revision "$SOURCE_SHA" \
  --output "$MANIFEST"
```

Immediately verify the source bytes against that manifest:

```bash
python "$SOURCE_DIR/_protocol/distribution/vendor_manifest.py" check-source \
  --root "$SOURCE_DIR" \
  --manifest "$MANIFEST"
```

Record:

- source SHA;
- release metadata;
- manifest path;
- `manifest_fingerprint`;
- successful `check-source` result.

A failed source check blocks provisioning. Do not regenerate the manifest merely to make drift pass.

## 4. Materialize the Hermes Agent Skills view

Use the existing installer only against the new revision-specific runtime directory.

Preview first:

```bash
python "$SOURCE_DIR/_protocol/scripts/install_global_skills.py" \
  --source "$SOURCE_DIR/skills" \
  --destination "$RUNTIME_SKILLS" \
  --dry-run
```

The dry run must name only the new revision-specific destination.

Then materialize:

```bash
python "$SOURCE_DIR/_protocol/scripts/install_global_skills.py" \
  --source "$SOURCE_DIR/skills" \
  --destination "$RUNTIME_SKILLS"
```

Verify that:

- the destination now contains the expected flattened Coferlandia skill directories;
- every installed skill has its `SKILL.md`;
- no unrelated directory outside `$RUNTIME_SKILLS` changed;
- the source checkout is still clean;
- `vendor_manifest.py check-source` still succeeds.

Do not run this installer directly against:

- `~/.hermes/skills`;
- another profile's local skills directory;
- a user-managed shared skill directory;
- an already active Coferlandia revision;
- an existing revision directory that shows unexplained drift.

The installer replaces matching Coferlandia skill names inside the destination supplied to it. The
dedicated revision directory makes that behavior safe and bounded.

## 5. Protect canonical artifacts

The approved security boundary must make ordinary worker execution unable to modify the canonical
revision when immutability is claimed.

Prefer enforceable environment controls such as:

- read-only mounts;
- filesystem ownership/permissions separating provisioner and worker identities;
- equivalent sandbox controls supplied by the selected execution backend.

Hermes v0.23.4 also supports:

```bash
hermes -p <profile> curator lock <skill-name>
```

A Hermes skill lock blocks `skill_manage`, file-tool and terminal writes to that skill and may be
used as defense in depth after effective discovery is proven.

Do not treat any of the following as a complete immutable boundary by itself:

- `skills.external_dirs`;
- `skills.write_approval`;
- a profile name;
- `SOUL.md` or another prompt instruction.

If the approved plan requires an enforceable read-only boundary and the consuming environment cannot
provide one, stop with `BLOCKED`.

## 6. Prepare activation without losing existing external directories

Read the current profile value again immediately before activation:

```bash
hermes -p <profile> config get skills.external_dirs --json
```

Build the desired JSON list using these deterministic rules:

1. preserve every existing entry that is not managed by this Coferlandia integration;
2. identify managed entries only when they resolve under
   `<install-root>/runtime/<40-character-sha>/skills`;
3. allow zero or one previously managed Coferlandia entry;
4. if more than one managed Coferlandia entry is present, stop as ambiguous;
5. replace the previous managed entry with the absolute new `$RUNTIME_SKILLS` path, or append it
   when this is the first activation;
6. preserve the relative order of every unrelated existing entry.

Keep both the previous and desired JSON values in local activation evidence.

Do not rewrite the whole `config.yaml` merely to change this list.

## 7. Activate the new revision

Apply the complete desired JSON list through Hermes' config writer:

```bash
hermes -p <profile> config set skills.external_dirs '<desired-json-list>'
```

Read it back:

```bash
hermes -p <profile> config get skills.external_dirs --json
```

The resulting value must exactly represent the desired list.

If the write fails, restore the previous JSON list if any partial change occurred and stop.

## 8. Verify effective Agent Skills discovery

Use a fresh Hermes process/session for discovery evidence.

List the effective skills for the selected profile:

```bash
hermes -p <profile> skills list
```

For every Coferlandia skill expected from the pinned source revision, prove:

- it is present and enabled when required;
- Hermes reports it through the external-skill tier;
- no higher-precedence project, local, or `skills.create_dir` copy shadows it;
- no same-tier ambiguous duplicate exists.

When the Hermes skills tool surface is available, call `skill_view(name)` for the required skills and
inspect its deterministic JSON result. In Hermes v0.23.4 the result includes `skill_dir`; that path
must resolve inside the exact `$RUNTIME_SKILLS` revision directory. A different path is a failed
activation even when the skill name and content appear correct.

Hermes v0.23.4 resolves names in this order:

```text
project -> local (~/.hermes/skills) -> skills.create_dir -> external_dirs
```

If a higher-precedence intentional project override exists, the approved plan must explicitly allow
that override. Otherwise a shadow is drift and activation fails closed.

Do not infer success from the configured directory existing. Hermes silently skips non-existent
external directories.

## 9. Verify Chat controllers and delivery contracts

The Chat controller family is not an Agent Skill family and must not be copied into Hermes skill
directories or duplicated into profiles.

From the exact `$SOURCE_DIR`, verify at minimum:

```text
prompts/BOOTSTRAP.md
prompts/registry.json
_protocol/delivery/
```

Then resolve every controller required by the selected delivery mode through
`prompts/registry.json` and verify that its referenced prompt file exists under the same exact
checkout.

The execution surface that invokes Chat controllers must receive this pinned source root or exact
files through its normal public mechanism. Do not copy prompt bodies into `SOUL.md`, profile
descriptions, Kanban cards, or other mutable runtime state.

If the selected execution surface cannot access both the prompt catalog and the shared delivery
contracts from the pinned revision, provisioning is incomplete.

## 10. Commit activation

Activation is successful only when all of these are true:

- source SHA is exact and source checkout remains clean;
- source manifest verification is GREEN;
- runtime Agent Skills were materialized from that source;
- the approved immutability/security property is established;
- `skills.external_dirs` preserves unrelated entries and names the new revision;
- effective Hermes discovery resolves the expected skills without unapproved shadows;
- Chat controller and delivery artifacts are readable from the same pinned source root.

Record:

```text
COFERLANDIA_PROVISIONING
status = PROVISIONED_CANDIDATE
source_revision = <40-char-sha>
release_metadata = <value>
manifest_fingerprint = <sha256>
source_root = <local path>
runtime_skills = <local path>
profile = <profile>
previous_revision = <sha or NONE>
external_dirs = PASS
skill_discovery = PASS
controller_catalog = PASS
delivery_contracts = PASS
immutability_boundary = PASS | UNVERIFIED
rollback = READY
limitations = <summary>
```

Paths are local evidence. Replace installation-specific paths with synthetic placeholders before
publishing reusable evidence.

## Rollback

Keep the previous revision and the exact previous `skills.external_dirs` JSON until the new
activation is accepted.

Rollback means:

1. set `skills.external_dirs` back to the exact previous JSON value;
2. read the value back through Hermes;
3. start a fresh process/session;
4. verify the previous effective Coferlandia skill set again;
5. verify the previous pinned controller source is still readable;
6. record the failed candidate and rollback reason.

Use:

```bash
hermes -p <profile> config set skills.external_dirs '<previous-json-list>'
hermes -p <profile> config get skills.external_dirs --json
hermes -p <profile> skills list
```

Do not delete the failed new revision as part of rollback. Preserve it for diagnosis until the
operator explicitly authorizes cleanup.

A rollback that cannot re-establish the previous effective revision is `ROLLBACK_BLOCKED`, not a
successful provisioning result.

## Reexecution and drift

### Interrupted first staging

Treat a partially created revision as evidence to inspect, not as permission to overwrite it.

Allowed recovery is narrow:

- **source exists, runtime skills absent, manifest absent:** verify exact source SHA, clean status and
  public origin, then continue from source-integrity generation;
- **source exists, valid manifest exists, runtime skills absent:** re-run `check-source`; when GREEN,
  continue with first materialization into the still-absent runtime path;
- **source and runtime skills exist:** treat the revision as staged and use the clean-revision checks
  below; do not reinstall merely because activation was interrupted;
- **runtime skills exist without a verifiable exact source checkout:** fail closed;
- **an existing manifest fails `check-source`:** fail closed; do not regenerate it to bless drift.

No recovery case may delete or replace an existing revision tree implicitly.

### Same SHA, clean staged revision

Do not reinstall.

Re-run:

- exact SHA/clean-tree verification;
- `vendor_manifest.py check-source`;
- protection checks;
- Hermes effective discovery;
- controller/delivery accessibility.

Return the existing revision as reusable when all checks pass.

### Same SHA, drifted or ambiguous staged revision

Fail closed.

Do not:

- overwrite it;
- regenerate evidence to bless the new bytes;
- silently repair it in place.

Preserve the drifted tree for diagnosis and stage a separately authorized replacement only when the
control authority approves the recovery plan.

### Upgrade to a new SHA

Create a sibling `source/<new-sha>` and `runtime/<new-sha>/skills`.

Fully stage and verify it before changing the active profile reference.

Then activate it through the normal procedure. Keep the previous revision intact until acceptance.

### Cleanup

Deleting inactive revision trees is a separate operator action.

Before cleanup prove that:

- the revision is not referenced by any Hermes profile;
- it is not needed for rollback or open evidence;
- no active controller execution is bound to it.

Cleanup is not part of ordinary provisioning or rollback.

## Failure states

Return a precise blocked state rather than weakening the procedure:

- `SOURCE_IDENTITY_BLOCKED` — exact public SHA cannot be established;
- `SOURCE_INTEGRITY_FAILED` — manifest/source bytes do not match;
- `STAGING_COLLISION` — revision path already exists unexpectedly;
- `PROTECTION_BLOCKED` — required immutable boundary cannot be established;
- `ACTIVATION_AMBIGUOUS` — multiple managed entries or unresolved config ownership;
- `SKILL_DISCOVERY_FAILED` — missing, disabled, ambiguous, or shadowed required skill;
- `CONTROLLER_CATALOG_FAILED` — required prompt/controller artifact cannot be resolved;
- `ROLLBACK_BLOCKED` — previous effective state cannot be re-established.

Never convert one of these states to success merely because the agent can continue using some other
copy of the skill.

## Upstream Hermes references

The candidate behavior used by this procedure is documented for Hermes Agent v0.23.4 at:

- [Skills system](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/features/skills.md)
- [Configuration](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/configuration.md)
- [Profiles](https://github.com/NousResearch/hermes-agent/blob/v0.23.4/website/docs/user-guide/profiles.md)

This provisioning contract does not make v0.23.4 a universal compatibility claim. Exact runtime
support remains tied to the integration's verified compatibility evidence.

## Next stages

After a `PROVISIONED_CANDIDATE` result, configure or execute the selected supervision mode only
through [WORKFLOW.md](./WORKFLOW.md).

After provisioning/workflow setup, establish any security or isolation claim only through
[VALIDATION.md](./VALIDATION.md).

Provisioning success does not itself authorize work admission, profile role assignment, Kanban task
creation, Qualification, Integration, work-item closeout, or a conformance `PASS`.
