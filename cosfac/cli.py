import argparse
import importlib.util
import json
import os
import re
import shutil
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from .runtime import (
    CandidateFailure, Codex, DeliveryBlocked, GitHub, ProcessFailed, command, git, progress,
)


ISSUE_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/([1-9][0-9]*)", re.ASCII)
REMOTE_URL = re.compile(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+/[\w.-]+)", re.ASCII)
PROFILE = ".coferlandia/ci/profile.json"
DEVELOPMENT = ".coferlandia/development/validation.json"
MAX_ROUNDS = 3


def create_workspace(number, parent):
    if os.name != "nt":
        return Path(tempfile.mkdtemp(prefix=f"cosfac-{number}-", dir=parent)).resolve()
    # Python 3.13's mkdtemp ACL excludes Codex's restricted Windows process.
    root = Path(parent or tempfile.gettempdir()) / f"cosfac-{number}-{uuid4().hex}"
    root.mkdir()
    return root.resolve()


def resumable_workspace(number, parent, branch, candidate, base):
    parent = Path(parent or tempfile.gettempdir())
    matches = []
    for root in parent.glob(f"cosfac-{number}-*"):
        work = root / "work"
        if not work.exists():
            continue
        try:
            if (git(work, "rev-parse", "HEAD") == candidate and not git(work, "status", "--porcelain")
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
        output = runner([bash, "-c", "printf COSFAC_BASH_OK"], cwd=directory, validation=True)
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
            runner([bash, "-c", 'name=$1; [[ -n "${!name}" ]]', "cosfac", name], cwd=directory, validation=True)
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
            completed[identity] = f"{identity}: accepted candidate-bound Development evidence"
            continue
        if git(work, "status", "--porcelain") or git(work, "rev-parse", "HEAD") != candidate:
            raise RuntimeError("Candidate changed before validation")
        progress(f"Validating {check['id']} at {candidate[:12]}")
        # These commands come from the repository's approved validation contract.
        try:
            runner([bash, "-c", shell], cwd=directory, validation=True)
        except ProcessFailed as error:
            if error.code in {126, 127} or error.code >= 128 or error.code < 0:
                raise DeliveryBlocked(f"Validation {identity} could not run (exit {error.code})",
                                      "Restore the required validation tools or runtime before retrying.") from None
            raise CandidateFailure(f"Validation {identity} failed on {candidate}: {shell} (exit {error.code}). "
                                   "Reproduce the check and stop if the failure is environmental.",
                                   "Inspect the failed candidate check before retrying.",
                                   evidence=f"{identity} (exit {error.code})") from None
        if git(work, "status", "--porcelain") or git(work, "rev-parse", "HEAD") != candidate:
            raise RuntimeError(f"Validation {check['id']} modified the candidate")
        completed[identity] = f"{identity}: {shell} (exit 0)"
    return completed


def require_supported_services(config):
    if config["required_services"]:
        services = ", ".join(config["required_services"])
        raise DeliveryBlocked(f"Cannot verify required services in the local validation runtime: {services}",
                              "Verify the repository's required services in an authorized validation runtime.")


def validate_remote_runner_requirements(config):
    if not config["required_services"]:
        return
    github = config["github"]
    labels = [label.casefold() for label in github["runner_labels"]]
    missing = [service for service in config["required_services"]
               if not any(service.casefold() in label for label in labels)]
    if missing:
        raise DeliveryBlocked(
            f"Declared remote runner labels do not advertise required services: {', '.join(missing)}",
            "Reconcile the repository-owned Development contract and runner labels before submission.")
    submission = github["submission"]
    trigger = submission.get("trigger")
    if submission["mode"] != "existing-pr-events" or not trigger or trigger.get("kind") != "pull-request-label":
        raise DeliveryBlocked("Required Development services have no supported remote validation trigger",
                              "Use an authorized execution surface declared by the repository contract.")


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
        progress(f"Preparing workspace: {identity}")
        exit_code = None
        failed = False
        try:
            runner([bash, "-c", entry["command"]], cwd=directory, validation=True)
        except (ProcessFailed, RuntimeError, OSError, KeyboardInterrupt) as error:
            failed = True
            exit_code = getattr(error, "code", None)
        require_clean_identity(identity)
        if failed:
            detail = f" (exit {exit_code})" if exit_code is not None else " (did not complete)"
            raise DeliveryBlocked(f"Workspace preparation {identity} failed{detail}",
                                  "Resolve the declared local workspace preparation failure before retrying.")
        preparation["checks"].append({"id": identity, "exit_code": 0})


def reusable_checks(development, qualification, approved):
    keys = ("working_directory", "environment", "required_services")
    if any(development[key] != qualification[key] for key in keys):
        return set()
    return {
        check["id"] for check in qualification["qualification_commands"]
        if check["id"] in approved and check in development["commands"]
    }


def worker_result(worker, role, work, context):
    progress(f"Codex {role}")
    data = worker(role, work, context)
    if (not isinstance(data, dict) or data.get("status") not in {"pass", "fix", "blocked"}
            or not isinstance(data.get("detail"), str) or not data["detail"].strip()):
        raise RuntimeError(f"Invalid structured {role} result")
    if role == "development" and context.get("remote_development_pending"):
        checks = data.get("not_run_checks")
        if not isinstance(checks, list) or any(not isinstance(item, str) for item in checks):
            raise RuntimeError("Developer must explicitly identify checks not run locally")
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


def develop(work, root, worker, github, context, result, validation, runner, round_number, parent, feedback):
    base = context["base"]
    previous = git(work, "rev-parse", "HEAD")
    identity = workspace_identity(work, context["branch"], previous, base)
    remote_pending = bool(validation["required_services"])
    development = worker_result(worker, "development", work,
                                {**context, "feedback": feedback, "workspace_identity": identity,
                                 "remote_development_pending": remote_pending,
                                 "unrun_development_checks": [item["id"] for item in validation["commands"]]
                                 if remote_pending else []})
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
    result["candidate"] = candidate
    result["last_state"] = "CANDIDATE_CREATED"
    result["validations"] = []
    observed_base = github.ref(context["branch"])
    prepare_base_ref(work, context["branch"], observed_base, github.fetch_base)
    result["base_observed"] = observed_base
    if git(work, "diff", "--name-only", base, candidate, "--", PROFILE, DEVELOPMENT):
        raise RuntimeError("Candidate changed the validation contracts. Reconcile with repository authority.")
    remote = bool(validation["required_services"])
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
        check = root / f"validate-{round_number}"
        git(work, "worktree", "add", "--detach", str(check), candidate)
        completed = validate(check, validation, "commands", candidate, runner)
    result["validations"] = list(completed.values())
    return completed


def independent_review(work, root, worker, context, result, completed, round_number):
    candidate = result["candidate"]
    observed_base = result["base_observed"]
    review = root / f"review-{round_number}"
    git(work, "worktree", "add", "--detach", str(review), candidate)
    identity = workspace_identity(review, context["branch"], candidate, observed_base)
    assessment = worker_result(worker, "review", review, {
        **context, "base": observed_base, "candidate": candidate, "validation": list(completed.values()),
        "workspace_identity": identity,
    })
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


def development_review(work, root, worker, context, result, validation, round_number, phase):
    candidate = result["candidate"]
    observed_base = result["base_observed"]
    review = root / f"development-review-{phase}-{round_number}"
    git(work, "worktree", "add", "--detach", str(review), candidate)
    identity = workspace_identity(review, context["branch"], candidate, observed_base)
    verdict = worker_result(worker, "development_review", review, {
        **context, "base": observed_base, "candidate": candidate,
        "development_fingerprint": validation["fingerprint"],
        "workspace_identity": identity, "unrun_checks": list(result["validations"]),
        "review_phase": phase,
    })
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
        github.fetch_base(work, observed)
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
    policies.update(gate["workflow"] for gate in config["github"]["gates"] if gate.get("workflow"))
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
    if assessment is not None:
        strategy, environment, closeout, method = validate_qualification_decisions(
            work, context, result, assessment, integrate)
    branch = f"cosfac/issue-{number}"
    pr = result["pr"]
    if pr:
        # The PR head is the publication identity; the JSON field is only a report.
        published_head, published_base = github.snapshot(pr)
        if published_head != candidate:
            github.update(work, pr, (published_head, published_base), candidate)
    else:
        result["stage"] = "PR publication"
        pr = github.publish(work, branch, candidate, context["title"])
        result["pr"] = pr
    head, current_base = github.snapshot(pr)
    if head != candidate:
        raise RuntimeError("Candidate changed before Qualification")
    expected = (candidate, current_base)
    result.update(published_branch=branch, published_candidate=candidate, last_state="PR_PUBLISHED")
    completed = {item.split(":", 1)[0]: item for item in result["validations"]}
    remote = bool(validation["required_services"])
    if remote:
        pre_review = development_review(work, root, worker, context, result, validation,
                                        round_number, "pre-submission")
        if pre_review["status"] == "fix":
            raise CandidateFailure(pre_review["detail"], "Address the Development pre-submission findings before activation.")
        if pre_review["status"] == "blocked":
            raise DeliveryBlocked(pre_review["detail"], "Resolve the Development pre-submission blocker before activation.")
        result["stage"] = "remote Development Validation"
        try:
            evidence = github.validate_development_remote(
                pr, validation, validation["fingerprint"], expected)
        except (RuntimeError, OSError, ValueError, KeyError, TypeError):
            # A failed or timed-out one-shot activation must not remain armed.
            try:
                github.development_label(pr, validation["github"]["submission"]["trigger"]["label"], False)
            except (RuntimeError, OSError):
                pass
            raise
        result["validations"] = [evidence]
        result["development_evidence"] = evidence
        completed = {"remote-development": evidence}
        try:
            terminal = development_review(work, root, worker, context, result, validation,
                                           round_number, "terminal-after-green")
            if terminal["status"] == "fix":
                raise CandidateFailure(terminal["detail"], "Address the terminal Development findings before READY_FOR_CI.")
            if terminal["status"] == "blocked":
                raise DeliveryBlocked(terminal["detail"], "Resolve the terminal Development blocker before READY_FOR_CI.")
        finally:
            github.development_label(pr, validation["github"]["submission"]["trigger"]["label"], False)
    if assessment is None:
        result["stage"] = "Independent Review"
        assessment = independent_review(work, root, worker, context, result, completed, round_number)
        strategy, environment, closeout, method = validate_qualification_decisions(
            work, context, result, assessment, integrate)
    qualification_base(work, github, candidate, current_base, base, assessment, validation, config)

    def require_current():
        if github.snapshot(pr) != expected:
            raise RuntimeError("Candidate or base changed. Reconcile and requalify the observed PR before integration.")

    require_current()
    github.require_link(pr)
    pr_number = pr.rsplit("/", 1)[1]
    disposition = f"\nWork-item closeout: {closeout}"
    if closeout == "KEEP_OPEN":
        disposition += f"\nCloseout authority: {url}"
    findings = "\n".join(f"> {line.replace('<', '&lt;')}" for line in assessment["detail"].splitlines())
    github.evidence(pr, (
        f"<!-- independent-review:v1 -->\nTarget: PR #{pr_number}\nHead reviewed: {candidate}\n"
        f"Base reviewed: {context['branch']}@{result['base_observed']}\nCritical: {assessment['critical']}\n"
        f"Important: {assessment['important']}\nMinor: {assessment['minor']}\n"
        f"Completeness: {assessment['completeness']}\nReady: YES\n\n"
        f"Findings:\n{findings}"
    ))
    github.evidence(pr, (
        "<!-- coferlandia-ready-for-ci:v1 -->\nState: READY_FOR_CI\nSchema: 1\n"
        f"Issue: {url}\nPR: {pr_number}\nBranch: {branch}\nCandidate SHA: {candidate}\nBase ref: {context['branch']}\n"
        f"Base SHA studied: {base}\nBase SHA observed: {result['base_observed']}\nImplementation: COMPLETE\n"
        f"Development validation: {json.dumps(result['validations'])}\n"
        f"Development evidence: {result.get('development_evidence', 'fresh read-only Codex review')}; candidate:{candidate}\n"
        f"Review Critical: 0\nReview Important: 0\nEnvironment change: {environment}\nEnvironment evidence: NONE\n"
        f"Next stage: Qualification{disposition}"
    ))
    result.update(stage=f"{strategy} Qualification", last_state="READY_FOR_CI")
    for attempt in range(2):
        head, current_base = github.snapshot(pr)
        if head != candidate:
            raise RuntimeError("Candidate changed before Qualification")
        expected = (candidate, current_base)
        prepare_base_ref(work, context["branch"], current_base, github.fetch_base)
        effective = qualification_base(work, github, candidate, current_base, base, assessment, validation, config)
        result["qualification_base"] = current_base
        try:
            if strategy == "LOCAL":
                check = root / f"qualify-{round_number}-{attempt}"
                git(work, "worktree", "add", "--detach", str(check), effective)
                local = config["local"]
                reused = reusable_checks(validation, local, assessment["equivalent_checks"]) if effective == candidate else ()
                qualification = list(validate(check, local, "qualification_commands", effective, runner, reused).values())
            else:
                effective, qualification = github.qualify(pr, config, expected)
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
    result["validations"] = qualification
    result["qualified_against"] = current_base
    github.evidence(pr, (
        "<!-- coferlandia-ready-for-merge:v1 -->\nState: READY_FOR_MERGE\nSchema: 1\n"
        f"Issue: {url}\nPR: {pr_number}\nCandidate SHA: {candidate}\nQualified base SHA: {current_base}\n"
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
        if strategy == "GITHUB_NATIVE":
            github.confirm_qualification(pr, config, expected, effective)
        github.integrate(pr, expected, closeout, method)
    result["status"] = "COMPLETE" if integrate else "PR_READY"


def deliver(url, integrate, checkout, github=None, worker=None, workspace_root=None):
    result = {"status": "BLOCKED", "issue": url, "pr": None, "candidate": None, "validations": []}
    claim = None
    result.update(stage="repository preflight", last_state="NOT_STARTED")
    try:
        checkout = Path(git(checkout, "rev-parse", "--show-toplevel"))
        repository, number = checked_repo(url, checkout)
        github = github or GitHub(repository, number, checkout)
        issue = github.inspect()
        worker = worker or Codex()
        runner = command
        base = issue["base"]
        result.update(base=base, default_branch=issue["default_branch"],
                      development_base=issue["development_base"],
                      integration_target=issue["integration_target"])
        reusable = resumable_workspace(number, workspace_root, issue["branch"],
                                       issue["existing_pr"]["head"], base) if issue.get("existing_pr") else None
        root, work = reusable if reusable else (create_workspace(number, workspace_root), None)
        work = work or root / "work"
        progress(f"Preparing isolated checkout at {work}")
        resumed = issue.get("existing_pr")
        if not reusable:
            git(checkout, "clone", "--no-hardlinks", "--no-checkout", "--", str(checkout), str(work))
            if not git(work, "cat-file", "-t", base, allow_failure=True):
                git(work, "fetch", "--no-tags", git(checkout, "remote", "get-url", "origin"), base)
            git(work, "checkout", "--detach", base)
            prepare_base_ref(work, issue["branch"], base, github.fetch_base)
        resumed_entry = bool(resumed)
        if resumed:
            if github.snapshot(resumed["url"]) != (resumed["head"], resumed["base"]):
                raise RuntimeError("Existing COSFAC PR changed during recovery preflight")
            if not reusable:
                git(work, "fetch", "--no-tags", "origin", resumed["head"])
                git(work, "checkout", "--detach", resumed["head"])
            result.update(pr=resumed["url"], candidate=resumed["head"],
                          published_candidate=resumed["head"], published_branch=resumed["branch"],
                          base_observed=base, last_state="PR_PUBLISHED")
        for key in ("user.name", "user.email"):
            value = git(checkout, "config", "--get", key, allow_failure=True)
            if value:
                git(work, "config", key, value)
        result["workspace"] = str(work)
        validation = configuration(work, DEVELOPMENT, base if resumed else None)
        config = configuration(work, PROFILE, base if resumed else None)
        development_contract = contract_module("development")
        development_contract.validate_development_contract(validation, verify_fingerprint=True)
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
        result["last_state"] = "IN_PROGRESS"
        context = {**issue, "url": url, "number": number, "integrate": integrate}
        if "workspace_setup" in validation and not resumed:
            result["stage"] = "workspace preparation"
            result["preparation"] = {"base": base, "working_directory": validation["working_directory"], "checks": []}
            prepare_workspace(work, validation, issue["branch"], base, runner, result["preparation"])
            context["preparation"] = result["preparation"]
        feedback = ""
        if resumed:
            if not reusable and "workspace_setup" in validation:
                result["stage"] = "workspace preparation"
                result["preparation"] = {"base": base, "candidate": resumed["head"],
                                         "working_directory": validation["working_directory"], "checks": []}
                prepare_workspace(work, validation, issue["branch"], base, runner,
                                  result["preparation"], head_sha=resumed["head"])
                context["preparation"] = result["preparation"]
        for round_number in range(MAX_ROUNDS):
            try:
                if resumed_entry:
                    resumed_entry = False
                    if validation["required_services"]:
                        result["validations"] = [
                            f"{check['id']}: pending remote Development (not run locally)"
                            for check in validation["commands"]
                        ]
                        completed = {}
                    else:
                        check = root / f"validate-resumed-{round_number}"
                        git(work, "worktree", "add", "--detach", str(check), result["candidate"])
                        completed = validate(check, validation, "commands", result["candidate"], runner)
                        result["validations"] = list(completed.values())
                    result["stage"] = "Independent Review"
                else:
                    result["stage"] = "Development and independent review"
                    parent = result.get("published_candidate", base)
                    completed = develop(work, root, worker, github, context, result, validation, runner,
                                        round_number, parent, feedback)
                assessment = None
                if not validation["required_services"]:
                    assessment = independent_review(work, root, worker, context, result, completed, round_number)
                qualify(work, root, github, worker, context, result, assessment, validation, config,
                        fingerprint, runner, round_number)
                break
            except CandidateFailure as error:
                feedback = str(error)
                if result["stage"].endswith(" Qualification"):
                    if github.snapshot(result["pr"]) != (result["candidate"], result["qualification_base"]):
                        raise RuntimeError("Candidate or base changed while Qualification was running") from None
                    evidence = json.dumps(error.evidence).replace("<", "&lt;")
                    github.evidence(result["pr"], f"Qualification failed\nCandidate SHA: {result['candidate']}\n"
                                                  f"Evidence: {evidence}")
                    if result["qualification_base"] != base:
                        raise RuntimeError("DEVELOPMENT_RECONCILIATION_REQUIRED: correction needs the current base") from None
                if round_number + 1 == MAX_ROUNDS:
                    raise DeliveryBlocked(f"Correction limit exhausted: {feedback}",
                                          "Review the last failed check or review before starting another run.") from None
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, KeyboardInterrupt) as error:
        result["reason"] = str(error) or "Interrupted. Reconcile the issue, PR and preserved checkout before retrying."
        result["blocked_stage"] = result["stage"]
        result["public_reason"] = getattr(error, "public_reason",
            f"Reconcile the last observed state before retrying {result['stage']}.")
        result["last_state"] = getattr(error, "last_state", result["last_state"])
        if hasattr(error, "published_branch"):
            result.update(published_branch=error.published_branch,
                          published_candidate=error.published_candidate, last_state="BRANCH_PUBLISHED")
    if result["status"] != "BLOCKED":
        result["last_state"] = result["status"]
    result.pop("stage")
    if claim is not None:
        try:
            github.finish(claim, result)
        except (RuntimeError, OSError, KeyboardInterrupt) as error:
            result["coordination"] = "UPDATE_FAILED"
            result["status"] = "BLOCKED"
            result["reason"] = f"{result.get('reason', 'Delivery reached its goal')}; cannot update issue marker: {error}"
    return result


def main():
    parser = argparse.ArgumentParser(description="Deliver one approved GitHub issue")
    parser.add_argument("issue", help="https://github.com/OWNER/REPO/issues/NUMBER")
    parser.add_argument("--integrate", action="store_true", help="Integrate under repository policy after qualification")
    args = parser.parse_args()
    result = deliver(args.issue, args.integrate, Path.cwd())
    print(json.dumps(result, ensure_ascii=True))
    return int(result["status"] == "BLOCKED")


if __name__ == "__main__":
    raise SystemExit(main())
