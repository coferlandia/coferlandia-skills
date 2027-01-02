import argparse
import hashlib
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from uuid import uuid4

from .runtime import (
    CandidateFailure, Codex, DeliveryBlocked, GitHub, ProcessFailed, command, git, issue_identity_matches,
    command_environment, progress, verify_checkout,
)


ISSUE_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/([1-9][0-9]*)", re.ASCII)
REMOTE_URL = re.compile(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+/[\w.-]+)", re.ASCII)
PROFILE = ".coferlandia/ci/profile.json"
DEVELOPMENT = ".coferlandia/development/validation.json"
MAX_ROUNDS = 3


class LocalValidationUnavailable(DeliveryBlocked):
    pass


def recovery_round(rounds, failed_candidate=False):
    round_number = int(rounds) if failed_candidate else int(rounds) - 1
    if not 1 <= int(rounds) <= MAX_ROUNDS or round_number >= MAX_ROUNDS:
        raise DeliveryBlocked("Correction limit exhausted after the recovered candidate",
                              "Reconcile the failed candidate before starting another round.")
    return max(0, round_number)


def require_recovery_base(qualified_base, candidate_base, current_base):
    if qualified_base != candidate_base or candidate_base != current_base:
        raise RuntimeError("DEVELOPMENT_RECONCILIATION_REQUIRED: failed candidate needs the current base")


def require_recovered_candidate_lineage(work, candidate_base, candidate):
    try:
        git(work, "merge-base", "--is-ancestor", candidate_base, candidate)
    except ProcessFailed as error:
        if error.code != 1:
            raise
        raise RuntimeError("Recovered candidate does not descend from its recorded base SHA") from None


def record_qualification_base_revalidation(github, pr, candidate, current_base):
    advance = getattr(github, "qualification_base_advance", None)
    if advance and advance[1] == current_base:
        github.evidence(pr, (
            "<!-- cosfac-qualification-base-revalidated:v1 -->\nState: QUALIFICATION_BASE_REVALIDATED\n"
            f"Issue: {github.url}\nPR: {pr.rsplit('/', 1)[1]}\nCandidate SHA: {candidate}\n"
            f"Previous Qualification base SHA: {advance[0]}\nQualified base SHA: {current_base}"
        ))
        github.qualification_revalidated = True


def preserve_activation_handoff(result):
    return bool(result.get("resume_pending_qualification")
                and result.get("resume_activation_base") == result.get("qualification_base"))


def normalize_recovery_fields(fields):
    normalized = dict(fields)
    if "Base SHA observed" not in normalized and normalized.get("Base SHA synchronized"):
        normalized["Base SHA observed"] = normalized["Base SHA synchronized"]
    return normalized


def require_resumed_qualification_strategy(result, strategy):
    authorized = result.get("qualification_strategy")
    if ((result.get("resume_pending_qualification") or authorized == "GITHUB_NATIVE")
            and strategy != "GITHUB_NATIVE"):
        raise DeliveryBlocked(
            "Pending GitHub Qualification cannot resume with a different strategy",
            "Preserve the activated GITHUB_NATIVE gate strategy and its exact candidate evidence.")


def require_recovered_workspace_setup(historical, current):
    fields = ("commands", "working_directory", "required_services", "environment")
    if (historical.get("workspace_setup", []) != current.get("workspace_setup", [])
            or any(historical.get(field, []) != current.get(field, []) for field in fields)
            or historical.get("github", {}) != current.get("github", {})):
        raise DeliveryBlocked(
            "Recovered workspace setup differs from the current target policy",
            "Do not execute historical preparation commands; reconcile the PR with current repository policy.")


def require_resumed_closeout(result, closeout):
    authorized = result.get("resume_work_item_closeout")
    if authorized and closeout != authorized:
        raise DeliveryBlocked(
            "Qualification closeout differs from the authorized READY_FOR_CI",
            "Resume Qualification with the exact authorized work-item closeout or reconcile the issue authority.")


def safe_progress_detail(value):
    value = re.sub(r"\x1b(?:\[[0-?]*[ -/]*[@-~]|.)", "", value)
    value = "".join(character if character.isprintable() else " " for character in value)
    return " ".join(value.split())[:180]


def validate_resumed_local_development_evidence(evidence, commands, development_evidence, candidate):
    if not isinstance(evidence, list) or not isinstance(development_evidence, str):
        raise RuntimeError("Pending Qualification has no exact Development evidence")
    if f"candidate:{candidate}" not in development_evidence:
        raise RuntimeError("Pending Qualification Development evidence does not identify the exact candidate")
    expected = {check["id"]: check["command"] for check in commands}
    expected_entries = {f"{identity}: {command} (exit 0)": identity
                        for identity, command in expected.items()}
    completed = {}
    for item in evidence:
        identity = expected_entries.get(item) if isinstance(item, str) else None
        if identity not in expected or identity in completed:
            raise RuntimeError("Pending Qualification has unexpected or duplicate local Development validation evidence")
        completed[identity] = item
    if set(completed) != set(expected) or len(completed) != len(expected):
        raise RuntimeError("Pending Qualification is missing local Development validation evidence")
    return completed


def recovered_instruction_policy_changes(work, candidate_base, current_base, documentation=(), candidate=None):
    protected = {"agents.md", *(Path(item).as_posix().casefold() for item in documentation)}
    changed_paths = set()
    pairs = [(candidate_base, current_base)]
    if candidate:
        pairs.append((candidate_base, candidate))
    for left, right in pairs:
        changed = git(work, "diff", "--name-only", "--no-renames", "-z", left, right, strip=False)
        for path in changed.split("\0"):
            if not path:
                continue
            posix = Path(path).as_posix()
            if posix.casefold() in protected or Path(path).name.casefold() == "agents.md":
                changed_paths.add(posix)
    return sorted(changed_paths)


def check_staged_conflict_markers(work, conflicted):
    proc = subprocess.run(
        ["git", "--literal-pathspecs", "diff", "--cached", "--check", "--", *conflicted],
        cwd=work, env=command_environment(), capture_output=True, text=True,
        encoding="utf-8", errors="replace", check=False,
    )
    if proc.returncode == 0:
        return
    output = f"{proc.stdout}\n{proc.stderr}"
    if proc.returncode == 2:
        if "leftover conflict marker" in output:
            raise DeliveryBlocked(
                f"Merge conflict markers remain in: {', '.join(conflicted)}",
                "Remove all Git conflict markers before retrying.")
        return
    raise RuntimeError(f"Git conflict-marker check failed (exit {proc.returncode}): {output.strip()}")


def synchronize_candidate_with_base(work, worker, context, result, github, old_head, target_base,
                                    policy_changes=()):
    branch = context["branch"]
    prepare_base_ref(work, branch, target_base, github.fetch_base)
    try:
        git(work, "merge-base", "--is-ancestor", target_base, old_head)
        return None
    except ProcessFailed as error:
        if error.code != 1:
            raise
    if not policy_changes:
        try:
            git(work, "merge-tree", "--write-tree", target_base, old_head)
            progress(f"[Base Sync] clean merge-tree with {branch}@{target_base[:8]} - preserving candidate {old_head[:8]}")
            return None
        except ProcessFailed as error:
            if error.code != 1:
                raise
    progress(f"[Base Sync] merging {branch}@{target_base[:8]} into candidate {old_head[:8]}")
    conflict_error = None
    try:
        git(work, "merge", "--no-edit", "--no-commit", target_base)
    except ProcessFailed as error:
        conflict_error = error
    conflicted = [path for path in git(work, "diff", "--name-only", "--diff-filter=U", "-z", strip=False).split("\0") if path]
    if conflict_error is not None and not conflicted:
        git(work, "merge", "--abort", allow_failure=True)
        raise DeliveryBlocked(f"Could not synchronize candidate with {branch}@{target_base[:8]}: {conflict_error}",
                              "Resolve the synchronization failure before retrying.") from None
    if conflicted:
        progress(f"[Base Sync] conflicts detected ({len(conflicted)}): {', '.join(conflicted)}")
        allowed = set(conflicted)
        before_index = git(work, "ls-files", "-s", "-z", strip=False)
        identity = workspace_identity(work, branch, old_head, target_base)
        resolution = worker_result(worker, "development", work, {
            **context,
            "base": target_base,
            "candidate": old_head,
            "merge_conflict": True,
            "conflicted_files": conflicted,
            "policy_documentation_changes": list(policy_changes),
            "agent_role": "Developer (Conflict Resolution)",
            "workspace_identity": identity,
        })
        result.setdefault("agent_runs", []).append(resolution["_cosfac_execution"])
        if resolution["status"] != "pass":
            git(work, "merge", "--abort", allow_failure=True)
            raise DeliveryBlocked(
                f"Merge conflict could not be resolved: {resolution['detail']}",
                "Resolve the conflicting changes against the current target branch before retrying.")
        if git(work, "rev-parse", "HEAD") != old_head:
            git(work, "merge", "--abort", allow_failure=True)
            raise RuntimeError("Conflict resolver moved HEAD outside its authority")
        if git(work, "rev-parse", "MERGE_HEAD", allow_failure=True) != target_base:
            git(work, "merge", "--abort", allow_failure=True)
            raise RuntimeError("Conflict resolver altered the pending merge target")
        after_index = git(work, "ls-files", "-s", "-z", strip=False)
        changed_index_paths = set()
        if after_index != before_index:
            before_lines = set(before_index.split("\0"))
            after_lines = set(after_index.split("\0"))
            for line in before_lines ^ after_lines:
                if "\t" in line:
                    changed_index_paths.add(line.split("\t", 1)[1])
        unstaged = {path for path in git(work, "diff", "--name-only", "-z", strip=False).split("\0") if path}
        untracked = {path for path in git(work, "ls-files", "--others", "--exclude-standard", "-z", strip=False).split("\0") if path}
        out_of_scope = sorted(((unstaged | changed_index_paths) - allowed) | untracked)
        if out_of_scope:
            git(work, "merge", "--abort", allow_failure=True)
            raise DeliveryBlocked(
                f"Conflict resolution modified files outside the conflict set: {', '.join(out_of_scope)}",
                "Resolve only the conflicted files before retrying synchronization.")
        git(work, "--literal-pathspecs", "add", "--", *conflicted)
        if git(work, "ls-files", "-u"):
            git(work, "merge", "--abort", allow_failure=True)
            raise DeliveryBlocked("Merge conflict remains unresolved after Developer pass",
                                  "Complete conflict resolution for all unmerged files before retrying.")
        check_staged_conflict_markers(work, conflicted)
        git(work, "commit", "--no-edit")
        new_head = git(work, "rev-parse", "HEAD")
        resolution["_cosfac_execution"]["candidate"] = new_head
        progress(f"[Base Sync] conflicts resolved - candidate {new_head[:8]}")
    else:
        git(work, "commit", "--no-edit")
        new_head = git(work, "rev-parse", "HEAD")
        progress(f"[Base Sync] clean merge - candidate {new_head[:8]}")
    if (git(work, "rev-parse", f"{new_head}^1") != old_head
            or git(work, "rev-parse", f"{new_head}^2") != target_base):
        raise RuntimeError("Synchronized candidate does not preserve the exact candidate and base parents")
    if git(work, "diff", "--name-only", target_base, new_head, "--",
           PROFILE, DEVELOPMENT, ".github/workflows"):
        raise RuntimeError("Synchronized candidate changed validation contracts or GitHub Actions workflows")
    if hasattr(github, "development_evidence_identity"):
        github.development_evidence_identity = None
    result["candidate"] = new_head
    result["synced_candidate"] = new_head
    result["base_observed"] = target_base
    result["development_freeze_base"] = target_base
    result["synced_target_base"] = target_base
    result["last_state"] = "CANDIDATE_CREATED"
    result["validations"] = []
    result.pop("development_evidence", None)
    result.pop("development_run_base", None)
    result.pop("remote_development", None)
    return new_head


def resumed_development_run_base(handoff):
    evidence = handoff.get("Development evidence", "")
    match = re.search(
        r"run (\d+), attempt (\d+), candidate:([0-9a-f]{40}), fingerprint:([0-9a-f]{64})"
        r"(?:, base:([0-9a-f]{40}))?", evidence)
    base = (handoff.get("Development run base SHA")
            or (match.group(5) if match else None)
            or handoff.get("Base SHA observed"))
    return base, match


def create_workspace(number, parent):
    if os.name != "nt":
        return Path(tempfile.mkdtemp(prefix=f"cosfac-{number}-", dir=parent)).resolve()
    # Python 3.13's mkdtemp ACL excludes Codex's restricted Windows process.
    root = Path(parent or tempfile.gettempdir()) / f"cosfac-{number}-{uuid4().hex}"
    root.mkdir()
    return root.resolve()


def acquire_workspace_lock(root, name="cosfac.lock"):
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    handle = (root / name).open("a+b")
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0, os.SEEK_END)
            if handle.tell() == 0:
                handle.write(b"\0")
                handle.flush()
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except (OSError, BlockingIOError) as error:
        handle.close()
        raise RuntimeError("Another COSFAC execution owns the preserved workspace") from error
    return handle


def release_workspace_lock(handle):
    if not handle:
        return
    try:
        if os.name == "nt":
            import msvcrt
            handle.seek(0)
            msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


def workspace_lock_name(repository, number):
    digest = hashlib.sha256(repository.casefold().encode("utf-8")).hexdigest()[:16]
    return f"cosfac-{digest}-{number}.lock"


def resumable_workspace(number, parent, branch, candidate, base, checkout):
    parent = Path(parent or tempfile.gettempdir())
    expected_origin = Path(checkout).resolve()
    matches = []
    for root in parent.glob(f"cosfac-{number}-*"):
        if root.resolve().parent != parent.resolve():
            continue
        work = root / "work"
        if not work.exists():
            continue
        resolved_root = root.resolve()
        if work.is_symlink() or work.resolve() != resolved_root / "work":
            continue
        try:
            origin = Path(git(work, "remote", "get-url", "origin")).resolve()
            if (origin == expected_origin and git(work, "rev-parse", "HEAD") == candidate
                    and not git(work, "status", "--porcelain")
                    and workspace_identity(work, branch, candidate, base)):
                matches.append((root.resolve(), work.resolve()))
        except (RuntimeError, OSError, ValueError):
            continue
    return matches[0] if len(matches) == 1 else None


def checked_repo(url, checkout):
    match = ISSUE_URL.fullmatch(url)
    if not match:
        raise RuntimeError("Expected https://github.com/OWNER/REPO/issues/NUMBER")
    remote_url = git(checkout, "remote", "get-url", "origin")
    push_url = git(checkout, "remote", "get-url", "--push", "origin")
    for value in (remote_url, push_url):
        remote = REMOTE_URL.fullmatch(value.removesuffix(".git"))
        if not remote or remote[1].lower() != match[1].lower():
            raise RuntimeError("The checkout's origin fetch and push URLs must match the issue repository")
    return match[1], int(match[2])


def configuration(work, file, revision=None):
    if revision is not None:
        value = json.loads(git(work, "show", f"{revision}:{file}"))
        if not isinstance(value, dict):
            raise RuntimeError(f"Invalid repository contract {file}")
        return value
    path = work / file
    if path.is_symlink() or not path.resolve().is_relative_to(work.resolve()) or not path.is_file():
        raise RuntimeError(f"Missing repository contract {file}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError(f"Invalid repository contract {file}")
    return value


def prepare_base_ref(work, branch, base, fetch_base):
    if not git(work, "cat-file", "-t", base, allow_failure=True):
        fetch_base(work, base)
    git(work, "update-ref", f"refs/heads/{branch}", base)


def validation_shell(runner, directory):
    bash = shutil.which("bash")
    if not bash:
        raise DeliveryBlocked("Bash is unavailable on PATH",
                              "Start COSFAC from Git Bash or another environment with Bash available.")
    path = Path(bash)
    if not path.is_absolute():
        raise DeliveryBlocked("Bash did not resolve to an absolute path",
                              "Restore an absolute Git Bash executable on PATH before retrying.")
    path = Path(os.path.abspath(path))
    if os.name == "nt":
        windows_root = Path(os.environ.get("SystemRoot", r"C:\Windows"))
        local_root = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
        launchers = (windows_root / "System32", local_root / "Microsoft" / "WindowsApps")
        paths = (path, Path(os.path.realpath(bash)))
        if any(candidate.is_relative_to(root.resolve()) for candidate in paths for root in launchers):
            raise DeliveryBlocked("Bash resolved to a Windows shell launcher",
                                  "Run COSFAC from Git Bash; WSL and Windows app aliases are not supported.")
    try:
        output = runner([bash, "-c", "printf COSFAC_BASH_OK"], cwd=directory, validation=True,
                        wait_for_output=True)
    except ProcessFailed as error:
        raise DeliveryBlocked(f"Could not start the local Bash validation runtime (exit {error.code})",
                              "Restore the Git Bash runtime on PATH before retrying.") from None
    if output != "COSFAC_BASH_OK":
        raise DeliveryBlocked("The Bash validation probe returned an unexpected result",
                              "Restore a working Git Bash runtime on PATH before retrying.")
    return bash


def contract_module(name):
    catalog = Path(__file__).resolve().parents[1]
    path = catalog / "skills/meta/coferlandia-ci-adapter/scripts/coferlandia_ci_adapter_cli" / f"{name}.py"
    if not path.is_file():
        raise RuntimeError("Install COSFAC in editable mode from the Coferlandia Skills checkout")
    spec = importlib.util.spec_from_file_location(f"cosfac_{name}_contract", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate(work, config, key, candidate, runner, reused=()):
    directory = (work / config["working_directory"]).resolve()
    if not directory.is_relative_to(work.resolve()) or not directory.is_dir():
        raise RuntimeError("Validation working directory must be inside the candidate checkout")
    if not config[key]:
        raise RuntimeError(f"Repository declares no {key}")
    require_supported_services(config)
    bash = validation_shell(runner, directory)
    for name in config["environment"]:
        try:
            runner([bash, "-c", 'name=$1; [[ -n "${!name}" ]]', "cosfac", name], cwd=directory,
                   validation=True, wait_for_output=True)
        except ProcessFailed as error:
            if error.code == 1:
                raise DeliveryBlocked(f"Missing required validation environment in the local runtime: {name}",
                                      "Restore the repository's declared environment in the validation runtime.") from None
            raise DeliveryBlocked(f"Could not start the local validation environment probe (exit {error.code})",
                                  "Restore the local validation runtime and shell before retrying.") from None
    completed = {}
    for check in config[key]:
        shell = check["command"]
        identity = check["id"]
        if identity in reused:
            progress(f"[{identity}] REUSED - candidate {candidate[:8]}")
            completed[identity] = f"{identity}: accepted candidate-bound Development evidence"
            continue
        if git(work, "status", "--porcelain") or git(work, "rev-parse", "HEAD") != candidate:
            raise RuntimeError("Candidate changed before validation")
        started = time.monotonic()
        progress(f"[Validation] {check['id']} - candidate {candidate[:8]} - started")
        # These commands come from the repository's approved validation contract.
        try:
            activity = {"activity": f"Validation {identity} / {candidate[:8]}"} if runner is command else {}
            runner([bash, "-euo", "pipefail", "-c", validation_script(shell)], cwd=directory, validation=True,
                   wait_for_output=True, **activity)
        except ProcessFailed as error:
            if error.code in {126, 127}:
                raise LocalValidationUnavailable(
                    f"Validation {identity} could not run (exit {error.code})",
                    "Restore the required validation tools or use the declared remote Development gate.") from None
            if error.code >= 128 or error.code < 0:
                raise DeliveryBlocked(f"Validation {identity} could not run (exit {error.code})",
                                      "Restore the required validation tools or runtime before retrying.") from None
            raise CandidateFailure(f"Validation {identity} failed on {candidate}: {shell} (exit {error.code}). "
                                   "Reproduce the check and stop if the failure is environmental.",
                                   "Inspect the failed candidate check before retrying.",
                                   evidence=f"{identity} (exit {error.code})") from None
        if git(work, "status", "--porcelain") or git(work, "rev-parse", "HEAD") != candidate:
            raise RuntimeError(f"Validation {check['id']} modified the candidate")
        completed[identity] = f"{identity}: {shell} (exit 0)"
        progress(f"[Validation] {check['id']} OK - {int(time.monotonic() - started)}s")
    return completed


def validation_script(shell):
    return (
        "cosfac_finish() {\n"
        "  cosfac_status=$?\n"
        "  set +e\n"
        "  while IFS= read -r cosfac_pid; do\n"
        "    wait \"$cosfac_pid\"\n"
        "    cosfac_child_status=$?\n"
        "    if (( cosfac_status == 0 && cosfac_child_status != 0 )); then\n"
        "      cosfac_status=$cosfac_child_status\n"
        "    fi\n"
        "  done < <(jobs -p)\n"
        "  exit \"$cosfac_status\"\n"
        "}\n"
        "trap cosfac_finish EXIT\n"
        f"{shell}\n"
    )


def require_supported_services(config):
    if config["required_services"]:
        services = ", ".join(config["required_services"])
        raise DeliveryBlocked(f"Cannot verify required services in the local validation runtime: {services}",
                              "Verify the repository's required services in an authorized validation runtime.")


def validate_remote_runner_requirements(config):
    if not config["required_services"]:
        return
    if not remote_development_available(config):
        requirements = ", ".join(config["required_services"] or config.get("environment", []))
        raise DeliveryBlocked(f"Required Development prerequisites ({requirements}) have no supported remote validation trigger",
                              "Use an authorized execution surface declared by the repository contract.")


def remote_development_available(config):
    submission = config["github"]["submission"]
    trigger = submission.get("trigger")
    return bool(submission.get("mode") == "existing-pr-events"
                and isinstance(trigger, dict) and trigger.get("kind") == "pull-request-label")


def remote_development_required(config):
    validation_env = command_environment(validation=True)
    missing_environment = any(not validation_env.get(name) for name in config.get("environment", []))
    return bool(config["required_services"] or (missing_environment and remote_development_available(config)))


def require_remote_development_target(config, target):
    trigger = config.get("github", {}).get("submission", {}).get("trigger")
    if trigger and trigger.get("kind") == "pull-request-label" and target not in trigger.get("base_branches", []):
        raise DeliveryBlocked("Authorized delivery target is not allowed by the remote Development trigger",
                              "Reconcile the target branch and Development route before publishing a PR.")


def require_ready_action_run_name(work, config, base):
    activation = config.get("github", {}).get("submission", {}).get("activation")
    if not activation or activation.get("kind") != "ready-for-review":
        return
    workflows = {gate.get("workflow") for gate in config["github"]["gates"]}
    if any(not path or str(path).isdecimal() for path in workflows):
        raise DeliveryBlocked("Ready activation cannot bind a GitHub run to its triggering PR action",
                              "Declare a workflow run-name containing the exact PR action before activation.")
    for path in workflows:
        try:
            content = git(work, "show", f"{base}:{path}")
        except (RuntimeError, OSError, ProcessFailed):
            content = ""
        if not re.search(r"(?m)^run-name:\s*.*action:\$\{\{\s*github\.event\.action\b", content):
            raise DeliveryBlocked("Ready activation workflow has no action-bound run name",
                                  "Add a run-name containing action:${{ github.event.action }} before activation.")


def remote_development_enabled(config, result=None):
    if result and "remote_development" in result:
        return result["remote_development"] is True
    return remote_development_required(config)


def resumed_remote_development(config, run_identity, recorded_mode=None):
    required = bool(config["required_services"])
    if recorded_mode is not None:
        if recorded_mode not in {"LOCAL", "GITHUB_ACTIONS"}:
            raise DeliveryBlocked("Pending Qualification has an unknown Development route",
                                  "Restore its exact local or GitHub Actions Development evidence.")
        remote = recorded_mode == "GITHUB_ACTIONS"
        if remote != bool(run_identity):
            raise DeliveryBlocked("Pending Qualification Development route and run evidence disagree",
                                  "Reconcile the exact candidate-bound Development run before resuming.")
        if required and not remote:
            raise DeliveryBlocked("Pending Qualification lacks its required remote Development route",
                                  "Restore the exact candidate-bound GitHub Actions evidence.")
        return remote
    if required and not run_identity:
        raise DeliveryBlocked(
            "Pending Qualification is missing its required remote Development run identity",
            "Restore the candidate-bound Development run evidence before resuming Qualification.")
    return bool(run_identity)


def prepare_workspace(work, validation, branch, base, runner, preparation, head_sha=None):
    entries = validation.get("workspace_setup", [])
    directory = (work / validation["working_directory"]).resolve()
    first_id = entries[0]["id"]
    if not directory.is_relative_to(work.resolve()) or not directory.is_dir():
        raise DeliveryBlocked(f"Workspace preparation {first_id} has an invalid working directory",
                              "Restore a repository-local Development working directory before retrying.")

    def require_clean_identity(identity):
        try:
            workspace_identity(work, branch, head_sha or base, base)
            if git(work, "status", "--porcelain"):
                raise RuntimeError("workspace has tracked or untracked changes")
        except (RuntimeError, OSError, ProcessFailed) as error:
            raise DeliveryBlocked(f"Workspace preparation {identity} did not preserve the clean detached base identity",
                                  "Reconcile the preserved workspace before retrying preparation.") from None

    try:
        bash = validation_shell(runner, directory)
    except (DeliveryBlocked, RuntimeError, OSError):
        raise DeliveryBlocked(f"Workspace preparation {first_id} cannot run in the local shell",
                              "Restore the supported local Bash runtime before retrying preparation.") from None

    for entry in entries:
        identity = entry["id"]
        require_clean_identity(identity)
        started = time.monotonic()
        progress(f"Preparing workspace: {identity}")
        exit_code = None
        failed = False
        try:
            activity = {"activity": f"Workspace preparation {identity}"} if runner is command else {}
            runner([bash, "-euo", "pipefail", "-c", validation_script(entry["command"])],
                   cwd=directory, validation=True, wait_for_output=True, **activity)
        except (ProcessFailed, RuntimeError, OSError, KeyboardInterrupt) as error:
            failed = True
            exit_code = getattr(error, "code", None)
        require_clean_identity(identity)
        if failed:
            detail = f" (exit {exit_code})" if exit_code is not None else " (did not complete)"
            raise DeliveryBlocked(f"Workspace preparation {identity} failed{detail}",
                                  "Resolve the declared local workspace preparation failure before retrying.")
        preparation["checks"].append({"id": identity, "exit_code": 0})
        progress(f"[Workspace preparation] {identity} OK - {int(time.monotonic() - started)}s")


def prepare_recovered_workspace(work, root, validation, branch, base, head_sha, runner, preparation):
    if git(work, "status", "--porcelain"):
        raise DeliveryBlocked("Recovery workspace is dirty before trusted preparation",
                              "Reconcile the preserved candidate workspace before recovery.")
    git(work, "reset", "--hard", base)
    prepare_workspace(work, validation, branch, base, runner, preparation)
    git(work, "reset", "--hard", head_sha)
    workspace_identity(work, branch, head_sha, base)
    if git(work, "status", "--porcelain"):
        raise DeliveryBlocked("Recovery artifacts make the candidate workspace dirty",
                              "Reconcile ignored workspace outputs before recovery.")


def workspace_preparation_key(validation, base, candidate):
    contract = {"base": base, "candidate": candidate,
                "working_directory": validation["working_directory"],
                "workspace_setup": validation.get("workspace_setup", [])}
    return hashlib.sha256(json.dumps(contract, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def workspace_preparation_record(root, validation, base, candidate):
    path = Path(root) / ".cosfac-workspace-preparation.json"
    expected = {"status": "completed", "key": workspace_preparation_key(validation, base, candidate)}
    try:
        return json.loads(path.read_text(encoding="utf-8")) == expected
    except (OSError, ValueError):
        return False


def workspace_preparation_summary(validation, base, candidate):
    return {"base": base, "candidate": candidate,
            "working_directory": validation["working_directory"],
            "checks": [{"id": entry["id"], "exit_code": 0}
                       for entry in validation.get("workspace_setup", [])]}


def save_workspace_preparation_record(root, validation, base, candidate):
    path = Path(root) / ".cosfac-workspace-preparation.json"
    temporary = path.with_suffix(".tmp")
    temporary.write_text(json.dumps({"status": "completed",
                                     "key": workspace_preparation_key(validation, base, candidate)},
                                    sort_keys=True) + "\n", encoding="utf-8")
    temporary.replace(path)


def reusable_checks(development, qualification, approved, development_remote=False):
    if development_remote:
        return set()
    keys = ("working_directory", "environment", "required_services")
    if any(development[key] != qualification[key] for key in keys):
        return set()
    return {
        check["id"] for check in qualification["qualification_commands"]
        if check["id"] in approved and check in development["commands"]
    }


def worker_result(worker, role, work, context):
    model, effort = getattr(worker, "ROLE_MODELS", {}).get(role, ("configured", "configured"))
    label = context.get("agent_role") or {
        "development": "Developer", "development_review": "Development Review", "review": "Independent Reviewer"
    }[role]
    started = time.monotonic()
    progress(f"[{label}] Codex {model} / {effort} - started")
    data = worker(role, work, {**context, "execution_role": label,
                               "execution_model": model, "reasoning_effort": effort})
    if (not isinstance(data, dict) or data.get("status") not in {"pass", "fix", "blocked"}
            or not isinstance(data.get("detail"), str) or not data["detail"].strip()):
        raise RuntimeError(f"Invalid structured {role} result")
    if role == "development" and context.get("remote_development_pending"):
        checks = data.get("not_run_checks")
        if not isinstance(checks, list) or any(not isinstance(item, str) for item in checks):
            raise RuntimeError("Developer must explicitly identify checks not run locally")
    duration = int(time.monotonic() - started)
    # Model-authored prose can accidentally contain secrets or private context.
    # Keep terminal progress to the fixed status vocabulary and exact SHA only.
    candidate = context.get("candidate") or context.get("base")
    sha = f" - {candidate[:8]}" if isinstance(candidate, str) and re.fullmatch(r"[0-9a-f]{40}", candidate) else ""
    progress(f"[{label}] {data['status'].upper()} - {duration}s{sha}")
    data["_cosfac_execution"] = {"role": label, "model": model, "reasoning_effort": effort,
                                 "model_selection": "explicit Codex CLI arguments",
                                 "duration_seconds": duration,
                                 "candidate": context.get("candidate") or context.get("base")}
    return data


def workspace_identity(work, logical_branch, head_sha, logical_base_sha):
    work = Path(work).resolve()
    if (Path(git(work, "rev-parse", "--show-toplevel")).resolve() != work
            or git(work, "rev-parse", "HEAD") != head_sha
            or git(work, "rev-parse", "--abbrev-ref", "HEAD") != "HEAD"):
        raise RuntimeError("Assigned workspace does not match its exact detached HEAD identity")
    if git(work, "rev-parse", f"refs/heads/{logical_branch}") != logical_base_sha:
        raise RuntimeError("Logical development branch does not match its authorized base SHA")
    return {"path": str(work), "checkout": "detached", "head_sha": head_sha,
            "logical_branch": logical_branch, "logical_base_sha": logical_base_sha}


def recovered_candidate_base(work, candidate, issue_number, target_base=None, max_rounds=MAX_ROUNDS):
    commit = candidate
    expected_subject = f"Implement #{issue_number}"
    for _ in range(max_rounds + 5):
        subject = git(work, "show", "-s", "--format=%s", commit)
        parents = git(work, "show", "-s", "--format=%P", commit).split()
        if len(parents) == 2 and subject.startswith("Merge "):
            if target_base:
                try:
                    git(work, "merge-base", "--is-ancestor", commit, target_base)
                    return commit
                except ProcessFailed as error:
                    if error.code != 1:
                        raise
                try:
                    git(work, "merge-base", "--is-ancestor", parents[1], target_base)
                    return parents[1]
                except ProcessFailed as error:
                    if error.code != 1:
                        raise
            commit = parents[0]
            continue
        if subject != expected_subject:
            return commit
        if len(parents) != 1:
            raise RuntimeError("Cannot verify the original base of the recovered COSFAC candidate")
        commit = parents[0]
    if git(work, "show", "-s", "--format=%s", commit) == expected_subject:
        raise RuntimeError("Recovered COSFAC candidate exceeds the supported correction history")
    return commit


def recovered_candidate_rounds(work, candidate, issue_number, candidate_base, max_rounds=MAX_ROUNDS):
    try:
        git(work, "merge-base", "--is-ancestor", candidate_base, candidate)
    except ProcessFailed as error:
        if error.code != 1:
            raise
        raise RuntimeError("Recovered candidate studied base is not an ancestor of its history") from None
    commit = candidate
    expected_subject = f"Implement #{issue_number}"
    rounds = 0
    while commit != candidate_base:
        parents = git(work, "show", "-s", "--format=%P", commit).split()
        subject = git(work, "show", "-s", "--format=%s", commit)
        if len(parents) == 2 and subject.startswith("Merge "):
            if parents[1] == candidate_base:
                return rounds
            commit = parents[0]
            continue
        if subject != expected_subject:
            if commit == candidate and parents == [candidate_base]:
                return 0
            raise RuntimeError("Recovered candidate history is ambiguous before its studied base")
        rounds += 1
        if rounds > max_rounds:
            raise RuntimeError("Recovered COSFAC candidate exceeds the supported correction history")
        if len(parents) != 1:
            raise RuntimeError("Cannot verify the original base of the recovered COSFAC candidate")
        commit = parents[0]
    return rounds


def develop(work, root, worker, github, context, result, validation, runner, round_number, parent, feedback):
    result.pop("remote_development", None)
    if hasattr(github, "development_evidence_identity"):
        github.development_evidence_identity = None
    base = context["base"]
    previous = git(work, "rev-parse", "HEAD")
    identity = workspace_identity(work, context["branch"], previous, base)
    remote_pending = remote_development_required(validation)
    development = worker_result(worker, "development", work,
                                {**context, "feedback": feedback,
                                 "agent_role": "Fix Agent" if feedback else "Developer",
                                 "workspace_identity": identity,
                                 "remote_development_pending": remote_pending,
                                 "unrun_development_checks": [item["id"] for item in validation["commands"]]
                                 if remote_pending else []})
    result.setdefault("agent_runs", []).append(development["_cosfac_execution"])
    if development["status"] != "pass":
        raise RuntimeError(development["detail"])
    if git(work, "rev-parse", "HEAD") != previous:
        raise RuntimeError("Developer moved HEAD outside its authority")
    git(work, "add", "-A")
    if not git(work, "diff", "--cached", "--name-only", "HEAD"):
        raise RuntimeError("Developer produced no new change")
    git(work, "reset", "--soft", parent)
    git(work, "commit", "-m", f"Implement #{context['number']}")
    candidate = git(work, "rev-parse", "HEAD")
    development["_cosfac_execution"]["candidate"] = candidate
    result["candidate"] = candidate
    result["last_state"] = "CANDIDATE_CREATED"
    result["validations"] = []
    result.pop("development_evidence", None)
    result.pop("development_run_base", None)
    observed_base = github.ref(context["branch"])
    prepare_base_ref(work, context["branch"], observed_base, github.fetch_base)
    policy_base = result.get("development_freeze_base") or base
    policy_paths = sorted({"AGENTS.md", PROFILE, DEVELOPMENT, ".github/workflows",
                           *validation.get("documentation", [])})
    if git(work, "diff", "--name-only", policy_base, observed_base, "--", *policy_paths):
        raise DeliveryBlocked("Target validation policy changed while Development was running",
                              "Reconcile the current target's validation policy before running local checks.")
    result["base_observed"] = observed_base
    result["development_freeze_base"] = observed_base
    if git(work, "diff", "--name-only", policy_base, candidate, "--", PROFILE, DEVELOPMENT):
        raise RuntimeError("Candidate changed the validation contracts. Reconcile with repository authority.")
    if git(work, "diff", "--name-only", base, candidate, "--", ".github/workflows"):
        raise RuntimeError("Candidate changed GitHub Actions workflows. Reconcile with repository authority.")
    if validation.get("workspace_setup"):
        save_workspace_preparation_record(root, validation, base, candidate)
    remote = remote_development_required(validation)
    if remote:
        result["remote_development"] = True
    if remote:
        trigger = validation["github"]["submission"].get("trigger")
        if validation["github"]["submission"]["mode"] != "existing-pr-events" or not trigger or trigger.get("kind") != "pull-request-label":
            raise DeliveryBlocked("Required Development services have no supported remote validation trigger",
                                  "Use an authorized execution surface declared by the repository contract.")
        pending = [f"{check['id']}: pending remote Development (not run locally)" for check in validation["commands"]]
        if development.get("not_run_checks") != [check["id"] for check in validation["commands"]]:
            raise DeliveryBlocked("Developer did not identify all unrun remote Development checks",
                                  "Report exact executed and unrun checks without claiming a pass.")
        completed = {check["id"]: line for check, line in zip(validation["commands"], pending)}
    else:
        check = root / f"validate-{round_number}-{uuid4().hex}"
        git(work, "worktree", "add", "--detach", str(check), candidate)
        try:
            completed = validate(check, validation, "commands", candidate, runner)
        except LocalValidationUnavailable:
            if not remote_development_available(validation):
                raise
            remote = True
            result["remote_development"] = True
            progress(f"[Development Validation] Local prerequisites unavailable; using declared GitHub Actions gate")
            pending = [f"{item['id']}: pending remote Development (not run locally)"
                       for item in validation["commands"]]
            completed = {item["id"]: line for item, line in zip(validation["commands"], pending)}
    result["validations"] = list(completed.values())
    if remote:
        require_remote_development_target(validation, context["branch"])
    return completed


def independent_review(work, root, worker, context, result, completed, round_number):
    candidate = result["candidate"]
    observed_base = result["base_observed"]
    review = root / f"review-{round_number}-{uuid4().hex}"
    git(work, "worktree", "add", "--detach", str(review), candidate)
    logical_base = git(work, "rev-parse", f"refs/heads/{context['branch']}")
    candidate_diff_base = git(work, "merge-base", observed_base, candidate)
    identity = workspace_identity(review, context["branch"], candidate, logical_base)
    assessment = worker_result(worker, "review", review, {
        **context, "base": observed_base, "candidate": candidate, "candidate_diff_base": candidate_diff_base,
        "validation": list(completed.values()),
        "workspace_identity": identity,
    })
    result.setdefault("agent_runs", []).append(assessment["_cosfac_execution"])
    if git(review, "status", "--porcelain") or git(review, "rev-parse", "HEAD") != candidate:
        raise RuntimeError("Reviewer modified the frozen candidate")
    git(work, "worktree", "remove", str(review))
    counts = [assessment.get(key) for key in ("critical", "important", "minor")]
    completeness = assessment.get("completeness")
    status = assessment["status"]
    if (any(type(count) is not int or count < 0 for count in counts)
            or completeness not in {"COMPLETE", "INCOMPLETE"}
            or (status == "pass" and (any(counts[:2]) or completeness != "COMPLETE"))
            or (status == "fix" and not any(counts[:2]))):
        raise RuntimeError("Invalid independent review verdict")
    if status == "blocked":
        raise DeliveryBlocked(assessment["detail"], "Resolve the independent review blocker before retrying.")
    if status == "fix":
        raise CandidateFailure(assessment["detail"], "Address the blocking independent review findings.")
    missing = assessment.get("unverified_checks")
    equivalent = assessment.get("equivalent_checks")
    if any(not isinstance(values, list) or any(not isinstance(item, str) for item in values)
           for values in (missing, equivalent)):
        raise RuntimeError("Invalid Development evidence disposition")
    if assessment.get("development_coverage") != "COMPLETE" or missing:
        raise DeliveryBlocked(f"Unverified Development obligations: {', '.join(missing) or 'coverage incomplete'}",
                              "Collect the repository's missing Development validation evidence.")
    return assessment


def has_private_issue_context(context):
    return (context.get("private_context") is True
            or any(reference.get("private") is True
                   for reference in (context.get("referenced_issues") or [])
                   if isinstance(reference, dict)))


def can_publish_review_findings(context):
    return (not has_private_issue_context(context)
            or context.get("private_same_owner_only") is True)


def review_findings(assessment, context):
    if not can_publish_review_findings(context):
        return "Private issue context omitted from public evidence."
    return "\n".join(f"> {line.replace('<', '&lt;')}" for line in assessment["detail"].splitlines())


def record_review_findings(github, pr, candidate, base, branch, phase, verdict, context):
    if not pr or not can_publish_review_findings(context):
        return
    execution = verdict.get("_cosfac_execution") or {}
    findings = "\n".join(f"> {line.replace('<', '&lt;')}" for line in verdict["detail"].splitlines())
    github.evidence(pr, (
        "<!-- cosfac-review-findings:v1 -->\n"
        f"Phase: {phase}\n"
        f"Candidate SHA: {candidate}\n"
        f"Base reviewed: {branch}@{base}\n"
        f"Verdict: {verdict['status'].upper()}\n"
        f"Reviewer model: {execution.get('model', 'configured')} / "
        f"{execution.get('reasoning_effort', 'configured')}\n\n"
        f"Findings:\n{findings}"
    ))


def detect_project_ref(work, base):
    agents = git(work, "show", f"{base}:AGENTS.md", allow_failure=True)
    match = re.search(r"\b([A-Za-z0-9_.-]+/projects/[1-9][0-9]*)\b", agents or "")
    return match.group(1) if match else None


def development_review(work, root, worker, context, result, validation, round_number, phase):
    candidate = result["candidate"]
    observed_base = result["base_observed"]
    review = root / f"development-review-{phase}-{round_number}-{uuid4().hex}"
    git(work, "worktree", "add", "--detach", str(review), candidate)
    logical_base = git(work, "rev-parse", f"refs/heads/{context['branch']}")
    identity = workspace_identity(review, context["branch"], candidate, logical_base)
    payload = {
        **context, "base": observed_base, "candidate": candidate,
        "development_fingerprint": validation.get("fingerprint")
        or contract_module("development").development_fingerprint(validation),
        "workspace_identity": identity, "validation": list(result["validations"]),
        "unrun_checks": (list(result["validations"])
                         if phase == "pre-submission" and remote_development_enabled(validation, result) else []),
        "review_phase": phase,
    }
    if phase == "pre-submission" and result.get("prior_review_findings"):
        payload["review_mode"] = "verify-fixes"
        payload["prior_review_findings"] = result["prior_review_findings"]
        baseline = result.get("review_baseline_sha")
        if baseline and git(work, "cat-file", "-t", baseline, allow_failure=True) == "commit":
            payload["review_baseline_sha"] = baseline
            changed = git(work, "diff", "--name-only", baseline, candidate, allow_failure=True)
            if changed:
                payload["changed_since_review"] = changed.splitlines()
            delta = git(work, "diff", baseline, candidate, allow_failure=True)
            if delta:
                payload["delta_diff"] = delta[:16000]
    elif phase == "pre-submission":
        payload["review_mode"] = "full"
    elif phase == "terminal-after-green":
        payload["review_mode"] = "verify-green-evidence"
    verdict = worker_result(worker, "development_review", review, payload)
    result.setdefault("agent_runs", []).append(verdict["_cosfac_execution"])
    if git(review, "status", "--porcelain") or git(review, "rev-parse", "HEAD") != candidate:
        raise RuntimeError("Development reviewer modified the frozen candidate")
    git(work, "worktree", "remove", str(review))
    return verdict


def qualification_base(work, github, source, observed, basis, assessment, validation, config):
    if observed == basis:
        return source
    if not re.fullmatch(r"[0-9a-f]{40}", observed):
        raise RuntimeError("Candidate or base changed and the authoritative base cannot be verified")
    if assessment.get("base_sync") != "NOT_REQUIRED":
        raise RuntimeError("DEVELOPMENT_RECONCILIATION_REQUIRED: repository source synchronization is required or unresolved")
    if not git(work, "cat-file", "-t", observed, allow_failure=True):
        try:
            github.fetch_base(work, observed)
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            raise DeliveryBlocked("DEVELOPMENT_RECONCILIATION_REQUIRED: authoritative base is unavailable",
                                  "Reconcile the authoritative target ref before Qualification.") from error
    try:
        git(work, "merge-base", "--is-ancestor", basis, observed)
    except ProcessFailed as error:
        if error.code != 1:
            raise
        raise DeliveryBlocked("DEVELOPMENT_RECONCILIATION_REQUIRED: non-fast-forward change to the authoritative base",
                              "Reconcile the rewritten base before reusing Development evidence.") from None
    sources = assessment.get("base_policies")
    if not isinstance(sources, list) or not sources or any(
        not isinstance(path, str) or not path or Path(path).is_absolute() or ".." in Path(path).parts
        or not git(work, "cat-file", "-t", f"{basis}:{path}", allow_failure=True) == "blob"
        for path in sources
    ):
        raise RuntimeError("Cannot verify the policy sources used to resolve base synchronization")
    policies = {PROFILE, DEVELOPMENT, "AGENTS.md", *validation["documentation"], *config["documentation"]}
    policies.update(sources)
    policies.add(validation["github"]["submission"]["workflow"])
    submission = config["github"]["submission"].get("workflow")
    if submission:
        policies.add(submission)
    for gate in config["github"]["gates"]:
        workflow = gate.get("workflow")
        if workflow:
            policies.add(".github/workflows" if str(workflow).isdecimal() else workflow)
    if git(work, "--literal-pathspecs", "diff", "--name-only", basis, observed, "--", *sorted(policies)):
        raise RuntimeError("Requalification blocked: authoritative base changed the repository validation policy")
    if not config["identity"]["base_sensitive"]:
        return source
    if assessment["strategy"] == "GITHUB_NATIVE":
        # GitHub must supply its own effective candidate for a GitHub-native gate.
        return source
    try:
        tree = git(work, "merge-tree", "--write-tree", observed, source)
        return git(work, "commit-tree", tree, "-p", observed, "-p", source, "-m", "COSFAC local Qualification")
    except ProcessFailed as error:
        raise DeliveryBlocked("DEVELOPMENT_RECONCILIATION_REQUIRED: cannot construct the effective candidate",
                              "Reconcile the candidate with the authoritative base before Qualification.") from error


def verify_policy_before_activation(work, github, observed, basis, validation, config):
    if observed == basis:
        return
    if not git(work, "cat-file", "-t", observed, allow_failure=True):
        try:
            github.fetch_base(work, observed)
        except (RuntimeError, OSError, subprocess.SubprocessError) as error:
            raise DeliveryBlocked("DEVELOPMENT_RECONCILIATION_REQUIRED: authoritative base is unavailable",
                                  "Reconcile the authoritative target ref before Qualification.") from error
    try:
        git(work, "merge-base", "--is-ancestor", basis, observed)
    except ProcessFailed as error:
        if error.code != 1:
            raise
        raise DeliveryBlocked("DEVELOPMENT_RECONCILIATION_REQUIRED: authoritative base was rewritten",
                              "Reconcile the base before activating remote Development.") from None
    policies = {PROFILE, DEVELOPMENT, "AGENTS.md", *validation["documentation"], *config["documentation"],
                validation["github"]["submission"]["workflow"]}
    submission = config["github"]["submission"].get("workflow")
    if submission:
        policies.add(submission)
    for gate in config["github"]["gates"]:
        workflow = gate.get("workflow")
        if workflow:
            policies.add(".github/workflows" if str(workflow).isdecimal() else workflow)
    if git(work, "--literal-pathspecs", "diff", "--name-only", basis, observed, "--", *sorted(policies)):
        raise RuntimeError("Repository validation policy changed before remote Development activation")


def validate_qualification_decisions(work, context, result, assessment, integrate):
    strategy = assessment.get("strategy")
    environment = assessment.get("environment")
    closeout = assessment.get("closeout")
    authority = assessment.get("authority", "")
    if assessment.get("linkage") != "REFERENCE":
        raise DeliveryBlocked("Unsupported or unverified repository work-item linkage",
                              "Resolve the repository's rule for linking the PR to its issue.")
    if environment != "NO":
        raise RuntimeError("Qualification requires verified evidence for environment/configuration changes")
    if closeout != "CLOSE" and (closeout != "KEEP_OPEN" or not authority or authority not in context["body"]):
        raise RuntimeError("Closeout policy conflict: KEEP_OPEN requires current issue-body authority")
    if strategy not in {"LOCAL", "GITHUB_NATIVE"}:
        raise RuntimeError("Unable to resolve the repository's Qualification strategy")
    if result.setdefault("qualification_strategy", strategy) != strategy:
        raise DeliveryBlocked("Qualification strategy changed during correction",
                              "Reconcile the correction with the Qualification strategy selected for this run.")
    if assessment.get("integration_target") != context["branch"]:
        raise RuntimeError("Repository policy does not confirm the proposed base as the delivery target")
    method = assessment.get("merge_method")
    if integrate:
        policy = assessment.get("integration_policy", "")
        excerpt = assessment.get("integration_evidence", "")
        declaration = git(work, "show", f"{context['base']}:{policy}", allow_failure=True) if policy else ""
        if method not in {"merge", "squash", "rebase"} or not excerpt or excerpt not in declaration:
            raise RuntimeError("Cannot verify direct Integration method and target in repository policy")
    return strategy, environment, closeout, method


def qualify(work, root, github, worker, context, result, assessment, validation, config, fingerprint, runner, round_number):
    url, number, base, integrate = (context[key] for key in ("url", "number", "base", "integrate"))
    candidate = result["candidate"]
    round_evidence = "unknown" if result.get("recovery_rounds_unknown") else str(round_number + 1)
    development_identity = getattr(github, "development_evidence_identity", None)
    matching_identity = (development_identity if development_identity and development_identity[0] == candidate
                         else None)
    development_freeze_base = (result.get("development_freeze_base") or result.get("base_observed")
                               or (matching_identity[5] if matching_identity else base))
    if assessment is not None:
        strategy, environment, closeout, method = validate_qualification_decisions(
            work, context, result, assessment, integrate)
        require_resumed_qualification_strategy(result, strategy)
        require_resumed_closeout(result, closeout)
    branch = context.get("publication_branch", f"cosfac/issue-{number}")
    pr = result["pr"]
    github.candidate_evidence(
        branch, candidate, base, "unknown" if result.get("recovery_rounds_unknown") else round_number + 1,
        result.get("development_freeze_base") or result.get("base_observed") or base,
        [entry for entry in result.get("agent_runs", []) if entry.get("candidate") == candidate])
    progress(f"[Qualification] starting - round {round_number + 1}/{result.get('round_limit', MAX_ROUNDS)} - candidate {candidate[:8]}")
    if pr:
        # The PR head is the publication identity; the JSON field is only a report.
        published_head, published_base = github.snapshot(pr)
        synced_base = result.get("synced_target_base")
        if published_head != candidate:
            if synced_base and (published_base != synced_base
                                or published_head != result.get("published_candidate")):
                raise RuntimeError("PR head or target branch changed during synchronization; reconcile before updating Draft")
            try:
                if isinstance(github, GitHub):
                    github.update(work, pr, (published_head, published_base), candidate, validation)
                else:
                    github.update(work, pr, (published_head, published_base), candidate)
            except RuntimeError as error:
                if getattr(error, "published_candidate", None) == candidate:
                    result.update(pr=pr, published_branch=branch,
                                  published_candidate=candidate, last_state="PR_PUBLISHED")
                raise
    else:
        result["stage"] = "PR publication"
        pr = github.publish(work, branch, candidate, context["title"])
        result["pr"] = pr
    result.update(published_branch=branch, published_candidate=candidate, last_state="PR_PUBLISHED")
    result.pop("synced_candidate", None)
    github.evidence(pr, (
        "<!-- cosfac-candidate:v1 -->\n"
        f"Issue: {url}\nPR: {pr.rsplit('/', 1)[1]}\nCandidate SHA: {candidate}\n"
        f"Issue authority: {github.approved_authority}\nBase ref: {context['branch']}\n"
        f"Base SHA studied: {base}\nRounds: {round_evidence}"
    ))
    head, current_base = github.snapshot(pr)
    if head != candidate:
        raise RuntimeError("Candidate changed before Qualification")
    expected = (candidate, current_base)
    completed = {item.split(":", 1)[0]: item for item in result["validations"]}
    if assessment is not None and result.get("base_observed") != current_base:
        prior_base = result["base_observed"]
        verify_policy_before_activation(work, github, current_base, prior_base, validation, config)
        prepare_base_ref(work, context["branch"], current_base, github.fetch_base)
        context = {**context, "base": current_base}
        result["base_observed"] = current_base
        progress(f"[Independent Review] base advanced - rechecking candidate {candidate[:8]} at {current_base[:8]}")
        refreshed = development_review(work, root, worker, context, result, validation,
                                       round_number, "terminal-after-base-advance")
        if refreshed["status"] != "pass":
            raise DeliveryBlocked("A base advance changed the Development Review result",
                                  "Reconcile the candidate against the current base before another review.")
        result.update(stage="Independent Review", qualification_base=current_base)
        assessment = independent_review(work, root, worker, context, result, completed, round_number)
        strategy, environment, closeout, method = validate_qualification_decisions(
            work, context, result, assessment, integrate)
        require_resumed_qualification_strategy(result, strategy)
        require_resumed_closeout(result, closeout)
    elif assessment is None:
        prepare_base_ref(work, context["branch"], current_base, github.fetch_base)
        result["base_observed"] = current_base
    if not result.get("development_freeze_base"):
        result["development_freeze_base"] = result.get("base_observed", current_base)
    context = {**context, "pr": pr, "candidate": candidate,
               "development_fingerprint": validation.get("fingerprint")}
    result.update(published_branch=branch, published_candidate=candidate, last_state="PR_PUBLISHED")
    remote = remote_development_enabled(validation, result)
    if result.get("resume_pending_qualification"):
        require_resumed_qualification_strategy(result, strategy)
    if remote and result.get("resume_pending_qualification"):
        github.require_issue(current_base)
        github.confirm_development_remote(validation, expected, validation["fingerprint"])
        completed = {"remote-development": result.get("development_evidence", "verified candidate-bound run")}
    elif remote:
        github.require_issue(current_base)
        verify_policy_before_activation(
            work, github, current_base, result.get("development_freeze_base") or base,
            validation, config)
        pre_review = development_review(work, root, worker, context, result, validation,
                                        round_number, "pre-submission")
        if pre_review["status"] == "fix":
            result["prior_review_findings"] = pre_review["detail"]
            result["review_baseline_sha"] = candidate
            record_review_findings(github, pr, candidate, result["base_observed"], context["branch"],
                                   "pre-submission", pre_review, context)
            raise CandidateFailure(pre_review["detail"], "Address the Development pre-submission findings before activation.")
        if pre_review["status"] == "blocked":
            record_review_findings(github, pr, candidate, result["base_observed"], context["branch"],
                                   "pre-submission", pre_review, context)
            raise DeliveryBlocked(pre_review["detail"], "Resolve the Development pre-submission blocker before activation.")
        result.pop("review_baseline_sha", None)
        result.pop("prior_review_findings", None)
        github.require_issue(current_base)
        result["stage"] = "remote Development Validation"
        progress(f"[Development Validation] GitHub Actions - candidate {candidate[:8]} - starting")
        try:
            evidence = github.validate_development_remote(
                pr, validation, validation["fingerprint"], expected)
        except (RuntimeError, OSError, ValueError, KeyError, TypeError, KeyboardInterrupt) as error:
            # A failed or timed-out one-shot activation must not remain armed.
            try:
                github.development_label(pr, validation["github"]["submission"]["trigger"]["label"],
                                        False, timeout=30)
            except (RuntimeError, OSError, ValueError, KeyError, TypeError) as cleanup_error:
                raise DeliveryBlocked(
                    f"Remote Development failed and activation cleanup could not be verified: {cleanup_error}",
                    "Verify the Development activation label is removed before retrying or correcting the candidate.",
                ) from error
            raise
        result["validations"] = [evidence]
        result["development_evidence"] = evidence
        identity = getattr(github, "development_evidence_identity", None)
        result["development_run_base"] = identity[5] if identity else None
        completed = {"remote-development": evidence}
        try:
            terminal = development_review(work, root, worker, context, result, validation,
                                           round_number, "terminal-after-green")
            if terminal["status"] == "fix":
                raise CandidateFailure(terminal["detail"], "Address the terminal Development findings before READY_FOR_CI.")
            if terminal["status"] == "blocked":
                raise DeliveryBlocked(terminal["detail"], "Resolve the terminal Development blocker before READY_FOR_CI.")
        finally:
            github.development_label(pr, validation["github"]["submission"]["trigger"]["label"],
                                    False, timeout=30)
    if assessment is None:
        result["stage"] = "Independent Review"
        progress(f"[Independent Review] candidate {candidate[:8]} - starting")
        assessment = independent_review(work, root, worker, context, result, completed, round_number)
        strategy, environment, closeout, method = validate_qualification_decisions(
            work, context, result, assessment, integrate)
        require_resumed_closeout(result, closeout)
    qualification_base(work, github, candidate, current_base, base,
                       assessment, validation, config)

    def require_current():
        github.require_issue(expected[1])
        if github.snapshot(pr) != expected:
            raise RuntimeError("Candidate or base changed. Reconcile and requalify the observed PR before integration.")

    require_current()
    github.require_link(pr)
    if remote:
        github.confirm_development_remote(validation, expected, validation["fingerprint"], timeout=30)
    development_identity = getattr(github, "development_evidence_identity", None)
    matching_identity = (development_identity if development_identity and development_identity[0] == candidate
                         else None)
    development_run_base = (result.get("development_run_base") or
                            (matching_identity[5] if matching_identity else None))
    development_run_field = (f"Development run base SHA: {development_run_base}\n"
                             if remote and development_run_base else "")
    pr_number = pr.rsplit("/", 1)[1]
    disposition = f"\nWork-item closeout: {closeout}"
    if closeout == "KEEP_OPEN":
        disposition += f"\nCloseout authority: {url}"
    findings = review_findings(assessment, context)
    github.evidence(pr, (
        f"<!-- independent-review:v1 -->\nTarget: PR #{pr_number}\nHead reviewed: {candidate}\n"
        f"Base reviewed: {context['branch']}@{result['base_observed']}\nCritical: {assessment['critical']}\n"
        f"Important: {assessment['important']}\nMinor: {assessment['minor']}\n"
        f"Reviewer model: {assessment['_cosfac_execution']['model']} / "
        f"{assessment['_cosfac_execution']['reasoning_effort']}\n"
        f"Completeness: {assessment['completeness']}\nReady: YES\n\n"
        f"Findings:\n{findings}"
    ))
    require_current()
    if not preserve_activation_handoff(result):
        github.evidence(pr, (
            "<!-- coferlandia-ready-for-ci:v1 -->\nState: READY_FOR_CI\nSchema: 1\n"
        f"Issue: {url}\nPR: {pr_number}\nBranch: {branch}\nCandidate SHA: {candidate}\nBase ref: {context['branch']}\n"
        f"Issue authority: {github.approved_authority}\n"
        f"Base SHA studied: {base}\nBase SHA observed: {development_freeze_base}\n"
        f"Qualification base SHA: {result['base_observed']}\n"
        f"Rounds: {round_evidence}\nImplementation: COMPLETE\n"
        f"Development validation: {json.dumps(result['validations'])}\n"
        f"Development mode: {'GITHUB_ACTIONS' if remote else 'LOCAL'}\n"
        f"Agent model evidence: {json.dumps(result.get('agent_runs', []))}\n"
        f"Development evidence: {result.get('development_evidence', 'fresh read-only Codex review')}; candidate:{candidate}\n"
        f"{development_run_field}"
        f"Review Critical: 0\nReview Important: 0\nEnvironment change: {environment}\nEnvironment evidence: NONE\n"
            f"Next stage: Qualification{disposition}"
        ))
        record_qualification_base_revalidation(github, pr, candidate, result["base_observed"])
    result.pop("resume_pending_qualification", None)
    result.update(stage=f"{strategy} Qualification", last_state="READY_FOR_CI")
    for attempt in range(2):
        head, current_base = github.snapshot(pr)
        if head != candidate:
            raise RuntimeError("Candidate changed before Qualification")
        expected = (candidate, current_base)
        if current_base != result["base_observed"]:
            prior_base = result["base_observed"]
            verify_policy_before_activation(work, github, current_base, prior_base, validation, config)
            activation_base = getattr(github, "qualification_activation_base", None)
            if activation_base:
                github.qualification_base_advance = (activation_base, current_base)
            prepare_base_ref(work, context["branch"], current_base, github.fetch_base)
            result["base_observed"] = current_base
            refreshed = development_review(work, root, worker, context, result, validation,
                                           round_number, "qualification-base-advance")
            if refreshed["status"] != "pass":
                raise DeliveryBlocked("A base advance changed the Development Review result",
                                      "Reconcile the candidate against the current base before another review.")
            result.update(stage="Independent Review", qualification_base=current_base)
            assessment = independent_review(work, root, worker, context, result, completed, round_number)
            require_current()
            github.require_link(pr)
            strategy, environment, closeout, method = validate_qualification_decisions(
                work, context, result, assessment, integrate)
            require_resumed_qualification_strategy(result, strategy)
            require_resumed_closeout(result, closeout)
            result["stage"] = f"{strategy} Qualification"
            disposition = f"\nWork-item closeout: {closeout}"
            if closeout == "KEEP_OPEN":
                disposition += f"\nCloseout authority: {url}"
            if github.snapshot(pr) != expected:
                raise RuntimeError("Candidate or base changed before refreshed READY_FOR_CI evidence")
            if remote:
                github.confirm_development_remote(validation, expected, validation["fingerprint"], timeout=30)
            qualification_base(work, github, candidate, current_base, base,
                               assessment, validation, config)
            refreshed_findings = review_findings(assessment, context)
            github.evidence(pr, (
                f"<!-- independent-review:v1 -->\nTarget: PR #{pr.rsplit('/', 1)[1]}\n"
                f"Head reviewed: {candidate}\nBase reviewed: {context['branch']}@{current_base}\n"
                f"Critical: {assessment['critical']}\nImportant: {assessment['important']}\n"
                f"Minor: {assessment['minor']}\nReviewer model: {assessment['_cosfac_execution']['model']} / "
                f"{assessment['_cosfac_execution']['reasoning_effort']}\n"
                f"Completeness: {assessment['completeness']}\nReady: YES\n\nFindings:\n{refreshed_findings}"
            ))
            require_current()
            github.require_link(pr)
            if github.snapshot(pr) != expected:
                raise RuntimeError("Candidate or base changed before refreshed READY_FOR_CI evidence")
            github.evidence(pr, (
                "<!-- coferlandia-ready-for-ci:v1 -->\nState: READY_FOR_CI\nSchema: 1\n"
                f"Issue: {url}\nPR: {pr.rsplit('/', 1)[1]}\nBranch: {branch}\n"
                f"Candidate SHA: {candidate}\nBase ref: {context['branch']}\n"
                f"Issue authority: {github.approved_authority}\n"
                f"Base SHA studied: {base}\nBase SHA observed: {development_freeze_base}\n"
                f"Qualification base SHA: {current_base}\n"
                f"Rounds: {round_evidence}\nImplementation: COMPLETE\n"
                f"Development validation: {json.dumps(result['validations'])}\n"
                f"Development mode: {'GITHUB_ACTIONS' if remote else 'LOCAL'}\n"
                f"Agent model evidence: {json.dumps(result.get('agent_runs', []))}\n"
                f"Development evidence: {result.get('development_evidence', 'fresh read-only Codex review')}; candidate:{candidate}\n"
                f"{development_run_field}"
                f"Review Critical: 0\nReview Important: 0\nEnvironment change: {environment}\n"
                f"Environment evidence: NONE\nNext stage: Qualification{disposition}"
            ))
            record_qualification_base_revalidation(github, pr, candidate, current_base)
        prepare_base_ref(work, context["branch"], current_base, github.fetch_base)
        effective = qualification_base(work, github, candidate, current_base, base, assessment, validation, config)
        result["qualification_base"] = current_base
        require_current()
        github.require_link(pr)
        try:
            if strategy == "LOCAL":
                check = root / f"qualify-{round_number}-{attempt}-{uuid4().hex}"
                git(work, "worktree", "add", "--detach", str(check), effective)
                local = config["local"]
                reused = (reusable_checks(validation, local, assessment["equivalent_checks"], remote)
                          if effective == candidate else ())
                qualification = list(validate(check, local, "qualification_commands", effective, runner, reused).values())
            else:
                require_ready_action_run_name(work, config, current_base)
                effective, qualification = github.qualify(pr, config, expected,
                                                          ready_authorized=True)
        except RuntimeError:
            refreshed = github.snapshot(pr)
            if refreshed[0] != candidate or refreshed[1] == current_base:
                raise
        else:
            if github.snapshot(pr) == expected:
                break
    else:
        raise RuntimeError("Candidate or base changed repeatedly during Qualification. Reconcile before retrying.")
    require_current()
    if remote:
        github.confirm_development_remote(validation, expected, validation["fingerprint"], timeout=30)
    if strategy == "GITHUB_NATIVE":
        github.confirm_qualification(pr, config, expected, effective)
    result["validations"] = qualification
    result["qualified_against"] = current_base
    github.evidence(pr, (
        "<!-- coferlandia-ready-for-merge:v1 -->\nState: READY_FOR_MERGE\nSchema: 1\n"
        f"Issue: {url}\nPR: {pr_number}\nCandidate SHA: {candidate}\nQualified base SHA: {current_base}\n"
        f"Issue authority: {github.approved_authority}\n"
        f"Effective candidate: {effective}\nQualification strategy: {strategy}\n"
        f"CI profile fingerprint: {fingerprint}\nQualification evidence: {json.dumps(qualification)}\n"
        f"Review Critical: 0\nReview Important: 0\nNext stage: Merge{disposition}"
    ))
    require_current()
    result["last_state"] = "READY_FOR_MERGE"
    if integrate:
        result["stage"] = "Integration and issue closeout"
        if current_base != base:
            raise RuntimeError("Integration requires source synchronization with the qualified base")
        if remote:
            github.confirm_development_remote(validation, expected, validation["fingerprint"], timeout=30)
        integration_evidence = github.integrate(
            pr, expected, closeout, method, config if strategy == "GITHUB_NATIVE" else None,
            validation if remote_development_enabled(validation, result) else None)
        if integration_evidence is not None:
            result["validations"] = integration_evidence
    result["status"] = "COMPLETE" if integrate else "PR_READY"


def deliver(url, integrate, checkout, github=None, worker=None, workspace_root=None, extra_rounds=0,
            reauthorize=False, project=None):
    if extra_rounds < 0:
        raise ValueError("extra_rounds must be >= 0")
    round_limit = MAX_ROUNDS + extra_rounds
    started = time.monotonic()
    result = {"status": "BLOCKED", "issue": url, "pr": None, "candidate": None, "validations": [],
              "round_limit": round_limit}
    claim = None
    workspace_lock = None
    result.update(stage="repository preflight", last_state="NOT_STARTED")
    progress(f"[COSFAC] {url} - {'integration authorized' if integrate else 'PR_READY target'}")
    progress("[Preflight] Running")
    try:
        checkout = Path(git(checkout, "rev-parse", "--show-toplevel"))
        repository, number = checked_repo(url, checkout)
        workspace_parent = Path(workspace_root or tempfile.gettempdir())
        workspace_lock = acquire_workspace_lock(workspace_parent, workspace_lock_name(repository, number))
        github = github or GitHub(repository, number, checkout)
        if isinstance(github, GitHub):
            github.push_target = git(checkout, "remote", "get-url", "--push", "origin")
        issue = github.inspect()
        resumed = issue.get("existing_pr")
        if resumed and resumed.get("failed_qualification") and not resumed["draft"]:
            failed_base = (resumed.get("failed_qualification_base")
                           or resumed.get("qualification_activation_base"))
            if not failed_base:
                raise DeliveryBlocked("Failed Qualification has no recorded base identity",
                                      "Reconcile the failure evidence against its activation before recovery.")
            github.restore_failed_qualification_draft(resumed["url"], (resumed["head"], failed_base))
            resumed["draft"] = True
        if resumed:
            result.update(pr=resumed["url"], candidate=resumed["head"], observed_pr=resumed["url"],
                          observed_candidate=resumed["head"])
        if resumed and resumed.get("qualification_activation_at"):
            result["qualification_strategy"] = "GITHUB_NATIVE"
        if resumed and resumed.get("failed_qualification_strategy"):
            result["qualification_strategy"] = resumed["failed_qualification_strategy"]
        if resumed and not resumed.get("failed_qualification") and not resumed["draft"] \
                and not resumed.get("pending_qualification"):
            progress(f"[Recovery] PR #{resumed['number']} - restoring Draft after interrupted integration")
            github.restore_draft(resumed["url"], (resumed["head"], issue["base"]))
            resumed["draft"] = True
        progress(f"[Preflight] OK - {repository} #{number} - target {issue['integration_target']}")
        worker = worker or Codex()
        runner = command
        base = issue["base"]
        result.update(base=base, base_observed=base, default_branch=issue["default_branch"],
                      development_base=issue["development_base"],
                      integration_target=issue["integration_target"])
        reusable = resumable_workspace(number, workspace_parent, issue["branch"],
                                       issue["existing_pr"]["head"], base, checkout) if issue.get("existing_pr") else None
        root, work = reusable if reusable else (create_workspace(number, workspace_root), None)
        work = work or root / "work"
        progress(f"Preparing isolated checkout at {work}")
        progress(f"[COSFAC] {'resumption' if resumed else 'new execution'} - {repository} #{number} - "
                 f"target {issue['integration_target']}"
                 + (f" - PR #{resumed['number']} - candidate {resumed['head'][:8]}" if resumed else ""))
        if not reusable:
            git(checkout, "clone", "--no-hardlinks", "--no-checkout", "--", str(checkout), str(work))
            verify_checkout(work)
            if not git(work, "cat-file", "-t", base, allow_failure=True):
                git(work, "fetch", "--no-tags", git(checkout, "remote", "get-url", "origin"), base)
            git(work, "checkout", "--detach", base)
            prepare_base_ref(work, issue["branch"], base, github.fetch_base)
        resumed_entry = bool(resumed) and not bool(resumed and resumed.get("failed_qualification"))
        starting_round = 0
        context_base = base
        if resumed:
            observed_head, _ = github.snapshot(resumed["url"])
            if observed_head != resumed["head"]:
                raise RuntimeError("Existing COSFAC PR head changed during recovery preflight")
            if not reusable:
                github.fetch_base(work, resumed["head"])
                git(work, "checkout", "--detach", resumed["head"])
            recovery = None
            legacy_publication = None
            legacy_ready_handoff = None
            prior_owned_publications = []
            conflicting_ancestor_authority = False
            for note in resumed.get("comments", []):
                body = note.get("body") or ""
                fields = normalize_recovery_fields(
                    dict(line.split(": ", 1) for line in body.splitlines() if ": " in line))
                if body.startswith("<!-- coferlandia-ready-for-ci:v1 -->\n"):
                    if (fields.get("State") == "READY_FOR_CI"
                            and issue_identity_matches(fields.get("Issue"), url)
                            and fields.get("PR") == str(resumed["number"])
                            and fields.get("Branch") == resumed["branch"]
                            and fields.get("Candidate SHA") == resumed["head"]
                            and fields.get("Issue authority") == github.approved_authority
                            and fields.get("Base ref") == issue["branch"]
                            and fields.get("Base SHA studied")
                            and (not fields.get("Rounds") or fields["Rounds"].isdecimal()
                                 or fields["Rounds"].lower() == "unknown")):
                        legacy_ready_handoff = fields
                if body.startswith("<!-- cosfac:v1 -->\nCOSFAC: BLOCKED\n"):
                    fields = dict(line.split(": ", 1) for line in body.splitlines() if ": " in line)
                    exact_legacy_candidate = (
                        fields.get("published_branch") == resumed["branch"]
                        and fields.get("published_candidate") == resumed["head"])
                    if (fields.get("published_branch") == resumed["branch"]
                            and re.fullmatch(r"[0-9a-f]{40}", fields.get("published_candidate", ""))
                            and (not fields.get("issue") or issue_identity_matches(fields.get("issue"), url))
                            and (not fields.get("pr") or fields["pr"].rstrip("/") in
                                 (str(resumed["number"]), resumed["url"].rstrip("/")))):
                        if (fields.get("Base ref") and fields["Base ref"] != issue["branch"]) or (
                                not reauthorize and fields.get("Issue authority")
                                and fields["Issue authority"] != github.approved_authority):
                            conflicting_ancestor_authority = True
                        else:
                            prior_owned_publications.append(fields)
                    if exact_legacy_candidate and (
                            (fields.get("Base ref") and fields["Base ref"] != issue["branch"])
                            or (not reauthorize and fields.get("Issue authority")
                                and fields["Issue authority"] != github.approved_authority)):
                        raise RuntimeError("Legacy recovery evidence conflicts with current Issue authority or Base ref")
                    if exact_legacy_candidate and fields.get("pr"):
                        recorded_pr = fields["pr"].rstrip("/")
                        if recorded_pr not in (str(resumed["number"]), resumed["url"].rstrip("/")):
                            raise RuntimeError("Legacy recovery evidence conflicts with the exact PR")
                    if exact_legacy_candidate:
                        legacy_publication = fields
                if not body.startswith(("<!-- cosfac-candidate-recovery:v1 -->\n",
                                        "<!-- cosfac-candidate:v1 -->\n")):
                    continue
                exact_candidate_evidence = (
                    fields.get("PR", str(resumed["number"])) == str(resumed["number"])
                    and fields.get("Branch", resumed["branch"]) == resumed["branch"]
                    and fields.get("Candidate SHA") == resumed["head"]
                    and issue_identity_matches(fields.get("Issue"), url))
                if exact_candidate_evidence and (
                        fields.get("Base ref") != issue["branch"]
                        or (not reauthorize and fields.get("Issue authority") != github.approved_authority)):
                    raise RuntimeError("Recovered candidate evidence does not match the current Issue authority or Base ref")
                if (exact_candidate_evidence and reauthorize
                        and fields.get("Issue authority") != github.approved_authority):
                    progress(f"[Recovery] reauthorizing candidate {resumed['head'][:8]} under updated Issue authority")
                if (exact_candidate_evidence and fields.get("Base SHA studied") and fields.get("Rounds")):
                    if recovery and recovery["Base SHA studied"] != fields["Base SHA studied"]:
                        raise RuntimeError("Conflicting recovery evidence for the exact PR candidate")
                    if recovery and recovery["Rounds"] != fields["Rounds"]:
                        if "unknown" in (recovery["Rounds"].lower(), fields["Rounds"].lower()):
                            fields["Rounds"] = "unknown"
                        else:
                            raise RuntimeError("Conflicting recovery evidence for the exact PR candidate")
                    recovery = fields
            recorded_observed_base = ((legacy_ready_handoff or {}).get("Base SHA observed")
                                      or (legacy_ready_handoff or {}).get("Base SHA synchronized")
                                      or (legacy_publication or {}).get("Base SHA observed")
                                      or (legacy_publication or {}).get("Base SHA synchronized"))
            if recorded_observed_base:
                try:
                    git(work, "merge-base", "--is-ancestor", recorded_observed_base, base)
                except ProcessFailed as error:
                    if error.code != 1:
                        raise
                    raise RuntimeError("Recovered candidate observed base is outside the authorized target history") from None
            if recovery:
                candidate_base = recovery["Base SHA studied"]
                if recovery["Rounds"].lower() == "unknown":
                    recovered_candidate_rounds(work, resumed["head"], number, candidate_base, max_rounds=round_limit)
                    result["recovery_rounds_unknown"] = True
                    starting_round = MAX_ROUNDS - 1
                else:
                    recorded_rounds = int(recovery["Rounds"])
                    verified_rounds = recovered_candidate_rounds(
                        work, resumed["head"], number, candidate_base, max_rounds=round_limit)
                    starting_round = recovery_round(
                        max(recorded_rounds, verified_rounds), resumed.get("failed_qualification"))
                if recovery.get("Agent model evidence"):
                    try:
                        result["agent_runs"] = json.loads(recovery["Agent model evidence"])
                    except (TypeError, ValueError):
                        raise RuntimeError("Recovered candidate has malformed agent model evidence") from None
                    if not isinstance(result["agent_runs"], list):
                        raise RuntimeError("Recovered candidate has malformed agent model evidence")
            elif legacy_ready_handoff or legacy_publication:
                historical_target = ((legacy_ready_handoff or {}).get("Base SHA observed")
                                     or (legacy_ready_handoff or {}).get("Base SHA synchronized")
                                     or (legacy_publication or {}).get("Base SHA observed")
                                     or (legacy_publication or {}).get("Base SHA synchronized")
                                     or resumed["base"])
                candidate_base = ((legacy_ready_handoff or {}).get("Base SHA studied")
                                  or (legacy_publication or {}).get("Base SHA studied")
                                  or git(work, "merge-base", resumed["head"], historical_target))
                try:
                    git(work, "merge-base", "--is-ancestor", candidate_base, resumed["head"])
                except ProcessFailed as error:
                    if error.code != 1:
                        raise
                    candidate_base = recovered_candidate_base(work, resumed["head"], number, target_base=base,
                                                              max_rounds=round_limit)
                try:
                    git(work, "merge-base", "--is-ancestor", historical_target, base)
                except ProcessFailed as error:
                    if error.code != 1:
                        raise
                    raise RuntimeError("Legacy PR recovery cannot verify a fast-forward from its historical target") from None
                if (not (legacy_ready_handoff or {}).get("Base SHA studied")
                        and not (legacy_publication or {}).get("Base SHA studied")
                        and git(work, "show", "-s", "--format=%s", candidate_base) == f"Implement #{number}"):
                    raise RuntimeError("Legacy PR recovery cannot infer its original base from candidate history")
                if not legacy_ready_handoff or not legacy_ready_handoff.get("Rounds"):
                    result["recovery_rounds_unknown"] = True
                if legacy_ready_handoff and legacy_ready_handoff.get("Rounds"):
                    if legacy_ready_handoff["Rounds"].lower() == "unknown":
                        result["recovery_rounds_unknown"] = True
                        starting_round = MAX_ROUNDS - 1
                    else:
                        committed_rounds = int(legacy_ready_handoff["Rounds"])
                        committed_rounds = max(
                            committed_rounds,
                            recovered_candidate_rounds(work, resumed["head"], number, candidate_base,
                                                       max_rounds=round_limit))
                        if not 1 <= committed_rounds <= round_limit:
                            raise RuntimeError("Legacy PR recovery cannot verify its bounded correction history")
                        starting_round = recovery_round(committed_rounds, resumed.get("failed_qualification"))
                else:
                    # Legacy publication markers did not reliably retain attempted rounds.
                    # Revalidate once at the final allowed round and never grant another fix.
                    recovered_candidate_rounds(work, resumed["head"], number, candidate_base, max_rounds=round_limit)
                    starting_round = MAX_ROUNDS - 1
            else:
                if conflicting_ancestor_authority:
                    raise RuntimeError("Legacy recovery evidence conflicts with current Issue authority or Base ref")
                # Fall back to verifiable Git/GitHub provenance only when an authenticated
                # historical COSFAC record binds this PR/branch to an ancestor of HEAD.
                verified_ancestor = None
                for record in reversed(prior_owned_publications):
                    prior_sha = record["published_candidate"]
                    if not git(work, "cat-file", "-t", prior_sha, allow_failure=True):
                        continue
                    try:
                        git(work, "merge-base", "--is-ancestor", prior_sha, resumed["head"])
                        verified_ancestor = prior_sha
                        break
                    except ProcessFailed as error:
                        if error.code != 1:
                            raise
                if not verified_ancestor:
                    raise RuntimeError("Recovered PR has no exact candidate and round evidence")
                candidate_base = recovered_candidate_base(work, resumed["head"], number, target_base=base,
                                                              max_rounds=round_limit)
                require_recovered_candidate_lineage(work, candidate_base, resumed["head"])
                verified_rounds = recovered_candidate_rounds(
                    work, resumed["head"], number, candidate_base, max_rounds=round_limit)
                if not 1 <= verified_rounds <= round_limit:
                    raise RuntimeError("Recovered PR has no exact candidate and round evidence")
                result["recovery_rounds_unknown"] = True
                starting_round = MAX_ROUNDS - 1
                progress(f"[Recovery] PR #{resumed['number']} - verified via Git/GitHub provenance "
                         f"(ancestor {verified_ancestor[:8]}; {verified_rounds} commit(s); rounds unknown)")
            if legacy_ready_handoff and legacy_ready_handoff.get("Base SHA observed"):
                result["development_freeze_base"] = legacy_ready_handoff["Base SHA observed"]
            elif recovery and recovery.get("Base SHA observed"):
                result["development_freeze_base"] = recovery["Base SHA observed"]
            elif legacy_publication:
                result["development_freeze_base"] = (legacy_publication.get("Base SHA observed")
                                                      or legacy_publication.get("Base SHA synchronized"))
            if resumed.get("failed_qualification"):
                if result.get("recovery_rounds_unknown"):
                    raise DeliveryBlocked("Legacy failed Qualification has unknown correction rounds",
                                          "Reconcile the candidate history before another correction attempt.")
                if not resumed.get("failed_qualification_base"):
                    raise DeliveryBlocked("Failed Qualification has no recorded base identity",
                                          "Reconcile the failure evidence against the current base before correcting.")
                result["qualification_base"] = resumed["failed_qualification_base"]
                require_recovery_base(result["qualification_base"], candidate_base, base)
            try:
                git(work, "merge-base", "--is-ancestor", resumed["base"], base)
            except ProcessFailed as error:
                if error.code != 1:
                    raise
                raise RuntimeError("Recovered PR historical base is outside the authorized target history") from None
            try:
                git(work, "merge-base", "--is-ancestor", candidate_base, base)
            except ProcessFailed as error:
                if error.code != 1:
                    raise
                raise RuntimeError("Recovered candidate base is outside the authorized target history") from None
            require_recovered_candidate_lineage(work, candidate_base, resumed["head"])
            if git(work, "diff", "--name-only", candidate_base, resumed["head"], "--",
                   PROFILE, DEVELOPMENT, ".github/workflows"):
                raise RuntimeError("Recovered candidate changed validation contracts or GitHub Actions workflows")
            prepare_base_ref(work, issue["branch"], candidate_base, github.fetch_base)
            context_base = candidate_base
            result["base"] = candidate_base
            result.update(pr=resumed["url"], candidate=resumed["head"],
                          published_candidate=resumed["head"], published_branch=resumed["branch"],
                          base_observed=base, last_state="PR_PUBLISHED")
            progress(f"[Recovery] PR #{resumed['number']} - HEAD {resumed['head'][:8]}")
        result["workspace"] = str(work)
        policy_documentation_changes = []
        if resumed:
            github.fetch_base(work, base)
            historical_validation = configuration(work, DEVELOPMENT, context_base)
            current_validation = configuration(work, DEVELOPMENT, base)
            policy_documentation_changes = recovered_instruction_policy_changes(
                work, context_base, base,
                (*historical_validation.get("documentation", []),
                 *current_validation.get("documentation", [])),
                candidate=resumed["head"])
            if policy_documentation_changes:
                progress(f"[Recovery] policy documentation changed on base "
                         f"({', '.join(policy_documentation_changes)}) - evaluating against current instructions")
            require_recovered_workspace_setup(historical_validation, current_validation)
        validation = configuration(work, DEVELOPMENT, context_base if resumed else None)
        config = configuration(work, PROFILE, context_base if resumed else None)
        development_contract = contract_module("development")
        development_contract.validate_development_contract(validation, verify_fingerprint=True)
        validation.setdefault("fingerprint", development_contract.development_fingerprint(validation))
        profile_contract = contract_module("profile")
        fingerprint = profile_contract.profile_fingerprint(config)
        profile_contract.validate_profile(config, verify_fingerprint=True)
        if any(repo["repository"].lower() != repository.lower() for repo in (validation, config)):
            raise RuntimeError("Validation contracts identify a different repository")
        # Re-read before the cooperative claim. A different base must be inspected afresh.
        if github.inspect() != issue:
            raise RuntimeError("Issue or base changed during checkout preparation")
        validate_remote_runner_requirements(validation)
        claim = github.start()
        if isinstance(github, GitHub):
            project_ref = project or detect_project_ref(work, base)
            if project_ref:
                github.move_project_in_progress(project_ref)
        result["last_state"] = "IN_PROGRESS"
        context = {**issue, "base": context_base, "url": url, "number": number, "integrate": integrate}
        if policy_documentation_changes:
            context["policy_documentation_changes"] = policy_documentation_changes
        pending_qualification = bool(resumed and resumed.get("pending_qualification") and not reauthorize)
        if pending_qualification:
            github.qualification_activation_at = resumed.get("qualification_activation_at")
            github.qualification_activation_candidate = resumed.get("qualification_activation_candidate")
            github.qualification_activation_base = resumed.get("qualification_activation_base")
            github.qualification_timeline_baseline = resumed.get("qualification_timeline_baseline")
            github.qualification_baselines = resumed.get("qualification_baselines", {})
            if not github.qualification_activation_at:
                raise RuntimeError("Pending Qualification has no verified activation timestamp")
            result["resume_activation_base"] = github.qualification_activation_base
            result["qualification_base"] = base
        if "workspace_setup" in validation and not resumed:
            result["stage"] = "workspace preparation"
            result["preparation"] = {"base": base, "working_directory": validation["working_directory"], "checks": []}
            prepare_workspace(work, validation, issue["branch"], base, runner, result["preparation"])
            save_workspace_preparation_record(root, validation, base, base)
            context["preparation"] = result["preparation"]
        feedback = (resumed.get("failed_qualification_summary")
                    or resumed.get("failed_qualification_detail", "")) if resumed else ""
        if resumed and policy_documentation_changes:
            policy_context = {**context, "base": base, "candidate": resumed["head"]}
            result["candidate"] = resumed["head"]
            prepare_base_ref(work, issue["branch"], base, github.fetch_base)
            verdict = development_review(work, root, worker, policy_context, result,
                                         current_validation, starting_round, "policy-reconciliation")
            if verdict["status"] != "pass":
                raise DeliveryBlocked(
                    f"Updated repository policy blocks recovery: {verdict['detail']}",
                    "Resolve the policy incompatibility before running local setup or validation.")
            prepare_base_ref(work, issue["branch"], context_base, github.fetch_base)
        if resumed:
            prepared = ("workspace_setup" not in validation
                        or workspace_preparation_record(root, validation, context_base, resumed["head"]))
            if "workspace_setup" in validation and prepared:
                result["preparation"] = workspace_preparation_summary(validation, context_base, resumed["head"])
                context["preparation"] = result["preparation"]
            if not prepared:
                if reusable:
                    root = create_workspace(number, workspace_parent)
                    work = root / "work"
                    git(checkout, "clone", "--no-hardlinks", "--no-checkout", "--", str(checkout), str(work))
                    verify_checkout(work)
                    github.fetch_base(work, resumed["head"])
                    git(work, "checkout", "--detach", resumed["head"])
                    prepare_base_ref(work, issue["branch"], context_base, github.fetch_base)
                    result["workspace"] = str(work)
                    progress(f"[Recovery] preserved prior workspace; preparing a fresh checkout at {resumed['head'][:8]}")
                result["stage"] = "workspace preparation"
                result["preparation"] = {"base": context_base, "candidate": resumed["head"],
                                         "working_directory": validation["working_directory"], "checks": []}
                prepare_recovered_workspace(work, root, validation, issue["branch"], context_base,
                                            resumed["head"], runner, result["preparation"])
                save_workspace_preparation_record(root, validation, context_base, resumed["head"])
                context["preparation"] = result["preparation"]
        for key in ("user.name", "user.email"):
            value = git(checkout, "config", "--get", key, allow_failure=True)
            if value:
                git(work, "config", key, value)
        if resumed and not pending_qualification and context_base != base:
            synced = synchronize_candidate_with_base(
                work, worker, context, result, github, resumed["head"], base,
                policy_changes=policy_documentation_changes)
            if synced:
                context_base = base
                context["base"] = base
                context["candidate"] = synced
                validation = configuration(work, DEVELOPMENT, base)
                config = configuration(work, PROFILE, base)
                development_contract.validate_development_contract(validation, verify_fingerprint=True)
                validation.setdefault("fingerprint", development_contract.development_fingerprint(validation))
                fingerprint = profile_contract.profile_fingerprint(config)
                profile_contract.validate_profile(config, verify_fingerprint=True)
                resumed_entry = True
                progress(f"[Revalidation] candidate {synced[:8]} invalidated prior evidence after base sync")
        for round_number in range(starting_round, round_limit):
            result["rounds"] = round_number + 1
            try:
                prepare_base_ref(work, issue["branch"], context_base, github.fetch_base)
                if pending_qualification:
                    pending_qualification = False
                    resumed_entry = False
                    ready_for_ci = resumed["ready_for_ci"]
                    result["resume_work_item_closeout"] = ready_for_ci.get("Work-item closeout")
                    try:
                        result["validations"] = json.loads(ready_for_ci["Development validation"])
                    except (KeyError, TypeError, ValueError):
                        raise RuntimeError("Pending Qualification has no exact Development evidence") from None
                    result["development_evidence"] = ready_for_ci.get("Development evidence", "")
                    development_base, match = resumed_development_run_base(ready_for_ci)
                    result["remote_development"] = resumed_remote_development(
                        validation, match, ready_for_ci.get("Development mode"))
                    if not remote_development_enabled(validation, result):
                        completed = validate_resumed_local_development_evidence(
                            result["validations"], validation["commands"],
                            result["development_evidence"], result["candidate"])
                    result["development_freeze_base"] = ready_for_ci["Base SHA observed"]
                    result["resume_pending_qualification"] = True
                    if match:
                        github.development_evidence_identity = (
                            match.group(3), resumed["number"], int(match.group(1)),
                            int(match.group(2)), match.group(4), development_base)
                    if remote_development_enabled(validation, result):
                        github.confirm_development_remote(
                            validation, (result["candidate"], resumed["base"]), validation["fingerprint"])
                    if remote_development_enabled(validation, result):
                        completed = {check["id"]: result["development_evidence"]
                                     for check in validation["commands"]}
                    result["stage"] = "Development Review"
                    verdict = development_review(work, root, worker, context, result, validation,
                                                 round_number, "qualification-resume")
                    if verdict["status"] == "fix":
                        raise CandidateFailure(verdict["detail"], "Correct the resumed candidate before Qualification.")
                    if verdict["status"] == "blocked":
                        raise DeliveryBlocked(verdict["detail"], "Resolve the Development Review blocker before Qualification.")
                    assessment = independent_review(work, root, worker, context, result, completed, round_number)
                    qualify(work, root, github, worker, context, result, assessment, validation, config,
                            fingerprint, runner, round_number)
                    break
                elif resumed_entry:
                    resumed_entry = False
                    if remote_development_enabled(validation, result):
                        result["validations"] = [
                            f"{check['id']}: pending remote Development (not run locally)"
                            for check in validation["commands"]
                        ]
                        completed = {}
                    else:
                        check = root / f"validate-resumed-{round_number}-{uuid4().hex}"
                        git(work, "worktree", "add", "--detach", str(check), result["candidate"])
                        try:
                            completed = validate(check, validation, "commands", result["candidate"], runner)
                            result["validations"] = list(completed.values())
                        except LocalValidationUnavailable:
                            if not remote_development_available(validation):
                                raise
                            result["remote_development"] = True
                            completed = {item["id"]: f"{item['id']}: pending remote Development (not run locally)"
                                         for item in validation["commands"]}
                            result["validations"] = list(completed.values())
                    result["stage"] = "Independent Review"
                else:
                    result["stage"] = "Development and independent review"
                    parent = result.get("synced_candidate") or result.get("published_candidate", base)
                    completed = develop(work, root, worker, github, context, result, validation, runner,
                                        round_number, parent, feedback)
                assessment = None
                if not remote_development_enabled(validation, result):
                    result["stage"] = "Development Review"
                    progress(f"[Development Review] candidate {result['candidate'][:8]} - round "
                             f"{round_number + 1}/{round_limit}")
                    verdict = development_review(work, root, worker, context, result, validation,
                                                 round_number, "terminal-local")
                    if verdict["status"] == "fix":
                        raise CandidateFailure(verdict["detail"], "Address Development Review findings before Qualification.")
                    if verdict["status"] == "blocked":
                        raise DeliveryBlocked(verdict["detail"], "Resolve the Development Review blocker before Qualification.")
                    assessment = independent_review(work, root, worker, context, result, completed, round_number)
                qualify(work, root, github, worker, context, result, assessment, validation, config,
                        fingerprint, runner, round_number)
                break
            except CandidateFailure as error:
                feedback = str(error)
                qualification_failure = (result["stage"].endswith(" Qualification")
                                         or result["stage"] == "Integration and issue closeout")
                review_after_base_advance = (
                    result["stage"] == "Independent Review"
                    and result.get("qualification_base") is not None
                    and result.get("qualification_base") != context["base"])
                resumed_review_failure = bool(
                    resumed and resumed.get("pending_qualification")
                    and result["stage"] in {"Development Review", "Independent Review"})
                if qualification_failure or resumed_review_failure or review_after_base_advance:
                    expected = (result["candidate"], result["qualification_base"])
                    if github.snapshot(result["pr"]) != expected:
                        raise RuntimeError("Candidate or base changed while Qualification was running") from None
                    evidence = json.dumps(error.evidence).replace("<", "&lt;")
                    failure_summary = " ".join(
                        str(getattr(error, "public_reason", "Inspect the recorded failure evidence.")).split())
                    marker = "Qualification failed" if qualification_failure else "Candidate failed"
                    github.evidence(result["pr"], f"{marker}\nCandidate SHA: {result['candidate']}\n"
                                                  f"Issue authority: {github.approved_authority}\n"
                                                  f"Qualification base SHA: {result.get('qualification_base', '')}\n"
                                                  f"Qualification strategy: {result.get('qualification_strategy', '')}\n"
                                                  f"Failure summary: {failure_summary}\n"
                                                  f"Evidence: {evidence}")
                    if isinstance(github, GitHub) and not github.pull(result["pr"])["draft"]:
                        github.restore_failed_qualification_draft(result["pr"], expected)
                    if resumed_review_failure:
                        resumed["pending_qualification"] = False
                        result.pop("resume_pending_qualification", None)
                    if result["qualification_base"] != context["base"]:
                        raise RuntimeError(
                            f"DEVELOPMENT_RECONCILIATION_REQUIRED: correction needs the current base; "
                            f"review finding requires candidate reconciliation: {feedback}") from None
                if round_number + 1 < round_limit and remote_development_enabled(validation, result) and result.get("pr"):
                    expected = github.snapshot(result["pr"])
                    if expected[0] != result.get("candidate"):
                        raise RuntimeError("Candidate changed before Development correction") from None
                    label = validation["github"]["submission"]["trigger"]["label"]
                    progress(f"[Development Validation] disarming {label} before correction")
                    github.disarm_development_label(result["pr"], label, expected)
                if round_number + 1 == round_limit:
                    raise DeliveryBlocked(f"Correction limit exhausted: {feedback}",
                                          "Review the last failed check or review before starting another run.") from None
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, KeyboardInterrupt) as error:
        active_context = locals().get("context") or {}
        private_context = has_private_issue_context(active_context)
        redact_output = private_context and not can_publish_review_findings(active_context)
        raw_reason = str(error) or "Interrupted. Reconcile the issue, PR and preserved checkout before retrying."
        if private_context and "root" in locals():
            try:
                log_path = Path(root) / "last-failure.txt"
                log_path.write_text(
                    f"Issue: {url}\nPR: {result.get('pr') or 'none'}\n"
                    f"Candidate: {result.get('candidate') or 'none'}\n"
                    f"Stage: {result.get('stage') or 'unknown'}\n"
                    f"Reason:\n{raw_reason}\n",
                    encoding="utf-8",
                )
                progress(f"[Diagnostics] private failure detail saved locally: {log_path}")
            except OSError:
                pass
        result["reason"] = ("Private issue context omitted from output." if redact_output else raw_reason)
        result["blocked_stage"] = result["stage"]
        safe_public_reason = (getattr(error, "public_reason", None)
                              if isinstance(error, DeliveryBlocked) else None)
        result["public_reason"] = (safe_public_reason or f"Reconcile the last observed state before retrying {result['stage']}.")
        result["last_state"] = getattr(error, "last_state", result["last_state"])
        if hasattr(error, "published_branch"):
            published_pr = getattr(error, "published_pr", None)
            result.update(published_branch=error.published_branch,
                          published_candidate=error.published_candidate,
                          last_state="PR_PUBLISHED" if published_pr else "BRANCH_PUBLISHED")
            if published_pr:
                result["pr"] = published_pr
    if result["status"] != "BLOCKED":
        result["last_state"] = result["status"]
    result.pop("stage")
    if claim is not None:
        try:
            github.finish(claim, result)
        except (RuntimeError, OSError, ValueError, KeyError, TypeError, KeyboardInterrupt) as error:
            result["coordination"] = "UPDATE_FAILED"
            result["status"] = "BLOCKED"
            result["reason"] = f"{result.get('reason', 'Delivery reached its goal')}; cannot update issue marker: {error}"
    release_workspace_lock(workspace_lock)
    progress(f"[COSFAC] {result['status']} - {repository if 'repository' in locals() else url}"
             f" #{number if 'number' in locals() else '?'} - PR {result.get('pr') or 'none'}"
             f" - candidate {str(result.get('candidate') or '')[:8]}"
             f" - rounds {result.get('rounds', 0)} - validations {len(result.get('validations', []))}"
             f" - total {int(time.monotonic() - started)}s")
    return result


def main():
    parser = argparse.ArgumentParser(description="Deliver one approved GitHub issue")
    parser.add_argument("issue", help="https://github.com/OWNER/REPO/issues/NUMBER")
    parser.add_argument("--integrate", action="store_true",
                        help="Request Integration; blocked until GitHub can bind exact head and base SHAs")
    parser.add_argument("--extra-rounds", type=int, default=0,
                        help="Explicitly authorize additional correction rounds beyond MAX_ROUNDS without resetting history")
    parser.add_argument("--reauthorize", action="store_true",
                        help="Accept an updated Issue authority hash on recovery and revalidate the candidate afresh")
    parser.add_argument("--project", default=None,
                        help="Optional GitHub Project (OWNER/NUMBER) to move the issue to 'In progress' on start")
    args = parser.parse_args()
    result = deliver(args.issue, args.integrate, Path.cwd(), extra_rounds=args.extra_rounds,
                     reauthorize=args.reauthorize, project=args.project)
    print(json.dumps(result, ensure_ascii=True))
    return int(result["status"] == "BLOCKED")


if __name__ == "__main__":
    raise SystemExit(main())
