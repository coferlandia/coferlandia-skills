import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from uuid import uuid4

from .runtime import Codex, GitHub, SandboxUnavailable, command, git, progress


ISSUE_URL = re.compile(r"https://github\.com/([\w.-]+/[\w.-]+)/issues/([1-9][0-9]*)", re.ASCII)
REMOTE_URL = re.compile(r"(?:https://github\.com/|git@github\.com:|ssh://git@github\.com/)([\w.-]+/[\w.-]+)", re.ASCII)
PROFILE = ".coferlandia/ci/profile.json"
DEVELOPMENT = ".coferlandia/development/validation.json"
MAX_CORRECTIONS = 3


def create_workspace(number, parent):
    if os.name != "nt":
        return Path(tempfile.mkdtemp(prefix=f"cosfac-{number}-", dir=parent)).resolve()
    # Python 3.13's mkdtemp ACL excludes Codex's restricted Windows process.
    root = Path(parent or tempfile.gettempdir()) / f"cosfac-{number}-{uuid4().hex}"
    root.mkdir()
    return root.resolve()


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


def configuration(work, file):
    path = work / file
    if path.is_symlink() or not path.resolve().is_relative_to(work.resolve()) or not path.is_file():
        raise RuntimeError(f"Missing repository contract {file}")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise RuntimeError(f"Invalid repository contract {file}")
    return value


def contract_module(name):
    catalog = Path(__file__).resolve().parents[1]
    path = catalog / "skills/meta/coferlandia-ci-adapter/scripts/coferlandia_ci_adapter_cli" / f"{name}.py"
    if not path.is_file():
        raise RuntimeError("Install COSFAC in editable mode from the Coferlandia Skills checkout")
    spec = importlib.util.spec_from_file_location(f"cosfac_{name}_contract", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate(work, config, key, candidate, completed, runner):
    directory = (work / config["working_directory"]).resolve()
    if not directory.is_relative_to(work.resolve()) or not directory.is_dir():
        raise RuntimeError("Validation working directory must be inside the candidate checkout")
    if not config[key]:
        raise RuntimeError(f"Repository declares no {key}")
    missing = [name for name in config.get("environment", []) if not os.environ.get(name)]
    if missing:
        raise RuntimeError(f"Missing required validation environment: {', '.join(missing)}")
    bash = shutil.which("bash")
    if not bash:
        raise RuntimeError("Run COSFAC with Bash available on PATH")
    for check in config[key]:
        shell = check["command"]
        signature = (directory.relative_to(work.resolve()), shell)
        if signature in completed:
            continue
        if git(work, "status", "--porcelain") or git(work, "rev-parse", "HEAD") != candidate:
            raise RuntimeError("Candidate changed before validation")
        progress(f"Validating {check['id']} at {candidate[:12]}")
        # These commands come from the repository's approved validation contract.
        try:
            runner([bash, "-c", shell], cwd=directory, validation=True)
        except SandboxUnavailable:
            raise
        except RuntimeError:
            raise RuntimeError(f"Validation {check['id']} failed: {shell}") from None
        if git(work, "status", "--porcelain") or git(work, "rev-parse", "HEAD") != candidate:
            raise RuntimeError(f"Validation {check['id']} modified the candidate")
        completed[signature] = f"{check['id']}: {shell} (exit 0)"


def worker_result(worker, role, work, context):
    progress(f"Codex {role}")
    data = worker(role, work, context)
    if (not isinstance(data, dict) or data.get("status") not in {"pass", "fix", "blocked"}
            or not isinstance(data.get("detail"), str) or not data["detail"].strip()):
        raise RuntimeError(f"Invalid structured {role} result")
    return data


def develop(work, root, worker, context, result, validation, runner):
    base = context["base"]
    previous = base
    feedback = ""
    for round_number in range(MAX_CORRECTIONS + 1):
        development = worker_result(worker, "development", work, {**context, "feedback": feedback})
        if development["status"] != "pass":
            raise RuntimeError(development["detail"])
        if git(work, "rev-parse", "HEAD") != previous:
            raise RuntimeError("Developer moved HEAD outside its authority")
        git(work, "add", "-A")
        if not git(work, "diff", "--cached", "--name-only", "HEAD"):
            raise RuntimeError("Developer produced no new change")
        git(work, "reset", "--soft", base)
        git(work, "commit", "-m", f"Implement #{context['number']}")
        candidate = git(work, "rev-parse", "HEAD")
        result["candidate"] = candidate
        result["validations"] = []
        previous = candidate
        completed = {}
        if git(work, "diff", "--name-only", base, candidate, "--", PROFILE, DEVELOPMENT):
            raise RuntimeError("Candidate changed the validation contracts. Reconcile with repository authority.")
        check = root / f"validate-{round_number}"
        git(work, "worktree", "add", "--detach", str(check), candidate)
        try:
            validate(check, validation, "commands", candidate, completed, runner)
        except SandboxUnavailable:
            raise
        except RuntimeError as error:
            feedback = str(error)
            continue

        review = root / f"review-{round_number}"
        git(work, "worktree", "add", "--detach", str(review), candidate)
        assessment = worker_result(worker, "review", review, {
            **context, "candidate": candidate, "validation": list(completed.values()),
        })
        if git(review, "status", "--porcelain") or git(review, "rev-parse", "HEAD") != candidate:
            raise RuntimeError("Reviewer modified the frozen candidate")
        git(work, "worktree", "remove", str(review))
        result["validations"] = list(completed.values())
        if assessment["status"] == "blocked":
            raise RuntimeError(assessment["detail"])
        if assessment["status"] == "pass":
            return assessment, completed
        feedback = assessment["detail"]
    raise RuntimeError(f"Correction limit exhausted: {feedback}")


def deliver(url, integrate, checkout, github=None, worker=None, workspace_root=None):
    result = {"status": "BLOCKED", "issue": url, "pr": None, "candidate": None, "validations": []}
    claim = None
    stage = "repository preflight"
    try:
        checkout = Path(git(checkout, "rev-parse", "--show-toplevel"))
        repository, number = checked_repo(url, checkout)
        github = github or GitHub(repository, number, checkout)
        issue = github.inspect()
        worker = worker or Codex()
        runner = getattr(worker, "validate", command)
        base = issue["base"]
        result["base"] = base
        root = create_workspace(number, workspace_root)
        work = root / "work"
        progress(f"Preparing isolated checkout at {work}")
        git(checkout, "clone", "--no-hardlinks", "--no-checkout", "--", str(checkout), str(work))
        if not git(work, "cat-file", "-t", base, allow_failure=True):
            git(work, "fetch", "--no-tags", git(checkout, "remote", "get-url", "origin"), base)
        git(work, "checkout", "--detach", base)
        for key in ("user.name", "user.email"):
            value = git(checkout, "config", "--get", key, allow_failure=True)
            if value:
                git(work, "config", key, value)
        result["workspace"] = str(work)
        validation = configuration(work, DEVELOPMENT)
        config = configuration(work, PROFILE)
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
        claim = github.start()
        stage = "Development and independent review"
        assessment, completed = develop(work, root, worker, {
            **issue, "url": url, "number": number, "integrate": integrate,
        }, result, validation, runner)
        candidate = result["candidate"]
        strategy = assessment.get("strategy")
        environment = assessment.get("environment")
        if environment != "NO":
            raise RuntimeError("Qualification requires verified evidence for environment/configuration changes")
        closeout = assessment.get("closeout")
        authority = assessment.get("authority", "")
        # The issue body is the frozen product contract. Comments are never integration authority.
        if closeout != "CLOSE" and (closeout != "KEEP_OPEN" or not authority or authority not in issue["body"]):
            raise RuntimeError("Closeout policy conflict: KEEP_OPEN requires current issue-body authority")
        if strategy not in {"LOCAL", "GITHUB_NATIVE"}:
            raise RuntimeError("Unable to resolve the repository's Qualification strategy")
        if assessment.get("integration_target") != issue["branch"]:
            raise RuntimeError("Repository policy does not confirm the proposed base as the delivery target")
        method = assessment.get("merge_method")
        if integrate:
            policy = assessment.get("integration_policy", "")
            excerpt = assessment.get("integration_evidence", "")
            declaration = git(work, "show", f"{base}:{policy}", allow_failure=True) if policy else ""
            if method not in {"merge", "squash", "rebase"} or not excerpt or excerpt not in declaration:
                raise RuntimeError("Cannot verify direct Integration method and target in repository policy")
        branch = f"cosfac/issue-{number}"
        stage = "PR publication"
        pr = github.publish(work, branch, candidate, base, issue["title"])
        result["pr"] = pr
        expected = (candidate, base)

        def require_current():
            if github.snapshot(pr) != expected:
                raise RuntimeError("Candidate or base changed. Reconcile and requalify the observed PR before integration.")

        require_current()
        pr_number = pr.rsplit("/", 1)[1]
        disposition = f"\nWork-item closeout: {closeout}"
        if closeout == "KEEP_OPEN":
            disposition += f"\nCloseout authority: {url}"
        findings = "\n".join(f"> {line.replace('<', '&lt;')}" for line in assessment["detail"].splitlines())
        github.evidence(pr, (
            f"<!-- independent-review:v1 -->\nTarget: PR #{pr_number}\nHead reviewed: {candidate}\n"
            f"Base reviewed: {issue['branch']}@{base}\nCritical: 0\nImportant: 0\nMinor: "
            f"{assessment.get('minor', '0')}\nCompleteness: COMPLETE\nReady: YES\n\n"
            f"Findings:\n{findings}"
        ))
        github.evidence(pr, (
            "<!-- coferlandia-ready-for-ci:v1 -->\nState: READY_FOR_CI\nSchema: 1\n"
            f"Issue: {url}\nPR: {pr_number}\nBranch: {branch}\nCandidate SHA: {candidate}\nBase ref: {issue['branch']}\n"
            f"Base SHA studied: {base}\nBase SHA observed: {base}\nImplementation: COMPLETE\n"
            f"Development validation: {json.dumps(list(completed.values()))}\n"
            f"Development evidence: fresh read-only Codex review, candidate:{candidate}\n"
            f"Review Critical: 0\nReview Important: 0\nEnvironment change: {environment}\nEnvironment evidence: NONE\n"
            f"Next stage: Qualification{disposition}"
        ))
        stage = f"{strategy} Qualification"
        effective = candidate
        if strategy == "LOCAL":
            qualify = root / "qualify"
            git(work, "worktree", "add", "--detach", str(qualify), candidate)
            validate(qualify, config["local"], "qualification_commands", candidate, completed, runner)
            qualification = list(completed.values())
        else:
            effective, qualification = github.qualify(pr, config, expected)
        require_current()
        result["validations"] = qualification
        github.evidence(pr, (
            "<!-- coferlandia-ready-for-merge:v1 -->\nState: READY_FOR_MERGE\nSchema: 1\n"
            f"Issue: {url}\nPR: {pr_number}\nCandidate SHA: {candidate}\nQualified base SHA: {base}\n"
            f"Effective candidate: {effective}\nQualification strategy: {strategy}\n"
            f"CI profile fingerprint: {fingerprint}\nQualification evidence: {json.dumps(qualification)}\n"
            f"Review Critical: 0\nReview Important: 0\nNext stage: Merge{disposition}"
        ))
        require_current()
        if integrate:
            stage = "Integration and issue closeout"
            github.integrate(pr, expected, closeout, method)
        result["status"] = "COMPLETE" if integrate else "PR_READY"
    except (RuntimeError, OSError, ValueError, KeyError, TypeError, KeyboardInterrupt) as error:
        result["reason"] = str(error) or "Interrupted. Reconcile the issue, PR and preserved checkout before retrying."
        result["blocked_stage"] = stage
    if claim is not None:
        try:
            github.finish(claim, result)
        except (RuntimeError, OSError, KeyboardInterrupt) as error:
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
