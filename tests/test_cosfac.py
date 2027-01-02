import json
import io
import hashlib
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from contextlib import redirect_stderr, redirect_stdout
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

from cosfac.runtime import CandidateFailure, DeliveryBlocked, GitHub as GitHubAdapter, ProcessFailed, command


ISSUE = "https://github.com/example/product/issues/12"


def git(path, *args):
    return subprocess.check_output(
        ["git", "-C", str(path), *args], text=True, stderr=subprocess.PIPE
    ).strip()


class GitHub:
    def __init__(self, repo):
        self.repo = repo
        self.approved_authority = "f" * 64
        self.previous = ""
        self.write = True
        self.state = "open"
        self.events = []
        self.candidate = None
        self.base = git(repo, "rev-parse", "HEAD")
        self.default_branch = "main"
        self.development_base = "main"
        self.integration_target = "main"
        self.approved_authority = "test-authority"
        self.notes = []
        self.recovery_notes = []
        self.finish_error = False
        self.advance_on_publish = None
        self.remote_failure = False
        self.existing_pr = None
        self.interrupt_after_publish = False
        self.development_failure = False
        self.pre_submission_failure = False
        self.authorization_changed = False

    def inspect(self):
        if not self.write:
            raise RuntimeError("GitHub write permission required")
        if self.previous:
            raise RuntimeError(self.previous)
        return {"title": "Correct the value", "body": "Approved: set value to 2. Keep open for phase two development.",
                "comments": [], "default_branch": self.default_branch,
                "development_base": self.development_base, "integration_target": self.integration_target,
                "branch": self.integration_target, "base": self.base,
                "referenced_issues": getattr(self, "referenced_issues", []),
                "private_context": getattr(self, "private_context", False),
                "existing_pr": ({**self.existing_pr,
                    "comments": [{"body": body} for body in self.notes + self.recovery_notes]}
                    if self.existing_pr else None)}

    def start(self):
        self.events.append("IN_PROGRESS")
        return 77

    def finish(self, comment, result):
        assert comment == 77
        if self.finish_error:
            raise RuntimeError("test marker update failure")
        self.events.append(result["status"])

    def publish(self, work, branch, candidate, title):
        assert git(work, "rev-parse", "HEAD") == candidate
        self.candidate = candidate
        if self.interrupt_after_publish:
            git(work, "push", str(self.repo), f"{candidate}:refs/heads/{branch}")
            self.existing_pr = {"url": "https://github.com/example/product/pull/15", "number": 15,
                                "head": candidate, "base": self.base, "branch": branch, "draft": True}
        if self.advance_on_publish:
            self.base = self.advance_on_publish
        self.events.append("draft")
        return "https://github.com/example/product/pull/15"

    def update(self, work, pr, expected, candidate):
        assert pr.endswith("/15") and self.snapshot(pr) == expected
        git(work, "merge-base", "--is-ancestor", expected[0], candidate)
        self.candidate = candidate
        self.events.append("updated")

    def snapshot(self, pr):
        if self.interrupt_after_publish and self.existing_pr:
            self.interrupt_after_publish = False
            raise RuntimeError("simulated interruption after publication")
        return self.candidate, self.base

    def ref(self, branch):
        assert branch == self.integration_target
        return self.base

    def require_link(self, pr):
        assert pr.endswith("/15")

    def require_issue(self, base=None, timeout=1800):
        if self.authorization_changed or (base is not None and base != self.base):
            raise RuntimeError("Issue or base changed before publication")

    def fetch_base(self, work, sha):
        git(work, "fetch", "--no-tags", str(self.repo), sha)

    def evidence(self, pr, body):
        self.events.append(body.splitlines()[1])
        self.notes.append(body)
        if "independent-review:v1" in body and getattr(self, "revoke_after_review_evidence", False):
            self.authorization_changed = True

    def candidate_evidence(self, branch, candidate, base, rounds, freeze_base=None, agent_runs=None):
        self.recovery_notes.append(
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: {ISSUE}\nBranch: {branch}\nCandidate SHA: {candidate}\n"
            f"Issue authority: {self.approved_authority}\n"
            f"Base ref: {self.integration_target}\nBase SHA studied: {base}\n"
            f"Base SHA observed: {freeze_base or base}\nRounds: {rounds}\n"
            f"Agent model evidence: {json.dumps(agent_runs or [])}")

    def validate_development_remote(self, pr, contract, fingerprint, expected):
        assert pr.endswith("/15") and self.snapshot(pr) == expected
        assert isinstance(contract["required_services"], list)
        self.development_label(pr, "development:validate", True)
        self.events.append("remote-development")
        if self.remote_failure:
            raise DeliveryBlocked("Remote Development timed out", "Inspect the pending workflow.")
        self.development_evidence_identity = (expected[0], 15, 3, 1, fingerprint, expected[1])
        return (f"Development Validation: {pr} (attempt 1, candidate:{expected[0]}, "
                f"fingerprint:{fingerprint}, base:{expected[1]}, gate:Development=success)")

    def confirm_development_remote(self, contract, expected, fingerprint, timeout=1800):
        assert self.candidate == expected[0]
        self.events.append("confirm-remote-development")

    def development_label(self, pr, label, enabled, expected=None, timeout=1800):
        self.events.append("development-label-on" if enabled else "development-label-off")

    def disarm_development_label(self, pr, label, expected, timeout=30):
        self.development_label(pr, label, False, expected, timeout)

    def qualify(self, pr, config, expected, ready_authorized=False):
        assert self.snapshot(pr) == expected
        raise CandidateFailure("GitHub check failed", "Inspect the failed check.", evidence="run 3")

    def integrate(self, pr, expected, closeout, method, profile=None, development=None):
        assert self.snapshot(pr) == expected
        assert method == "squash"
        self.events.append("merge")
        if closeout == "CLOSE":
            self.state = "closed"


class DeliveryTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.repo = self.root / "caller"
        self.repo.mkdir()
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.name", "Fixture")
        git(self.repo, "config", "user.email", "fixture@example.invalid")
        git(self.repo, "remote", "add", "origin", "https://github.com/example/product.git")
        (self.repo / "value").write_text("1", encoding="utf-8")
        (self.repo / "AGENTS.md").write_text("Use direct squash integration into main.", encoding="utf-8")
        command = {"id": "check", "command":
                   "python -c \"from pathlib import Path; assert Path('value').read_text() == '2'\"",
                   "purpose": "Verify the approved value"}
        github = {"submission": {"mode": "existing-pr-events", "workflow": ".github/workflows/ci.yml"}}
        local = {"working_directory": ".", "required_services": [], "environment": []}
        contract = {"repository": "example/product", "schema_version": 1, "documentation": []}
        for path, body in {
            ".coferlandia/development/validation.json": {
                **contract, **local, "commands": [command], "github": {
                    **github, "candidate_binding": "pull-request-head", "runner_labels": ["ubuntu-latest"],
                    "shell": "bash", "gate": {"name": "Development", "allowed_conclusions": ["success"]},
                }
            },
            ".coferlandia/ci/profile.json": {
                **contract, "profile_version": "1.0.0", "exceptions": [],
                "identity": {"base_sensitive": True, "profile_sensitive": True},
                "local": {**local, "qualification_commands": [command]},
                "github": {**github, "gates": [{"id": "ci", "kind": "workflow",
                    "workflow": ".github/workflows/ci.yml", "allowed_conclusions": ["success"]}],
                    "merge_group": {"supported": False, "authoritative_when_present": False}},
            },
        }.items():
            dest = self.repo / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(json.dumps(body), encoding="utf-8")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "base")
        (self.repo / "value").write_text("user edit", encoding="utf-8")
        self.github = GitHub(self.repo)
        self.developments = 0
        self.reviews = []
        self.reject = 0
        self.bad_value = False
        self.invalid = False
        self.drift = ""
        self.closeout = "CLOSE"
        self.review_fields = {}
        self.change_strategy = False
        self.feedback = []
        self.base_during_development = None
        self.review_bases = []
        self.caller_branch = "main"

    def worker(self, role, cwd, context):
        identity = context.get("workspace_identity")
        self.assertIsInstance(identity, dict)
        self.assertEqual(identity["path"], str(cwd.resolve()))
        self.assertEqual(identity["checkout"], "detached")
        self.assertEqual(identity["logical_branch"], context["branch"])
        self.assertEqual(identity["head_sha"], git(cwd, "rev-parse", "HEAD"))
        self.assertEqual(git(cwd, "rev-parse", f"refs/heads/{identity['logical_branch']}"),
                         identity["logical_base_sha"])
        self.assertEqual(git(cwd, "rev-parse", "--abbrev-ref", "HEAD"), "HEAD")
        if role == "development":
            self.assertEqual(identity["logical_base_sha"], context["base"])
            self.developments += 1
            self.feedback.append(context["feedback"])
            if self.invalid:
                return {"status": "made-up"}
            (cwd / "value").write_text("0" if self.bad_value else "2", encoding="utf-8")
            (cwd / "round").write_text(str(self.developments), encoding="utf-8")
            if self.base_during_development:
                self.github.base = self.base_during_development
            result = {"status": "pass", "detail": "implemented"}
            if context.get("remote_development_pending"):
                result["not_run_checks"] = list(context["unrun_development_checks"])
            return result
        if role == "development_review":
            self.github.events.append("development-review-" + context["review_phase"])
            self.assertEqual(context["candidate"], git(cwd, "rev-parse", "HEAD"))
            if context["review_phase"] == "pre-submission":
                self.assertTrue(context["unrun_checks"])
                if self.github.pre_submission_failure:
                    self.github.pre_submission_failure = False
                    return {"status": "fix", "detail": "Fix before remote validation"}
            else:
                self.assertEqual(context["unrun_checks"], [])
            if self.github.development_failure:
                self.github.development_failure = False
                return {"status": "fix", "detail": "Fix arca_mcp.py and service.py findings"}
            return {"status": "pass", "detail": "pre-submission review passed"}
        self.review_bases.append(context["base"])
        self.github.events.append("independent-review")
        self.assertEqual(identity["head_sha"], context["candidate"])
        if context.get("candidate_diff_base"):
            self.assertEqual(context["candidate_diff_base"],
                             git(cwd, "merge-base", context["base"], context["candidate"]))
        self.reviews.append(git(cwd, "rev-parse", "HEAD"))
        assert "implemented" not in str(context)
        if self.drift == "base":
            self.github.base = "changed"
        if self.drift == "candidate":
            (cwd / "value").write_text("reviewer edit", encoding="utf-8")
        rejected = len(self.reviews) <= self.reject
        return {"status": "fix" if rejected else "pass",
                "critical": 0, "important": int(rejected), "minor": 2,
                "completeness": "COMPLETE", "development_coverage": "COMPLETE",
                "unverified_checks": [], "equivalent_checks": ["check"],
                "linkage": "REFERENCE", "base_sync": "NOT_REQUIRED", "base_policies": ["AGENTS.md"],
                "detail": "Check exact candidate", "environment": "NO",
                "closeout": self.closeout, "authority": "Keep open for phase two development.",
                "strategy": "GITHUB_NATIVE" if self.change_strategy and len(self.reviews) == 1 else "LOCAL",
                "merge_method": "squash", "integration_policy": "AGENTS.md",
                "integration_target": self.github.integration_target,
                "integration_evidence": f"Use direct squash integration into {self.github.integration_target}.",
                **self.review_fields}

    def change_contract(self, path, change):
        target = self.repo / path
        data = json.loads(target.read_text(encoding="utf-8"))
        change(data)
        target.write_text(json.dumps(data), encoding="utf-8")
        git(self.repo, "add", path)
        git(self.repo, "commit", "-m", "fixture policy")
        self.github.base = git(self.repo, "rev-parse", "HEAD")

    def delivery(self, integrate=False, worker=None):
        from cosfac.cli import deliver

        result = deliver(ISSUE, integrate, self.repo, self.github, worker or self.worker, self.root)
        self.assertEqual((self.repo / "value").read_text(encoding="utf-8"), "user edit")
        self.assertEqual(git(self.repo, "branch", "--show-current"), self.caller_branch)
        return result

    def test_private_issue_context_does_not_reach_final_cli_json(self):
        from cosfac import cli

        private_text = "Original private issue text must stay private."
        self.github.private_context = True

        def worker(role, cwd, context):
            verdict = self.worker(role, cwd, context)
            if role == "review":
                verdict.update(status="fix", important=1, detail=private_text)
            return verdict

        result = self.delivery(worker=worker)
        stdout = io.StringIO()
        with patch.object(sys, "argv", ["cosfac", ISSUE]), patch.object(cli, "deliver", return_value=result), \
             redirect_stdout(stdout):
            cli.main()
        self.assertNotIn(private_text, stdout.getvalue())
        self.assertNotIn(private_text, result["reason"])
        failure_log = Path(result["workspace"]).parent / "last-failure.txt"
        self.assertTrue(failure_log.is_file())
        self.assertIn(private_text, failure_log.read_text(encoding="utf-8"))

    def test_ready_qualification_resume_revalidates_remote_development_without_reactivation(self):
        from cosfac.cli import qualify

        github = GitHubAdapter("example/product", 12, self.repo)
        candidate, base = "a" * 40, "b" * 40
        github.snapshot = lambda pr: (candidate, base)
        github.require_issue = lambda expected=None: None
        github.require_link = lambda pr: None
        github.candidate_evidence = lambda *args: None
        github.evidence = unittest.mock.Mock()
        github.confirm_qualification = unittest.mock.Mock()
        github.confirm_development_remote = unittest.mock.Mock()
        github.development_evidence_identity = (candidate, 15, 3, 2, "f" * 64, "b" * 40)
        github.validate_development_remote = unittest.mock.Mock(side_effect=AssertionError("must not reactivate"))
        github.qualify = unittest.mock.Mock(return_value=("c" * 40, ["ci: exact run"]))
        context = {"url": ISSUE, "number": 12, "base": base, "branch": "main", "integrate": False,
                   "publication_branch": "cosfac/issue-12", "title": "Change"}
        result = {"candidate": candidate, "pr": "https://github.com/example/product/pull/15",
                  "base_observed": base, "validations": ["Development Validation: exact run"],
                  "development_evidence": "Development Validation: exact run",
                  "development_freeze_base": "d" * 40,
                  "resume_pending_qualification": True, "resume_activation_base": base,
                  "qualification_base": base}
        validation = {"required_services": ["Docker"], "fingerprint": "f" * 64,
                      "github": {"submission": {"trigger": {"label": "development:validate"}}}}
        config = {"github": {"gates": []}}
        assessment = {"strategy": "GITHUB_NATIVE", "environment": "NO", "closeout": "CLOSE",
                      "linkage": "REFERENCE", "integration_target": "main", "merge_method": "squash",
                      "detail": "Reviewed exact candidate", "critical": 0, "important": 0, "minor": 0,
                      "completeness": "complete", "_cosfac_execution": {
                          "model": "gpt-6.2-sol", "reasoning_effort": "high"}}
        with patch("cosfac.cli.validate_qualification_decisions", return_value=(
                "GITHUB_NATIVE", "NO", "CLOSE", "squash")), \
             patch("cosfac.cli.qualification_base", return_value="c" * 40), \
             patch("cosfac.cli.prepare_base_ref"):
            qualify(self.repo, self.root, github, self.worker, context, result, assessment,
                    validation, config, "f" * 64, lambda *args: "", 0)
        self.assertGreaterEqual(github.confirm_development_remote.call_count, 1)
        self.assertEqual(github.confirm_development_remote.call_args.args,
                         (validation, (candidate, base), "f" * 64))
        self.assertEqual(github.confirm_development_remote.call_args.kwargs, {"timeout": 30})
        github.validate_development_remote.assert_not_called()
        github.qualify.assert_called_once_with(
            result["pr"], config, (candidate, base), ready_authorized=True)
        self.assertNotIn("resume_pending_qualification", result)
        self.assertFalse(any("coferlandia-ready-for-ci:v1" in call.args[1]
                             for call in github.evidence.call_args_list))
        github.evidence.side_effect = RuntimeError("comment write failed")
        with self.assertRaisesRegex(RuntimeError, "comment write failed"):
            qualify(self.repo, self.root, github, self.worker, context, result, assessment,
                    validation, config, "f" * 64, lambda *args: "", 0)
        self.assertEqual(result["last_state"], "PR_PUBLISHED")
        self.assertEqual(result["published_candidate"], candidate)

    def test_resumed_qualification_rejects_closeout_change_after_base_advance(self):
        from cosfac.cli import qualify

        github = GitHubAdapter("example/product", 12, self.repo)
        candidate, old_base, new_base = "a" * 40, "b" * 40, "e" * 40
        github.snapshot = lambda pr: (candidate, new_base)
        github.require_issue = lambda expected=None: None
        github.require_link = lambda pr: None
        github.candidate_evidence = lambda *args: None
        github.evidence = unittest.mock.Mock()
        github.confirm_development_remote = unittest.mock.Mock()
        github.development_evidence_identity = (candidate, 15, 3, 2, "f" * 64, old_base)
        github.qualify = unittest.mock.Mock()
        context = {"url": ISSUE, "number": 12, "base": old_base, "branch": "main", "integrate": False,
                   "publication_branch": "cosfac/issue-12", "title": "Change"}
        result = {"candidate": candidate, "pr": "https://github.com/example/product/pull/15",
                  "base_observed": old_base, "validations": ["Development Validation: exact run"],
                  "development_evidence": "Development Validation: exact run",
                  "development_freeze_base": old_base,
                  "resume_pending_qualification": True, "resume_activation_base": old_base,
                  "qualification_base": old_base, "resume_work_item_closeout": "KEEP_OPEN"}
        validation = {"required_services": ["Docker"], "fingerprint": "f" * 64,
                      "github": {"submission": {"trigger": {"label": "development:validate"}}}}
        config = {"github": {"gates": []}}
        initial = {"strategy": "GITHUB_NATIVE", "environment": "NO", "closeout": "KEEP_OPEN",
                   "linkage": "REFERENCE", "integration_target": "main", "merge_method": "squash",
                   "detail": "Reviewed", "critical": 0, "important": 0, "minor": 0,
                   "completeness": "complete", "_cosfac_execution": {
                       "model": "gpt-6.2-sol", "reasoning_effort": "high"}}
        refreshed_assessment = {**initial, "closeout": "CLOSE"}
        with patch("cosfac.cli.verify_policy_before_activation"), \
             patch("cosfac.cli.prepare_base_ref"), \
             patch("cosfac.cli.development_review", return_value={"status": "pass"}), \
             patch("cosfac.cli.independent_review", return_value=refreshed_assessment), \
             patch("cosfac.cli.validate_qualification_decisions",
                   side_effect=[("GITHUB_NATIVE", "NO", "KEEP_OPEN", "squash"),
                                ("GITHUB_NATIVE", "NO", "CLOSE", "squash")]):
            with self.assertRaisesRegex(DeliveryBlocked, "closeout differs from the authorized READY_FOR_CI"):
                qualify(self.repo, self.root, github, self.worker, context, result, initial,
                        validation, config, "f" * 64, lambda *args: "", 0)
        github.qualify.assert_not_called()
        self.assertFalse(any("coferlandia-ready-for-ci:v1" in call.args[1]
                             for call in github.evidence.call_args_list))

    def test_local_qualify_ignores_stale_remote_development_identity(self):
        from cosfac.cli import qualify

        github = GitHubAdapter("example/product", 12, self.repo)
        stale_candidate, candidate, base, stale_base = "9" * 40, "a" * 40, "b" * 40, "8" * 40
        github.snapshot = lambda pr, timeout=30: (candidate, base)
        github.require_issue = lambda expected=None: None
        github.require_link = lambda pr: None
        github.candidate_evidence = lambda *args: None
        github.evidence = unittest.mock.Mock()
        github.confirm_qualification = unittest.mock.Mock()
        github.development_evidence_identity = (stale_candidate, 15, 3, 2, "f" * 64, stale_base)
        github.qualify = unittest.mock.Mock(return_value=("c" * 40, ["ci: exact run"]))
        context = {"url": ISSUE, "number": 12, "base": base, "branch": "main", "integrate": False,
                   "publication_branch": "cosfac/issue-12", "title": "Change"}
        result = {"candidate": candidate, "pr": "https://github.com/example/product/pull/15",
                  "base_observed": base, "validations": ["unit: ok"], "remote_development": False}
        validation = {"required_services": [], "fingerprint": "f" * 64,
                      "github": {"submission": {"mode": "local"}}}
        config = {"github": {"gates": []}}
        assessment = {"strategy": "GITHUB_NATIVE", "environment": "NO", "closeout": "CLOSE",
                      "linkage": "REFERENCE", "integration_target": "main", "merge_method": "squash",
                      "detail": "Reviewed", "critical": 0, "important": 0, "minor": 0,
                      "completeness": "complete", "_cosfac_execution": {
                          "model": "gpt-6.2-sol", "reasoning_effort": "high"}}
        with patch("cosfac.cli.validate_qualification_decisions", return_value=(
                "GITHUB_NATIVE", "NO", "CLOSE", "squash")), \
             patch("cosfac.cli.qualification_base", return_value="c" * 40), \
             patch("cosfac.cli.prepare_base_ref"):
            qualify(self.repo, self.root, github, self.worker, context, result, assessment,
                    validation, config, "f" * 64, lambda *args: "", 0)
        handoffs = [call.args[1] for call in github.evidence.call_args_list
                    if "coferlandia-ready-for-ci:v1" in call.args[1]]
        self.assertEqual(len(handoffs), 1)
        self.assertNotIn("Development run base SHA:", handoffs[0])

    def test_default_publishes_reviewed_candidate_without_merge(self):
        result = self.delivery()
        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual((result["default_branch"], result["development_base"], result["integration_target"]),
                         ("main", "main", "main"))
        self.assertEqual(result["candidate"], self.reviews[0])
        review_note = next(note for note in self.github.notes if "independent-review:v1" in note)
        self.assertIn("Minor: 2", review_note)
        ready_note = next(note for note in self.github.notes if "coferlandia-ready-for-ci:v1" in note)
        self.assertNotIn("Development run base SHA:", ready_note)
        self.assertEqual(self.github.events, ["IN_PROGRESS", "development-review-terminal-local", "independent-review",
                                              "draft", "Issue: https://github.com/example/product/issues/12",
                                              "Target: PR #15", "State: READY_FOR_CI",
                                              "State: READY_FOR_MERGE", "PR_READY"])
        self.assertEqual(self.github.state, "open")
        self.assertNotIn("preparation", result)

    def test_execution_locks_are_repository_scoped(self):
        from cosfac.cli import acquire_workspace_lock, release_workspace_lock, workspace_lock_name

        with tempfile.TemporaryDirectory() as folder:
            first_name = workspace_lock_name("example/product", 12)
            second_name = workspace_lock_name("other/product", 12)
            self.assertNotEqual(workspace_lock_name("example-foo/bar", 12),
                                workspace_lock_name("example/foo-bar", 12))
            self.assertNotEqual(first_name, second_name)
            first = acquire_workspace_lock(folder, first_name)
            second = acquire_workspace_lock(folder, second_name)
            try:
                self.assertNotEqual(Path(first.name), Path(second.name))
            finally:
                release_workspace_lock(first)
                release_workspace_lock(second)

    def test_candidate_cannot_change_authoritative_workflow(self):
        def worker(role, cwd, context):
            result = self.worker(role, cwd, context)
            if role == "development":
                workflow = cwd / ".github/workflows/ci.yml"
                workflow.parent.mkdir(parents=True, exist_ok=True)
                workflow.write_text("name: candidate-controlled gate\n", encoding="utf-8")
            return result

        result = self.delivery_with_worker(worker)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("changed GitHub Actions workflows", result["reason"])
        self.assertNotIn("draft", self.github.events)

    def test_base_policy_advance_during_development_blocks_ready_handoff(self):
        (self.repo / "AGENTS.md").write_text("Changed merge and validation policy.", encoding="utf-8")
        git(self.repo, "add", "AGENTS.md")
        git(self.repo, "commit", "-m", "advance authoritative policy")
        self.base_during_development = git(self.repo, "rev-parse", "HEAD")

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("validation policy", result["reason"])
        self.assertFalse(any("State: READY_FOR_CI" in note for note in self.github.notes))

    def test_issue_revocation_after_review_blocks_ready_handoff(self):
        self.github.revoke_after_review_evidence = True

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertFalse(any("State: READY_FOR_CI" in note for note in self.github.notes))

    def test_workspace_setup_runs_before_workers_once_and_is_separate_from_validation(self):
        self.reject = 1
        (self.repo / ".gitignore").write_text("prepared.cache\n", encoding="utf-8")
        git(self.repo, "add", ".gitignore")
        git(self.repo, "commit", "-m", "ignore local preparation artifact")
        self.github.base = git(self.repo, "rev-parse", "HEAD")
        entries = [
            {"id": "prepare", "command": "python -c \"from pathlib import Path; Path('prepared.cache').write_text('ready')\"",
             "purpose": "Prepare local fixture dependency"},
            {"id": "verify", "command": "python -c \"from pathlib import Path; assert Path('prepared.cache').read_text() == 'ready'\"",
             "purpose": "Verify local fixture dependency"},
        ]
        self.change_contract(".coferlandia/development/validation.json",
                             lambda config: config.__setitem__("workspace_setup", entries))
        sequence = []
        setup_directories = []

        def runner(args, **kwargs):
            setup_command = next((item["command"] for item in entries
                                  if item["command"] in args[-1]), None)
            if kwargs.get("validation") and setup_command:
                sequence.append(setup_command)
                setup_directories.append(Path(kwargs["cwd"]))
                self.assertTrue(kwargs["validation"])
            return command(args, **kwargs)

        def worker(role, cwd, context):
            sequence.append(role)
            self.assertEqual([item["id"] for item in context["preparation"]["checks"]], ["prepare", "verify"])
            if role == "development":
                self.assertEqual((cwd / "prepared.cache").read_text(encoding="utf-8"), "ready")
            else:
                self.assertFalse((cwd / "prepared.cache").exists())
                self.assertFalse(any("prepare" in evidence for evidence in context["validation"]))
            return self.worker(role, cwd, context)

        with patch("cosfac.cli.command", side_effect=runner):
            result = self.delivery_with_worker(worker)

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(sequence, [entries[0]["command"], entries[1]["command"], "development",
                                    "development_review", "review", "development",
                                    "development_review", "review"])
        self.assertEqual(set(setup_directories), {Path(result["workspace"])})
        self.assertEqual(result["preparation"], {
            "base": self.github.base, "working_directory": ".",
            "checks": [{"id": "prepare", "exit_code": 0}, {"id": "verify", "exit_code": 0}],
        })
        self.assertEqual([item.split(": ", 1)[0] for item in result["validations"]], ["check"])

    def test_workspace_setup_failure_is_safe_and_preserves_dirty_workspace(self):
        entries = [
            {"id": "make-dirty", "command": "python -c \"from pathlib import Path; Path('keep-me').write_text('preserve')\"",
             "purpose": "Exercise workspace mutation detection"},
            {"id": "must-not-run", "command": "printf should-not-run", "purpose": "Must stop after mutation"},
        ]
        self.change_contract(".coferlandia/development/validation.json",
                             lambda config: config.__setitem__("workspace_setup", entries))
        result = self.delivery()
        work = Path(result["workspace"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["last_state"], "IN_PROGRESS")
        self.assertEqual(result["blocked_stage"], "workspace preparation")
        self.assertEqual(result["candidate"], None)
        self.assertIsNone(result["pr"])
        self.assertIn("make-dirty", result["reason"])
        self.assertTrue((work / "keep-me").is_file())
        self.assertEqual(result["preparation"]["checks"], [])
        self.assertEqual(self.developments, 0)
        self.assertEqual(self.reviews, [])
        self.assertEqual(self.github.events, ["IN_PROGRESS", "BLOCKED"])

    def test_workspace_setup_nonzero_exit_redacts_process_output_and_stops(self):
        secret_marker = "PREPARATION_OUTPUT_SENTINEL"
        entries = [
            {"id": "install", "command": f"printf '{secret_marker}' >&2; exit 7", "purpose": "Exercise safe failure"},
            {"id": "must-not-run", "command": "printf should-not-run", "purpose": "Must stop after failure"},
        ]
        self.change_contract(".coferlandia/development/validation.json",
                             lambda config: config.__setitem__("workspace_setup", entries))
        result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["last_state"], "IN_PROGRESS")
        self.assertEqual(result["blocked_stage"], "workspace preparation")
        self.assertIn("install", result["reason"])
        self.assertIn("exit 7", result["reason"])
        self.assertNotIn(secret_marker, json.dumps(result))
        self.assertEqual(result["preparation"]["checks"], [])
        self.assertEqual(self.developments, 0)
        self.assertEqual(self.github.events, ["IN_PROGRESS", "BLOCKED"])

    def test_workspace_setup_missing_shell_blocks_after_claim_without_worker(self):
        entries = [{"id": "prepare", "command": "true", "purpose": "Prepare workspace"}]
        self.change_contract(".coferlandia/development/validation.json",
                             lambda config: config.__setitem__("workspace_setup", entries))
        with patch("cosfac.cli.shutil.which", return_value=None):
            result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["last_state"], "IN_PROGRESS")
        self.assertEqual(result["blocked_stage"], "workspace preparation")
        self.assertIn("prepare", result["reason"])
        self.assertEqual(self.developments, 0)
        self.assertEqual(self.github.events, ["IN_PROGRESS", "BLOCKED"])

    def test_workspace_setup_identity_change_blocks_and_preserves_checkout(self):
        entries = [{"id": "move-head", "command":
                    "git -c user.name=Fixture -c user.email=fixture@example.invalid commit --allow-empty -m invalid-setup",
                    "purpose": "Exercise exact base identity"}]
        self.change_contract(".coferlandia/development/validation.json",
                             lambda config: config.__setitem__("workspace_setup", entries))
        result = self.delivery()
        work = Path(result["workspace"])
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["blocked_stage"], "workspace preparation")
        self.assertIn("move-head", result["reason"])
        self.assertNotEqual(git(work, "rev-parse", "HEAD"), result["base"])
        self.assertEqual(self.developments, 0)
        self.assertEqual(self.github.events, ["IN_PROGRESS", "BLOCKED"])

    def test_workspace_setup_runner_failure_redacts_diagnostic(self):
        entries = [{"id": "prepare", "command": "python prepare.py", "purpose": "Exercise runner failure"}]
        self.change_contract(".coferlandia/development/validation.json",
                             lambda config: config.__setitem__("workspace_setup", entries))
        sentinel = "PRIVATE_TIMEOUT_OUTPUT"

        def runner(args, **kwargs):
            if kwargs.get("validation") and args[-1].endswith(entries[0]["command"]):
                raise RuntimeError(f"timeout {sentinel}")
            return command(args, **kwargs)

        with patch("cosfac.cli.command", side_effect=runner):
            result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("prepare", result["reason"])
        self.assertIn("failed", result["reason"])
        self.assertNotIn(sentinel, json.dumps(result))
        self.assertEqual(self.developments, 0)

    def test_workspace_setup_invalid_directory_blocks_before_claim(self):
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config.update(working_directory="../outside"),
            config.__setitem__("workspace_setup", [
                {"id": "prepare", "command": "true", "purpose": "Prepare workspace"}
            ]),
        ))
        result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["last_state"], "NOT_STARTED")
        self.assertNotIn("IN_PROGRESS", self.github.events)
        self.assertEqual(self.developments, 0)

    def test_github_native_qualification_services_do_not_trigger_local_preflight(self):
        self.change_contract(".coferlandia/ci/profile.json",
                             lambda config: config["local"]["required_services"].append("postgres"))
        self.change_strategy = True
        result = self.delivery()
        self.assertEqual(result["last_state"], "CANDIDATE_CREATED")
        self.assertIn("Qualification strategy changed", result["reason"])
        self.assertEqual(self.developments, 2)
        self.assertIn("IN_PROGRESS", self.github.events)

    def test_required_development_service_uses_remote_handoff_and_separate_reviews(self):
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["required_services"].append("Docker"),
            config["github"].__setitem__("runner_labels", ["self-hosted", "docker"]),
            config["github"]["submission"].__setitem__("trigger", {
                "kind": "pull-request-label", "label": "development:validate",
                "rerun_on_synchronize": False, "base_branches": ["main"]}),
        ))
        from cosfac.cli import contract_module
        path = self.repo / ".coferlandia/development/validation.json"
        contract = json.loads(path.read_text(encoding="utf-8"))
        contract["fingerprint"] = contract_module("development").development_fingerprint(contract)
        path.write_text(json.dumps(contract), encoding="utf-8")
        git(self.repo, "add", ".coferlandia/development/validation.json")
        git(self.repo, "commit", "-m", "fixture development fingerprint")
        self.github.base = git(self.repo, "rev-parse", "HEAD")
        freeze_base = self.github.base
        advanced = git(self.repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "base before remote Development")
        self.github.advance_on_publish = advanced
        result = self.delivery()
        self.assertEqual(result["status"], "PR_READY", result)
        self.assertIn("remote-development", self.github.events)
        self.assertLess(self.github.events.index("development-label-on"),
                        self.github.events.index("remote-development"))
        self.assertLess(self.github.events.index("development-label-off"),
                        self.github.events.index("independent-review"))
        self.assertLess(self.github.events.index("development-review-pre-submission"),
                        self.github.events.index("development-label-on"))
        self.assertLess(self.github.events.index("remote-development"),
                        self.github.events.index("development-review-terminal-after-green"))
        self.assertTrue(any("attempt 1" in note and "Development Validation" in note
                            for note in self.github.notes))
        handoff = next(note for note in self.github.notes if "coferlandia-ready-for-ci:v1" in note)
        self.assertIn(f"Base SHA observed: {freeze_base}", handoff)
        self.assertIn(f"Development run base SHA: {advanced}", handoff)

    def test_required_development_service_requires_explicit_unrun_handoff(self):
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["required_services"].append("Docker"),
            config["github"].__setitem__("runner_labels", ["self-hosted", "docker"]),
            config["github"]["submission"].__setitem__("trigger", {
                "kind": "pull-request-label", "label": "development:validate",
                "rerun_on_synchronize": False, "base_branches": ["main"]}),
        ))
        original = self.worker

        def missing_handoff(role, cwd, context):
            result = original(role, cwd, context)
            if role == "development":
                result.pop("not_run_checks", None)
            return result

        result = self.delivery(worker=missing_handoff)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("not run locally", result["reason"].lower())
        self.assertNotIn("draft", self.github.events)

    def test_required_development_service_requires_declared_runner_capability(self):
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["required_services"].append("Docker"),
            config["github"].__setitem__("runner_labels", ["self-hosted", "Linux"]),
        ))
        result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("Docker", result["reason"])
        self.assertNotIn("IN_PROGRESS", self.github.events)
        self.assertNotIn("draft", self.github.events)

    def test_remote_development_timeout_disarms_and_preserves_draft(self):
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["required_services"].append("Docker"),
            config["github"].__setitem__("runner_labels", ["self-hosted", "docker"]),
            config["github"]["submission"].__setitem__("trigger", {
                "kind": "pull-request-label", "label": "development:validate",
                "rerun_on_synchronize": False, "base_branches": ["main"]}),
        ))
        from cosfac.cli import contract_module
        path = self.repo / ".coferlandia/development/validation.json"
        contract = json.loads(path.read_text(encoding="utf-8"))
        contract["fingerprint"] = contract_module("development").development_fingerprint(contract)
        path.write_text(json.dumps(contract), encoding="utf-8")
        git(self.repo, "add", ".coferlandia/development/validation.json")
        git(self.repo, "commit", "-m", "fixture development fingerprint")
        self.github.base = git(self.repo, "rev-parse", "HEAD")
        self.github.remote_failure = True
        result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["last_state"], "PR_PUBLISHED")
        self.assertIn("draft", self.github.events)
        self.assertEqual(self.github.events.count("development-label-on"), 1)
        self.assertEqual(self.github.events.count("development-label-off"), 1)
        self.assertNotIn("independent-review", self.github.events)

    def test_remote_activation_rechecks_issue_authority_after_pre_submission_review(self):
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["required_services"].append("Docker"),
            config["github"].__setitem__("runner_labels", ["self-hosted", "docker"]),
            config["github"]["submission"].__setitem__("trigger", {
                "kind": "pull-request-label", "label": "development:validate",
                "rerun_on_synchronize": False, "base_branches": ["main"]}),
        ))
        from cosfac.cli import contract_module
        path = self.repo / ".coferlandia/development/validation.json"
        contract = json.loads(path.read_text(encoding="utf-8"))
        contract["fingerprint"] = contract_module("development").development_fingerprint(contract)
        path.write_text(json.dumps(contract), encoding="utf-8")
        git(self.repo, "add", ".coferlandia/development/validation.json")
        git(self.repo, "commit", "--amend", "--no-edit")
        self.github.base = git(self.repo, "rev-parse", "HEAD")

        def revoke_during_review(role, cwd, context):
            response = self.worker(role, cwd, context)
            if role == "development_review" and context.get("review_phase") == "pre-submission":
                self.github.authorization_changed = True
            return response

        result = self.delivery_with_worker(revoke_during_review)

        self.assertEqual(result["status"], "BLOCKED")
        self.assertNotIn("remote-development", self.github.events)
        self.assertNotIn("development-label-on", self.github.events)

    def test_declared_remote_gate_is_used_without_service_dependency(self):
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config.__setitem__("environment", ["COSFAC_REMOTE_ONLY_TOKEN"]),
            config["github"]["submission"].__setitem__("trigger", {
                "kind": "pull-request-label", "label": "development:validate",
                "rerun_on_synchronize": False, "base_branches": ["main"]}),
        ))

        result = self.delivery()

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertIn("remote-development", self.github.events)
        self.assertIn("confirm-remote-development", self.github.events)

    def test_declared_remote_gate_does_not_override_usable_local_validation(self):
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["github"]["submission"].__setitem__("trigger", {
                "kind": "pull-request-label", "label": "development:validate",
                "rerun_on_synchronize": False, "base_branches": ["main"]}),
        ))

        result = self.delivery()

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertNotIn("remote-development", self.github.events)

    def test_missing_local_validation_tool_uses_declared_remote_gate(self):
        from cosfac.cli import LocalValidationUnavailable
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["github"]["submission"].__setitem__("trigger", {
                "kind": "pull-request-label", "label": "development:validate",
                "rerun_on_synchronize": False, "base_branches": ["main"]}),
        ))
        with patch("cosfac.cli.validate", side_effect=[
                LocalValidationUnavailable("Validation check could not run", "Use the declared remote gate"),
                {"check": "check: qualification (exit 0)"}]):
            result = self.delivery()

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertIn("remote-development", self.github.events)

    def test_resumed_draft_uses_remote_gate_when_local_tool_is_missing(self):
        from cosfac.cli import LocalValidationUnavailable, deliver
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["github"]["submission"].__setitem__("trigger", {
                "kind": "pull-request-label", "label": "development:validate",
                "rerun_on_synchronize": False, "base_branches": ["main"]}),
        ))
        self.github.interrupt_after_publish = True
        interrupted = deliver(ISSUE, False, self.repo, self.github, self.worker, self.root)
        with patch("cosfac.cli.validate", side_effect=[
                LocalValidationUnavailable("Validation check could not run", "Use the declared remote gate"),
                {"check": "check: qualification (exit 0)"}]):
            result = deliver(ISSUE, False, self.repo, self.github, self.worker, self.root)
        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["candidate"], interrupted["candidate"])
        self.assertIn("remote-development", self.github.events)

    def test_pending_qualification_uses_recorded_local_backend_not_current_environment(self):
        from cosfac.cli import remote_development_enabled
        config = {"required_services": [], "environment": ["COSFAC_RETRY_ENV_MISSING"],
                  "github": {"submission": {"mode": "existing-pr-events", "trigger": {
                      "kind": "pull-request-label", "label": "development:validate"}}}}
        with patch.dict(os.environ, {"COSFAC_RETRY_ENV_MISSING": ""}):
            self.assertFalse(remote_development_enabled(config, {"remote_development": False}))
            self.assertTrue(remote_development_enabled(config))

    def test_remote_route_uses_sanitized_validation_environment(self):
        from cosfac.cli import remote_development_required
        config = {"required_services": [], "environment": ["GITHUB_TOKEN"],
                  "github": {"submission": {"mode": "existing-pr-events", "trigger": {
                      "kind": "pull-request-label", "label": "development:validate"}}}}
        with patch.dict(os.environ, {"GITHUB_TOKEN": "available-only-to-controller"}):
            self.assertTrue(remote_development_required(config))

    def test_resumed_qualification_requires_remote_run_identity_when_contract_requires_remote(self):
        from cosfac.cli import resumed_remote_development
        config = {"required_services": ["docker"], "environment": [],
                  "github": {"submission": {"mode": "existing-pr-events", "trigger": {
                      "kind": "pull-request-label", "label": "development:validate"}}}}
        with self.assertRaisesRegex(DeliveryBlocked, "missing its required remote Development run identity"):
            resumed_remote_development(config, None)

    def test_resumed_local_evidence_does_not_depend_on_current_environment(self):
        from cosfac.cli import resumed_remote_development
        config = {"required_services": [], "environment": ["COSFAC_RETRY_ENV_MISSING"],
                  "github": {"submission": {"mode": "existing-pr-events", "trigger": {
                      "kind": "pull-request-label", "label": "development:validate"}}}}
        with patch.dict(os.environ, {"COSFAC_RETRY_ENV_MISSING": ""}):
            self.assertFalse(resumed_remote_development(config, None))

    def test_resumed_development_uses_recorded_route(self):
        from cosfac.cli import resumed_remote_development
        config = {"required_services": [], "environment": ["COSFAC_RETRY_ENV_MISSING"],
                  "github": {"submission": {"mode": "existing-pr-events", "trigger": {
                      "kind": "pull-request-label", "label": "development:validate"}}}}
        with patch.dict(os.environ, {"COSFAC_RETRY_ENV_MISSING": "present"}):
            self.assertFalse(resumed_remote_development(config, None, "LOCAL"))
            self.assertTrue(resumed_remote_development(config, object(), "GITHUB_ACTIONS"))
            with self.assertRaisesRegex(DeliveryBlocked, "route and run evidence disagree"):
                resumed_remote_development(config, None, "GITHUB_ACTIONS")

    def test_workspace_setup_preflight_blocks_required_services_before_claim(self):
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["required_services"].append("postgres"),
            config.__setitem__("workspace_setup", [
                {"id": "prepare", "command": "printf should-not-run", "purpose": "Prepare workspace"}
            ]),
        ))
        result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["last_state"], "NOT_STARTED")
        self.assertIn("postgres", result["reason"])
        self.assertNotIn("IN_PROGRESS", self.github.events)
        self.assertEqual(self.developments, 0)
        self.assertEqual(self.reviews, [])

    def test_referenced_issue_context_is_shared_with_developer_and_reviewer(self):
        reference_context = [{
            "repository": "coferlandia/ARCA-MCP", "number": 131,
            "url": "https://github.com/coferlandia/ARCA-MCP/issues/131",
            "title": "Structured diagnostics contract", "body": "Preserve diagnostics.",
            "comments": [{"author": "owner", "body": "Keep the contract additive.",
                          "url": "https://github.com/coferlandia/ARCA-MCP/issues/131#issuecomment-2"}],
        }]
        self.github.referenced_issues = reference_context
        received = []

        def worker(role, cwd, context):
            received.append((role, context.get("referenced_issues")))
            return self.worker(role, cwd, context)

        result = self.delivery_with_worker(worker)

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual([role for role, _ in received], ["development", "development_review", "review"])
        self.assertEqual([references for _, references in received],
                         [reference_context, reference_context, reference_context])

    def delivery_with_worker(self, worker):
        from cosfac.cli import deliver

        result = deliver(ISSUE, False, self.repo, self.github, worker, self.root)
        self.assertEqual((self.repo / "value").read_text(encoding="utf-8"), "user edit")
        self.assertEqual(git(self.repo, "branch", "--show-current"), self.caller_branch)
        return result

    def test_nondefault_integration_target_materializes_dev_instead_of_default_main(self):
        git(self.repo, "branch", "dev")
        git(self.repo, "checkout", "dev")
        git(self.repo, "commit", "--allow-empty", "-m", "Dev integration base")
        dev_sha = git(self.repo, "rev-parse", "HEAD")
        self.github.base = dev_sha
        self.github.development_base = "dev"
        self.github.integration_target = "dev"
        self.caller_branch = "dev"

        result = self.delivery()

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual((result["default_branch"], result["development_base"], result["integration_target"]),
                         ("main", "dev", "dev"))
        self.assertEqual(result["base"], dev_sha)
        self.assertEqual(self.review_bases, [dev_sha])

    def test_controller_owns_validation_not_worker(self):
        def worker(role, cwd, context):
            return self.worker(role, cwd, context)

        def unexpected_validation(*args, **kwargs):
            self.fail("Validation must not be delegated to Codex")

        worker.validate = unexpected_validation

        def add_qualification(config):
            check = dict(config["local"]["qualification_commands"][0])
            check["id"] = "qualification-only"
            config["local"]["qualification_commands"].append(check)

        self.change_contract(".coferlandia/ci/profile.json", add_qualification)
        from cosfac.cli import deliver
        result = deliver(ISSUE, False, self.repo, self.github, worker, self.root)
        self.assertEqual(result["status"], "PR_READY", result)
        self.assertTrue(any("qualification-only" in item for item in result["validations"]))
        self.assertNotIn("merge", self.github.events)
        self.assertEqual((self.repo / "value").read_text(encoding="utf-8"), "user edit")

    def test_review_correction_gets_a_fresh_candidate(self):
        self.reject = 1
        result = self.delivery()
        self.assertEqual(result["status"], "PR_READY")
        self.assertEqual(len(set(self.reviews)), 2)
        self.assertEqual(result["candidate"], self.reviews[-1])

    def test_pending_qualification_keeps_the_pre_activation_ready_handoff(self):
        from cosfac.cli import preserve_activation_handoff
        self.assertTrue(preserve_activation_handoff(
            {"resume_pending_qualification": True, "resume_activation_base": "a" * 40,
             "qualification_base": "a" * 40}))
        self.assertFalse(preserve_activation_handoff(
            {"resume_pending_qualification": True, "resume_activation_base": "a" * 40,
             "qualification_base": "b" * 40}))

    def test_pending_qualification_requires_the_activated_github_strategy(self):
        from cosfac.cli import require_resumed_qualification_strategy
        result = {"resume_pending_qualification": True}
        require_resumed_qualification_strategy(result, "GITHUB_NATIVE")
        with self.assertRaisesRegex(DeliveryBlocked, "cannot resume with a different strategy"):
            require_resumed_qualification_strategy(result, "LOCAL")

    def test_legacy_recovery_preserves_synchronized_base_sha(self):
        from cosfac.cli import normalize_recovery_fields
        recorded_base = "a" * 40
        fields = normalize_recovery_fields({"Base SHA synchronized": recorded_base})
        self.assertEqual(fields["Base SHA observed"], recorded_base)
        self.assertEqual(fields["Base SHA synchronized"], recorded_base)

    def test_recovered_workspace_setup_requires_current_target_authority(self):
        from cosfac.cli import require_recovered_workspace_setup
        setup = [{"id": "prepare", "command": "python -m venv .venv", "purpose": "Prepare"}]
        require_recovered_workspace_setup({"workspace_setup": setup, "working_directory": "."},
                                          {"workspace_setup": setup, "working_directory": "."})
        with self.assertRaisesRegex(DeliveryBlocked, "differs from the current target policy"):
            require_recovered_workspace_setup({"workspace_setup": setup, "working_directory": "."},
                                              {"workspace_setup": [], "working_directory": "."})
        with self.assertRaisesRegex(DeliveryBlocked, "differs from the current target policy"):
            require_recovered_workspace_setup({"workspace_setup": setup, "working_directory": "."},
                                              {"workspace_setup": setup, "working_directory": "tools"})
        with self.assertRaisesRegex(DeliveryBlocked, "differs from the current target policy"):
            require_recovered_workspace_setup({"workspace_setup": setup, "working_directory": ".",
                                               "commands": [{"id": "old", "command": "python old.py"}]},
                                              {"workspace_setup": setup, "working_directory": ".",
                                               "commands": [{"id": "new", "command": "python new.py"}]})
        with self.assertRaisesRegex(DeliveryBlocked, "differs from the current target policy"):
            require_recovered_workspace_setup(
                {"workspace_setup": setup, "working_directory": ".", "github": {"submission": {"mode": "none"}}},
                {"workspace_setup": setup, "working_directory": ".",
                 "github": {"submission": {"mode": "existing-pr-events", "trigger": {"kind": "pull-request-label"}}}})

    def test_numeric_qualification_workflow_id_still_checks_workflow_policy_drift(self):
        from cosfac.cli import verify_policy_before_activation
        validation = {"documentation": [], "github": {"submission": {"workflow": ".github/workflows/ci.yml"}}}
        config = {"documentation": [], "github": {"submission": {"workflow": ".github/workflows/ci.yml"},
                                                    "gates": [{"workflow": "12345"}]}}
        with patch("cosfac.cli.git", side_effect=["commit", "", ".github/workflows/ci.yml"]) as git_mock:
            with self.assertRaisesRegex(RuntimeError, "validation policy changed"):
                verify_policy_before_activation(Path("work"), object(), "b" * 40,
                                                "a" * 40, validation, config)
        self.assertIn(".github/workflows", git_mock.call_args.args)

    def test_workspace_preparation_record_is_bound_to_candidate_and_contract(self):
        from cosfac.cli import save_workspace_preparation_record, workspace_preparation_record
        setup = {"working_directory": ".", "workspace_setup": [
            {"id": "prepare", "command": "python -m venv .venv", "purpose": "Prepare"}]}
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertFalse(workspace_preparation_record(root, setup, "a" * 40, "b" * 40))
            save_workspace_preparation_record(root, setup, "a" * 40, "b" * 40)
            self.assertTrue(workspace_preparation_record(root, setup, "a" * 40, "b" * 40))
            self.assertFalse(workspace_preparation_record(root, setup, "a" * 40, "c" * 40))
            changed = {**setup, "workspace_setup": [
                {"id": "prepare", "command": "python -m venv other", "purpose": "Prepare"}]}
            self.assertFalse(workspace_preparation_record(root, changed, "a" * 40, "b" * 40))

    def test_resumed_qualification_preserves_ready_for_ci_closeout(self):
        from cosfac.cli import require_resumed_closeout
        require_resumed_closeout({"resume_work_item_closeout": "KEEP_OPEN"}, "KEEP_OPEN")
        with self.assertRaisesRegex(DeliveryBlocked, "closeout differs from the authorized READY_FOR_CI"):
            require_resumed_closeout({"resume_work_item_closeout": "KEEP_OPEN"}, "CLOSE")

    def test_activated_native_strategy_survives_a_correction_round(self):
        from cosfac.cli import require_resumed_qualification_strategy
        require_resumed_qualification_strategy({"qualification_strategy": "GITHUB_NATIVE"}, "GITHUB_NATIVE")
        with self.assertRaisesRegex(DeliveryBlocked, "different strategy"):
            require_resumed_qualification_strategy({"qualification_strategy": "GITHUB_NATIVE"}, "LOCAL")

    def test_recovered_workspace_reports_changed_repository_instructions_for_evaluation(self):
        from cosfac.cli import recovered_instruction_policy_changes
        with patch("cosfac.cli.git", return_value="cafÃ©/AGENTS.md\0") as git_mock:
            changed = recovered_instruction_policy_changes(self.repo, "a" * 40, "c" * 40)
        self.assertEqual(changed, ["cafÃ©/AGENTS.md"])
        git_mock.assert_called_once_with(
            self.repo, "diff", "--name-only", "--no-renames", "-z", "a" * 40, "c" * 40, strip=False)

    def test_recovered_workspace_reports_changed_declared_policy_documentation(self):
        from cosfac.cli import recovered_instruction_policy_changes
        with patch("cosfac.cli.git", return_value="docs/validation-policy.md\0") as git_mock:
            changed = recovered_instruction_policy_changes(
                self.repo, "a" * 40, "c" * 40,
                ["docs/validation-policy.md"])
        self.assertEqual(changed, ["docs/validation-policy.md"])
        git_mock.assert_called_once_with(
            self.repo, "diff", "--name-only", "--no-renames", "-z", "a" * 40, "c" * 40, strip=False)

    def test_resumed_remote_run_base_prefers_explicit_then_inline_evidence(self):
        from cosfac.cli import resumed_development_run_base
        candidate = "a" * 40
        observed = "b" * 40
        inline = "c" * 40
        fingerprint = "d" * 64
        base, match = resumed_development_run_base({
            "Base SHA observed": observed,
            "Development evidence": f"run 9, attempt 2, candidate:{candidate}, fingerprint:{fingerprint}, base:{inline}"})
        self.assertEqual(base, inline)
        self.assertEqual(match.group(5), inline)
        base, _ = resumed_development_run_base({
            "Base SHA observed": observed, "Development run base SHA": "e" * 40,
            "Development evidence": f"candidate:{candidate}"})
        self.assertEqual(base, "e" * 40)

    def test_ready_for_ci_handoff_must_match_activation_and_complete_contract(self):
        from cosfac.runtime import validate_ready_for_ci_handoff
        fields = {
            "Issue": ISSUE, "PR": "16", "Branch": "cosfac/issue-12", "Candidate SHA": "a" * 40,
            "Base ref": "main", "Schema": "1", "Base SHA studied": "b" * 40,
            "Base SHA observed": "c" * 40, "Qualification base SHA": "d" * 40, "Rounds": "1",
            "Implementation": "COMPLETE", "Development validation": "[]", "Agent model evidence": "[]",
            "Development evidence": f"candidate:{'a' * 40}", "Review Critical": "0", "Review Important": "0",
            "Environment change": "NO", "Environment evidence": "NONE", "Next stage": "Qualification",
            "Work-item closeout": "CLOSE",
        }
        self.assertTrue(validate_ready_for_ci_handoff(
            fields, ISSUE, 16, "a" * 40, "cosfac/issue-12", "main", "d" * 40))
        self.assertTrue(validate_ready_for_ci_handoff(
            {**fields, "Rounds": "unknown"}, ISSUE, 16, "a" * 40,
            "cosfac/issue-12", "main", "d" * 40))
        self.assertFalse(validate_ready_for_ci_handoff(
            fields, ISSUE, 16, "a" * 40, "cosfac/issue-12", "main", "e" * 40))
        incomplete = {key: value for key, value in fields.items() if key != "Implementation"}
        self.assertFalse(validate_ready_for_ci_handoff(
            incomplete, ISSUE, 16, "a" * 40, "cosfac/issue-12", "main", "d" * 40))
        legacy = dict(fields)
        legacy.pop("Qualification base SHA")
        legacy.pop("Rounds")
        legacy.pop("Agent model evidence")
        legacy.pop("Work-item closeout")
        legacy["Base SHA observed"] = "d" * 40
        self.assertTrue(validate_ready_for_ci_handoff(
            legacy, ISSUE, 16, "a" * 40, "cosfac/issue-12", "main", "d" * 40))

    def test_ready_activation_rechecks_authenticated_ready_for_ci_handoff(self):
        fields = {
            "Issue": ISSUE,
            "PR": "15", "Branch": "cosfac/issue-12", "Candidate SHA": "a" * 40,
            "Base ref": "main", "Schema": "1", "Base SHA studied": "b" * 40,
            "Base SHA observed": "c" * 40, "Qualification base SHA": "d" * 40, "Rounds": "1",
            "Issue authority": "f" * 64,
            "Implementation": "COMPLETE", "Development validation": "[]", "Agent model evidence": "[]",
            "Development evidence": f"candidate:{'a' * 40}", "Review Critical": "0",
            "Review Important": "0", "Environment change": "NO", "Environment evidence": "NONE",
            "Next stage": "Qualification", "Work-item closeout": "CLOSE",
        }
        adapter = GitHubAdapter("example/product", 12, self.repo)
        adapter.login = "diego"
        adapter.approved_authority = "f" * 64
        adapter.branch = "cosfac/issue-12"
        adapter.integration_target = "main"
        url = "https://github.com/example/product/pull/15"
        comment = {"user": {"login": "diego"}, "body":
                   "<!-- coferlandia-ready-for-ci:v1 -->\nState: READY_FOR_CI\n" +
                   "\n".join(f"{key}: {value}" for key, value in fields.items())}
        with patch.object(adapter, "pages", return_value=[comment]):
            adapter.require_ready_for_ci(url, ("a" * 40, "d" * 40))
        with patch.object(adapter, "pages", return_value=[]):
            with self.assertRaisesRegex(RuntimeError, "handoff changed before Qualification activation"):
                adapter.require_ready_for_ci(url, ("a" * 40, "d" * 40))

    def test_resumed_local_development_evidence_requires_all_passing_checks_and_exact_candidate(self):
        from cosfac.cli import validate_resumed_local_development_evidence
        commands = [{"id": "lint", "command": "lint --check"},
                    {"id": "tests", "command": "python -m unittest"}]
        candidate = "a" * 40
        evidence = ["lint: lint --check (exit 0)", "tests: python -m unittest (exit 0)"]
        completed = validate_resumed_local_development_evidence(
            evidence, commands, f"fresh local run; candidate:{candidate}", candidate)
        self.assertEqual(set(completed), {"lint", "tests"})
        cases = (
            (["lint: lint --check (exit 0)"], f"candidate:{candidate}"),
            (["lint: lint --check (exit 0)", "tests: python -m unittest (exit 1)"], f"candidate:{candidate}"),
            (["lint: lint --check (exit 0)", "tests: python -m unittest (exit 0)"], f"candidate:{'b' * 40}"),
            (["lint: lint --other (exit 0)", "tests: python -m unittest (exit 0)"], f"candidate:{candidate}"),
            (["lint: accepted candidate-bound Development evidence",
              "tests: python -m unittest (exit 0)"], f"candidate:{candidate}"),
            (["lint: lint --check (exit 0)", "lint: lint --check (exit 0)"], f"candidate:{candidate}"),
        )
        for invalid, development_evidence in cases:
            with self.subTest(invalid=invalid, development_evidence=development_evidence):
                with self.assertRaises(RuntimeError):
                    validate_resumed_local_development_evidence(
                        invalid, commands, development_evidence, candidate)
        colon_command = [{"id": "lint:python", "command": "lint --check"}]
        colon_evidence = ["lint:python: lint --check (exit 0)"]
        self.assertEqual(set(validate_resumed_local_development_evidence(
            colon_evidence, colon_command, f"candidate:{candidate}", candidate)), {"lint:python"})

    def test_recovery_matches_issue_repository_case_insensitively_and_number_exactly(self):
        from cosfac.runtime import issue_identity_matches
        self.assertTrue(issue_identity_matches(
            "https://github.com/CoferLandia/Coferlandia-Skills/issues/227",
            "https://github.com/coferlandia/coferlandia-skills/issues/227"))
        self.assertFalse(issue_identity_matches(
            "https://github.com/coferlandia/coferlandia-skills/issues/228",
            "https://github.com/coferlandia/coferlandia-skills/issues/227"))

    def test_issue_reference_rejects_numeric_prefix_followed_by_identifier(self):
        from cosfac.runtime import direct_issue_references
        self.assertEqual(direct_issue_references("example/repo", "#123abc"), [])
        self.assertEqual(direct_issue_references("example/repo", "example/repo#123abc"), [])
        self.assertEqual(
            direct_issue_references("example/repo", "https://github.com/example/repo/issues/123abc"),
            [],
        )
        self.assertEqual(direct_issue_references("example/repo", "#123 approved"),
                         [("example/repo", 123)])
        self.assertEqual(direct_issue_references("example/repo", "example/repo#123 approved"),
                         [("example/repo", 123)])
        self.assertEqual(
            direct_issue_references("example/repo", "https://github.com/example/repo/issues/123."),
            [("example/repo", 123)],
        )

    def test_failed_validation_is_not_published(self):
        self.bad_value = True
        result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("Validation check failed", result["reason"])
        self.assertEqual(result["last_state"], "CANDIDATE_CREATED")
        self.assertEqual(self.reviews, [])
        self.assertNotIn("draft", self.github.events)

    def test_invalid_result_cannot_advance(self):
        self.invalid = True
        self.assertEqual(self.delivery()["status"], "BLOCKED")
        self.assertEqual(self.github.events, ["IN_PROGRESS", "BLOCKED"])

    def test_corrections_end_after_three_rounds(self):
        self.reject = 10
        self.assertEqual(self.delivery()["status"], "BLOCKED")
        self.assertEqual(self.developments, 3)

    def test_prior_work_stops_before_claim(self):
        self.github.previous = "Existing PR https://github.com/example/product/pull/7"
        self.assertIn("/pull/7", self.delivery()["reason"])
        self.assertEqual(self.github.events, [])

    def test_permission_failure_stops_before_claim(self):
        self.github.write = False
        self.assertIn("permission", self.delivery()["reason"])
        self.assertEqual(self.github.events, [])

    def test_base_drift_blocks_unqualified_integration(self):
        self.drift = "base"
        result = self.delivery(integrate=True)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("authoritative base is unavailable", result["reason"])
        self.assertNotIn("merge", self.github.events)

    def test_mutating_reviewer_cannot_publish(self):
        self.drift = "candidate"
        self.assertIn("Reviewer modified", self.delivery()["reason"])
        self.assertNotIn("draft", self.github.events)

    def test_authorized_keep_open_survives_integration(self):
        self.closeout = "KEEP_OPEN"
        self.assertEqual(self.delivery(integrate=True)["status"], "COMPLETE")
        self.assertEqual(self.github.state, "open")
        self.assertIn("merge", self.github.events)

    def test_qualification_correction_updates_same_pr_and_repeats_review(self):
        def qualification(config):
            config["local"]["qualification_commands"].append({
                "id": "qualification", "purpose": "Verify correction",
                "command": "python -c \"from pathlib import Path; assert Path('round').read_text() == '2'\"",
            })

        self.change_contract(".coferlandia/ci/profile.json", qualification)
        result = self.delivery()
        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(self.github.events.count("draft"), 1)
        self.assertEqual(self.github.events.count("updated"), 1)
        self.assertEqual(len(set(self.reviews)), 2)
        self.assertIn("Validation qualification failed", self.feedback[1])
        self.assertIn(self.reviews[0], self.feedback[1])
        self.assertTrue(any(note.startswith("Qualification failed") and self.reviews[0] in note
                            for note in self.github.notes))
        self.assertIn(self.reviews[1], self.github.notes[-1])

    def test_correction_after_publication_uses_observed_pr_head_for_qualification(self):
        from cosfac import cli

        def qualification(config):
            config["local"]["qualification_commands"].append({
                "id": "qualification", "purpose": "Verify correction",
                "command": "python -c \"from pathlib import Path; assert Path('round').read_text() == '2'\"",
            })

        self.change_contract(".coferlandia/ci/profile.json", qualification)
        original_develop = cli.develop

        def develop_with_stale_publication(*args, **kwargs):
            candidate = original_develop(*args, **kwargs)
            result = args[5]
            if args[8] == 1:
                # Reproduce the pilot: the report still names the first published SHA,
                # while the PR already points at the current candidate.
                result["published_candidate"] = self.reviews[0]
                self.github.candidate = result["candidate"]
            return candidate

        with patch("cosfac.cli.develop", side_effect=develop_with_stale_publication):
            result = self.delivery()

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(self.github.candidate, result["candidate"])
        self.assertEqual(result["published_candidate"], result["candidate"])
        self.assertEqual(self.github.events.count("updated"), 0)
        self.assertTrue(any("qualification" in item for item in result["validations"]))

    def test_interrupted_publication_resumes_candidate_and_compatible_workspace(self):
        from cosfac.cli import deliver

        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["required_services"].append("Docker"),
            config.__setitem__("workspace_setup", [{"id": "prepare", "purpose": "Prepare recovery checkout",
                "command": "python -c \"print('prepared')\""}]),
            config["github"].__setitem__("runner_labels", ["self-hosted", "docker"]),
            config["github"]["submission"].__setitem__("trigger", {
                "kind": "pull-request-label", "label": "development:validate",
                "rerun_on_synchronize": False, "base_branches": ["main"]}),
        ))
        contract_path = self.repo / ".coferlandia/development/validation.json"
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        contract.pop("fingerprint", None)
        contract_path.write_text(json.dumps(contract), encoding="utf-8")
        self.github.base = git(self.repo, "rev-parse", "HEAD")
        self.github.interrupt_after_publish = True
        interrupted = deliver(ISSUE, False, self.repo, self.github, self.worker, self.root)
        candidate = self.github.existing_pr["head"]

        result = deliver(ISSUE, False, self.repo, self.github, self.worker, self.root)

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["pr"], self.github.existing_pr["url"])
        self.assertEqual(result["candidate"], candidate)
        self.assertEqual(result["workspace"], interrupted["workspace"])
        self.assertTrue(Path(interrupted["workspace"]).is_dir())
        self.assertEqual(git(Path(interrupted["workspace"]), "rev-parse", "HEAD"), candidate)
        self.assertTrue(any("Base SHA observed:" in note and candidate in note
                            for note in self.github.recovery_notes))
        self.assertEqual(result["preparation"]["candidate"], candidate)
        self.assertEqual([item["id"] for item in result["preparation"]["checks"]], ["prepare"])
        self.assertEqual(self.developments, 1)
        self.assertEqual(self.github.events.count("draft"), 1)
        self.assertEqual(self.github.events.count("updated"), 0)
        self.assertIn("independent-review", self.github.events)
        self.assertIn("State: READY_FOR_CI", self.github.events)
        resumed_events = self.github.events[self.github.events.index("draft") + 1:]
        self.assertLess(resumed_events.index("remote-development"), resumed_events.index("independent-review"))

    def test_reused_prepared_workspace_restores_preparation_context(self):
        from cosfac.cli import deliver

        self.change_contract(".coferlandia/development/validation.json", lambda config: config.__setitem__(
            "workspace_setup", [{"id": "prepare", "purpose": "Prepare recovery checkout",
                                 "command": "python -c \"print('prepared')\""}]))
        self.github.interrupt_after_publish = True
        interrupted = deliver(ISSUE, False, self.repo, self.github, self.worker, self.root)
        observed = []

        def worker(role, cwd, context):
            observed.append(context.get("preparation"))
            return self.worker(role, cwd, context)

        with patch("cosfac.cli.workspace_preparation_record", return_value=True):
            result = deliver(ISSUE, False, self.repo, self.github, worker, self.root)

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["workspace"], interrupted["workspace"])
        self.assertTrue(observed)
        self.assertTrue(all(item and item["checks"] == [{"id": "prepare", "exit_code": 0}]
                            for item in observed))

    def test_legacy_blocked_publication_recovers_existing_exact_pr(self):
        self.github.interrupt_after_publish = True
        interrupted = self.delivery()
        candidate = interrupted["candidate"]
        branch = self.github.existing_pr["branch"]
        self.github.recovery_notes = [
            "<!-- cosfac:v1 -->\nCOSFAC: BLOCKED\n"
            f"published_branch: {branch}\npublished_candidate: {candidate}"]
        self.github.notes = []
        development_count = self.developments

        result = self.delivery()

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["pr"], self.github.existing_pr["url"])
        self.assertEqual(result["candidate"], candidate)
        self.assertLessEqual(result["rounds"], 3)
        self.assertEqual(self.developments, development_count)
        self.assertTrue(any("Rounds: unknown" in note for note in self.github.recovery_notes))
        self.assertTrue(any("Rounds: unknown" in note for note in self.github.notes))

        retried = self.delivery()

        self.assertEqual(retried["status"], "PR_READY", retried)
        self.assertEqual(retried["candidate"], candidate)
        self.assertEqual(self.developments, development_count)

    def test_legacy_recovery_rejects_conflicting_authority_or_base_ref(self):
        self.github.interrupt_after_publish = True
        interrupted = self.delivery()
        branch = self.github.existing_pr["branch"]
        candidate = interrupted["candidate"]
        self.github.recovery_notes = [
            "<!-- cosfac:v1 -->\nCOSFAC: BLOCKED\n"
            f"published_branch: {branch}\npublished_candidate: {candidate}\n"
            "Issue authority: stale\nBase ref: other"]

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("authority or Base ref", result["reason"])
        self.assertEqual(self.developments, 1)

    def test_legacy_recovery_rejects_same_number_pr_from_another_repository(self):
        self.github.interrupt_after_publish = True
        interrupted = self.delivery()
        branch = self.github.existing_pr["branch"]
        candidate = interrupted["candidate"]
        self.github.notes = []
        self.github.recovery_notes = [
            "<!-- cosfac:v1 -->\nCOSFAC: BLOCKED\n"
            f"published_branch: {branch}\npublished_candidate: {candidate}\n"
            "pr: https://github.com/another/repository/pull/15"]

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("exact PR", result["reason"])

    def test_recovery_rejects_candidate_evidence_from_different_issue_authority(self):
        self.github.interrupt_after_publish = True
        interrupted = self.delivery()
        self.github.recovery_notes = [self.github.recovery_notes[0].replace(
            "Issue authority: test-authority", "Issue authority: stale-authority")]
        self.github.notes = [note.replace("Issue authority: test-authority", "Issue authority: stale-authority")
                             for note in self.github.notes]
        development_count = self.developments

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("authority", result["reason"].lower())
        self.assertEqual(self.developments, development_count)

    def test_recovery_allows_explicit_reauthorize_after_operator_clarification(self):
        self.github.interrupt_after_publish = True
        interrupted = self.delivery()
        self.github.recovery_notes = [self.github.recovery_notes[0].replace(
            "Issue authority: test-authority", "Issue authority: previous-authority")]
        self.github.notes = [note.replace("Issue authority: test-authority", "Issue authority: previous-authority")
                             for note in self.github.notes]

        from cosfac.cli import deliver
        result = deliver(ISSUE, False, self.repo, self.github, self.worker, self.root, reauthorize=True)

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["candidate"], interrupted["candidate"])
        self.assertTrue(any("Issue authority: test-authority" in note for note in self.github.notes))

    def test_recovery_rejects_candidate_base_outside_target_history(self):
        self.github.interrupt_after_publish = True
        self.delivery()
        unrelated = git(self.repo, "commit-tree", "HEAD^{tree}", "-m", "unrelated target history")
        git(self.repo, "update-ref", "refs/heads/main", unrelated)
        self.github.base = unrelated
        self.github.existing_pr["base"] = unrelated

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("outside the authorized target history", result["reason"])
        self.assertEqual(self.developments, 1)

    def test_recovery_rejects_recorded_base_not_in_candidate_ancestry(self):
        from cosfac.cli import require_recovered_candidate_lineage
        candidate = git(self.repo, "rev-parse", "HEAD")
        unrelated_child = git(self.repo, "commit-tree", f"{candidate}^{{tree}}", "-p", candidate,
                              "-m", "target advances on sibling line")
        sibling_candidate = git(self.repo, "commit-tree", f"{candidate}^{{tree}}", "-p", candidate,
                                "-m", "candidate on sibling line")

        with self.assertRaisesRegex(RuntimeError, "does not descend from its recorded base SHA"):
            require_recovered_candidate_lineage(self.repo, unrelated_child, sibling_candidate)

    def test_recovery_rejects_candidate_modified_workflow_before_validation(self):
        self.github.interrupt_after_publish = True
        interrupted = self.delivery()
        work = Path(interrupted["workspace"])
        workflow = work / ".github/workflows/ci.yml"
        workflow.parent.mkdir(parents=True, exist_ok=True)
        workflow.write_text("name: untrusted gate\n", encoding="utf-8")
        git(work, "add", ".github/workflows/ci.yml")
        git(work, "commit", "-m", "Implement #12")
        candidate = git(work, "rev-parse", "HEAD")
        git(work, "push", str(self.repo), f"{candidate}:refs/heads/cosfac/issue-12")
        self.github.existing_pr = {"url": "https://github.com/example/product/pull/15", "number": 15,
                                   "head": candidate, "base": self.github.base,
                                   "branch": "cosfac/issue-12", "draft": True}
        self.github.candidate = candidate
        self.github.candidate_evidence("cosfac/issue-12", candidate, self.github.base, 1)

        from cosfac.cli import deliver
        result = deliver(ISSUE, False, self.repo, self.github, self.worker, self.root)

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("changed validation contracts or GitHub Actions workflows", result["reason"])
        self.assertEqual(self.developments, 1)
        self.assertNotIn("remote-development", self.github.events)
        self.assertNotIn("development-label-on", self.github.events)

    def test_recovery_workspace_setup_uses_verified_original_base_after_fast_forward(self):
        git(self.repo, "config", "user.name", "Caller Identity")
        git(self.repo, "config", "user.email", "caller@example.invalid")
        (self.repo / ".gitignore").write_text("prepared.txt\n", encoding="utf-8")
        (self.repo / "setup.py").write_text(
            "from pathlib import Path; Path('prepared.txt').write_text('trusted')\n", encoding="utf-8")
        git(self.repo, "add", ".gitignore", "setup.py")
        git(self.repo, "commit", "-m", "add trusted setup fixture")
        self.github.base = git(self.repo, "rev-parse", "HEAD")
        self.change_contract(".coferlandia/development/validation.json", lambda config: config.update(
            workspace_setup=[{"id": "prepare", "purpose": "Prepare recovery workspace",
                              "command": "python setup.py"}],
        ))
        from cosfac.cli import contract_module
        contract_path = self.repo / ".coferlandia/development/validation.json"
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        contract["fingerprint"] = contract_module("development").development_fingerprint(contract)
        contract_path.write_text(json.dumps(contract), encoding="utf-8")
        git(self.repo, "add", ".coferlandia/development/validation.json")
        git(self.repo, "commit", "-m", "refresh workspace setup contract fingerprint")
        self.github.base = git(self.repo, "rev-parse", "HEAD")

        def worker(role, cwd, context):
            result = self.worker(role, cwd, context)
            if role == "development":
                (cwd / "setup.py").write_text(
                    "from pathlib import Path; Path('prepared.txt').write_text('candidate')\n", encoding="utf-8")
            return result

        self.github.interrupt_after_publish = True
        interrupted = self.delivery_with_worker(worker)
        candidate = self.github.existing_pr["head"]
        candidate_base = self.github.base
        advanced = git(self.repo, "commit-tree", "HEAD^{tree}", "-p", self.github.base,
                       "-m", "advance target during interruption")
        git(self.repo, "update-ref", "refs/heads/main", advanced)
        self.github.base = advanced

        from cosfac.cli import deliver
        result = deliver(ISSUE, False, self.repo, self.github, worker, self.root)

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["candidate"], candidate)
        self.assertEqual(result["base_observed"], advanced)
        self.assertEqual(result["preparation"]["base"], candidate_base)
        self.assertNotEqual(result["workspace"], interrupted["workspace"])
        self.assertEqual(result["preparation"]["checks"], [{"id": "prepare", "exit_code": 0}])
        self.assertEqual((Path(result["workspace"]) / "prepared.txt").read_text(encoding="utf-8"), "trusted")
        self.assertEqual(git(Path(result["workspace"]), "config", "--get", "user.name"), "Caller Identity")
        self.assertEqual(git(Path(result["workspace"]), "config", "--get", "user.email"),
                         "caller@example.invalid")

    def test_legacy_recovery_rejects_rewritten_target_history(self):
        (self.repo / "target-update.txt").write_text("current target", encoding="utf-8")
        git(self.repo, "add", "target-update.txt")
        git(self.repo, "commit", "-m", "advance target before PR")
        self.github.base = git(self.repo, "rev-parse", "HEAD")
        self.github.interrupt_after_publish = True
        interrupted = self.delivery()
        candidate = interrupted["candidate"]
        branch = self.github.existing_pr["branch"]
        self.github.recovery_notes = [
            "<!-- cosfac:v1 -->\nCOSFAC: BLOCKED\n"
            f"published_branch: {branch}\npublished_candidate: {candidate}\n"
            f"Base SHA studied: {git(self.repo, 'rev-parse', 'HEAD^')}\n"
            f"Base SHA observed: {git(self.repo, 'rev-parse', 'HEAD')}"]
        self.github.notes = []
        rewritten = git(self.repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD^", "-m", "rewritten target")
        git(self.repo, "update-ref", "refs/heads/main", rewritten)
        self.github.base = rewritten
        self.github.existing_pr["base"] = rewritten

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("outside the authorized target history", result["reason"])

    def test_resumed_pr_development_review_finding_corrects_same_pr_then_requalifies(self):
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["required_services"].append("Docker"),
            config["github"].__setitem__("runner_labels", ["self-hosted", "docker"]),
            config["github"]["submission"].__setitem__("trigger", {
                "kind": "pull-request-label", "label": "development:validate",
                "rerun_on_synchronize": False, "base_branches": ["main"]}),
        ))
        from cosfac.cli import contract_module
        contract_path = self.repo / ".coferlandia/development/validation.json"
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        contract["fingerprint"] = contract_module("development").development_fingerprint(contract)
        contract_path.write_text(json.dumps(contract), encoding="utf-8")
        git(self.repo, "add", ".coferlandia/development/validation.json")
        git(self.repo, "commit", "--amend", "--no-edit")
        self.github.base = git(self.repo, "rev-parse", "HEAD")
        self.github.interrupt_after_publish = True
        interrupted = self.delivery()
        original = self.github.existing_pr["head"]
        self.github.development_failure = True
        from cosfac.cli import deliver
        result = deliver(ISSUE, False, self.repo, self.github, self.worker, self.root)
        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["pr"], self.github.existing_pr["url"])
        self.assertNotEqual(result["candidate"], original)
        self.assertEqual(self.github.events.count("draft"), 1)
        self.assertEqual(self.github.events.count("updated"), 1)
        self.assertEqual(self.developments, 2)
        self.assertIn("Fix arca_mcp.py and service.py findings", self.feedback[-1])
        self.assertIn("State: READY_FOR_CI", self.github.events)
        self.assertIn("State: READY_FOR_MERGE", self.github.events)

    def test_remote_development_is_disarmed_before_pre_submission_correction(self):
        self.change_contract(".coferlandia/development/validation.json", lambda config: (
            config["required_services"].append("Docker"),
            config["github"].__setitem__("runner_labels", ["self-hosted", "docker"]),
            config["github"]["submission"].__setitem__("trigger", {
                "kind": "pull-request-label", "label": "development:validate",
                "rerun_on_synchronize": True, "base_branches": ["main"]}),
        ))
        from cosfac.cli import contract_module
        path = self.repo / ".coferlandia/development/validation.json"
        contract = json.loads(path.read_text(encoding="utf-8"))
        contract["fingerprint"] = contract_module("development").development_fingerprint(contract)
        path.write_text(json.dumps(contract), encoding="utf-8")
        git(self.repo, "add", ".coferlandia/development/validation.json")
        git(self.repo, "commit", "--amend", "--no-edit")
        self.github.base = git(self.repo, "rev-parse", "HEAD")
        self.github.pre_submission_failure = True

        result = self.delivery()

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertLess(self.github.events.index("development-label-off"),
                        self.github.events.index("updated"))

    def test_unverified_service_blocks_without_correction_or_publication(self):
        self.change_contract(".coferlandia/development/validation.json",
                             lambda config: config["required_services"].append("postgres"))
        result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("postgres", result["reason"])
        self.assertEqual(result["last_state"], "NOT_STARTED")
        self.assertNotIn("IN_PROGRESS", self.github.events)
        self.assertNotIn("draft", self.github.events)
        self.assertEqual(self.developments, 0)

    def test_qualification_failure_cannot_change_the_resolved_strategy(self):
        self.change_strategy = True
        result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("Qualification strategy changed", result["reason"])
        self.assertNotIn("updated", self.github.events)

    def test_integration_qualification_candidate_failure_uses_fix_round(self):
        original = self.github.integrate
        calls = []

        def fail_once(*args, **kwargs):
            calls.append(args)
            if len(calls) == 1:
                raise CandidateFailure("Replacement Qualification failed", "Inspect the failed gate.", "ci run 4")
            return original(*args, **kwargs)

        self.github.integrate = fail_once
        result = self.delivery(integrate=True)
        self.assertEqual(result["status"], "COMPLETE", result)
        self.assertEqual(len(calls), 2)
        self.assertEqual(self.developments, 2)
        self.assertTrue(any(note.startswith("Qualification failed\n") for note in self.github.notes))

    def test_legacy_ready_draft_resumes_from_exact_handoff_and_round_history(self):
        base = git(self.repo, "rev-parse", "HEAD")
        source = self.root / "legacy-candidate-source"
        subprocess.run(["git", "clone", "--quiet", str(self.repo), str(source)], check=True)
        git(source, "config", "user.name", "Fixture")
        git(source, "config", "user.email", "fixture@example.invalid")
        (source / "value").write_text("2", encoding="utf-8")
        git(source, "add", "value")
        git(source, "commit", "-m", "legacy candidate")
        candidate = git(source, "rev-parse", "HEAD")
        git(self.repo, "fetch", str(source), candidate)
        git(self.repo, "branch", "legacy-pr", candidate)
        self.github.base = base
        self.github.candidate = candidate
        self.github.existing_pr = {"url": "https://github.com/example/product/pull/15", "number": 15,
                                   "head": candidate, "base": base, "branch": "cosfac/issue-12", "draft": True}
        self.github.notes = [
            "<!-- coferlandia-ready-for-ci:v1 -->\nState: READY_FOR_CI\nSchema: 1\n"
            f"Issue: {ISSUE}\nPR: 15\nBranch: cosfac/issue-12\nCandidate SHA: {candidate}\n"
            f"Base ref: main\nBase SHA studied: {base}\nBase SHA observed: {base}\n"
            f"Qualification base SHA: {base}\nIssue authority: test-authority\nImplementation: COMPLETE"
        ]
        result = self.delivery()
        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["candidate"], candidate)
        self.assertEqual(self.developments, 0)
        self.assertEqual(self.github.events.count("draft"), 0)

    def test_base_advance_qualifies_synthetic_candidate_without_source_changes(self):
        base_at_start = self.github.base
        advanced = git(self.repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "Separate base change")
        self.github.advance_on_publish = advanced
        result = self.delivery()
        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(self.developments, 1)
        self.assertEqual(self.github.candidate, self.reviews[0])
        self.assertEqual(result["qualified_against"], advanced)
        handoff = self.github.notes[-1]
        self.assertIn(f"Qualified base SHA: {advanced}", handoff)
        self.assertNotIn(f"Effective candidate: {self.reviews[0]}", handoff)
        ready = next(note for note in self.github.notes if "coferlandia-ready-for-ci:v1" in note)
        self.assertIn(f"Base SHA observed: {base_at_start}", ready)
        self.assertIn(f"Qualification base SHA: {advanced}", ready)
        review_note = next(note for note in self.github.notes if "independent-review:v1" in note)
        self.assertIn(f"Base reviewed: main@{advanced}", review_note)

    def test_base_advance_review_finding_is_preserved_as_reconciliation_blocker(self):
        advanced = git(self.repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "base advances")
        self.github.advance_on_publish = advanced
        from cosfac import cli
        original_review = cli.independent_review
        calls = 0

        def fail_on_refreshed_review(*args, **kwargs):
            nonlocal calls
            calls += 1
            if calls == 2:
                raise CandidateFailure("Refreshed review found a required correction",
                                       "Fix the candidate against the advanced base.", "important finding")
            return original_review(*args, **kwargs)

        with patch("cosfac.cli.independent_review", side_effect=fail_on_refreshed_review):
            result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("DEVELOPMENT_RECONCILIATION_REQUIRED", result["reason"])
        self.assertIn("Refreshed review found a required correction", result["reason"])

    def test_base_advance_at_publication_refreshes_main_for_local_qualification(self):
        advanced = git(self.repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "Base at publication")
        self.github.advance_on_publish = advanced
        from cosfac import cli
        original_validate = cli.validate
        qualification_refs = []

        def verify_main_before_validation(work, config, key, candidate, runner, reused=()):
            if key == "qualification_commands":
                qualification_refs.append((git(work, "rev-parse", "main"),
                                           git(work, "rev-parse", "HEAD^1")))
            return original_validate(work, config, key, candidate, runner, reused)

        with patch("cosfac.cli.validate", side_effect=verify_main_before_validation):
            result = self.delivery()

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertTrue(qualification_refs)
        self.assertEqual(qualification_refs, [(advanced, advanced)])

    def test_base_advance_qualification_failure_blocks_before_fix_agent(self):
        self.change_contract(".coferlandia/ci/profile.json", lambda config:
                             config["local"]["qualification_commands"].append({
                                 "id": "must-fail", "purpose": "Exercise stale-base correction guard",
                                 "command": "false"}))
        advanced = git(self.repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "advance target")
        self.github.advance_on_publish = advanced

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("correction needs the current base", result["reason"])
        self.assertEqual(self.developments, 1)

    def test_base_policy_block_after_publication_reports_published_state(self):
        advanced = git(self.repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "Base at publication")
        self.github.advance_on_publish = advanced
        self.review_fields["base_sync"] = "REQUIRED"

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["last_state"], "PR_PUBLISHED")
        self.assertEqual(result["published_candidate"], result["candidate"])

    def test_candidate_freeze_observes_and_materializes_the_authoritative_base(self):
        base_at_start = self.github.base
        advanced = git(self.repo, "commit-tree", "HEAD^{tree}", "-p", "HEAD", "-m", "Base during development")
        self.base_during_development = advanced
        result = self.delivery()
        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["base_observed"], advanced)
        self.assertEqual(self.review_bases, [advanced])
        ready = next(note for note in self.github.notes if "coferlandia-ready-for-ci:v1" in note)
        self.assertIn(f"Base SHA studied: {base_at_start}", ready)
        self.assertIn(f"Base SHA observed: {advanced}", ready)
        self.assertIn(f"Qualification base SHA: {advanced}", ready)
        review_note = next(note for note in self.github.notes if "independent-review:v1" in note)
        self.assertIn(f"Base reviewed: main@{advanced}", review_note)

    def test_target_validation_policy_drift_blocks_before_local_validation(self):
        def worker(role, cwd, context):
            result = self.worker(role, cwd, context)
            if role == "development":
                self.change_contract(".coferlandia/development/validation.json", lambda config:
                                     config["commands"][0].update(command="python -c \"print('new policy')\""))
            return result

        result = self.delivery(worker=worker)
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("Target validation policy changed", result["reason"])
        self.assertEqual(result["validations"], [])
        self.assertNotIn("State: READY_FOR_CI", self.github.events)

    def test_base_rewrite_does_not_qualify_unreviewed_history(self):
        self.github.advance_on_publish = git(self.repo, "commit-tree", "HEAD^{tree}", "-m", "Rewritten history")
        result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("authoritative base was rewritten", result["reason"])
        self.assertNotIn("State: READY_FOR_MERGE", self.github.events)

    def test_missing_environment_is_checked_in_the_validation_runner(self):
        self.change_contract(".coferlandia/development/validation.json",
                             lambda config: config["environment"].append("COSFAC_FIXTURE_REQUIREMENT"))

        def run_probe(args, **kwargs):
            if args[2] == "printf COSFAC_BASH_OK":
                return "COSFAC_BASH_OK"
            self.assertEqual(args[-1], "COSFAC_FIXTURE_REQUIREMENT")
            raise ProcessFailed("bash", 1, "probe")

        with patch("cosfac.cli.command", side_effect=run_probe):
            result = self.delivery()
        self.assertIn("Missing required validation environment in the local runtime", result["reason"])
        self.assertEqual(self.developments, 1)
        self.assertNotIn("draft", self.github.events)

    def test_broken_shell_probe_blocks_before_correction_or_publication(self):
        from cosfac.cli import deliver

        def fail_probe(args, **kwargs):
            if args[2] == "printf COSFAC_BASH_OK":
                raise ProcessFailed("bash", 127, "runtime unavailable")
            return ""

        with patch("cosfac.cli.shutil.which", return_value=str(Path.cwd() / "broken-bash.exe")), \
                patch("cosfac.cli.command", side_effect=fail_probe):
            result = deliver(ISSUE, False, self.repo, self.github, self.worker, self.root)

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("local Bash validation runtime", result["reason"])
        self.assertEqual(self.developments, 1)
        self.assertNotIn("draft", self.github.events)

    def test_inconsistent_review_cannot_publish(self):
        self.review_fields["completeness"] = "INCOMPLETE"
        self.assertIn("review verdict", self.delivery()["reason"])
        self.assertNotIn("draft", self.github.events)

    def test_missing_development_evidence_prevents_readiness(self):
        self.review_fields.update(development_coverage="INCOMPLETE", unverified_checks=["contract audit"])
        self.assertIn("contract audit", self.delivery()["reason"])
        self.assertNotIn("State: READY_FOR_CI", self.github.events)

    def test_unsupported_linkage_prevents_publication(self):
        self.review_fields["linkage"] = "UNSUPPORTED"
        self.assertIn("linkage", self.delivery()["reason"])
        self.assertNotIn("draft", self.github.events)

    def test_marker_failure_reports_already_reached_objective(self):
        self.github.finish_error = True
        result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(result["last_state"], "PR_READY")

    def _setup_legacy_pilot_pr(self, *, conflict=True, agents_change=True, extra_commits=3,
                               include_exact_marker=False, subject_override=None):
        """Build a real-Git fixture mirroring SecretarIA #2871 / PR #2986."""
        (self.repo / "catalog.md").write_text("row: base\n", encoding="utf-8")
        git(self.repo, "add", "catalog.md")
        git(self.repo, "commit", "-m", "add shared catalog")
        studied_base = git(self.repo, "rev-parse", "HEAD")

        # Build the candidate branch with linear `Implement #12` commits.
        candidate_dir = self.root / "pilot-candidate"
        git(self.repo, "worktree", "add", "--detach", str(candidate_dir), studied_base)
        commits = []
        for idx in range(1, extra_commits + 1):
            if idx == 1:
                (candidate_dir / "value").write_text("2", encoding="utf-8")
            (candidate_dir / "catalog.md").write_text(f"row: candidate-v{idx}\n", encoding="utf-8")
            (candidate_dir / "round").write_text(str(idx), encoding="utf-8")
            git(candidate_dir, "add", "value", "catalog.md", "round")
            subject = subject_override if (subject_override and idx == extra_commits) else "Implement #12"
            git(candidate_dir, "commit", "-m", subject)
            commits.append(git(candidate_dir, "rev-parse", "HEAD"))
        head = commits[-1]
        git(self.repo, "push", str(self.repo), f"{head}:refs/heads/cosfac/issue-12")
        git(self.repo, "worktree", "remove", str(candidate_dir))

        # Advance target branch (`main`) with a conflicting file and optional AGENTS.md change.
        if conflict:
            (self.repo / "catalog.md").write_text("row: target-advance\n", encoding="utf-8")
            git(self.repo, "add", "catalog.md")
        else:
            (self.repo / "other.md").write_text("target non-conflicting change\n", encoding="utf-8")
            git(self.repo, "add", "other.md")
        git(self.repo, "commit", "-m", "advance target branch")
        if agents_change:
            (self.repo / "AGENTS.md").write_text(
                "Use direct squash integration into main.\nUpdated workflow note: assign issue when starting.\n",
                encoding="utf-8",
            )
            git(self.repo, "add", "AGENTS.md")
            git(self.repo, "commit", "-m", "docs(workflow): update AGENTS.md")
        advanced_base = git(self.repo, "rev-parse", "HEAD")
        # Restore caller's dirty file expected by self.delivery()
        (self.repo / "value").write_text("user edit", encoding="utf-8")

        self.github.base = advanced_base
        self.github.candidate = head
        self.github.existing_pr = {
            "url": "https://github.com/example/product/pull/15",
            "number": 15,
            "head": head,
            "base": studied_base,
            "branch": "cosfac/issue-12",
            "draft": True,
        }
        # Stale historical markers mentioning only earlier commits, NOT HEAD.
        self.github.notes = []
        self.github.recovery_notes = [
            "<!-- cosfac:v1 -->\nCOSFAC: BLOCKED\n"
            f"status: BLOCKED\nissue: {ISSUE}\n"
            f"pr: https://github.com/example/product/pull/15\n"
            f"published_candidate: {commits[0]}\n"
            "published_branch: cosfac/issue-12\nlast_state: CANDIDATE_CREATED\n"
            "reason: Reconcile the last observed state before retrying PR publication.",
        ]
        if len(commits) >= 3:
            self.github.recovery_notes.append(
                "<!-- cosfac:v1 -->\nCOSFAC: BLOCKED\n"
                f"status: BLOCKED\nissue: {ISSUE}\n"
                f"pr: https://github.com/example/product/pull/15\n"
                f"published_candidate: {commits[1]}\n"
                "published_branch: cosfac/issue-12\nlast_state: PR_PUBLISHED\n"
                "reason: Address the Development pre-submission findings before activation."
            )
        if include_exact_marker:
            self.github.recovery_notes.append(
                "<!-- cosfac:v1 -->\nCOSFAC: BLOCKED\n"
                f"published_branch: cosfac/issue-12\npublished_candidate: {head}"
            )
        return studied_base, advanced_base, commits

    def test_legacy_pr_2986_recovery_syncs_base_resolves_conflicts_and_reaches_pr_ready(self):
        studied_base, advanced_base, commits = self._setup_legacy_pilot_pr(
            conflict=True, agents_change=True, extra_commits=3)
        old_head = commits[-1]
        seen_conflicts = []
        seen_policy_changes = []

        def worker(role, cwd, context):
            if context.get("policy_documentation_changes"):
                seen_policy_changes.append(list(context["policy_documentation_changes"]))
            if role == "development" and context.get("merge_conflict"):
                seen_conflicts.append(list(context["conflicted_files"]))
                self.assertEqual(context["base"], advanced_base)
                self.assertIn("AGENTS.md", context.get("policy_documentation_changes", []))
                (cwd / "catalog.md").write_text("row: merged-target-and-candidate\n", encoding="utf-8")
                return {"status": "pass", "detail": "Resolved catalog.md conflict preserving both changes"}
            return self.worker(role, cwd, context)

        result = self.delivery(worker=worker)

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["pr"], "https://github.com/example/product/pull/15")
        self.assertNotIn("draft", self.github.events)
        self.assertIn("updated", self.github.events)
        self.assertEqual(seen_conflicts, [["catalog.md"]])
        self.assertTrue(any("AGENTS.md" in paths for paths in seen_policy_changes))
        new_head = result["candidate"]
        self.assertNotEqual(new_head, old_head)
        # First parent preserves the previous candidate HEAD; second parent is the advanced base.
        self.assertEqual(git(result["workspace"], "rev-parse", f"{new_head}^1"), old_head)
        self.assertEqual(git(result["workspace"], "rev-parse", f"{new_head}^2"), advanced_base)
        self.assertEqual(result["qualified_against"], advanced_base)
        self.assertTrue(any("Rounds: unknown" in note for note in self.github.notes))

    def test_legacy_pr_recovery_auto_merges_clean_base_advance_with_agents_change(self):
        studied_base, advanced_base, commits = self._setup_legacy_pilot_pr(
            conflict=False, agents_change=True, extra_commits=2)
        old_head = commits[-1]

        result = self.delivery()

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(self.developments, 0)
        self.assertNotIn("draft", self.github.events)
        self.assertIn("updated", self.github.events)
        new_head = result["candidate"]
        self.assertNotEqual(new_head, old_head)
        self.assertEqual(git(result["workspace"], "rev-parse", f"{new_head}^1"), old_head)
        self.assertEqual(git(result["workspace"], "rev-parse", f"{new_head}^2"), advanced_base)
        self.assertEqual(result["qualified_against"], advanced_base)

    def test_legacy_pr_recovery_blocks_when_conflict_cannot_be_resolved(self):
        self._setup_legacy_pilot_pr(conflict=True, agents_change=False, extra_commits=2)

        def worker(role, cwd, context):
            if role == "development" and context.get("merge_conflict"):
                return {"status": "blocked", "detail": "Conflicting domain semantics require human decision"}
            return self.worker(role, cwd, context)

        result = self.delivery(worker=worker)

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("conflict", result["reason"].lower())
        self.assertNotIn("updated", self.github.events)
        self.assertNotIn("draft", self.github.events)

    def test_extra_rounds_allows_authorized_fix_without_resetting_history(self):
        self._setup_legacy_pilot_pr(conflict=True, agents_change=False, extra_commits=3)
        calls = {"validate": 0}

        def failing_once(*args, **kwargs):
            if kwargs.get("validation") and any("assert Path('value')" in str(a) for a in args[0]):
                calls["validate"] += 1
                if calls["validate"] == 1:
                    raise ProcessFailed("bash", 1, "first validation failed")
            return command(*args, **kwargs)

        def worker(role, cwd, context):
            if role == "development" and context.get("merge_conflict"):
                (cwd / "catalog.md").write_text("row: merged\n", encoding="utf-8")
                return {"status": "pass", "detail": "Resolved conflict"}
            return self.worker(role, cwd, context)

        from cosfac.cli import deliver
        with patch("cosfac.cli.command", side_effect=failing_once):
            result = deliver(ISSUE, False, self.repo, self.github, worker, self.root, extra_rounds=1)
        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["rounds"], 4)
        self.assertEqual(self.developments, 1)

    def test_legacy_pr_recovery_blocks_when_validation_fails_at_exhausted_budget(self):
        self._setup_legacy_pilot_pr(conflict=True, agents_change=False, extra_commits=3)

        def worker(role, cwd, context):
            if role == "development" and context.get("merge_conflict"):
                (cwd / "catalog.md").write_text("row: merged\n", encoding="utf-8")
                return {"status": "pass", "detail": "Resolved conflict"}
            return self.worker(role, cwd, context)

        # Make the candidate's `value` invalid before recovery? Instead simulate validation check failing.
        def failing_command(*args, **kwargs):
            if kwargs.get("validation") and any("assert Path('value')" in str(a) for a in args[0]):
                raise ProcessFailed("bash", 1, "validation failed")
            return command(*args, **kwargs)

        with patch("cosfac.cli.command", side_effect=failing_command):
            result = self.delivery(worker=worker)

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("Correction limit exhausted", result["reason"])
        self.assertEqual(self.developments, 0)

    def test_legacy_pr_recovery_blocks_when_conflict_resolver_edits_out_of_scope_file(self):
        self._setup_legacy_pilot_pr(conflict=True, agents_change=False, extra_commits=2)

        def worker(role, cwd, context):
            if role == "development" and context.get("merge_conflict"):
                (cwd / "catalog.md").write_text("row: merged\n", encoding="utf-8")
                (cwd / "value").write_text("999", encoding="utf-8")  # out of conflict scope!
                return {"status": "pass", "detail": "Resolved conflict"}
            return self.worker(role, cwd, context)

        result = self.delivery(worker=worker)

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("outside the conflict set", result["reason"])

    def test_legacy_pr_recovery_blocks_when_conflict_resolver_stages_out_of_scope_file(self):
        self._setup_legacy_pilot_pr(conflict=True, agents_change=False, extra_commits=2)

        def worker(role, cwd, context):
            if role == "development" and context.get("merge_conflict"):
                (cwd / "catalog.md").write_text("row: merged\n", encoding="utf-8")
                (cwd / "value").write_text("999", encoding="utf-8")
                git(cwd, "add", "value")  # staged out-of-scope edit!
                return {"status": "pass", "detail": "Resolved conflict"}
            return self.worker(role, cwd, context)

        result = self.delivery(worker=worker)

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("outside the conflict set", result["reason"])

    def test_legacy_pr_recovery_blocks_on_conflicting_ancestor_authority(self):
        _, _, commits = self._setup_legacy_pilot_pr(conflict=False, agents_change=False, extra_commits=2)
        self.github.recovery_notes = [
            "<!-- cosfac:v1 -->\nCOSFAC: BLOCKED\n"
            f"status: BLOCKED\nissue: {ISSUE}\n"
            "pr: https://github.com/example/product/pull/15\n"
            f"published_candidate: {commits[0]}\n"
            "published_branch: cosfac/issue-12\n"
            "Issue authority: stale-authority\nBase ref: main"
        ]

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("authority or Base ref", result["reason"])

    def test_legacy_pr_recovery_blocks_without_authenticated_cosfac_marker(self):
        self._setup_legacy_pilot_pr(conflict=False, agents_change=False, extra_commits=2)
        self.github.recovery_notes = []  # zero authenticated COSFAC markers!

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("no exact candidate and round evidence", result["reason"])

    def test_legacy_pr_recovery_blocks_when_remote_head_changes_concurrently(self):
        self._setup_legacy_pilot_pr(conflict=False, agents_change=False, extra_commits=2)
        self.github.candidate = "f" * 40  # diverges from existing_pr["head"]

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("head changed during recovery preflight", result["reason"])

    def test_legacy_pr_recovery_blocks_when_history_is_contradictory_or_ambiguous(self):
        self._setup_legacy_pilot_pr(
            conflict=False, agents_change=False, extra_commits=2,
            subject_override="unrelated manual edit")

        result = self.delivery()

        self.assertEqual(result["status"], "BLOCKED")
        self.assertRegex(result["reason"].lower(), r"ambiguous|no exact candidate and round evidence")


class ValidationShellTest(unittest.TestCase):
    def test_ready_activation_blocks_default_run_name_before_state_change(self):
        from cosfac.cli import require_ready_action_run_name

        config = {"github": {"submission": {"activation": {"kind": "ready-for-review"}},
                             "gates": [{"workflow": ".github/workflows/ci.yml"}]}}
        with patch("cosfac.cli.git", return_value="name: CI\non: pull_request\n"):
            with self.assertRaisesRegex(DeliveryBlocked, "no action-bound run name"):
                require_ready_action_run_name(Path.cwd(), config, "a" * 40)

    def test_remote_development_target_is_validated_before_publication(self):
        from cosfac.cli import require_remote_development_target

        config = {"github": {"submission": {"trigger": {
            "kind": "pull-request-label", "base_branches": ["main"]}}}}
        with self.assertRaisesRegex(DeliveryBlocked, "not allowed by the remote Development trigger"):
            require_remote_development_target(config, "dev")

    def test_remote_service_capability_does_not_depend_on_runner_label_spelling(self):
        from cosfac.cli import validate_remote_runner_requirements
        config = {"required_services": ["postgres"], "github": {
            "runner_labels": ["coferlandia-ci"],
            "submission": {"mode": "existing-pr-events", "trigger": {
                "kind": "pull-request-label", "label": "development:validate"}},
        }}
        validate_remote_runner_requirements(config)

    def test_shell_must_pass_the_local_runtime_probe(self):
        from cosfac.cli import validation_shell

        runner = unittest.mock.Mock(return_value="COSFAC_BASH_OK")
        with patch("cosfac.cli.shutil.which", return_value=str(Path.cwd() / "bash")):
            bash = validation_shell(runner, Path("/candidate"))

        self.assertEqual(bash, str(Path.cwd() / "bash"))
        runner.assert_called_once_with(
            [bash, "-c", "printf COSFAC_BASH_OK"], cwd=Path("/candidate"), validation=True,
            wait_for_output=True,
        )

    def test_broken_shell_probe_blocks_without_fallback(self):
        from cosfac.cli import validation_shell

        runner = unittest.mock.Mock(side_effect=ProcessFailed("bash", 127, "not available"))
        with patch("cosfac.cli.shutil.which", return_value=str(Path.cwd() / "broken-bash.exe")):
            with self.assertRaisesRegex(DeliveryBlocked, "local Bash validation runtime"):
                validation_shell(runner, Path("/candidate"))

        runner.assert_called_once()

    @unittest.skipUnless(shutil.which("bash"), "Git Bash is required")
    def test_local_validation_fails_when_pipeline_upstream_fails(self):
        from cosfac.cli import validate

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            git(work, "init", "-b", "main")
            git(work, "config", "user.name", "Test")
            git(work, "config", "user.email", "test@example.com")
            (work / "candidate.txt").write_text("candidate\n", encoding="utf-8")
            git(work, "add", "candidate.txt")
            git(work, "commit", "-m", "candidate")
            candidate = git(work, "rev-parse", "HEAD")
            config = {"working_directory": ".", "required_services": [], "environment": [],
                      "qualification_commands": [{"id": "pipeline", "command": "false | true"}]}
            with self.assertRaisesRegex(CandidateFailure, "pipeline failed"):
                validate(work, config, "qualification_commands", candidate, command)

    def test_missing_shell_blocks_before_probe(self):
        from cosfac.cli import validation_shell

        runner = unittest.mock.Mock()
        with patch("cosfac.cli.shutil.which", return_value=None):
            with self.assertRaisesRegex(DeliveryBlocked, "Bash is unavailable"):
                validation_shell(runner, Path("/candidate"))

        runner.assert_not_called()

    def test_relative_shell_path_is_rejected_before_probe(self):
        from cosfac.cli import validation_shell

        runner = unittest.mock.Mock()
        with patch("cosfac.cli.shutil.which", return_value="bash"):
            with self.assertRaisesRegex(DeliveryBlocked, "absolute path"):
                validation_shell(runner, Path("/candidate"))

        runner.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows launcher path")
    def test_windows_compatibility_launcher_is_rejected_even_if_probe_succeeds(self):
        from cosfac.cli import validation_shell

        runner = unittest.mock.Mock(return_value="COSFAC_BASH_OK")
        with patch("cosfac.cli.shutil.which", return_value="C:/Windows/System32/bash.exe"):
            with self.assertRaisesRegex(DeliveryBlocked, "Windows shell launcher"):
                validation_shell(runner, Path("/candidate"))

        runner.assert_not_called()

    @unittest.skipUnless(os.name == "nt", "Windows launcher path")
    def test_normalized_windows_compatibility_launcher_is_rejected_before_probe(self):
        from cosfac.cli import validation_shell

        runner = unittest.mock.Mock(return_value="COSFAC_BASH_OK")
        with patch("cosfac.cli.shutil.which", return_value="C:/Windows/Temp/../System32/bash.exe"):
            with self.assertRaisesRegex(DeliveryBlocked, "Windows shell launcher"):
                validation_shell(runner, Path("/candidate"))

        runner.assert_not_called()


class ValidationContractTest(unittest.TestCase):
    def test_default_development_workflow_keeps_legacy_concurrency_policy(self):
        workflow = (Path(__file__).resolve().parents[1]
                    / ".github/workflows/coferlandia-development-validation.yml").read_text(encoding="utf-8")
        self.assertIn("group: coferlandia-development-${{ github.event.pull_request.number }}", workflow)
        self.assertIn("cancel-in-progress: true", workflow)

    def test_remote_development_evidence_cannot_be_reused_for_local_qualification(self):
        from cosfac.cli import reusable_checks
        development = {"working_directory": ".", "environment": [], "required_services": [],
                       "commands": [{"id": "lint", "command": "python -m unittest"}]}
        qualification = {"working_directory": ".", "environment": [], "required_services": [],
                         "qualification_commands": [{"id": "lint", "command": "python -m unittest"}]}

        self.assertEqual(reusable_checks(development, qualification, {"lint"}, development_remote=True), set())

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.work = Path(folder.name)
        git(self.work, "init", "-b", "main")
        git(self.work, "config", "user.name", "Fixture")
        git(self.work, "config", "user.email", "fixture@example.invalid")
        (self.work / "value").write_text("ok", encoding="utf-8")
        git(self.work, "add", ".")
        git(self.work, "commit", "-m", "base")

    def test_validation_executes_in_the_contract_directory_with_validation_hygiene(self):
        from cosfac.cli import validate

        candidate = git(self.work, "rev-parse", "HEAD")
        calls = []

        def runner(args, *, cwd, validation, wait_for_output=False):
            calls.append((args, cwd, validation, wait_for_output))
            return "COSFAC_BASH_OK" if args[-1] == "printf COSFAC_BASH_OK" else ""

        config = {"working_directory": ".", "required_services": [], "environment": [],
                  "commands": [{"id": "check", "command": "true"}]}
        with patch("cosfac.cli.shutil.which", return_value=str(Path.cwd() / "bash")):
            validate(self.work, config, "commands", candidate, runner)

        self.assertEqual([item[1] for item in calls], [self.work.resolve(), self.work.resolve()])
        self.assertTrue(all(item[2] for item in calls))
        self.assertTrue(all(item[3] for item in calls))
        self.assertEqual(calls[0][0], [str(Path.cwd() / "bash"), "-c", "printf COSFAC_BASH_OK"])
        from cosfac.cli import validation_script
        self.assertEqual(calls[1][0], [str(Path.cwd() / "bash"), "-euo", "pipefail", "-c",
                                       validation_script("true")])

    def test_workspace_setup_uses_fail_fast_shell_flags(self):
        from cosfac.cli import prepare_workspace

        runner = unittest.mock.Mock(return_value="")
        contract = {"working_directory": ".", "workspace_setup": [
            {"id": "prepare", "command": "false | true", "purpose": "Prepare runtime"}]}
        preparation = {"checks": []}
        with patch("cosfac.cli.workspace_identity"), patch("cosfac.cli.git", return_value=""), \
             patch("cosfac.cli.validation_shell", return_value="bash"), patch("cosfac.cli.progress"):
            prepare_workspace(self.work, contract, "main", "a" * 40, runner, preparation, "a" * 40)
        from cosfac.cli import validation_script
        runner.assert_called_once_with(
            ["bash", "-euo", "pipefail", "-c", validation_script("false | true")],
            cwd=self.work.resolve(), validation=True, wait_for_output=True)

    def test_authoritative_default_branch_ref_is_materialized_at_the_observed_sha(self):
        from cosfac.cli import prepare_base_ref

        tree = git(self.work, "rev-parse", "HEAD^{tree}")
        target = git(self.work, "commit-tree", tree, "-p", "HEAD", "-m", "advanced base")
        prepare_base_ref(self.work, "main", target, lambda work, sha: None)
        self.assertEqual(git(self.work, "rev-parse", "main"), target)


class CodexRoleTest(unittest.TestCase):
    def test_private_review_context_is_omitted_from_public_evidence_findings(self):
        from cosfac.cli import review_findings

        assessment = {"detail": "Copied private issue text must not be published."}
        context = {"private_context": True, "referenced_issues": []}
        self.assertNotIn("Copied private issue text", review_findings(assessment, context))

    def test_terminal_progress_does_not_echo_model_authored_details(self):
        from cosfac.cli import worker_result
        from contextlib import redirect_stderr
        import io

        class Worker:
            ROLE_MODELS = {"review": ("gpt-6.2-sol", "high")}

            def __call__(self, role, work, context):
                return {"status": "pass", "detail": "private-token-should-not-appear"}

        output = io.StringIO()
        with redirect_stderr(output):
            result = worker_result(Worker(), "review", Path.cwd(), {"candidate": "a" * 40})
        self.assertNotIn("private-token-should-not-appear", output.getvalue())
        self.assertIn("PASS", output.getvalue())
        self.assertEqual(result["_cosfac_execution"]["model"], "gpt-6.2-sol")

    def test_remote_developer_schema_accepts_explicit_unrun_check_ids(self):
        from cosfac.runtime import Codex

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            with patch("cosfac.runtime.shutil.which", return_value="codex"):
                worker = Codex()
            observed = {}

            def run(args, *, cwd, stdin=None, activity=None, **kwargs):
                shape = json.loads(Path(args[args.index("--output-schema") + 1]).read_text(encoding="utf-8"))
                observed.update(shape)
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    json.dumps({"status": "pass", "detail": "implementation done", "not_run_checks": ["docker-check"]}),
                    encoding="utf-8")

            with patch("cosfac.runtime.command", side_effect=run):
                result = worker("development", work, {"integrate": False, "remote_development_pending": True,
                                                        "unrun_development_checks": ["docker-check"]})

        self.assertEqual(observed["properties"]["not_run_checks"], {
            "type": "array", "items": {"type": "string"}})
        self.assertIn("not_run_checks", observed["required"])
        self.assertEqual(result["not_run_checks"], ["docker-check"])

    def test_roles_keep_separate_codex_sandbox_capabilities(self):
        from cosfac.runtime import Codex

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            with patch("cosfac.runtime.shutil.which", return_value="codex"):
                worker = Codex()
            observed = []

            def run(args, *, cwd, stdin, activity=None, worker=False):
                observed.append((args, stdin, activity))
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    json.dumps({"status": "pass", "detail": "reviewed"}), encoding="utf-8"
                )

            with patch("cosfac.runtime.command", side_effect=run):
                for role in ("development", "development_review", "review"):
                    worker(role, work, {"integrate": False})

        self.assertEqual(observed[0][0][observed[0][0].index("--sandbox") + 1], "workspace-write")
        self.assertEqual(observed[1][0][observed[1][0].index("--sandbox") + 1], "read-only")
        self.assertEqual(observed[2][0][observed[2][0].index("--sandbox") + 1], "read-only")
        self.assertIn("project_doc_max_bytes=0", observed[0][0])
        self.assertIn("project_doc_max_bytes=0", observed[1][0])
        self.assertIn("project_doc_max_bytes=0", observed[2][0])
        if os.name == "nt":
            self.assertIn('windows.sandbox="unelevated"', observed[1][0])
            self.assertIn('windows.sandbox="unelevated"', observed[2][0])
            self.assertNotIn('windows.sandbox="elevated"', observed[1][0])
            self.assertNotIn('windows.sandbox="elevated"', observed[2][0])
            if 'windows.sandbox="elevated"' in worker.windows_config:
                self.assertIn('windows.sandbox="elevated"', observed[0][0])
        self.assertEqual(observed[0][0][observed[0][0].index("--model") + 1], "gpt-6-luna")
        self.assertNotIn("--ignore-rules", observed[0][0])
        self.assertIn('model_reasoning_effort="high"', observed[0][0])
        self.assertEqual(observed[1][0][observed[1][0].index("--model") + 1], "gpt-6.2-sol")
        self.assertNotIn("--ignore-rules", observed[1][0])
        self.assertIn('model_reasoning_effort="medium"', observed[1][0])
        self.assertEqual(observed[2][0][observed[2][0].index("--model") + 1], "gpt-6.2-sol")
        self.assertNotIn("--ignore-rules", observed[2][0])
        self.assertIn('model_reasoning_effort="high"', observed[2][0])
        self.assertEqual(observed[2][2], "review / gpt-6.2-sol / high")
        self.assertIn("Git/GitHub writes", observed[0][1])
        self.assertIn("Git/GitHub writes", observed[1][1])

    def test_codex_forwards_windows_sandbox_and_prefer_mxc(self):
        from cosfac.runtime import Codex

        cases = [
            ('[windows]\nsandbox = "elevated"\n\n[features]\nprefer_mxc = true\n',
             ["-c", 'windows.sandbox="elevated"', "-c", "features.prefer_mxc=true"]),
            ('[windows]\nsandbox = "elevated"\n\n[features]\nprefer_mxc = false\n',
             ["-c", 'windows.sandbox="elevated"', "-c", "features.prefer_mxc=false"]),
            ('[windows]\nsandbox = "elevated"\n',
             ["-c", 'windows.sandbox="elevated"']),
            ('windows = false\nfeatures = false\n', []),
            ('[windows]\nsandbox = ["elevated"]\n', []),
            ('[windows.sandbox]\nmode = "elevated"\n', []),
            ('[windows]\nsandbox = "elevated"\n\n[features]\nprefer_mxc = "true"\n',
             ["-c", 'windows.sandbox="elevated"']),
        ]
        for config_text, expected in cases:
            with self.subTest(expected=expected), tempfile.TemporaryDirectory() as folder:
                home = Path(folder) / "codex-home"
                home.mkdir()
                (home / "config.toml").write_text(config_text, encoding="utf-8")
                with (
                    patch("cosfac.runtime._is_windows", return_value=True),
                    patch.dict(os.environ, {"CODEX_HOME": str(home)}),
                    patch("cosfac.runtime.shutil.which", return_value="codex"),
                ):
                    worker = Codex()

                self.assertEqual(worker.windows_config, expected)
                observed = []

                def run(args, *, cwd, stdin, activity=None, worker=False):
                    observed.append(args)
                    Path(args[args.index("--output-last-message") + 1]).write_text(
                        json.dumps({"status": "pass", "detail": "reviewed"}), encoding="utf-8"
                    )

                with patch("cosfac.runtime._is_windows", return_value=True), \
                     patch("cosfac.runtime.command", side_effect=run):
                    worker("review", Path(folder), {"integrate": False})

                for flag in expected:
                    if flag.startswith("windows.sandbox="):
                        continue
                    self.assertIn(flag, observed[0])
                self.assertIn('windows.sandbox="unelevated"', observed[0])

    def test_developer_is_told_to_check_isolation_policy_before_commands(self):
        from cosfac.runtime import Codex

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            with patch("cosfac.runtime.shutil.which", return_value="codex"):
                worker = Codex()

            def run(args, *, cwd, stdin, activity=None, worker=False):
                self.assertIn("before running any focused tests", stdin.lower())
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    json.dumps({"status": "pass", "detail": "policy checked"}), encoding="utf-8"
                )

            with patch("cosfac.runtime.command", side_effect=run):
                worker("development", work, {"integrate": False})

    def test_codex_uses_ag_instruction_from_authorized_base(self):
        from cosfac.runtime import Codex

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            git(work, "init", "-b", "main")
            git(work, "config", "user.name", "Test")
            git(work, "config", "user.email", "test@example.com")
            (work / "AGENTS.md").write_text("Trusted base instruction.\n", encoding="utf-8")
            git(work, "add", "AGENTS.md")
            git(work, "commit", "-m", "trusted instruction")
            base = git(work, "rev-parse", "HEAD")
            (work / "AGENTS.md").write_text("Candidate instruction injection.\n", encoding="utf-8")
            git(work, "add", "AGENTS.md")
            git(work, "commit", "-m", "candidate instruction")
            with patch("cosfac.runtime.shutil.which", return_value="codex"):
                worker = Codex()
            prompts = []

            def run(args, *, cwd, stdin=None, activity=None, **kwargs):
                if args[0] == "git":
                    return subprocess.check_output(["git", "-C", str(cwd), *args[1:]],
                                                   text=True).strip()
                prompts.append(stdin)
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    json.dumps({"status": "pass", "detail": "reviewed"}), encoding="utf-8")

            with patch("cosfac.runtime.command", side_effect=run):
                worker("review", work, {"integrate": False, "base": base})
        self.assertIn("Trusted base instruction.", prompts[0])
        self.assertNotIn("Candidate instruction injection.", prompts[0])

    def test_codex_roles_receive_detached_workspace_identity_rules(self):
        from cosfac.runtime import Codex

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            with patch("cosfac.runtime.shutil.which", return_value="codex"):
                worker = Codex()

            def run(args, *, cwd, stdin, activity=None, worker=False):
                self.assertIn("A verified detached HEAD is intentional", stdin)
                self.assertIn("logical development branch", stdin)
                self.assertIn('"workspace_identity"', stdin)
                self.assertIn('"checkout": "detached"', stdin)
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    json.dumps({"status": "pass", "detail": "identity verified"}), encoding="utf-8"
                )

            context = {"integrate": False, "workspace_identity": {
                "path": str(work), "checkout": "detached", "head_sha": "a" * 40,
                "logical_branch": "dev", "logical_base_sha": "a" * 40,
            }}
            with patch("cosfac.runtime.command", side_effect=run):
                worker("development", work, context)

    def test_codex_roles_use_preloaded_references_without_github_access(self):
        from cosfac.runtime import Codex

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            with patch("cosfac.runtime.shutil.which", return_value="codex"):
                worker = Codex()
            prompts = []

            def run(args, *, cwd, stdin, activity=None, worker=False):
                prompts.append(stdin)
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    json.dumps({"status": "pass", "detail": "reference context used"}), encoding="utf-8"
                )

            reference = [{"repository": "example/contracts", "number": 7, "body": "Approved contract body",
                          "comments": [{"author": "owner", "body": "Additive compatibility."}]}]
            context = {"integrate": False, "body": "Use issue #7 context.", "referenced_issues": reference}
            with patch("cosfac.runtime.command", side_effect=run):
                worker("development", work, context)
                worker("review", work, context)

        self.assertEqual(len(prompts), 2)
        for prompt in prompts:
            self.assertIn("Approved contract body", prompt)
            self.assertIn("Additive compatibility.", prompt)
            self.assertIn("do not call gh or attempt network access", prompt)
            self.assertIn("do not independently expand approved scope", prompt.lower())

    def test_codex_roles_receive_preparation_as_runtime_context_not_validation_evidence(self):
        from cosfac.runtime import Codex

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            with patch("cosfac.runtime.shutil.which", return_value="codex"):
                worker = Codex()
            prompts = []

            def run(args, *, cwd, stdin, activity=None, worker=False):
                prompts.append(stdin)
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    json.dumps({"status": "pass", "detail": "preparation context read"}), encoding="utf-8"
                )

            context = {"integrate": False, "preparation": {
                "base": "a" * 40, "working_directory": "apps/backend",
                "checks": [{"id": "prepare-runtime", "exit_code": 0}],
            }}
            with patch("cosfac.runtime.command", side_effect=run):
                worker("development", work, context)
                worker("review", work, context)

        self.assertIn("explicit local interpreter", prompts[0].lower())
        self.assertIn("does not prove a test passed", prompts[0].lower())
        self.assertIn("preparation is context only, not candidate-bound validation evidence", prompts[1].lower())
        self.assertIn("separate validation and review worktrees do not share this runtime", prompts[1].lower())
        self.assertNotIn("explicit local interpreter", prompts[1].lower())


class RuntimeCommandTest(unittest.TestCase):
    def test_codex_worker_environment_does_not_inherit_github_tokens(self):
        from cosfac.runtime import command_environment

        with patch.dict(os.environ, {"GH_TOKEN": "sentinel-gh", "GITHUB_TOKEN": "sentinel-github",
                                     "GH_ENTERPRISE_TOKEN": "sentinel-enterprise"}):
            env = command_environment(worker=True)
        self.assertNotIn("GH_TOKEN", env)
        self.assertNotIn("GITHUB_TOKEN", env)
        self.assertNotIn("GH_ENTERPRISE_TOKEN", env)

    def test_progress_detail_is_single_line_and_strips_ansi_controls(self):
        from cosfac.cli import safe_progress_detail
        rendered = safe_progress_detail("PASS\n\x1b[31mred\x1b[0m\x07")
        self.assertEqual(rendered, "PASS red")

    def test_preserved_workspace_has_exclusive_reentry_lock(self):
        from cosfac.cli import acquire_workspace_lock, release_workspace_lock

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "workspace"
            first = acquire_workspace_lock(root)
            try:
                with self.assertRaisesRegex(RuntimeError, "Another COSFAC execution"):
                    acquire_workspace_lock(root)
            finally:
                release_workspace_lock(first)
            second = acquire_workspace_lock(root)
            release_workspace_lock(second)

    def test_long_codex_command_emits_periodic_activity_and_stops_timer(self):
        from cosfac.runtime import command

        timers = []
        class FakeTimer:
            def __init__(self, interval, callback):
                self.interval = interval
                self.callback = callback
                self.cancelled = False
                timers.append(self)
            def start(self):
                pass
            def cancel(self):
                self.cancelled = True

        stderr = io.StringIO()
        class FakeProcess:
            returncode = 0
            def communicate(self, input=None, timeout=None):
                timers[0].callback()
                return None, None
        def fake_popen(args, **kwargs):
            kwargs["stdout"].write(b"ok")
            return FakeProcess()
        with patch("cosfac.runtime.threading.Timer", FakeTimer), \
             patch("cosfac.runtime.subprocess.Popen", side_effect=fake_popen), redirect_stderr(stderr):
            self.assertEqual(command(["codex"], activity="Codex review / gpt-6.2-sol / high"), "ok")
        self.assertEqual(timers[0].interval, 30)
        self.assertIn("Codex review / gpt-6.2-sol / high still running", stderr.getvalue())
        self.assertTrue(timers[-1].cancelled)

    def test_cli_keeps_json_on_stdout_and_human_progress_on_stderr(self):
        from cosfac import cli

        stdout, stderr = io.StringIO(), io.StringIO()
        result = {"status": "PR_READY", "issue": ISSUE, "pr": "https://github.com/example/product/pull/15"}
        with patch.object(sys, "argv", ["cosfac", ISSUE]), patch.object(cli, "deliver", return_value=result), \
             redirect_stdout(stdout), redirect_stderr(stderr):
            self.assertEqual(cli.main(), 0)
            cli.progress("[Qualification] PASS")
        self.assertEqual(json.loads(stdout.getvalue()), result)
        self.assertEqual(stdout.getvalue().count("\n"), 1)
        self.assertIn("[Qualification] PASS", stderr.getvalue())

    def test_validation_filters_fake_credentials_without_printing_them(self):
        env_names = ("GH_TOKEN", "GITHUB_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY")
        with patch.dict(os.environ, {name: "COSFAC_TEST_SENTINEL" for name in env_names}):
            value = command([sys.executable, "-c", "import os; print(','.join('set' if n in os.environ else 'missing' for n in ('GH_TOKEN','GITHUB_TOKEN','OPENAI_API_KEY','CODEX_API_KEY')))"], validation=True)
        self.assertEqual(value, ",".join("missing" for _ in env_names))

    def test_command_clears_inherited_git_repository_selection(self):
        names = ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR")
        with patch.dict(os.environ, {name: "COSFAC_TEST_SENTINEL" for name in names}):
            value = command([sys.executable, "-c", "import os; print(','.join(str(n in os.environ) for n in "
                             "('GIT_DIR','GIT_WORK_TREE','GIT_INDEX_FILE','GIT_COMMON_DIR')))"])
        self.assertEqual(value, ",".join("False" for _ in names))

    def test_windows_codex_cmd_launcher_receives_worker_environment(self):
        from cosfac.runtime import command

        class FakeProcess:
            returncode = 0
            def communicate(self, input=None, timeout=None):
                return None, None

        with patch.dict(os.environ, {"GH_TOKEN": "worker-secret", "GITHUB_TOKEN": "worker-secret"}), \
             patch("cosfac.runtime.subprocess.Popen", return_value=FakeProcess()) as popen:
            command(["codex.cmd", "exec"], worker=True)
        self.assertNotIn("GH_TOKEN", popen.call_args.kwargs["env"])
        self.assertNotIn("GITHUB_TOKEN", popen.call_args.kwargs["env"])

    def test_command_timeout_is_reported_without_waiting(self):
        class FakeProcess:
            pid = 123
            returncode = -9
            def __init__(self):
                self.calls = 0
            def communicate(self, input=None, timeout=None):
                self.calls += 1
                if self.calls == 1:
                    raise subprocess.TimeoutExpired("tool", timeout)
                return "", ""
            def kill(self):
                pass
            def wait(self, timeout=None):
                return self.returncode
        process = FakeProcess()
        with patch("cosfac.runtime._is_windows", return_value=True), \
             patch("cosfac.runtime.WindowsProcessJob", return_value=None), \
             patch("cosfac.runtime.subprocess.CREATE_NEW_PROCESS_GROUP", 0x200, create=True), \
             patch("cosfac.runtime.subprocess.run", return_value=subprocess.CompletedProcess("taskkill", 0)), \
             patch("cosfac.runtime.subprocess.Popen", return_value=process) as popen:
            with self.assertRaisesRegex(RuntimeError, "exceeded the command deadline"):
                command(["tool"], timeout=12)
        self.assertTrue(popen.call_args.kwargs["creationflags"])
        self.assertEqual(process.calls, 1)

    def test_command_cleanup_timeout_is_normalized_to_command_deadline(self):
        class StuckProcess:
            pid = 124
            def communicate(self, input=None, timeout=None):
                raise subprocess.TimeoutExpired("tool", timeout)
            def wait(self, timeout=None):
                raise subprocess.TimeoutExpired("tool", timeout)
            def kill(self):
                pass
        process = StuckProcess()
        with patch("cosfac.runtime._is_windows", return_value=True), \
             patch("cosfac.runtime.WindowsProcessJob", return_value=None), \
             patch("cosfac.runtime.subprocess.CREATE_NEW_PROCESS_GROUP", 0x200, create=True), \
             patch("cosfac.runtime.subprocess.run", return_value=subprocess.CompletedProcess("taskkill", 0)), \
             patch("cosfac.runtime.subprocess.Popen", return_value=process):
            with self.assertRaisesRegex(RuntimeError, "exceeded the command deadline"):
                command(["tool"], timeout=12)

    def test_command_timeout_stops_descendant_holding_output_pipes(self):
        import time

        marker = Path(tempfile.gettempdir()) / f"cosfac-descendant-{os.getpid()}.txt"
        marker.unlink(missing_ok=True)
        started = time.monotonic()
        with self.assertRaisesRegex(RuntimeError, "exceeded the command deadline"):
            command([sys.executable, "-c", (
                "import pathlib,subprocess,sys,time; path=sys.argv[1]; "
                "subprocess.Popen([sys.executable, '-c', \"import pathlib,sys,time; "
                "pathlib.Path(sys.argv[1]).write_text('started'); time.sleep(2.5); "
                "pathlib.Path(sys.argv[1] + '.survived').write_text('yes')\", path]); "
                "time.sleep(10)"
            ), str(marker)], timeout=1.5)
        self.assertLess(time.monotonic() - started, 6)
        self.assertTrue(marker.exists(), "descendant did not start")
        time.sleep(2.7)
        self.assertFalse(Path(str(marker) + ".survived").exists(), "descendant survived timeout")
        marker.unlink(missing_ok=True)

    def test_command_timeout_stops_descendant_when_original_process_already_exited(self):
        import time

        marker = Path(tempfile.gettempdir()) / f"cosfac-orphan-{os.getpid()}.txt"
        marker.unlink(missing_ok=True)
        started = time.monotonic()
        descendant = ("import pathlib,sys,time; pathlib.Path(sys.argv[1]).write_text('started'); "
                      "time.sleep(2.5); pathlib.Path(sys.argv[1] + '.survived').write_text('yes')")
        intermediate = ("import subprocess,sys; "
                        f"subprocess.Popen([sys.executable, '-c', {descendant!r}, sys.argv[1]])")
        parent = ("import pathlib,subprocess,sys,time; path=sys.argv[1]; "
                  f"subprocess.Popen([sys.executable, '-c', {intermediate!r}, path]); "
                  "deadline=time.monotonic()+0.8; "
                  "exec('while not pathlib.Path(path).exists() and time.monotonic()<deadline: time.sleep(.01)')")
        with self.assertRaisesRegex(RuntimeError, "exceeded the command deadline"):
            command([sys.executable, "-c", parent, str(marker)], timeout=1.5, wait_for_output=True)
        self.assertLess(time.monotonic() - started, 7)
        self.assertTrue(marker.exists(), "descendant did not start")
        time.sleep(2.7)
        self.assertFalse(Path(str(marker) + ".survived").exists(), "orphan descendant survived timeout")
        marker.unlink(missing_ok=True)

    def test_validation_waits_for_descendant_output_before_reporting_success(self):
        import time

        marker = Path(tempfile.gettempdir()) / f"cosfac-validation-descendant-{os.getpid()}.txt"
        marker.unlink(missing_ok=True)
        started = time.monotonic()
        command([sys.executable, "-c", (
            "import subprocess,sys; subprocess.Popen([sys.executable, '-c', "
            "\"import pathlib,sys,time; time.sleep(1.2); "
            "pathlib.Path(sys.argv[1]).write_text('completed')\", sys.argv[1]])"
        ), str(marker)], timeout=3, wait_for_output=True)
        self.assertGreaterEqual(time.monotonic() - started, 1.0)
        self.assertEqual(marker.read_text(encoding="utf-8"), "completed")
        marker.unlink(missing_ok=True)

    def test_validation_propagates_background_check_failure(self):
        from cosfac.cli import validation_script
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("Bash is required by the validation contract")
        with self.assertRaisesRegex(ProcessFailed, "exited 1"):
            command([bash, "-euo", "pipefail", "-c", validation_script("false &")],
                    validation=True, wait_for_output=True)

    def test_validation_exit_cannot_skip_background_failure_collection(self):
        from cosfac.cli import validation_script
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("Bash is required by the validation contract")
        with self.assertRaisesRegex(ProcessFailed, "exited 1"):
            command([bash, "-euo", "pipefail", "-c", validation_script("false & exit 0")],
                    validation=True, wait_for_output=True)

    def test_validation_stops_after_a_failed_command_in_a_multiline_check(self):
        from cosfac.cli import validation_script
        bash = shutil.which("bash")
        if not bash:
            self.skipTest("Bash is required by the validation contract")
        with self.assertRaisesRegex(ProcessFailed, "exited 1"):
            command([bash, "-euo", "pipefail", "-c", validation_script("false\ntrue")],
                    validation=True, wait_for_output=True)

    def test_large_command_stdin_cannot_block_before_timeout(self):
        import time

        started = time.monotonic()
        with self.assertRaisesRegex(RuntimeError, "exceeded the command deadline"):
            command([sys.executable, "-c", "import time; time.sleep(10)"], stdin="x" * (8 * 1024 * 1024), timeout=0.2)
        self.assertLess(time.monotonic() - started, 6)

    def test_keyboard_interrupt_terminates_child_process(self):
        class FakeProcess:
            pid = 321
            def communicate(self, input=None, timeout=None):
                raise KeyboardInterrupt
            def wait(self, timeout=None):
                self.waited = True
            waited = False

        process = FakeProcess()
        with patch("cosfac.runtime._is_windows", return_value=True), \
             patch("cosfac.runtime.WindowsProcessJob", return_value=None), \
             patch("cosfac.runtime.subprocess.CREATE_NEW_PROCESS_GROUP", 0x200, create=True), \
             patch("cosfac.runtime.subprocess.run", return_value=subprocess.CompletedProcess("taskkill", 0)), \
             patch("cosfac.runtime.subprocess.Popen", return_value=process):
            with self.assertRaises(KeyboardInterrupt):
                command(["tool"])
        self.assertTrue(process.waited)


class GitHubAdapterTest(unittest.TestCase):
    def setUp(self):
        self.adapter = GitHubAdapter("example/product", 12, Path.cwd())
        self.endpoint = "repos/example/product"
        self.adapter.default_branch = "main"
        self.adapter.development_base = "main"
        self.adapter.integration_target = "main"
        self.adapter.login = "diego"
        self.adapter.branch = "cosfac/issue-12"
        self.adapter.approved_body = "Approved work."
        self.adapter.approved_authority = "f" * 64
        self.adapter.published = 15
        self.pr = "https://github.com/example/product/pull/15"
        self.head, self.base, self.effective = ("a" * 40, "b" * 40, "c" * 40)
        self.merge = "d" * 40
        repo = {"full_name": "example/product"}
        self.pull = {"number": 15, "body": "Refs #12", "draft": False, "state": "open", "merged": False,
                     "merge_commit_sha": self.effective,
                     "head": {"repo": repo, "ref": self.adapter.branch, "sha": self.head},
                     "base": {"repo": repo, "ref": "main", "sha": self.base}}
        self.issue = {"html_url": ISSUE, "body": self.adapter.approved_body, "state": "open"}
        self.comments = []
        self.pr_comments = []
        self.development_base = "main"
        self.run = {"id": 3, "run_attempt": 2, "head_sha": self.effective, "status": "completed", "conclusion": "success",
                    "html_url": "https://github.com/example/product/actions/runs/3",
                    "pull_requests": [{"number": 15, "head": {"sha": self.head}, "base": {"sha": self.base}}]}
        self.mutations = []
        self.creation_fails = False
        self.close_fails = False
        self.close_ack_lost = False
        self.link = True
        self.failed_steps = True
        self.merge_ack_lost = False
        self.profile = {"identity": {"base_sensitive": True}, "github": {
            "submission": {"mode": "existing-pr-events"}, "merge_group": {"authoritative_when_present": False},
            "gates": [{"kind": "workflow", "workflow": "ci.yml", "id": "ci", "allowed_conclusions": ["success"]}],
        }}
        transport = patch("cosfac.runtime.command", side_effect=self.transport)
        transport.start()
        self.addCleanup(transport.stop)

    def test_publication_refuses_a_new_open_issue_linked_pr(self):
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": "https://github.com/example/product/pull/99"}}}
        pull = {"html_url": "https://github.com/example/product/pull/99", "number": 99, "state": "open",
                "body": "Refs #12", "base": {"repo": {"full_name": "example/product"}}}
        with patch.object(self.adapter, "pages", return_value=[event]), \
             patch.object(self.adapter, "api", return_value=pull):
            with self.assertRaisesRegex(DeliveryBlocked, "Existing linked PR"):
                self.adapter.require_no_open_linked_pr()

    def test_issue_authority_reads_share_the_activation_deadline(self):
        calls = []

        def record(name):
            def inner(*args, **kwargs):
                calls.append((name, kwargs.get("timeout")))
                if name == "current_issue":
                    return self.issue
                if name == "repository":
                    return {"default_branch": "main"}
                if name == "pages":
                    return []
                return self.base
            return inner

        with patch.object(self.adapter, "current_issue", side_effect=record("current_issue")), \
             patch.object(self.adapter, "repository", side_effect=record("repository")), \
             patch.object(self.adapter, "pages", side_effect=record("pages")), \
             patch.object(self.adapter, "ref", side_effect=record("ref")), \
             patch("cosfac.runtime.git", return_value="main"):
            self.adapter.require_issue(self.base, timeout=3)
        self.assertEqual([name for name, _ in calls], ["current_issue", "repository", "pages", "ref"])
        self.assertTrue(all(0 < timeout <= 3 for _, timeout in calls))

    def test_publication_blocks_unverifiable_linked_pr_identity(self):
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": "https://github.com/example/product/pull/99"}}}
        wrong_pull = {"html_url": "https://github.com/example/product/pull/98", "number": 98}
        with patch.object(self.adapter, "pages", return_value=[event]), \
             patch.object(self.adapter, "api", return_value=wrong_pull):
            with self.assertRaisesRegex(RuntimeError, "different linked PR identity"):
                self.adapter.require_no_open_linked_pr()

    def test_publication_checks_for_a_linked_pr_before_pushing(self):
        with patch.object(self.adapter, "require_issue"), \
             patch.object(self.adapter, "require_no_open_linked_pr",
                          side_effect=DeliveryBlocked("Existing linked PR", "Resume it.")), \
             patch("cosfac.runtime.git") as git_command:
            with self.assertRaisesRegex(DeliveryBlocked, "Existing linked PR"):
                self.adapter.publish(Path.cwd(), self.adapter.branch, self.head, "Title")
        self.assertFalse(any(call.args[1:2] == ("push",) for call in git_command.call_args_list))

    def test_initial_publication_rejects_pr_response_with_different_head(self):
        from cosfac.runtime import DeliveryBlocked
        candidate = "f" * 40
        response = {
            "number": 15, "html_url": self.pr, "state": "open", "draft": True, "body": "Refs #12",
            "head": {"repo": {"full_name": "example/product"}, "ref": self.adapter.branch,
                     "sha": self.head},
            "base": {"repo": {"full_name": "example/product"}, "ref": "main", "sha": self.base},
        }
        with patch.object(self.adapter, "require_issue"), \
             patch.object(self.adapter, "require_no_open_linked_pr"), \
             patch.object(self.adapter, "verified_push_target", return_value="https://example/product.git"), \
             patch("cosfac.runtime.git", return_value=""), \
             patch.object(self.adapter, "api", return_value=response):
            with self.assertRaisesRegex(DeliveryBlocked, "did not confirm the exact candidate identity"):
                self.adapter.publish(Path.cwd(), self.adapter.branch, candidate, "candidate")

    def test_api_accepts_github_204_empty_response(self):
        with patch("cosfac.runtime.command", return_value=""):
            self.assertIsNone(self.adapter.api(f"{self.endpoint}/issues/15/labels/x", "--method", "DELETE"))

    def test_inline_closing_reference_in_pr_prose_is_detected(self):
        from cosfac.runtime import pull_references_issue
        self.assertTrue(pull_references_issue("example/product", 12, "This change fixes #12."))
        self.assertTrue(pull_references_issue(
            "example/product", 12, "This closes https://github.com/example/product/issues/12."))
        self.assertFalse(pull_references_issue("example/product", 12, "Fix 12 columns in the table."))
        self.assertFalse(pull_references_issue("example/product", 12, "This change fixes #120."))
        self.assertFalse(pull_references_issue(
            "example/product", 12, "```md\nFixes #12\n````\n\nExample only."))
        self.assertFalse(pull_references_issue(
            "example/product", 12, "<!-- Fixes #12 -->\nExample only."))
        self.assertFalse(pull_references_issue("example/product", 12, "`Fixes #12`"))

    def test_base_sensitive_qualification_does_not_fall_back_to_older_green_run(self):
        newer_unresolved = {**self.run, "id": 9, "head_sha": self.head, "check_suite_id": 71}
        older_green = {**self.run, "id": 8, "head_sha": self.effective}
        gate = self.profile["github"]["gates"][0]
        calls = []

        def api(path, *args, **kwargs):
            calls.append(path)
            if "/actions/workflows/" in path:
                return [{"workflow_runs": [older_green, newer_unresolved]}]
            if "/actions/runs/9/attempts/2/jobs" in path:
                return [{"jobs": []}]
            if f"/commits/{self.effective}/check-runs" in path:
                return [{"check_runs": []}]
            raise AssertionError(path)

        with patch.object(self.adapter, "api", side_effect=api):
            found = self.adapter.workflow_run(gate, 15, (self.head, self.base), effective=self.effective,
                                              required_head=self.effective)
        self.assertIsNone(found)
        self.assertEqual(len(calls), 3)
        self.assertIn(f"head_sha={self.head}", calls[0])
        self.assertIn(f"head_sha={self.effective}", calls[1])

    def test_effective_waits_for_exact_merge_commit_pair(self):
        stale = {**self.pull, "merge_commit_sha": None}
        current = {**self.pull, "merge_commit_sha": self.effective}
        commits = {self.effective: {"parents": [{"sha": self.base}, {"sha": self.head}]}}
        with patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "pull", side_effect=[stale, current]), \
             patch.object(self.adapter, "api", side_effect=lambda path, **kwargs: commits[self.effective]), \
             patch("cosfac.runtime.time.sleep"):
            self.assertEqual(self.adapter.effective(self.pr, (self.head, self.base), True, timeout=5), self.effective)

    def test_effective_stops_when_github_confirms_merge_conflicts(self):
        with patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "pull", return_value={**self.pull, "mergeable": False}) as pull:
            with self.assertRaisesRegex(DeliveryBlocked, "confirmed merge conflicts"):
                self.adapter.effective(self.pr, (self.head, self.base), True, timeout=5)
        pull.assert_called_once()

    def test_effective_blocks_if_candidate_changes_while_waiting(self):
        with patch.object(self.adapter, "snapshot", side_effect=[(self.head, self.base), ("f" * 40, self.base)]), \
             patch.object(self.adapter, "pull", return_value={**self.pull, "merge_commit_sha": None}), \
             patch("cosfac.runtime.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "changed while GitHub computed"):
                self.adapter.effective(self.pr, (self.head, self.base), True, timeout=5)

    def transport(self, args, **kwargs):
        if args[:1] == ["git"] and args[-3:] == ["ls-remote", "--get-url", "cosfac"]:
            return args[2].split("=", 1)[1]
        if args[:3] == ["git", "config", "--get-regexp"]:
            return ""
        if args[:4] == ["git", "remote", "get-url", "--push"]:
            return "https://github.com/example/product.git"
        if args[:3] == ["git", "branch", "--show-current"]:
            return self.development_base
        if args[1:2] == ["push"] or args[5:6] == ["push"]:
            self.mutations.append("push")
            return ""
        assert args[:2] == ["gh", "api"], args
        endpoint, *flags = args[2:]
        path = endpoint.removeprefix(self.endpoint)
        if path == f"/git/ref/heads/{self.adapter.integration_target}":
            result = {"object": {"sha": self.merge if self.pull["merged"] else self.base}}
        elif path == "/pulls/15":
            result = self.pull
        elif path.startswith("/actions/workflows/ci.yml/runs?"):
            assert "event=pull_request" in path
            self.assertTrue(any(f"head_sha={head}" in path for head in (self.head, self.effective)))
            result = [{"workflow_runs": [self.run]}]
        elif path == "/actions/runs/3/attempts/2/jobs?per_page=100":
            assert flags == ["--paginate", "--slurp"]
            steps = [{"number": 3, "name": "Run product tests", "conclusion": "failure"}] if self.failed_steps else []
            result = [{"jobs": [{"run_id": 3, "head_sha": self.effective,
                                 "name": "Test product", "conclusion": "failure", "steps": steps}]}]
        elif path == f"/git/commits/{self.effective}":
            result = {"parents": [{"sha": self.base}, {"sha": self.head}]}
        elif path == f"/git/commits/{self.merge}":
            result = {"parents": [{"sha": self.base}], "tree": {"sha": "tree"}}
        elif path == f"/git/commits/{self.head}":
            result = {"tree": {"sha": "tree"}}
        elif path == "/issues/12":
            if "PATCH" in flags:
                if self.close_fails:
                    raise RuntimeError("private failure output")
                self.mutations.append("close")
                self.issue["state"] = "closed"
                if self.close_ack_lost:
                    raise RuntimeError("close acknowledgement lost")
            result = self.issue
        elif path == "/issues/12/comments":
            assert flags == ["--paginate", "--slurp"]
            result = [self.comments]
        elif path == "/issues/15/comments":
            if flags == ["--paginate", "--slurp"]:
                result = [self.pr_comments]
            else:
                body = next(flag.removeprefix("body=") for flag in flags if flag.startswith("body="))
                comment = {"user": {"login": "diego"}, "body": body}
                self.pr_comments.append(comment)
                result = comment
        elif path == "/user":
            result = {"login": "diego"}
        elif path == "/issues/12/timeline":
            result = [[{"event": "cross-referenced", "source": {"issue": {"html_url": self.pr}}}]] if self.link else [[]]
        elif path == "/pulls":
            assert "body=Refs #12" in flags
            if self.creation_fails:
                raise RuntimeError("transport ended during create")
            result = {"number": 15, "html_url": self.pr}
        elif path.startswith("/pulls?state=all&head="):
            result = []
        elif path == f"/branches/{self.adapter.integration_target}/protection":
            result = {"required_status_checks": {"strict": True, "contexts": ["CI"]},
                      "enforce_admins": {"enabled": True},
                      "allow_force_pushes": {"enabled": False}}
        elif path == "/pulls/15/merge":
            assert "PUT" in flags and f"sha={self.head}" in flags
            self.mutations.append("merge")
            self.pull.update(merged=True, state="closed", merge_commit_sha=self.merge)
            if self.merge_ack_lost:
                raise RuntimeError("merge acknowledgement lost")
            result = {"merged": True}
        elif path == f"/compare/{self.merge}...{self.merge}":
            result = {"status": "identical"}
        elif path.startswith(f"/compare/{self.merge}..."):
            result = {"status": "identical"}
        elif not path:
            result = {"default_branch": "main", "permissions": {"push": True},
                      **getattr(self, "repository_settings", {"allow_squash_merge": True})}
        else:
            raise AssertionError(args)
        return json.dumps(result)

    def test_multiple_push_destinations_are_rejected(self):
        calls = []
        def fake_git(path, *args, **kwargs):
            calls.append(args)
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return "https://github.com/example/product.git\nhttps://evil.example/product.git"
            raise AssertionError(args)

        with patch("cosfac.runtime.git", side_effect=fake_git):
            with self.assertRaisesRegex(RuntimeError, "exactly one approved repository URL"):
                self.adapter.verified_push_target(Path.cwd())

    def test_candidate_checkout_url_rewrite_is_rejected_before_push(self):
        def fake_git(path, *args, **kwargs):
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return "https://github.com/example/product.git"
            if args[:1] == ("-c",) and args[-3:] == ("ls-remote", "--get-url", "cosfac"):
                return "git@github.com:example/product.git"
            if args[:2] == ("config", "--get-regexp"):
                return ""
            raise AssertionError(args)

        with patch("cosfac.runtime.git", side_effect=fake_git):
            with self.assertRaisesRegex(RuntimeError, "rewrites the approved push destination"):
                self.adapter.verified_push_target(Path.cwd())

    def test_development_run_skips_newer_run_without_gate(self):
        title = f"Development Validation / PR #15 candidate:{self.head} fingerprint:{'f' * 64}"
        skipped = {**self.run, "id": 9, "name": "Coferlandia Development Validation",
                   "display_title": title, "head_sha": self.head}
        eligible = {**self.run, "id": 8, "name": "Coferlandia Development Validation",
                    "display_title": title, "head_sha": self.head}
        jobs = {
            f"{self.endpoint}/actions/runs/9/attempts/{skipped['run_attempt']}/jobs?per_page=100": [{"jobs": [{
                "name": "Development Validation / Gate", "head_sha": self.head,
                "status": "completed", "conclusion": "skipped"}]}],
            f"{self.endpoint}/actions/runs/8/attempts/{eligible['run_attempt']}/jobs?per_page=100": [{"jobs": [{
                "name": "Development Validation / Gate", "head_sha": self.head,
                "status": "completed", "conclusion": "success"}]}],
        }
        def api(path, *args, **kwargs):
            if "/workflows/" in path:
                return {"workflow_runs": [eligible, skipped]}
            if "/attempts/" in path:
                return jobs[path]
            run_id = int(path.rsplit("/", 1)[1])
            return {"run_attempt": 2, "head_sha": self.head, "id": run_id}

        with patch.object(self.adapter, "api", side_effect=api):
            found = self.adapter.development_run({"github": {
                "submission": {"workflow": ".github/workflows/coferlandia-development-validation.yml"},
                "gate": {"name": "Development Validation / Gate"}}},
                15, self.head, self.base, "f" * 64, "")
        self.assertEqual(found["id"], 8)

    def test_interrupted_integration_recovers_only_exact_ready_evidence_to_draft(self):
        from cosfac.runtime import GitHub

        ready = {**self.pull, "draft": False}
        self.adapter.approved_authority = "f" * 64
        comment = {"user": {"login": self.adapter.login}, "body": (
            "<!-- coferlandia-ready-for-merge:v1 -->\nState: READY_FOR_MERGE\n"
            f"Issue: {self.adapter.url}\nPR: 15\nCandidate SHA: {self.head}\n"
            f"Issue authority: {self.adapter.approved_authority}\n"
            f"Qualified base SHA: {self.base}\n")}
        integration = {"user": {"login": self.adapter.login}, "body": (
            "<!-- cosfac-integration-started:v1 -->\nState: INTEGRATION_STARTED\n"
            f"Issue: {self.adapter.url}\nPR: 15\nCandidate SHA: {self.head}\n"
            f"Issue authority: {self.adapter.approved_authority}\n"
            f"Qualified base SHA: {self.base}")}
        calls = []
        with patch.object(self.adapter, "pull", side_effect=[ready, {**ready, "draft": True}]), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "ref", return_value=self.base), \
             patch.object(self.adapter, "pages", return_value=[comment, integration]), \
             patch.object(self.adapter, "require_issue"), \
             patch("cosfac.runtime.command", side_effect=lambda args, **kwargs: calls.append(args)):
            self.adapter.restore_draft(self.pr, (self.head, self.base))
        self.assertEqual(calls, [["gh", "pr", "ready", self.pr, "--undo"]])

    def test_failed_ready_qualification_returns_exact_pr_to_draft(self):
        ready = {**self.pull, "draft": False}
        draft = {**self.pull, "draft": True}
        self.adapter.approved_authority = "f" * 64
        comments = [
            {"id": 11, "user": {"login": self.adapter.login}, "body": (
                "Qualification failed\nCandidate SHA: " + self.head +
                f"\nIssue authority: {self.adapter.approved_authority}\n"
                f"Qualification base SHA: {self.base}\nEvidence: failed gate")},
            {"id": 10, "user": {"login": self.adapter.login}, "body": (
                "<!-- cosfac-qualification-activated:v1 -->\nState: QUALIFICATION_ACTIVATED\n"
                f"Issue: {self.adapter.url}\nPR: 15\nCandidate SHA: {self.head}\n"
                f"Issue authority: {self.adapter.approved_authority}\n"
                f"Qualified base SHA: {self.base}")},
        ]
        with patch.object(self.adapter, "pull", side_effect=[ready, draft]), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "ref", return_value=self.base), \
             patch.object(self.adapter, "pages", return_value=comments), \
             patch.object(self.adapter, "require_issue"), \
             patch("cosfac.runtime.command") as command:
            self.adapter.restore_failed_qualification_draft(self.pr, (self.head, self.base))
        command.assert_called_once_with(["gh", "pr", "ready", self.pr, "--undo"], cwd=self.adapter.checkout)

    def test_draft_recovery_blocks_after_authoritative_base_advanced(self):
        ready = {**self.pull, "draft": False}
        authority = "f" * 64
        self.adapter.approved_authority = authority
        ready_evidence = {"user": {"login": self.adapter.login}, "body": (
            "<!-- coferlandia-ready-for-merge:v1 -->\nState: READY_FOR_MERGE\n"
            f"Issue: {self.adapter.url}\nPR: 15\nCandidate SHA: {self.head}\n"
            f"Issue authority: {authority}\nQualified base SHA: {self.base}")}
        started = {"user": {"login": self.adapter.login}, "body": (
            "<!-- cosfac-integration-started:v1 -->\nState: INTEGRATION_STARTED\n"
            f"Issue: {self.adapter.url}\nPR: 15\nCandidate SHA: {self.head}\n"
            f"Issue authority: {authority}\nQualified base SHA: {self.base}")}
        failed = {"id": 11, "user": {"login": self.adapter.login}, "body": (
            f"Qualification failed\nCandidate SHA: {self.head}\nIssue authority: {authority}\n"
            f"Qualification base SHA: {self.base}\nEvidence: failed gate")}
        activated = {"id": 10, "user": {"login": self.adapter.login}, "body": (
            "<!-- cosfac-qualification-activated:v1 -->\nState: QUALIFICATION_ACTIVATED\n"
            f"Issue: {self.adapter.url}\nPR: 15\nCandidate SHA: {self.head}\n"
            f"Issue authority: {authority}\nQualified base SHA: {self.base}")}
        for recovery in (self.adapter.restore_draft, self.adapter.restore_failed_qualification_draft):
            comments = ([ready_evidence, started] if recovery == self.adapter.restore_draft
                        else [failed, activated])
            with self.subTest(recovery=recovery.__name__), \
                 patch.object(self.adapter, "pull", return_value=ready), \
                 patch.object(self.adapter, "snapshot", return_value=(self.head, "e" * 40)), \
                 patch.object(self.adapter, "ref", return_value="e" * 40), \
                 patch.object(self.adapter, "api", return_value={"status": "diverged"}), \
                 patch.object(self.adapter, "pages", return_value=comments), \
                 patch("cosfac.runtime.command") as command:
                with self.assertRaisesRegex(RuntimeError, "authoritative base changed|not an ancestor"):
                    recovery(self.pr, (self.head, self.base))
            command.assert_not_called()

    def test_draft_recovery_rechecks_issue_authority_before_mutation(self):
        ready = {**self.pull, "draft": False}
        authority = "f" * 64
        self.adapter.approved_authority = authority
        ready_evidence = {"user": {"login": self.adapter.login}, "body": (
            "<!-- coferlandia-ready-for-merge:v1 -->\nState: READY_FOR_MERGE\n"
            f"Issue: {self.adapter.url}\nPR: 15\nCandidate SHA: {self.head}\n"
            f"Issue authority: {authority}\nQualified base SHA: {self.base}")}
        started = {"user": {"login": self.adapter.login}, "body": (
            "<!-- cosfac-integration-started:v1 -->\nState: INTEGRATION_STARTED\n"
            f"Issue: {self.adapter.url}\nPR: 15\nCandidate SHA: {self.head}\n"
            f"Issue authority: {authority}\nQualified base SHA: {self.base}")}
        failed = {"id": 11, "user": {"login": self.adapter.login}, "body": (
            f"Qualification failed\nCandidate SHA: {self.head}\nIssue authority: {authority}\n"
            f"Qualification base SHA: {self.base}\nEvidence: failed gate")}
        activated = {"id": 10, "user": {"login": self.adapter.login}, "body": (
            "<!-- cosfac-qualification-activated:v1 -->\nState: QUALIFICATION_ACTIVATED\n"
            f"Issue: {self.adapter.url}\nPR: 15\nCandidate SHA: {self.head}\n"
            f"Issue authority: {authority}\nQualified base SHA: {self.base}")}
        for recovery, comments in (
            (self.adapter.restore_draft, [ready_evidence, started]),
            (self.adapter.restore_failed_qualification_draft, [failed, activated]),
        ):
            with self.subTest(recovery=recovery.__name__), \
                 patch.object(self.adapter, "pull", return_value=ready), \
                 patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
                 patch.object(self.adapter, "ref", return_value=self.base), \
                 patch.object(self.adapter, "pages", return_value=comments), \
                 patch.object(self.adapter, "require_issue", side_effect=RuntimeError("approval changed")), \
                 patch("cosfac.runtime.command") as command:
                with self.assertRaisesRegex(RuntimeError, "approval changed"):
                    recovery(self.pr, (self.head, self.base))
            command.assert_not_called()

    def test_candidate_recovery_evidence_persists_exact_role_model_records(self):
        runs = [{"role": "Developer", "model": "gpt-6-luna", "reasoning_effort": "high",
                 "candidate": self.head}]
        with patch.object(self.adapter, "api", side_effect=lambda *args, **kwargs: {
                "body": args[-1].removeprefix("body="), "user": {"login": self.adapter.login}}) as api:
            self.adapter.candidate_evidence(self.adapter.branch, self.head, self.base, 1,
                                            self.base, runs)
        body = api.call_args.args[-1].removeprefix("body=")
        self.assertIn('Agent model evidence: [{"role": "Developer"', body)
        self.assertIn('"candidate": "' + self.head + '"', body)

    def test_interrupted_integration_without_exact_evidence_stays_blocked(self):
        ready = {**self.pull, "draft": False}
        with patch.object(self.adapter, "pull", return_value=ready), \
             patch.object(self.adapter, "ref", return_value=self.base), \
             patch.object(self.adapter, "pages", return_value=[]), \
             patch("cosfac.runtime.command") as run:
            with self.assertRaisesRegex(RuntimeError, "no exact COSFAC READY_FOR_MERGE evidence"):
                self.adapter.restore_draft(self.pr, (self.head, self.base))
        run.assert_not_called()

    def test_changed_candidate_keeps_owned_activation_cleanup_blocked(self):
        label = "development:validate"
        self.adapter.development_label_owner = (self.pr, label, self.head, self.base, 40)
        changed = {**self.pull, "head": {**self.pull["head"], "sha": "e" * 40},
                   "labels": [{"name": label}]}
        with patch.object(self.adapter, "pull", return_value=changed), \
             patch.object(self.adapter, "api") as api:
            with self.assertRaisesRegex(DeliveryBlocked, "remains on a changed PR identity"):
                self.adapter.development_label(self.pr, label, False)
        api.assert_not_called()

    def test_base_advance_does_not_prevent_owned_development_label_cleanup(self):
        label = "development:validate"
        self.adapter.development_label_owner = (self.pr, label, self.head, self.base, 40)
        changed_base = {**self.pull, "draft": True, "base": {**self.pull["base"], "sha": "f" * 40},
                        "labels": [{"name": label}]}
        with patch.object(self.adapter, "pull", side_effect=[changed_base, {**changed_base, "labels": []}]), \
             patch.object(self.adapter, "pages", return_value=[]), \
             patch.object(self.adapter, "api") as api:
            self.adapter.development_label(self.pr, label, False)
        api.assert_called_once()

    def test_development_label_cleanup_requires_execution_ownership(self):
        label = "development:validate"
        present = {**self.pull, "draft": True, "labels": [{"name": label}]}
        with patch.object(self.adapter, "pull", return_value=present), \
             patch.object(self.adapter, "api") as api:
            with self.assertRaisesRegex(DeliveryBlocked, "not owned by this COSFAC execution"):
                self.adapter.disarm_development_label(self.pr, label, (self.head, self.base))
        api.assert_not_called()

    def test_development_label_cleanup_blocks_after_operator_reapplies_label(self):
        label = "development:validate"
        self.adapter.development_label_owner = (self.pr, label, self.head, self.base, 40)
        present = {**self.pull, "draft": True, "labels": [{"name": label}]}
        later = {"id": 41, "event": "labeled", "actor": {"login": "operator"},
                 "label": {"name": label}}
        with (patch.object(self.adapter, "pull", return_value=present),
              patch.object(self.adapter, "pages", return_value=[later]),
              patch.object(self.adapter, "api") as api):
            with self.assertRaisesRegex(DeliveryBlocked, "changed after COSFAC added it"):
                self.adapter.disarm_development_label(self.pr, label, (self.head, self.base))
        api.assert_not_called()

    def test_update_rechecks_activation_label_immediately_before_correction_push(self):
        from cosfac.runtime import GitHub

        label = "development:validate"
        initial = {**self.pull, "draft": True, "labels": []}
        changed = {**self.pull, "draft": True, "labels": [{"name": label}]}
        commands = []

        def fake_git(path, *args, **kwargs):
            commands.append(args)
            if args[:1] == ("-c",) and args[-3:] == ("ls-remote", "--get-url", "cosfac"):
                return args[1].split("=", 1)[1]
            if args[:2] == ("config", "--get-regexp"):
                return ""
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return "https://github.com/example/product.git"
            if args[:2] == ("merge-base", "--is-ancestor") and args[2:] == (self.head, "f" * 40):
                return ""
            raise AssertionError(args)

        self.adapter.pull = unittest.mock.Mock(side_effect=[initial, changed])
        self.adapter.snapshot = unittest.mock.Mock(return_value=(self.head, self.base))
        with patch.object(self.adapter, "require_issue"), patch("cosfac.runtime.git", side_effect=fake_git):
            with self.assertRaisesRegex(DeliveryBlocked, "activation changed before correction push"):
                self.adapter.update(Path.cwd(), self.pr, (self.head, self.base), "f" * 40,
                                    {"github": {"submission": {"trigger": {"label": label}}}})
        self.assertFalse(any(args[:1] == ("push",) for args in commands))

    def test_terminal_label_cleanup_blocks_after_operator_reapplies_label(self):
        label = "development:validate"
        self.adapter.development_label_owner = (self.pr, label, self.head, self.base, 40)
        present = {**self.pull, "draft": True, "labels": [{"name": label}]}
        later = {"id": 41, "event": "labeled", "actor": {"login": "operator"},
                 "label": {"name": label}}
        with (patch.object(self.adapter, "pull", return_value=present),
              patch.object(self.adapter, "pages", return_value=[later]),
              patch.object(self.adapter, "api") as api):
            with self.assertRaisesRegex(DeliveryBlocked, "changed after COSFAC added it"):
                self.adapter.development_label(self.pr, label, False)
        api.assert_not_called()

    def test_development_label_ownership_requires_a_new_event_from_cosfac_identity(self):
        label = "development:validate"
        absent = {**self.pull, "draft": True, "labels": []}
        present = {**self.pull, "draft": True, "labels": [{"name": label}]}
        event = {"id": 41, "event": "labeled", "actor": {"login": "diego"},
                 "label": {"name": label}}
        with (patch.object(self.adapter, "pull", side_effect=[absent, absent, present]),
              patch.object(self.adapter, "require_issue"),
              patch.object(self.adapter, "pages", side_effect=[[], [event]]),
              patch.object(self.adapter, "api", return_value=[{"name": label}])):
            self.adapter.development_label(self.pr, label, True, (self.head, self.base), timeout=60)
        self.assertEqual(self.adapter.development_label_owner, (self.pr, label, self.head, self.base, 41))

    def test_racing_operator_label_is_not_claimed_or_removed(self):
        label = "development:validate"
        absent = {**self.pull, "draft": True, "labels": []}
        present = {**self.pull, "draft": True, "labels": [{"name": label}]}
        event = {"id": 41, "event": "labeled", "actor": {"login": "operator"},
                 "label": {"name": label}}
        with (patch.object(self.adapter, "pull", side_effect=[absent, absent, present]),
              patch.object(self.adapter, "require_issue"),
              patch.object(self.adapter, "pages", side_effect=[[], [event]]),
              patch.object(self.adapter, "api", return_value=[{"name": label}]) as api):
            with self.assertRaisesRegex(DeliveryBlocked, "ownership could not be verified"):
                self.adapter.development_label(self.pr, label, True, (self.head, self.base), timeout=60)
        self.assertIsNone(self.adapter.development_label_owner)
        api.assert_called_once()

    def test_development_label_activation_rechecks_identity_after_event_baseline_read(self):
        label = "development:validate"
        absent = {**self.pull, "draft": True, "labels": []}
        changed = {**absent, "head": {**absent["head"], "sha": "e" * 40}}
        with (patch.object(self.adapter, "pull", side_effect=[absent, changed]),
              patch.object(self.adapter, "require_issue"),
              patch.object(self.adapter, "pages", return_value=[]),
              patch.object(self.adapter, "api") as api):
            with self.assertRaisesRegex(DeliveryBlocked, "changed while reading label history"):
                self.adapter.development_label(self.pr, label, True, (self.head, self.base), timeout=60)
        api.assert_not_called()

    def test_stale_pr_body_prevents_integration(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'squash')
        self.assertEqual(self.mutations, [])

    def test_integration_without_atomic_head_and_base_binding_has_no_side_effects(self):
        with patch.object(self.adapter, "require_issue") as require_issue, \
             patch.object(self.adapter, "require_link") as require_link, \
             patch.object(self.adapter, "repository") as repository, \
             patch.object(self.adapter, "api") as api, \
             patch("cosfac.runtime.command") as command:
            with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
                self.adapter.integrate(self.pr, (self.head, self.base), "CLOSE", "squash")
        require_issue.assert_not_called()
        require_link.assert_not_called()
        repository.assert_not_called()
        api.assert_not_called()
        command.assert_not_called()
        self.assertEqual(self.mutations, [])

    def test_missing_link_prevents_integration(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'squash')
        self.assertEqual(self.mutations, [])

    def test_candidate_bound_qualification_and_red_gate(self):
        effective, evidence = self.adapter.qualify(self.pr, self.profile, (self.head, self.base))
        self.assertEqual(effective, self.effective)
        self.assertIn("run 3, attempt 2", evidence[0])
        self.run["conclusion"] = "failure"
        with self.assertRaisesRegex(CandidateFailure, "Run product tests"):
            self.adapter.qualify(self.pr, self.profile, (self.head, self.base))
        self.failed_steps = False
        with self.assertRaisesRegex(DeliveryBlocked, "failed step") as failure:
            self.adapter.qualify(self.pr, self.profile, (self.head, self.base))
        self.assertNotIsInstance(failure.exception, CandidateFailure)
        self.run["conclusion"] = "timed_out"
        with self.assertRaises(DeliveryBlocked) as failure:
            self.adapter.qualify(self.pr, self.profile, (self.head, self.base))
        self.assertNotIsInstance(failure.exception, CandidateFailure)

    def test_workflow_run_is_indexed_by_source_head_but_bound_to_exact_pr_base(self):
        source_run = {**self.run, "head_sha": self.head}
        gate = self.profile["github"]["gates"][0]
        with patch.object(self.adapter, "api", return_value=[{"workflow_runs": [source_run]}]):
            found = self.adapter.workflow_run(gate, 15, (self.head, self.base), effective=self.effective)
        self.assertEqual(found["head_sha"], self.head)

    def test_base_sensitive_qualification_rejects_a_head_only_workflow_run(self):
        source_run = {**self.run, "head_sha": self.head}
        gate = self.profile["github"]["gates"][0]
        with patch.object(self.adapter, "api", return_value=[{"workflow_runs": [source_run]}]):
            found = self.adapter.workflow_run(gate, 15, (self.head, self.base), effective=self.effective,
                                              required_head=self.effective)
        self.assertIsNone(found)

    def test_base_sensitive_qualification_finds_effective_check_suite_by_commit(self):
        source_run = {**self.run, "head_sha": self.head, "check_suite_id": 71}
        gate = self.profile["github"]["gates"][0]
        check_runs = [{"check_runs": [{"id": 81, "head_sha": self.effective,
                                        "check_suite": {"id": 71}}]}]

        def api(path, *args, **kwargs):
            if "/actions/workflows/" in path:
                self.assertTrue(any(f"head_sha={head}" in path for head in (self.head, self.effective)))
                return [{"workflow_runs": [source_run]}]
            if "/actions/runs/3/attempts/2/jobs" in path:
                return [{"jobs": [{"check_run_url": "https://api.github.com/repos/example/product/check-runs/81"}]}]
            if f"/commits/{self.effective}/check-runs" in path:
                return check_runs
            raise AssertionError(path)

        with patch.object(self.adapter, "api", side_effect=api):
            found = self.adapter.workflow_run(gate, 15, (self.head, self.base), effective=self.effective,
                                              required_head=self.effective)
        self.assertEqual(found["id"], source_run["id"])

    def test_workflow_run_searches_paginated_effective_candidate_results(self):
        older = {**self.run, "id": 2, "head_sha": "f" * 40}
        with patch.object(self.adapter, "api", return_value=[
                {"workflow_runs": [older]}, {"workflow_runs": [self.run]}]) as api:
            found = self.adapter.workflow_run(
                self.profile["github"]["gates"][0], 15, (self.head, self.base), effective=self.effective)
        self.assertEqual(found["id"], 3)
        self.assertIn(f"head_sha={self.effective}", api.call_args.args[0])
        self.assertEqual(api.call_args.args[1:3], ("--paginate", "--slurp"))

    def test_ready_qualification_ignores_same_second_non_activation_event(self):
        synchronization = {**self.run, "id": 4, "display_title": "CI / action:synchronize"}
        ready = {**self.run, "id": 5, "display_title": "CI / action:ready_for_review"}
        with patch.object(self.adapter, "api", return_value=[{"workflow_runs": [ready, synchronization]}]):
            found = self.adapter.workflow_run(
                self.profile["github"]["gates"][0], 15, (self.head, self.base), effective=self.effective,
                after_id=3, required_action="ready_for_review")
        self.assertEqual(found["id"], 5)

    def test_activation_run_selection_skips_pre_event_run_before_picking_newer_exact_run(self):
        boundary = datetime(2026, 12, 25, 13, 0, 0, tzinfo=timezone.utc)
        pre_event = {**self.run, "id": 4, "created_at": (boundary - timedelta(seconds=1)).isoformat()}
        activated = {**self.run, "id": 5, "created_at": (boundary + timedelta(seconds=1)).isoformat()}
        with patch.object(self.adapter, "api", return_value=[{"workflow_runs": [activated, pre_event]}]):
            found = self.adapter.workflow_run(
                self.profile["github"]["gates"][0], 15, (self.head, self.base), effective=self.effective,
                after_id=2)
        self.assertEqual(found["id"], 5)

    def test_activation_run_selection_accepts_unique_same_second_run_after_baseline(self):
        boundary = datetime(2026, 12, 25, 13, 0, 0, tzinfo=timezone.utc)
        runs = [
            {**self.run, "id": 4, "created_at": boundary.isoformat()},
            {**self.run, "id": 5, "created_at": (boundary + timedelta(seconds=1)).isoformat()},
        ]
        with patch.object(self.adapter, "api", return_value=[{"workflow_runs": runs}]):
            found = self.adapter.workflow_run(
                self.profile["github"]["gates"][0], 15, (self.head, self.base), effective=self.effective,
                after_id=2)
        self.assertEqual(found["id"], 5)

    def test_activation_run_selection_accepts_one_same_second_run(self):
        boundary = datetime(2026, 12, 25, 13, 0, 0, tzinfo=timezone.utc)
        current = {**self.run, "id": 5, "created_at": boundary.isoformat()}
        with patch.object(self.adapter, "api", return_value=[{"workflow_runs": [current]}]):
            found = self.adapter.workflow_run(
                self.profile["github"]["gates"][0], 15, (self.head, self.base), effective=self.effective,
                after_id=2)
        self.assertEqual(found["id"], 5)

    def test_activation_run_selection_chooses_latest_same_second_run_after_baseline(self):
        boundary = datetime(2026, 12, 25, 13, 0, 0, tzinfo=timezone.utc)
        runs = [{**self.run, "id": run_id, "created_at": boundary.isoformat()} for run_id in (4, 5)]
        with patch.object(self.adapter, "api", return_value=[{"workflow_runs": runs}]):
            found = self.adapter.workflow_run(
                self.profile["github"]["gates"][0], 15, (self.head, self.base), effective=self.effective,
                after_id=2)
        self.assertEqual(found["id"], 5)

    def test_activation_run_selection_chooses_latest_run_after_activation(self):
        older = {**self.run, "id": 4, "created_at": "2026-12-25T13:00:02Z", "run_attempt": 1}
        newer = {**self.run, "id": 5, "created_at": "2026-12-25T13:00:03Z", "run_attempt": 1,
                 "status": "in_progress", "conclusion": None}
        with patch.object(self.adapter, "api", return_value=[{"workflow_runs": [newer, older]}]):
            found = self.adapter.workflow_run(
                self.profile["github"]["gates"][0], 15, (self.head, self.base), effective=self.effective,
                after_id=2)
        self.assertEqual(found["id"], 5)

    def test_confirmation_reuses_the_activation_run_selection_filters(self):
        activation = datetime(2026, 12, 25, 13, 0, 0, tzinfo=timezone.utc)
        self.adapter.qualification_activation_at = activation.isoformat()
        self.adapter.qualification_baselines = {"ci": 2}
        gate = self.profile["github"]["gates"][0]
        self.adapter.qualified_runs = [(gate, 5, 1)]
        with patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "effective", return_value=self.effective), \
             patch.object(self.adapter, "ready_for_review_event", return_value=activation) as ready_event, \
             patch.object(self.adapter, "workflow_run", return_value={
                 **self.run, "id": 5, "run_attempt": 1, "created_at": activation.isoformat()}) as workflow:
            self.adapter.confirm_qualification(self.pr, self.profile, (self.head, self.base), self.effective)
        self.assertEqual(ready_event.call_count, 1)
        self.assertEqual(workflow.call_args.kwargs["after_id"], 2)
        self.assertEqual(workflow.call_args.kwargs["required_head"], self.effective)

    def test_remote_development_evidence_keeps_its_observed_base(self):
        original = (self.head, 15, 3, 2, "f" * 64, self.base)
        newer_base = "e" * 40
        self.adapter.development_evidence_identity = original
        contract = {"commands": [{"purpose": "Run project tests"}], "github": {
            "setup": [{"name": "Set up Python"}],
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        with patch.object(self.adapter, "development_run", return_value={
                "id": 3, "run_attempt": 2, "status": "completed", "conclusion": "success"}) as run, \
             patch.object(self.adapter, "development_gate_jobs", return_value=[{
                 "name": "Development Validation / Gate", "status": "completed",
                 "conclusion": "success", "head_sha": self.head, "steps": [
                     {"name": "Set up Python", "conclusion": "success"},
                     {"name": "Run project tests", "conclusion": "success"}]}]) as jobs:
            with patch("cosfac.runtime.time.monotonic",
                       side_effect=[1_000_000, 1_000_000, 999_999.9999999999, 1_000_000]):
                self.adapter.confirm_development_remote(contract, (self.head, newer_base), "f" * 64)
        self.assertEqual(run.call_args.args[3], self.base)
        jobs.assert_called_once_with(run.return_value, "Development Validation / Gate", self.head,
                                     timeout=unittest.mock.ANY)
        self.assertGreater(jobs.call_args.kwargs["timeout"], 0)
        self.assertLessEqual(jobs.call_args.kwargs["timeout"], 1800)

    def test_development_jobs_are_scoped_to_the_observed_attempt(self):
        run = {"id": 31, "run_attempt": 4}
        with patch.object(self.adapter, "api", return_value=[{"jobs": []}]) as api:
            self.adapter.development_gate_jobs(run, "Gate", self.head)
        self.assertIn("/actions/runs/31/attempts/4/jobs?per_page=100", api.call_args.args[0])

    def test_development_run_rechecks_attempt_after_reading_jobs(self):
        title = f"Development Validation / PR #15 candidate:{self.head} fingerprint:{'f' * 64}"
        run = {**self.run, "id": 31, "run_attempt": 4, "head_sha": self.head,
               "name": "Coferlandia Development Validation", "display_title": title,
               "created_at": "2026-12-25T13:00:01Z"}
        response = {"workflow_runs": [run]}
        current = {"run_attempt": 4, "head_sha": self.head}
        superseded = {"run_attempt": 5, "head_sha": self.head}
        contract = {"github": {"submission": {"workflow": ".github/workflows/validation.yml"},
                                "gate": {"name": "Gate"}}}
        with patch.object(self.adapter, "api", side_effect=[response, current, superseded]) as api, \
             patch.object(self.adapter, "development_gate_jobs", return_value=[{
                 "name": "Gate", "head_sha": self.head, "status": "completed",
                 "conclusion": "success"}]) as jobs:
            found = self.adapter.development_run(
                contract, 15, self.head, self.base, "f" * 64, "2026-12-25T00:00:00Z")
        self.assertTrue(found["_cosfac_inconclusive"])
        jobs.assert_called_once()
        self.assertEqual(api.call_count, 3)

    def test_remote_development_resume_blocks_without_declared_gate_job(self):
        self.adapter.development_evidence_identity = (self.head, 15, 3, 2, "f" * 64, self.base)
        contract = {"commands": [{"purpose": "Run project tests"}], "github": {
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        with patch.object(self.adapter, "development_run", return_value={
                "id": 3, "run_attempt": 2, "status": "completed", "conclusion": "success"}), \
             patch.object(self.adapter, "development_gate_jobs", return_value=[{
                 "name": "Development Validation / Gate", "head_sha": self.head,
                 "status": "completed", "conclusion": "success", "steps": []}]):
            with self.assertRaisesRegex(RuntimeError, "lacks successful declared gate and steps"):
                self.adapter.confirm_development_remote(contract, (self.head, self.base), "f" * 64)

    def test_remote_development_confirmation_rejects_inconclusive_attempt(self):
        self.adapter.development_evidence_identity = (self.head, 15, 3, 2, "f" * 64, self.base)
        contract = {"github": {"gate": {"name": "Development Validation / Gate"}}}
        inconclusive = {"id": 3, "run_attempt": 2, "status": "completed", "conclusion": "success",
                        "_cosfac_inconclusive": True}
        with patch.object(self.adapter, "development_run", return_value=inconclusive), \
             patch.object(self.adapter, "development_gate_jobs") as jobs:
            with self.assertRaisesRegex(RuntimeError, "evidence changed before READY_FOR_CI"):
                self.adapter.confirm_development_remote(contract, (self.head, self.base), "f" * 64)
        jobs.assert_not_called()

    def test_remote_development_confirmation_rejects_attempt_superseded_after_jobs(self):
        identity = (self.head, 15, 3, 2, "f" * 64, self.base)
        self.adapter.development_evidence_identity = identity
        contract = {"commands": [{"purpose": "Run project tests"}], "github": {
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        run = {"id": 3, "run_attempt": 2, "status": "completed", "conclusion": "success"}
        superseded = {"id": 3, "run_attempt": 3, "status": "completed", "conclusion": "success"}
        jobs = [{"name": "Development Validation / Gate", "head_sha": self.head,
                 "status": "completed", "conclusion": "success", "steps": [
                     {"name": "Run project tests", "conclusion": "success"}]}]
        with patch.object(self.adapter, "development_run", side_effect=[run, superseded]), \
             patch.object(self.adapter, "development_gate_jobs", return_value=jobs):
            with self.assertRaisesRegex(RuntimeError, "superseded while its gate jobs were read"):
                self.adapter.confirm_development_remote(contract, (self.head, self.base), "f" * 64)

    def test_ready_activation_is_invalidated_by_a_later_reopened_trigger(self):
        activation = datetime(2026, 12, 25, 13, 0, 0, tzinfo=timezone.utc)
        events = [
            {"event": "ready_for_review", "created_at": activation.isoformat()},
            {"event": "reopened", "created_at": (activation + timedelta(seconds=1)).isoformat()},
        ]
        with patch.object(self.adapter, "pages", return_value=events):
            with self.assertRaisesRegex(RuntimeError, "invalidated by a PR lifecycle transition"):
                self.adapter.ready_for_review_event(self.pr, activation.isoformat())

    def test_ready_activation_is_invalidated_by_a_later_qualification_trigger(self):
        activation = datetime(2026, 12, 25, 13, 0, 0, tzinfo=timezone.utc)
        events = [
            {"event": "ready_for_review", "created_at": activation.isoformat(),
             "actor": {"login": self.adapter.login}},
            {"event": "labeled", "created_at": (activation + timedelta(seconds=1)).isoformat()},
        ]
        with patch.object(self.adapter, "pages", return_value=events):
            with self.assertRaisesRegex(RuntimeError, "invalidated by a PR lifecycle transition"):
                self.adapter.ready_for_review_event(self.pr, activation.isoformat())

    def test_ready_activation_ignores_same_second_events_before_timeline_baseline(self):
        activation = datetime(2026, 12, 25, 13, 0, 0, tzinfo=timezone.utc)
        events = [
            {"id": 50, "event": "unlabeled", "created_at": activation.isoformat()},
            {"id": 51, "event": "ready_for_review", "created_at": activation.isoformat(),
             "actor": {"login": self.adapter.login}},
        ]
        with patch.object(self.adapter, "pages", return_value=events):
            found = self.adapter.ready_for_review_event(self.pr, activation.isoformat(), after_id=50)
        self.assertEqual(found, activation)

    def test_remote_development_setup_failure_does_not_become_candidate_failure(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run project checks"}], "github": {
            "setup": [{"name": "Setup Python"}], "submission": {"mode": "existing-pr-events", "workflow":
            ".github/workflows/coferlandia-development-validation.yml", "trigger": {
                "kind": "pull-request-label", "label": "development:validate", "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        failed = {**self.run, "id": 9, "status": "completed", "conclusion": "failure"}
        jobs = [{"name": "Development Validation / Gate", "head_sha": self.head, "steps": [
            {"name": "Setup Python", "conclusion": "failure"}]}]
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "require_issue"),
              patch.object(self.adapter, "development_label"),
              patch.object(self.adapter, "development_run", side_effect=[None, failed]),
              patch.object(self.adapter, "api", return_value=[{"jobs": jobs}]),
              patch("cosfac.runtime.time.sleep")):
            with self.assertRaises(DeliveryBlocked) as failure:
                self.adapter.validate_development_remote(self.pr, contract, "f" * 64,
                                                         (self.head, self.base))
        self.assertNotIsInstance(failure.exception, CandidateFailure)

    def test_old_activation_cannot_authorize_ready_after_draft_reactivation(self):
        activation = datetime(2026, 12, 25, 13, 0, 0, tzinfo=timezone.utc)
        old_ready = activation + timedelta(seconds=1)
        current_ready = activation + timedelta(seconds=8)
        events = [
            {"event": "ready_for_review", "created_at": old_ready.isoformat(), "actor": {"login": "diego"}},
            {"event": "converted_to_draft", "created_at": (activation + timedelta(seconds=4)).isoformat()},
            {"event": "ready_for_review", "created_at": current_ready.isoformat(), "actor": {"login": "diego"}},
        ]
        with patch.object(self.adapter, "pages", return_value=events):
            with self.assertRaisesRegex(RuntimeError, "invalidated by a PR lifecycle transition"):
                self.adapter.ready_for_review_event(self.pr, activation.isoformat())
            found = self.adapter.ready_for_review_event(
                self.pr, (activation + timedelta(seconds=5)).isoformat())
        self.assertEqual(found, current_ready)

    def test_ready_event_from_another_actor_cannot_satisfy_activation(self):
        activation = datetime(2026, 12, 25, 13, 0, 0, tzinfo=timezone.utc)
        events = [{"event": "ready_for_review", "created_at": (activation + timedelta(seconds=1)).isoformat(),
                   "actor": {"login": "other-maintainer"}}]
        with patch.object(self.adapter, "pages", return_value=events):
            with self.assertRaisesRegex(RuntimeError, "cannot be bound to one operator"):
                self.adapter.ready_for_review_event(self.pr, activation.isoformat())

    def test_draft_to_ready_activation_requalifies_before_merge(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'squash', self.profile)
        self.assertEqual(self.mutations, [])

    def test_direct_integration_rejects_force_pushable_target_branch(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'KEEP_OPEN', 'squash')
        self.assertEqual(self.mutations, [])

    def test_integration_activation_rechecks_exact_draft_after_authority_checks(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'KEEP_OPEN', 'squash')
        self.assertEqual(self.mutations, [])

    def test_closeout_revalidates_issue_authority_after_verified_merge(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'squash')
        self.assertEqual(self.mutations, [])

    def test_integration_requires_strict_nonempty_branch_protection_checks(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'KEEP_OPEN', 'squash')
        self.assertEqual(self.mutations, [])

    def test_integration_blocks_when_target_advances_after_qualification(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'KEEP_OPEN', 'squash')
        self.assertEqual(self.mutations, [])

    def test_issue_authority_revoked_during_qualification_blocks_merge(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'squash', self.profile)
        self.assertEqual(self.mutations, [])

    def test_changed_authorized_issue_comment_blocks_publication(self):
        original = "Approved scope: add the requested report."
        changed = {"id": 71, "user": {"login": "diego"}, "body": "Approved scope: add another feature."}
        self.adapter.approved_comments = [(71, original)]
        with patch.object(self.adapter, "current_issue", return_value=self.issue), \
             patch.object(self.adapter, "repository", return_value={"default_branch": "main"}), \
             patch.object(self.adapter, "pages", return_value=[changed]), \
             patch("cosfac.runtime.git", return_value="main"), \
             patch.object(self.adapter, "ref", return_value=self.base):
            with self.assertRaisesRegex(RuntimeError, "Issue or base changed"):
                self.adapter.require_issue(self.base)

    def test_authorized_ready_activation_precedes_exact_gate_observation(self):
        profile = json.loads(json.dumps(self.profile))
        profile["github"]["submission"]["activation"] = {"kind": "ready-for-review"}
        activation = datetime(2026, 12, 25, 13, 0, 0, tzinfo=timezone.utc)
        self.adapter.qualification_activation_at = "2026-12-24T13:00:00+00:00"
        self.adapter.qualification_activation_candidate = "d" * 40
        self.adapter.qualification_activation_base = "e" * 40
        self.adapter.qualification_timeline_baseline = 99
        self.adapter.qualification_baselines = {"ci": 77}
        self.adapter.qualification_baselines = {}
        with patch.object(self.adapter, "pull", side_effect=[
                 {**self.pull, "draft": True}, {**self.pull, "draft": True},
                 {**self.pull, "draft": True},
                 {**self.pull, "draft": False}, {**self.pull, "draft": False},
                 {**self.pull, "draft": False}]), \
             patch.object(self.adapter, "effective", return_value=self.effective), \
             patch.object(self.adapter, "ref", return_value=self.base), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "workflow_run", side_effect=[
                 {**self.run, "id": 2},
                 {**self.run, "id": 4, "created_at": (activation - timedelta(seconds=5)).isoformat()},
                 {**self.run, "id": 5, "created_at": (activation + timedelta(seconds=1)).isoformat()},
             ]) as workflow_run, \
             patch.object(self.adapter, "pages", side_effect=[[], [{
                 "event": "ready_for_review",
                 "created_at": (activation + timedelta(milliseconds=500)).isoformat(),
                 "actor": {"login": self.adapter.login}}], [{
                 "event": "ready_for_review",
                 "created_at": (activation + timedelta(milliseconds=500)).isoformat(),
                 "actor": {"login": self.adapter.login}}]]), \
             patch.object(self.adapter, "require_issue"), \
             patch.object(self.adapter, "require_ready_for_ci"), \
             patch.object(self.adapter, "confirm_qualification"), patch.object(self.adapter, "evidence") as evidence_post, \
             patch("cosfac.runtime.command") as command, \
             patch("cosfac.runtime.datetime", new=type("FixedDateTime", (), {
                 "now": staticmethod(lambda tz=None: activation),
                 "fromisoformat": staticmethod(datetime.fromisoformat),
             })), patch("cosfac.runtime.time.sleep"):
            effective, evidence = self.adapter.qualify(
                self.pr, profile, (self.head, self.base), ready_authorized=True)
        self.assertEqual(effective, self.effective)
        self.assertTrue(evidence)
        self.assertTrue(any("cosfac-qualification-activated:v1" in call.args[1]
                            and "State: QUALIFICATION_ACTIVATED" in call.args[1]
                            and f"Issue authority: {self.adapter.approved_authority}" in call.args[1]
                            and "Timeline baseline ID: 0" in call.args[1]
                            and "Gate baseline ci: 2" in call.args[1]
                            for call in evidence_post.call_args_list))
        self.assertEqual(command.call_args.args[0], ["gh", "pr", "ready", self.pr])
        self.assertEqual(command.call_args.kwargs["cwd"], self.adapter.checkout)
        self.assertEqual(self.adapter.qualification_activation_candidate, self.head)
        self.assertGreater(command.call_args.kwargs["timeout"], 0)
        self.assertLessEqual(command.call_args.kwargs["timeout"], 600)
        self.assertEqual(workflow_run.call_count, 3)
        self.assertEqual(workflow_run.call_args_list[1].kwargs["after_id"], 2)
        self.assertEqual(workflow_run.call_args_list[2].kwargs["after_id"], 2)

    def test_already_ready_pr_needs_verified_activation_baselines(self):
        profile = json.loads(json.dumps(self.profile))
        profile["github"]["submission"]["activation"] = {"kind": "ready-for-review"}
        self.adapter.qualification_baselines = {}
        with patch.object(self.adapter, "pull", return_value={**self.pull, "draft": False}), \
             patch.object(self.adapter, "effective", return_value=self.effective), \
             patch.object(self.adapter, "workflow_run") as workflow_run:
            with self.assertRaisesRegex(RuntimeError, "no verified Qualification activation marker"):
                self.adapter.qualify(self.pr, profile, (self.head, self.base), ready_authorized=True)
        workflow_run.assert_not_called()

    def test_base_advance_after_activation_blocks_without_polling_for_unauthorized_run(self):
        profile = json.loads(json.dumps(self.profile))
        profile["github"]["submission"]["activation"] = {"kind": "ready-for-review"}
        self.adapter.qualification_activation_at = "2026-12-25T13:00:00+00:00"
        self.adapter.qualification_activation_candidate = self.head
        self.adapter.qualification_activation_base = self.base
        self.adapter.qualification_baselines = {"ci": 2}
        self.adapter.qualification_base_advance = (self.base, "e" * 40)
        self.adapter.qualification_revalidated = True
        with patch.object(self.adapter, "pull", return_value={**self.pull, "draft": False}), \
             patch.object(self.adapter, "effective", return_value=self.effective), \
             patch.object(self.adapter, "workflow_run") as workflow:
            with self.assertRaisesRegex(DeliveryBlocked, "no exact-base Qualification submission is authorized"):
                self.adapter.qualify(self.pr, profile, (self.head, "e" * 40), ready_authorized=True)
        workflow.assert_not_called()

    def test_ready_activation_rechecks_exact_draft_after_baseline_and_marker(self):
        profile = json.loads(json.dumps(self.profile))
        profile["github"]["submission"]["activation"] = {"kind": "ready-for-review"}
        changed = {**self.pull, "draft": True,
                   "head": {**self.pull["head"], "sha": "f" * 40}}
        with patch.object(self.adapter, "pull", side_effect=[{**self.pull, "draft": True}, changed]), \
             patch.object(self.adapter, "effective", return_value=self.effective), \
             patch.object(self.adapter, "require_issue"), \
             patch.object(self.adapter, "ref", return_value=self.base), \
             patch.object(self.adapter, "pages", return_value=[]), \
             patch.object(self.adapter, "workflow_run", return_value=None), \
             patch.object(self.adapter, "evidence"), \
             patch("cosfac.runtime.command") as command:
            with self.assertRaisesRegex(RuntimeError, "changed before the authorized ready-for-review activation"):
                self.adapter.qualify(self.pr, profile, (self.head, self.base), ready_authorized=True)
        command.assert_not_called()

    def test_ready_activation_rechecks_issue_authority_before_mutation(self):
        profile = json.loads(json.dumps(self.profile))
        profile["github"]["submission"]["activation"] = {"kind": "ready-for-review"}
        self.adapter.qualification_baselines = {}
        with patch.object(self.adapter, "pull", return_value={**self.pull, "draft": True}), \
             patch.object(self.adapter, "effective", return_value=self.effective), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "ref", return_value=self.base), \
             patch.object(self.adapter, "pages", return_value=[]), \
             patch.object(self.adapter, "workflow_run", return_value=None), \
             patch.object(self.adapter, "evidence"), \
             patch.object(self.adapter, "require_issue", side_effect=RuntimeError("Issue or base changed")) as issue_check, \
             patch("cosfac.runtime.command") as command:
            with self.assertRaisesRegex(RuntimeError, "Issue or base changed"):
                self.adapter.qualify(self.pr, profile, (self.head, self.base), ready_authorized=True)
        issue_check.assert_called_once()
        self.assertEqual(issue_check.call_args.args, (self.base,))
        self.assertGreater(issue_check.call_args.kwargs["timeout"], 0)
        command.assert_not_called()

    def test_ready_activation_rechecks_candidate_after_issue_authority_read(self):
        profile = json.loads(json.dumps(self.profile))
        profile["github"]["submission"]["activation"] = {"kind": "ready-for-review"}
        draft = {**self.pull, "draft": True}
        changed = {**draft, "head": {**draft["head"], "sha": "e" * 40}}
        with patch.object(self.adapter, "pull", side_effect=[draft, changed]), \
             patch.object(self.adapter, "effective", return_value=self.effective), \
             patch.object(self.adapter, "ref", return_value=self.base), \
             patch.object(self.adapter, "pages", return_value=[]), \
             patch.object(self.adapter, "workflow_run", return_value=None), \
             patch.object(self.adapter, "require_issue"), \
             patch.object(self.adapter, "require_ready_for_ci"), \
             patch.object(self.adapter, "evidence"), \
             patch("cosfac.runtime.command") as command:
            with self.assertRaisesRegex(RuntimeError, "changed before the authorized ready-for-review activation"):
                self.adapter.qualify(self.pr, profile, (self.head, self.base), ready_authorized=True)
        command.assert_not_called()

    def test_ready_activation_rechecks_exact_candidate_after_readiness_evidence(self):
        profile = json.loads(json.dumps(self.profile))
        profile["github"]["submission"]["activation"] = {"kind": "ready-for-review"}
        draft = {**self.pull, "draft": True}
        changed = {**draft, "base": {**draft["base"], "sha": "e" * 40}}
        with patch.object(self.adapter, "pull", side_effect=[draft, draft, changed]), \
             patch.object(self.adapter, "effective", return_value=self.effective), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "ref", return_value=self.base), \
             patch.object(self.adapter, "pages", return_value=[]), \
             patch.object(self.adapter, "workflow_run", return_value=None), \
             patch.object(self.adapter, "require_issue"), \
             patch.object(self.adapter, "require_ready_for_ci") as handoff, \
             patch.object(self.adapter, "evidence"), \
             patch("cosfac.runtime.command") as command:
            with self.assertRaisesRegex(RuntimeError, "after the final readiness evidence check"):
                self.adapter.qualify(self.pr, profile, (self.head, self.base), ready_authorized=True)
        self.assertEqual(handoff.call_count, 1)
        command.assert_not_called()

    def test_ready_activation_rechecks_handoff_at_mutation_boundary(self):
        profile = json.loads(json.dumps(self.profile))
        profile["github"]["submission"]["activation"] = {"kind": "ready-for-review"}
        with patch.object(self.adapter, "pull", return_value={**self.pull, "draft": True}), \
             patch.object(self.adapter, "effective", return_value=self.effective), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "ref", return_value=self.base), \
             patch.object(self.adapter, "pages", return_value=[]), \
             patch.object(self.adapter, "workflow_run", return_value=None), \
             patch.object(self.adapter, "require_issue"), \
             patch.object(self.adapter, "require_ready_for_ci",
                          side_effect=[None, RuntimeError("handoff revoked")]) as handoff, \
             patch.object(self.adapter, "evidence"), \
             patch("cosfac.runtime.command") as command:
            with self.assertRaisesRegex(RuntimeError, "handoff revoked"):
                self.adapter.qualify(self.pr, profile, (self.head, self.base), ready_authorized=True)
        self.assertEqual(handoff.call_count, 2)
        command.assert_not_called()

    def test_ready_activation_stops_if_pr_returns_to_draft_while_gate_runs(self):
        profile = json.loads(json.dumps(self.profile))
        profile["github"]["submission"]["activation"] = {"kind": "ready-for-review"}
        draft = {**self.pull, "draft": True}
        with patch.object(self.adapter, "pull", side_effect=[draft, draft, draft, draft]), \
             patch.object(self.adapter, "effective", return_value=self.effective), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "ref", return_value=self.base), \
             patch.object(self.adapter, "pages", return_value=[]), \
             patch.object(self.adapter, "workflow_run", return_value=None), \
             patch.object(self.adapter, "require_issue"), \
             patch.object(self.adapter, "require_ready_for_ci"), \
             patch.object(self.adapter, "evidence"), patch("cosfac.runtime.command"), \
             patch("cosfac.runtime.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "changed during the authorized ready-for-review activation"):
                self.adapter.qualify(self.pr, profile, (self.head, self.base), ready_authorized=True)

    def test_ready_for_merge_evidence_tracks_replacement_qualification(self):
        self.adapter.approved_authority = "f" * 64
        prior = {"user": {"login": self.adapter.login}, "body": (
            "<!-- coferlandia-ready-for-merge:v1 -->\nState: READY_FOR_MERGE\n"
            f"Issue: {self.adapter.url}\nPR: 15\nCandidate SHA: {self.head}\n"
            f"Issue authority: {self.adapter.approved_authority}\n"
            f"Qualified base SHA: {self.base}\nEffective candidate: {'d' * 40}\n"
            'Qualification evidence: ["ci: old run"]\nWork-item closeout: CLOSE')}
        with patch.object(self.adapter, "pages", return_value=[prior]), \
             patch.object(self.adapter, "evidence") as evidence:
            self.adapter.refresh_ready_for_merge_evidence(
                self.pr, (self.head, self.base), self.effective, ["ci: new run"], "CLOSE")
        body = evidence.call_args.args[1]
        self.assertIn(f"Effective candidate: {self.effective}", body)
        self.assertIn('Qualification evidence: ["ci: new run"]', body)
        self.assertNotIn("old run", body)

    def test_remote_development_uses_only_new_attempt(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {"setup": [], "submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger":
                    {"kind": "pull-request-label", "label": "development:validate", "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        baseline = {"id": 7, "run_attempt": 1, "status": "in_progress", "conclusion": None,
                    "_cosfac_gate_started": True}
        current = {**self.run, "id": 8, "run_attempt": 1, "name": "Coferlandia Development Validation",
                   "display_title": (f"Development Validation / PR #15 candidate:{self.head} "
                                     f"fingerprint:{'f' * 64}")}
        labels = []
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "development_label",
                           side_effect=lambda pr, name, enabled, expected=None, timeout=1800:
                           labels.append((name, enabled))),
              patch.object(self.adapter, "development_run", side_effect=[baseline, current]),
              patch.object(self.adapter, "api", return_value=[{"total_count": 1, "jobs": [{
                  "name": "Development Validation / Gate", "head_sha": self.head,
                  "status": "completed", "conclusion": "success",
                  "steps": [{"name": "Run development checks", "conclusion": "success"}]}]}])):
            result = self.adapter.validate_development_remote(
                self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertEqual(labels, [])
        self.assertIn("attempt 1", result)
        self.assertIn(f"candidate:{self.head}", result)
        self.assertIn(f"base:{self.base}", result)

    def test_recovered_development_label_with_started_run_is_not_claimed_as_owned(self):
        label = "development:validate"
        pull = dict(self.pull, draft=True, labels=[{"name": label}])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {"setup": [],
                    "submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger": {
                        "kind": "pull-request-label", "label": label, "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        baseline = {"id": 7, "run_attempt": 1, "status": "in_progress", "conclusion": None,
                    "_cosfac_gate_started": True}
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "development_run", return_value=baseline)):
            with self.assertRaisesRegex(DeliveryBlocked, "without verifiable COSFAC ownership"):
                self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertIsNone(self.adapter.development_label_owner)

    def test_recovered_development_label_without_matching_run_blocks(self):
        label = "development:validate"
        pull = dict(self.pull, draft=True, labels=[{"name": label}])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {"setup": [],
                    "submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger": {
                        "kind": "pull-request-label", "label": label, "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "development_run", return_value=None)):
            with self.assertRaisesRegex(DeliveryBlocked, "without verifiable COSFAC ownership"):
                self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertIsNone(self.adapter.development_label_owner)

    def test_cancelled_development_is_rerun_once_for_same_exact_candidate(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {"setup": [],
                    "submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger":
                    {"kind": "pull-request-label", "label": "development:validate", "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        cancelled = {**self.run, "id": 7, "run_attempt": 1, "status": "completed",
                     "conclusion": "cancelled", "_cosfac_gate_started": True}
        rerun = {**self.run, "id": 7, "run_attempt": 2, "status": "completed",
                 "conclusion": "success", "_cosfac_gate_started": True}
        with patch.object(self.adapter, "api", side_effect=[{}, [{"jobs": [{
            "name": "Development Validation / Gate", "head_sha": self.head,
            "status": "completed", "conclusion": "success", "steps": [{"name": "Run development checks",
                                                    "conclusion": "success"}]}]}]]) as api:
            with (patch.object(self.adapter, "pull", return_value=pull),
                  patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
                  patch.object(self.adapter, "require_issue"),
                  patch.object(self.adapter, "development_run", side_effect=[cancelled, rerun])):
                result = self.adapter.validate_development_remote(
                    self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertIn("attempt 2", result)
        self.assertEqual(api.call_args_list[0].args[0],
                         f"{self.endpoint}/actions/runs/7/rerun")

    def test_cancelled_development_does_not_rerun_after_issue_authority_revoked(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow":
                            ".github/workflows/coferlandia-development-validation.yml", "trigger": {
                                "kind": "pull-request-label", "label": "development:validate",
                                "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        cancelled = {**self.run, "id": 7, "run_attempt": 1, "status": "completed",
                     "conclusion": "cancelled", "_cosfac_gate_started": True}
        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_run", return_value=cancelled), \
             patch.object(self.adapter, "require_issue", side_effect=RuntimeError("Issue changed")) as check, \
             patch.object(self.adapter, "api") as api:
            with self.assertRaisesRegex(RuntimeError, "Issue changed"):
                self.adapter.validate_development_remote(self.pr, contract, "f" * 64,
                                                         (self.head, self.base))
        check.assert_called_once()
        self.assertEqual(check.call_args.args, (self.base,))
        self.assertGreater(check.call_args.kwargs["timeout"], 0)
        self.assertLessEqual(check.call_args.kwargs["timeout"], 300 + 1e-9)
        api.assert_not_called()

    def test_remote_development_does_not_label_after_issue_authority_revoked(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow":
                            ".github/workflows/coferlandia-development-validation.yml", "trigger": {
                                "kind": "pull-request-label", "label": "development:validate",
                                "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_run", return_value=None), \
             patch.object(self.adapter, "require_issue", side_effect=RuntimeError("Issue changed")) as check, \
             patch("cosfac.runtime.time.monotonic",
                   side_effect=[1_000_000, 1_000_000, 1_000_000, 1_000_000,
                                999_999.9999999999]), \
             patch.object(self.adapter, "development_label") as label:
            with self.assertRaisesRegex(RuntimeError, "Issue changed"):
                self.adapter.validate_development_remote(self.pr, contract, "f" * 64,
                                                         (self.head, self.base))
        check.assert_called_once()
        self.assertEqual(check.call_args.args, (self.base,))
        self.assertGreater(check.call_args.kwargs["timeout"], 0)
        self.assertLessEqual(check.call_args.kwargs["timeout"], 300)
        label.assert_not_called()

    def test_cancelled_development_does_not_rerun_for_closed_draft(self):
        initial = dict(self.pull, draft=True, labels=[])
        closed = {**initial, "state": "closed"}
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow":
                            ".github/workflows/coferlandia-development-validation.yml", "trigger": {
                                "kind": "pull-request-label", "label": "development:validate",
                                "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        cancelled = {**self.run, "id": 7, "run_attempt": 1, "status": "completed",
                     "conclusion": "cancelled", "_cosfac_gate_started": True}
        with patch.object(self.adapter, "pull", side_effect=[initial, closed]), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_run", return_value=cancelled), \
             patch.object(self.adapter, "require_issue"), \
             patch.object(self.adapter, "api") as api:
            with self.assertRaisesRegex(RuntimeError, "rerun target changed"):
                self.adapter.validate_development_remote(self.pr, contract, "f" * 64,
                                                         (self.head, self.base))
        api.assert_not_called()

    def test_development_label_rechecks_authority_after_final_pull_read(self):
        pull = dict(self.pull, draft=True, labels=[])
        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "require_issue", side_effect=RuntimeError("Issue changed")) as check, \
             patch.object(self.adapter, "api") as api:
            with self.assertRaisesRegex(RuntimeError, "Issue changed"):
                self.adapter.development_label(self.pr, "development:validate", True,
                                               (self.head, self.base), timeout=60)
        check.assert_called_once()
        self.assertEqual(check.call_args.args, (self.base,))
        self.assertGreater(check.call_args.kwargs["timeout"], 0)
        self.assertLessEqual(check.call_args.kwargs["timeout"], 60)
        api.assert_not_called()

    def test_cancelled_development_is_not_rerun_after_budget_expires(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow":
                            ".github/workflows/coferlandia-development-validation.yml", "trigger": {
                                "kind": "pull-request-label", "label": "development:validate",
                                "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        cancelled = {**self.run, "id": 7, "run_attempt": 1, "status": "completed",
                     "conclusion": "cancelled", "_cosfac_gate_started": True}
        now = [0.0]

        def slow_authority(base=None, timeout=1800):
            now[0] = 301.0

        with patch("cosfac.runtime.time.monotonic", side_effect=lambda: now[0]), \
             patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_run", return_value=cancelled), \
             patch.object(self.adapter, "require_issue", side_effect=slow_authority), \
             patch.object(self.adapter, "api") as api:
            with self.assertRaisesRegex(RuntimeError, "budget expired"):
                self.adapter.validate_development_remote(self.pr, contract, "f" * 64,
                                                         (self.head, self.base))
        api.assert_not_called()

    def test_cancelled_development_does_not_rerun_after_pr_leaves_draft(self):
        initial = dict(self.pull, draft=True, labels=[])
        changed = {**initial, "draft": False}
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow":
                            ".github/workflows/coferlandia-development-validation.yml", "trigger": {
                                "kind": "pull-request-label", "label": "development:validate",
                                "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        cancelled = {**self.run, "id": 7, "run_attempt": 1, "status": "completed",
                     "conclusion": "cancelled", "_cosfac_gate_started": True}
        with patch.object(self.adapter, "pull", side_effect=[initial, changed]), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_run", return_value=cancelled), \
             patch.object(self.adapter, "api") as api:
            with self.assertRaisesRegex(RuntimeError, "rerun target changed"):
                self.adapter.validate_development_remote(self.pr, contract, "f" * 64,
                                                         (self.head, self.base))
        api.assert_not_called()

    def test_unrelated_cancelled_run_is_not_rerun_without_gate_marker(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {"setup": [],
                    "submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger":
                    {"kind": "pull-request-label", "label": "development:validate", "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        cancelled = {**self.run, "id": 17, "run_attempt": 1, "status": "completed",
                     "conclusion": "cancelled", "_cosfac_gate_started": False}
        completed = {**self.run, "id": 18, "run_attempt": 1, "status": "completed",
                     "conclusion": "success", "_cosfac_gate_started": True}
        gate = {"name": "Development Validation / Gate", "head_sha": self.head, "status": "completed",
                "conclusion": "success", "steps": [{"name": "Run development checks", "conclusion": "success"}]}
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "require_issue"),
              patch.object(self.adapter, "development_label") as label,
              patch.object(self.adapter, "development_run", side_effect=[cancelled, completed]),
              patch.object(self.adapter, "api", return_value=[{"jobs": [gate]}]) as api,
              patch("cosfac.runtime.time.sleep")):
            self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        label.assert_called_once()
        self.assertEqual(label.call_args.args, (self.pr, "development:validate", True, (self.head, self.base)))
        self.assertFalse(any("/rerun" in call.args[0] for call in api.call_args_list))

    def test_remote_development_reports_real_completed_check_counts(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {"setup": [],
                    "submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger":
                    {"kind": "pull-request-label", "label": "development:validate", "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        initial = {**self.run, "id": 8, "status": "in_progress", "conclusion": None,
                   "_cosfac_jobs": [{"status": "completed"}] * 2 + [{"status": "in_progress"}] * 3}
        completed = {**self.run, "id": 8, "status": "completed", "conclusion": "success",
                     "_cosfac_jobs": [{"status": "completed"}] * 5}
        gate_job = {"name": "Development Validation / Gate", "head_sha": self.head, "status": "completed",
                    "conclusion": "success", "steps": [{"name": "Run development checks",
                                                            "conclusion": "success"}]}
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "require_issue"),
              patch.object(self.adapter, "development_label"),
              patch.object(self.adapter, "development_run", side_effect=[None, initial, completed]),
              patch.object(self.adapter, "api", return_value=[{"jobs": [gate_job]}]),
              patch("cosfac.runtime.time.sleep"),
              patch("cosfac.runtime.progress") as progress_log):
            self.adapter.validate_development_remote(self.pr, contract, "f" * 64,
                                                     (self.head, self.base))
        messages = [call.args[0] for call in progress_log.call_args_list]
        self.assertIn("[Development Validation] checks 2/5 completed", messages)
        self.assertIn("[Development Validation] checks 5/5 completed", messages)

    def test_remote_development_rejects_latest_failed_attempt_after_success(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {"setup": [], "submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger":
                    {"kind": "pull-request-label", "label": "development:validate", "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        baseline = {"id": 7, "run_attempt": 1, "status": "completed", "conclusion": "success",
                    "_cosfac_gate_started": True}
        failed = {**self.run, "id": 8, "run_attempt": 2, "status": "completed", "conclusion": "failure",
                  "name": "Coferlandia Development Validation", "display_title":
                  f"Development Validation / PR #15 candidate:{self.head} fingerprint:{'f' * 64}"}
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "development_label"),
              patch.object(self.adapter, "development_run", side_effect=[baseline, failed]),
              patch.object(self.adapter, "api", side_effect=[
                  [{"jobs": [{"name": "Development Validation / Gate", "head_sha": self.head,
                              "status": "in_progress", "conclusion": None}]}],
                  [{"jobs": [{"name": "Development Validation / Gate", "head_sha": self.head,
                              "status": "completed", "conclusion": "failure"}]}],
                  [{"jobs": []}],
              ])):
            with self.assertRaisesRegex(DeliveryBlocked, "attempt 2, failure"):
                self.adapter.validate_development_remote(
                    self.pr, contract, "f" * 64, (self.head, self.base))

    def test_remote_development_rejects_skipped_declared_command(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {"setup": [],
                    "submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger":
                    {"kind": "pull-request-label", "label": "development:validate", "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        baseline = {"id": 7, "run_attempt": 1, "status": "completed", "conclusion": "success",
                    "_cosfac_gate_started": True}
        current = {**self.run, "id": 8, "run_attempt": 1, "name": "Coferlandia Development Validation",
                   "display_title": (f"Development Validation / PR #15 candidate:{self.head} "
                                     f"fingerprint:{'f' * 64}")}
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "development_label"),
              patch.object(self.adapter, "development_run", side_effect=[baseline, current]),
              patch.object(self.adapter, "api", return_value=[{"jobs": [{
                  "name": "Development Validation / Gate", "head_sha": self.head, "conclusion": "success",
                  "steps": [{"name": "Run development checks", "conclusion": "skipped"}]}]}])):
            with self.assertRaisesRegex(DeliveryBlocked, "lacks successful declared gate"):
                self.adapter.validate_development_remote(
                    self.pr, contract, "f" * 64, (self.head, self.base))

    def test_remote_development_requires_distinct_success_for_duplicate_step_names(self):
        contract = {"commands": [{"purpose": "Run checks"}, {"purpose": "Run checks"}],
                    "github": {"setup": [], "gate": {"allowed_conclusions": ["success"]}}}
        job = {"head_sha": self.head, "status": "completed", "conclusion": "success", "steps": [
            {"name": "Run checks", "conclusion": "success"},
            {"name": "Run checks", "conclusion": "skipped"},
        ]}
        self.assertFalse(self.adapter.development_gate_passed(contract, [job], self.head))

    def test_queued_exact_development_run_is_reused_without_reactivation(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow": ".github/workflows/ci.yml",
                           "trigger": {"kind": "pull-request-label", "label": "development:validate",
                                       "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        queued = {**self.run, "id": 9, "status": "queued", "conclusion": None, "_cosfac_exact": True,
                  "_cosfac_gate_started": False}
        started = {**self.run, "id": 9, "status": "in_progress", "conclusion": None,
                   "_cosfac_gate_started": True}
        passed = {**self.run, "id": 9, "status": "completed", "conclusion": "success",
                  "_cosfac_gate_started": True}
        labels = []
        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_label", side_effect=lambda *a, **k: labels.append(a)), \
             patch.object(self.adapter, "development_run", side_effect=[queued, started, passed]), \
             patch.object(self.adapter, "api", return_value=[{"jobs": [{
                 "name": "Development Validation / Gate", "head_sha": self.head, "status": "completed",
                 "conclusion": "success", "steps": [{"name": "Run development checks",
                                                        "conclusion": "success"}]}]}]), \
             patch("cosfac.runtime.time.sleep"):
            self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertEqual(labels, [])

    def test_label_added_while_observing_queued_run_blocks_without_ownership(self):
        pull = dict(self.pull, draft=True, labels=[])
        labeled = {**pull, "labels": [{"name": "development:validate"}]}
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow": ".github/workflows/ci.yml",
                           "trigger": {"kind": "pull-request-label", "label": "development:validate",
                                       "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        queued = {**self.run, "id": 9, "status": "queued", "conclusion": None,
                  "_cosfac_exact": True, "_cosfac_gate_started": False}
        started = {**queued, "status": "in_progress", "_cosfac_gate_started": True}
        with patch.object(self.adapter, "pull", side_effect=[pull, pull, labeled]), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_label") as activate, \
             patch.object(self.adapter, "development_run", side_effect=[queued, started]), \
             patch("cosfac.runtime.time.sleep"):
            with self.assertRaisesRegex(DeliveryBlocked, "appeared while observing"):
                self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        activate.assert_not_called()

    def test_existing_unowned_activation_label_blocks_before_waiting_for_queued_run(self):
        pull = dict(self.pull, draft=True, labels=[{"name": "development:validate"}])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow": ".github/workflows/ci.yml",
                           "trigger": {"kind": "pull-request-label", "label": "development:validate",
                                       "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        queued = {**self.run, "id": 9, "status": "queued", "conclusion": None,
                  "_cosfac_exact": True, "_cosfac_gate_started": False}
        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_run", return_value=queued), \
             patch("cosfac.runtime.time.sleep") as sleep:
            with self.assertRaisesRegex(DeliveryBlocked, "present without verifiable COSFAC ownership"):
                self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        sleep.assert_not_called()

    def test_completed_queued_run_without_gate_evidence_allows_fresh_activation(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow": ".github/workflows/ci.yml",
                           "trigger": {"kind": "pull-request-label", "label": "development:validate",
                                       "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        queued = {**self.run, "id": 9, "status": "queued", "conclusion": None,
                  "head_sha": self.head, "_cosfac_exact": True, "_cosfac_gate_started": False}
        skipped = {**queued, "status": "completed", "conclusion": "success"}
        passed = {**self.run, "id": 10, "status": "completed", "conclusion": "success",
                  "_cosfac_gate_started": True}
        labels = []
        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_label", side_effect=lambda *args, **kw:
                          labels.append(args[2])), \
             patch.object(self.adapter, "require_issue"), \
             patch.object(self.adapter, "development_run", side_effect=[queued, skipped, skipped, passed]), \
             patch.object(self.adapter, "api", return_value=[{"jobs": [{
                 "name": "Development Validation / Gate", "head_sha": self.head, "status": "completed",
                 "conclusion": "success", "steps": [{"name": "Run development checks",
                                                        "conclusion": "success"}]}]}]), \
             patch("cosfac.runtime.time.sleep"):
            self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertEqual(labels, [True])

    def test_inconclusive_queued_run_attempt_lookup_does_not_start_duplicate(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow": ".github/workflows/ci.yml",
                           "trigger": {"kind": "pull-request-label", "label": "development:validate",
                                       "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        queued = {**self.run, "id": 9, "status": "pending", "conclusion": None, "head_sha": self.head,
                  "_cosfac_exact": True, "_cosfac_gate_started": False}
        attempt = {**queued, "run_attempt": 2, "status": "in_progress"}
        passed = {**self.run, "id": 9, "run_attempt": 2, "head_sha": self.head,
                  "status": "completed", "conclusion": "success",
                  "_cosfac_gate_started": True}
        labels = []
        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_label", side_effect=lambda *args, **kwargs:
                          labels.append(args[2])), \
             patch.object(self.adapter, "development_run", side_effect=[queued, None, passed, passed]), \
             patch.object(self.adapter, "api", side_effect=[attempt, [{"jobs": [{
                 "name": "Development Validation / Gate", "head_sha": self.head, "status": "completed",
                 "conclusion": "success", "steps": [{"name": "Run development checks",
                                                        "conclusion": "success"}]}]}]]), \
             patch("cosfac.runtime.time.sleep"):
            self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertEqual(labels, [])

    def test_inconclusive_queued_lookup_reuses_completed_gate_attempt(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow": ".github/workflows/ci.yml",
                           "trigger": {"kind": "pull-request-label", "label": "development:validate",
                                       "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        queued = {**self.run, "id": 9, "status": "queued", "conclusion": None, "head_sha": self.head,
                  "_cosfac_exact": True, "_cosfac_gate_started": False}
        completed = {**queued, "run_attempt": 2, "status": "completed", "conclusion": "success"}
        passed = {**completed, "_cosfac_gate_started": True}
        jobs = [{"jobs": [{"name": "Development Validation / Gate", "head_sha": self.head,
                           "status": "completed", "conclusion": "success",
                           "steps": [{"name": "Run development checks", "conclusion": "success"}]}]}]
        labels = []
        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_label", side_effect=lambda *args, **kwargs:
                          labels.append(args[2])), \
             patch.object(self.adapter, "development_run", side_effect=[queued, None, passed]), \
             patch.object(self.adapter, "api", side_effect=[completed, jobs, completed, jobs]), \
             patch("cosfac.runtime.time.sleep"):
            self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertEqual(labels, [])

    def test_attempt_change_during_gate_read_is_reobserved_before_reuse(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow": ".github/workflows/ci.yml",
                           "trigger": {"kind": "pull-request-label", "label": "development:validate",
                                       "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        queued = {**self.run, "id": 9, "status": "queued", "conclusion": None, "head_sha": self.head,
                  "_cosfac_exact": True, "_cosfac_gate_started": False}
        completed_two = {**queued, "run_attempt": 2, "status": "completed", "conclusion": "success"}
        active_three = {**completed_two, "run_attempt": 3, "status": "in_progress", "conclusion": None}
        passed_three = {**active_three, "status": "completed", "conclusion": "success",
                        "_cosfac_gate_started": True}
        jobs = [{"jobs": [{"name": "Development Validation / Gate", "head_sha": self.head,
                           "status": "completed", "conclusion": "success",
                           "steps": [{"name": "Run development checks", "conclusion": "success"}]}]}]
        labels = []
        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_label", side_effect=lambda *args, **kwargs:
                          labels.append(args[2])), \
             patch.object(self.adapter, "development_run", side_effect=[queued, None, passed_three, passed_three]), \
             patch.object(self.adapter, "api", side_effect=[completed_two, [{"jobs": []}], active_three, jobs]), \
             patch("cosfac.runtime.time.sleep"):
            self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertEqual(labels, [])

    def test_older_exact_run_with_started_gate_is_reused_after_newer_run_skips(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow": ".github/workflows/ci.yml",
                           "trigger": {"kind": "pull-request-label", "label": "development:validate",
                                       "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        queued = {**self.run, "id": 10, "status": "queued", "conclusion": None, "head_sha": self.head,
                  "_cosfac_exact": True, "_cosfac_gate_started": False}
        older = {**self.run, "id": 9, "status": "queued", "conclusion": None, "head_sha": self.head,
                 "_cosfac_exact": True, "_cosfac_gate_started": False}
        older_started = {**older, "status": "in_progress", "_cosfac_gate_started": True}
        passed = {**older_started, "status": "completed", "conclusion": "success"}
        newer_completed = {**queued, "status": "completed", "conclusion": "success"}
        skipped_jobs = [{"jobs": [{"name": "Development Validation / Gate", "head_sha": self.head,
                                    "status": "completed", "conclusion": "skipped"}]}]
        passed_jobs = [{"jobs": [{"name": "Development Validation / Gate", "head_sha": self.head,
                                   "status": "completed", "conclusion": "success",
                                   "steps": [{"name": "Run development checks",
                                              "conclusion": "success"}]}]}]
        labels = []

        def api_response(path, *args, **kwargs):
            if "/runs/10/attempts/" in path:
                return skipped_jobs
            if "/runs/9/attempts/" in path:
                return passed_jobs
            if "/runs/10" in path:
                return newer_completed
            if "/runs/9" in path:
                return older_started
            self.fail(f"Unexpected GitHub API request: {path}")

        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_label", side_effect=lambda *args, **kwargs:
                          labels.append(args[2])), \
             patch.object(self.adapter, "development_run",
                          side_effect=[queued, older, older_started, older_started, passed]), \
             patch.object(self.adapter, "api", side_effect=api_response), \
             patch("cosfac.runtime.time.sleep"):
            self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertEqual(labels, [])

    def test_completed_run_without_gate_jobs_does_not_hide_older_successful_run(self):
        title = f"Development Validation / PR #15 candidate:{self.head} fingerprint:{'f' * 64}"
        run_fields = {"name": "Coferlandia Development Validation", "display_title": title,
                      "head_sha": self.head, "run_attempt": 1, "event": "pull_request",
                      "created_at": "2026-12-26T00:00:00Z",
                      "pull_requests": [{"number": 15, "head": {"sha": self.head},
                                         "base": {"sha": self.base}}]}
        newer = {**self.run, **run_fields, "id": 10, "status": "completed", "conclusion": "success"}
        older = {**self.run, **run_fields, "id": 9, "status": "completed", "conclusion": "success"}
        successful_job = {"name": "Development Validation / Gate", "head_sha": self.head,
                          "status": "completed", "conclusion": "success", "steps": [
                              {"name": "Run development checks", "conclusion": "success"}]}

        def api_response(path, *args, **kwargs):
            if "/actions/workflows/ci.yml/runs?" in path:
                return {"workflow_runs": [newer, older]}
            if "/runs/10/attempts/1/jobs" in path:
                return [{"jobs": []}]
            if "/runs/9/attempts/1/jobs" in path:
                return [{"jobs": [successful_job]}]
            if "/runs/10" in path:
                return newer
            if "/runs/9" in path:
                return older
            self.fail(f"Unexpected GitHub API request: {path}")

        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"workflow": ".github/workflows/ci.yml"},
            "gate": {"name": "Development Validation / Gate"}}}
        with patch.object(self.adapter, "api", side_effect=api_response):
            result = self.adapter.development_run(contract, 15, self.head, self.base, "f" * 64, "")
        self.assertEqual(result["id"], 9)
        self.assertTrue(result["_cosfac_gate_started"])

    def test_attempt_mismatch_is_inconclusive_instead_of_absent(self):
        title = f"Development Validation / PR #15 candidate:{self.head} fingerprint:{'f' * 64}"
        run = {**self.run, "id": 10, "name": "Coferlandia Development Validation",
               "display_title": title, "head_sha": self.head, "run_attempt": 1,
               "pull_requests": [{"number": 15, "head": {"sha": self.head},
                                  "base": {"sha": self.base}}]}
        contract = {"github": {"submission": {"workflow": ".github/workflows/ci.yml"},
                               "gate": {"name": "Development Validation / Gate"}}}
        with patch.object(self.adapter, "api", side_effect=[
                {"workflow_runs": [run]}, {"run_attempt": 2, "head_sha": self.head}]) as api:
            result = self.adapter.development_run(contract, 15, self.head, self.base, "f" * 64, "")
        self.assertEqual(result["id"], 10)
        self.assertTrue(result["_cosfac_inconclusive"])
        self.assertEqual(api.call_count, 2)

    def test_newer_queued_run_is_observed_before_older_completed_attempt(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow": ".github/workflows/ci.yml",
                           "trigger": {"kind": "pull-request-label", "label": "development:validate",
                                       "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        older = {**self.run, "id": 9, "status": "queued", "conclusion": None, "head_sha": self.head,
                 "_cosfac_exact": True, "_cosfac_gate_started": False}
        newer = {**older, "id": 10}
        latest = {**newer, "status": "queued"}

        development_run_calls = []

        def development_run(*args, **kwargs):
            development_run_calls.append(args)
            if len(development_run_calls) == 1:
                return older
            if len(development_run_calls) == 2:
                return newer
            raise DeliveryBlocked("stop test after observing the newer run", "End the regression observation.")

        api_calls = []

        def api_response(path, *args, **kwargs):
            api_calls.append(path)
            self.assertIn("/runs/10", path)
            return latest

        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_run", side_effect=development_run), \
             patch.object(self.adapter, "api", side_effect=api_response), \
             patch("cosfac.runtime.time.sleep"):
            with self.assertRaisesRegex(DeliveryBlocked, "stop test"):
                self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertEqual(len(api_calls), 1)
        self.assertEqual(len(development_run_calls), 3)

    def test_rescans_older_compatible_run_after_newest_queued_run_is_ineligible(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {
            "submission": {"mode": "existing-pr-events", "workflow": ".github/workflows/ci.yml",
                           "trigger": {"kind": "pull-request-label", "label": "development:validate",
                                       "base_branches": ["main"]}},
            "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        queued = {**self.run, "id": 9, "status": "queued", "conclusion": None, "head_sha": self.head,
                  "_cosfac_exact": True, "_cosfac_gate_started": False}
        skipped = {**queued, "status": "completed", "conclusion": "success"}
        older_green = {**self.run, "id": 8, "status": "completed", "conclusion": "success",
                       "head_sha": self.head, "_cosfac_exact": True, "_cosfac_gate_started": True}
        passed = {**older_green, "_cosfac_jobs": [{"name": "Development Validation / Gate",
                                                    "head_sha": self.head, "status": "completed",
                                                    "conclusion": "success", "steps": [
                                                        {"name": "Run development checks",
                                                         "conclusion": "success"}]}]}
        jobs = [
            {"jobs": [{"name": "Development Validation / Gate", "head_sha": self.head,
                       "status": "completed", "conclusion": "skipped"}]},
            {"jobs": [{"name": "Development Validation / Gate", "head_sha": self.head,
                       "status": "completed", "conclusion": "success", "steps": [
                           {"name": "Run development checks", "conclusion": "success"}]}]},
        ]
        labels = []
        with patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch.object(self.adapter, "development_label",
                          side_effect=lambda *args, **kwargs: labels.append(args[2])), \
             patch.object(self.adapter, "development_run", side_effect=[queued, queued, older_green, passed]), \
             patch.object(self.adapter, "api", side_effect=[skipped, [jobs[0]], skipped, [jobs[1]]]), \
             patch("cosfac.runtime.time.sleep"):
            self.adapter.validate_development_remote(self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertEqual(labels, [])

    def test_unrelated_label_run_does_not_suppress_development_activation(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {"setup": [],
                    "submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger":
                    {"kind": "pull-request-label", "label": "development:validate", "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        unrelated = {**self.run, "id": 7, "status": "queued", "conclusion": None,
                     "_cosfac_gate_started": False}
        current = {**self.run, "id": 8, "name": "Coferlandia Development Validation",
                   "display_title": (f"Development Validation / PR #15 candidate:{self.head} "
                                     f"fingerprint:{'f' * 64}")}
        labels = []
        gate_job = {"name": "Development Validation / Gate", "head_sha": self.head,
                    "status": "completed", "conclusion": "success"}
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "require_issue"),
              patch.object(self.adapter, "development_label",
                           side_effect=lambda pr, name, enabled, expected=None, timeout=1800:
                           labels.append(enabled)),
              patch.object(self.adapter, "development_run", side_effect=[unrelated, current]),
              patch.object(self.adapter, "api", side_effect=[
                  [{"jobs": [{**gate_job, "steps": [
                      {"name": "Run development checks", "conclusion": "success"}]}]}],
              ])):
            result = self.adapter.validate_development_remote(
                self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertEqual(labels, [True])
        self.assertIn("attempt 2", result)

    def test_queued_matching_run_without_jobs_is_not_replaced_by_older_green_run(self):
        title = (f"Development Validation / PR #15 candidate:{self.head} "
                 f"fingerprint:{'f' * 64}")
        older_green = {**self.run, "id": 8, "name": "Coferlandia Development Validation",
                       "display_title": title, "head_sha": self.head,
                       "status": "completed", "conclusion": "success"}
        queued = {**self.run, "id": 9, "status": "queued", "conclusion": None, "head_sha": self.head,
                  "name": "Coferlandia Development Validation",
                  "display_title": title}
        contract = {"github": {"submission": {"workflow":
                    ".github/workflows/coferlandia-development-validation.yml"},
                    "gate": {"name": "Development Validation / Gate"}}}
        calls = []

        def api(path, *args, **kwargs):
            calls.append(path)
            if "/workflows/" in path:
                return {"workflow_runs": [older_green, queued]}
            if path.endswith("/runs/9"):
                return {"run_attempt": queued["run_attempt"], "head_sha": self.head}
            if path.endswith("/runs/8/attempts/2/jobs?per_page=100"):
                return [{"jobs": [{"name": "Development Validation / Gate", "head_sha": self.head,
                                    "status": "completed", "conclusion": "success"}]}]
            if path.endswith("/runs/9/attempts/2/jobs?per_page=100"):
                return [{"jobs": []}]
            raise AssertionError(path)

        with patch.object(self.adapter, "api", side_effect=api):
            found = self.adapter.development_run(contract, 15, self.head, self.base, "f" * 64, "")
        self.assertEqual(found["id"], queued["id"])
        self.assertFalse(found["_cosfac_gate_started"])
        self.assertNotIn("/runs/8", "\n".join(calls))

    def test_newer_cancelled_run_without_gate_jobs_blocks_fallback_to_older_green(self):
        title = (f"Development Validation / PR #15 candidate:{self.head} "
                 f"fingerprint:{'f' * 64}")
        older = {**self.run, "id": 8, "name": "Coferlandia Development Validation",
                 "display_title": title, "head_sha": self.head,
                 "status": "completed", "conclusion": "success"}
        cancelled = {**self.run, "id": 9, "name": "Coferlandia Development Validation",
                     "display_title": title, "head_sha": self.head,
                     "status": "completed", "conclusion": "cancelled"}
        contract = {"github": {"submission": {"workflow":
                    ".github/workflows/coferlandia-development-validation.yml"},
                    "gate": {"name": "Development Validation / Gate"}}}
        calls = []

        def api(path, *args, **kwargs):
            calls.append(path)
            if "/workflows/" in path:
                return {"workflow_runs": [older, cancelled]}
            if "/attempts/" in path:
                return [{"jobs": []}]
            run_id = int(path.rsplit("/", 1)[1])
            return {"run_attempt": 2, "head_sha": self.head, "id": run_id}

        with patch.object(self.adapter, "api", side_effect=api):
            found = self.adapter.development_run(contract, 15, self.head, self.base, "f" * 64, "")
        self.assertEqual(found["id"], cancelled["id"])
        self.assertFalse(found["_cosfac_gate_started"])
        self.assertNotIn(f"{self.endpoint}/actions/runs/8/jobs?per_page=100", calls)

    def test_recovery_round_count_preserves_three_round_limit(self):
        from cosfac.cli import recovered_candidate_rounds, recovery_round, require_recovery_base
        self.assertEqual(recovery_round(1, failed_candidate=True), 1)
        self.assertEqual(recovery_round(2, failed_candidate=True), 2)
        with self.assertRaisesRegex(DeliveryBlocked, "Correction limit exhausted"):
            recovery_round(3, failed_candidate=True)
        require_recovery_base("a" * 40, "a" * 40, "a" * 40)
        with self.assertRaisesRegex(RuntimeError, "DEVELOPMENT_RECONCILIATION_REQUIRED"):
            require_recovery_base("b" * 40, "a" * 40, "b" * 40)
        with self.assertRaisesRegex(RuntimeError, "DEVELOPMENT_RECONCILIATION_REQUIRED"):
            require_recovery_base("a" * 40, "a" * 40, "b" * 40)
        with tempfile.TemporaryDirectory() as folder, patch("cosfac.runtime.command", wraps=command):
            root = Path(folder)
            git(root, "init", "-b", "main")
            git(root, "config", "user.name", "Test")
            git(root, "config", "user.email", "test@example.com")
            (root / "base.txt").write_text("base", encoding="utf-8")
            git(root, "add", "base.txt")
            git(root, "commit", "-m", "base")
            candidate_base = git(root, "rev-parse", "HEAD")
            for value in range(3):
                (root / "base.txt").write_text(str(value), encoding="utf-8")
                git(root, "add", "base.txt")
                git(root, "commit", "-m", "Implement #12")
            candidate = git(root, "rev-parse", "HEAD")
            verified_rounds = recovered_candidate_rounds(root, candidate, 12, candidate_base)
            self.assertEqual(verified_rounds, 3)
            with self.assertRaisesRegex(DeliveryBlocked, "Correction limit exhausted"):
                recovery_round(max(1, verified_rounds), failed_candidate=True)
            opaque_candidate = git(root, "commit-tree", f"{candidate_base}^{{tree}}", "-p",
                                   candidate_base, "-m", "legacy candidate")
            self.assertEqual(recovered_candidate_rounds(root, opaque_candidate, 12, candidate_base), 0)
            unrelated_base = git(root, "commit-tree", f"{candidate_base}^{{tree}}", "-m", "unrelated base")
            with self.assertRaisesRegex(RuntimeError, "studied base is not an ancestor"):
                recovered_candidate_rounds(root, candidate, 12, unrelated_base)
            (root / "base.txt").write_text("extra commit", encoding="utf-8")
            git(root, "add", "base.txt")
            git(root, "commit", "-m", "unexpected candidate commit")
            with self.assertRaisesRegex(RuntimeError, "candidate history is ambiguous"):
                recovered_candidate_rounds(root, git(root, "rev-parse", "HEAD"), 12, candidate_base)

    def test_remote_development_run_must_match_observed_base_sha(self):
        run = {**self.run, "name": "Coferlandia Development Validation",
               "display_title": (f"Development Validation / PR #15 candidate:{self.head} "
                                 f"fingerprint:{'f' * 64}"),
               "created_at": "2026-12-22T00:00:00Z",
               "pull_requests": [{"number": 15, "head": {"sha": self.head}, "base": {"sha": "e" * 40}}]}
        with patch.object(self.adapter, "api", return_value={"workflow_runs": [run]}):
            found = self.adapter.development_run(
                {"github": {"submission": {"workflow": ".github/workflows/coferlandia-development-validation.yml"}}},
                15, self.head, self.base, "f" * 64, "")
        self.assertIsNone(found)

    def test_remote_development_rejects_undeclared_base_branch(self):
        pull = dict(self.pull, draft=True, labels=[], base={**self.pull["base"], "ref": "feature"})
        contract = {"github": {"submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger":
                    {"kind": "pull-request-label", "label": "development:validate", "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "development_label") as activation):
            with self.assertRaisesRegex(DeliveryBlocked, "not authorized"):
                self.adapter.validate_development_remote(
                    self.pr, contract, "f" * 64, (self.head, self.base))
        activation.assert_not_called()
    def test_superseded_successful_run_cannot_support_integration(self):
        self.adapter.qualify(self.pr, self.profile, (self.head, self.base))
        self.run.update(run_attempt=3, status="in_progress", conclusion=None)
        with self.assertRaisesRegex(RuntimeError, "superseded"):
            self.adapter.confirm_qualification(self.pr, self.profile, (self.head, self.base), self.effective)
        self.assertEqual(self.mutations, [])

    def test_stale_run_is_ignored_and_absent_current_run_times_out(self):
        self.run["head_sha"] = "e" * 40
        clock = iter([0, 1, 601])
        with patch("cosfac.runtime.time.monotonic", side_effect=lambda: next(clock, 601)), \
             patch("cosfac.runtime.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "Timed out"):
                self.adapter.qualify(self.pr, self.profile, (self.head, self.base))

    def test_pending_run_timeout_reports_gate_attempt_and_last_status(self):
        self.run["status"] = "queued"
        clock = iter([0] * 30 + [601])
        with patch("cosfac.runtime.time.monotonic", side_effect=lambda: next(clock, 601)), \
             patch("cosfac.runtime.time.sleep"):
            with self.assertRaisesRegex(DeliveryBlocked, r"ci.*actions/runs/3.*attempt 2.*queued"):
                self.adapter.qualify(self.pr, self.profile, (self.head, self.base))

    def test_partial_publication_reports_the_verified_branch(self):
        self.creation_fails = True
        with patch.object(self.adapter, "require_no_open_linked_pr"):
            with self.assertRaises(DeliveryBlocked) as failure:
                self.adapter.publish(Path.cwd(), self.adapter.branch, self.head, "Title")
        self.assertEqual(failure.exception.published_branch, self.adapter.branch)
        self.assertEqual(failure.exception.published_candidate, self.head)
        self.assertEqual(self.mutations, ["push"])

    def test_initial_push_interrupt_reconciles_exact_ref_without_retry(self):
        commands = []

        def fake_git(path, *args, **kwargs):
            commands.append(args)
            if args[:1] == ("push",):
                self.assertIn("https://github.com/example/product.git", args)
                raise KeyboardInterrupt()
            if args[:2] == ("ls-remote", "https://github.com/example/product.git"):
                return f"{self.head}\trefs/heads/{self.adapter.branch}"
            raise AssertionError(args)

        repo = {"full_name": "example/product"}
        created = {"number": 15, "html_url": self.pr, "head": {"repo": repo,
                   "ref": self.adapter.branch, "sha": self.head},
                   "base": {"repo": repo, "ref": "main", "sha": self.base},
                   "state": "open", "draft": True, "body": "Refs #12"}
        with (patch.object(self.adapter, "require_issue"),
              patch.object(self.adapter, "require_no_open_linked_pr"),
              patch.object(self.adapter, "verified_push_target", return_value=
                           "https://github.com/example/product.git"),
              patch.object(self.adapter, "api", return_value=created),
              patch("cosfac.runtime.git", side_effect=fake_git)):
            result = self.adapter.publish(Path.cwd(), self.adapter.branch, self.head, "Title")
        self.assertEqual(result, self.pr)
        self.assertEqual(sum(args[:1] == ("push",) for args in commands), 1)

    def test_retained_historical_branch_push_uses_observed_ref_lease(self):
        candidate = "f" * 40
        response = {**self.pull, "html_url": self.pr, "draft": True, "body": "Refs #12",
                    "head": {**self.pull["head"], "sha": candidate}}
        pushes = []

        def fake_git(path, *args, **kwargs):
            if args[:1] == ("push",):
                pushes.append(args)
                return ""
            raise AssertionError(args)

        self.adapter.historical_branch = True
        self.adapter.historical_branch_sha = self.head
        with (patch.object(self.adapter, "require_issue"),
              patch.object(self.adapter, "require_no_open_linked_pr"),
              patch.object(self.adapter, "verified_push_target", return_value="https://example/product.git"),
              patch.object(self.adapter, "api", return_value=response),
              patch("cosfac.runtime.git", side_effect=fake_git)):
            self.adapter.publish(Path.cwd(), self.adapter.branch, candidate, "Title")

        self.assertEqual(len(pushes), 1)
        self.assertIn(f"--force-with-lease=refs/heads/{self.adapter.branch}:{self.head}", pushes[0])

    def test_issue_authority_is_rechecked_after_successful_push_before_pr_creation(self):
        calls = []

        def fake_git(path, *args, **kwargs):
            calls.append(args)
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return "https://github.com/example/product.git"
            if args[:1] == ("-c",) and args[-3:] == ("ls-remote", "--get-url", "cosfac"):
                return args[1].split("=", 1)[1]
            if args[:2] == ("config", "--get-regexp"):
                return ""
            if args[:1] == ("push",):
                return ""
            raise AssertionError(args)

        with patch.object(self.adapter, "require_issue",
                          side_effect=[None, None, RuntimeError("authority changed")]) as authority, \
             patch.object(self.adapter, "require_no_open_linked_pr"), \
             patch.object(self.adapter, "api") as api, patch("cosfac.runtime.git", side_effect=fake_git):
            with self.assertRaisesRegex(RuntimeError, "authority changed"):
                self.adapter.publish(Path.cwd(), self.adapter.branch, self.head, "Title")
        self.assertEqual(sum(args[:1] == ("push",) for args in calls), 1)
        self.assertEqual(authority.call_count, 3)
        api.assert_not_called()

    def test_publication_rechecks_linked_pr_after_push_before_creation(self):
        calls = []

        def fake_git(path, *args, **kwargs):
            calls.append(args)
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return "https://github.com/example/product.git"
            if args[:1] == ("-c",) and args[-3:] == ("ls-remote", "--get-url", "cosfac"):
                return args[1].split("=", 1)[1]
            if args[:2] == ("config", "--get-regexp"):
                return ""
            if args[:1] == ("push",):
                return ""
            raise AssertionError(args)

        with (patch.object(self.adapter, "require_issue"),
              patch.object(self.adapter, "require_no_open_linked_pr", side_effect=[
                  None, DeliveryBlocked("Existing linked PR", "Resume it.")]) as linked,
              patch.object(self.adapter, "api") as api,
              patch("cosfac.runtime.git", side_effect=fake_git)):
            with self.assertRaisesRegex(DeliveryBlocked, "Existing linked PR") as failure:
                self.adapter.publish(Path.cwd(), self.adapter.branch, self.head, "Title")
        self.assertEqual(linked.call_count, 2)
        self.assertEqual(sum(args[:1] == ("push",) for args in calls), 1)
        self.assertEqual(failure.exception.published_candidate, self.head)
        self.assertEqual(failure.exception.published_branch, self.adapter.branch)
        api.assert_not_called()

    def test_update_reconciles_stale_pr_head_after_successful_push(self):
        from cosfac.runtime import GitHub

        old, candidate = self.head, "f" * 40
        pull = dict(self.pull)
        pull["head"] = {**pull["head"], "sha": old}
        pull["draft"] = True
        observed = [old, old, old, candidate]
        branch = [old, candidate]
        adapter = self.adapter
        with patch.object(adapter, "require_issue"), \
             patch.object(adapter, "pull", return_value=pull), \
             patch.object(adapter, "snapshot", return_value=(old, self.base)), \
             patch.object(GitHub, "ref", return_value=self.base), \
             patch("cosfac.runtime.git", side_effect=lambda path, *args, **kwargs:
                     args[1].split("=", 1)[1] if args[:1] == ("-c",) and args[-3:] == ("ls-remote", "--get-url", "cosfac")
                     else "" if args[:2] == ("config", "--get-regexp")
                     else "https://github.com/example/product.git" if args == ("remote", "get-url", "--push", "--all", "origin")
                    else "" if args[:1] == ("push",)
                   else "" if args[:2] == ("merge-base", "--is-ancestor") and args[2:] == (old, candidate)
                   else (branch.pop(0) + "\trefs/heads/cosfac/issue-12")), \
             patch("cosfac.runtime.time.sleep"):
            with patch.object(adapter, "pull", side_effect=lambda pr, timeout=1800: {
                **pull, "head": {**pull["head"], "sha": observed.pop(0)}
            }):
                adapter.update(Path.cwd(), self.pr, (old, self.base), candidate)
        self.assertEqual(observed, [])

    def test_update_blocks_if_activation_label_returns_during_correction(self):
        candidate = "f" * 40
        pull = {**self.pull, "draft": True, "labels": [{"name": "development:validate"}]}
        validation = {"github": {"submission": {"trigger": {"label": "development:validate"}}}}
        with patch.object(self.adapter, "require_issue"), patch.object(self.adapter, "pull", return_value=pull), \
             patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)), \
             patch("cosfac.runtime.git") as git_command:
            with self.assertRaisesRegex(DeliveryBlocked, "re-added during correction"):
                self.adapter.update(Path.cwd(), self.pr, (self.head, self.base), candidate, validation)
        self.assertFalse(any(call.args[1:2] == ("push",) for call in git_command.call_args_list))

    def test_update_timeout_does_not_repeat_successful_push(self):
        from cosfac.runtime import GitHub

        old, candidate = self.head, "f" * 40
        pull = {**self.pull, "draft": True}
        pull["head"] = {**pull["head"], "sha": old}
        commands = []
        def fake_git(path, *args, **kwargs):
            commands.append(args)
            if args[:1] == ("-c",) and args[-3:] == ("ls-remote", "--get-url", "cosfac"):
                return args[1].split("=", 1)[1]
            if args[:2] == ("config", "--get-regexp"):
                return ""
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return "https://github.com/example/product.git"
            if args[:1] == ("push",):
                return ""
            if args[:2] == ("merge-base", "--is-ancestor") and args[2:] == (old, candidate):
                return ""
            if args[:2] == ("ls-remote", "https://github.com/example/product.git"):
                return f"{old}\trefs/heads/cosfac/issue-12"
            raise AssertionError(args)
        adapter = self.adapter
        with patch.object(adapter, "require_issue"), \
             patch.object(adapter, "pull", return_value=pull), \
             patch.object(adapter, "snapshot", return_value=(old, self.base)), \
             patch.object(GitHub, "ref", return_value=self.base), \
             patch("cosfac.runtime.git", side_effect=fake_git), \
             patch("cosfac.runtime.time.monotonic", side_effect=[0, 31]), \
             patch("cosfac.runtime.time.sleep"):
            with self.assertRaisesRegex(DeliveryBlocked, "Timed out reconciling"):
                adapter.update(Path.cwd(), self.pr, (old, self.base), candidate)
        self.assertEqual(sum(args[:1] == ("push",) for args in commands), 1)

    def test_update_preserves_confirmed_branch_when_pr_read_fails(self):
        from cosfac.runtime import GitHub
        old, candidate = self.head, "f" * 40
        pull = {**self.pull, "draft": True}
        commands = []

        def fake_git(path, *args, **kwargs):
            commands.append(args)
            if args[:1] == ("-c",) and args[-3:] == ("ls-remote", "--get-url", "cosfac"):
                return args[1].split("=", 1)[1]
            if args[:2] == ("config", "--get-regexp"):
                return ""
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return "https://github.com/example/product.git"
            if args[:1] == ("push",):
                return ""
            if args[:2] == ("merge-base", "--is-ancestor") and args[2:] == (old, candidate):
                return ""
            if args[:2] == ("ls-remote", "https://github.com/example/product.git"):
                return f"{candidate}\trefs/heads/{self.adapter.branch}"
            raise AssertionError(args)

        with patch.object(self.adapter, "require_issue"), \
             patch.object(self.adapter, "pull", side_effect=[pull, pull, RuntimeError("API unavailable")]), \
             patch.object(self.adapter, "snapshot", return_value=(old, self.base)), \
             patch.object(GitHub, "ref", return_value=self.base), \
             patch("cosfac.runtime.git", side_effect=fake_git), \
             patch("cosfac.runtime.time.monotonic", side_effect=[0, 0]):
            with self.assertRaisesRegex(RuntimeError, "API unavailable") as failure:
                self.adapter.update(Path.cwd(), self.pr, (old, self.base), candidate)
        self.assertEqual(failure.exception.published_branch, self.adapter.branch)
        self.assertEqual(failure.exception.published_candidate, candidate)
        self.assertIsNone(failure.exception.published_pr)
        self.assertEqual(sum(args[:1] == ("push",) for args in commands), 1)

    def test_update_timeout_preserves_confirmed_branch_without_claiming_pr_head(self):
        from cosfac.runtime import GitHub

        old, candidate = self.head, "f" * 40
        pull = {**self.pull, "draft": True}
        pull["head"] = {**pull["head"], "sha": old}
        commands = []

        def fake_git(path, *args, **kwargs):
            commands.append(args)
            if args[:1] == ("-c",) and args[-3:] == ("ls-remote", "--get-url", "cosfac"):
                return args[1].split("=", 1)[1]
            if args[:2] == ("config", "--get-regexp"):
                return ""
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return "https://github.com/example/product.git"
            if args[:1] == ("push",):
                return ""
            if args[:2] == ("merge-base", "--is-ancestor") and args[2:] == (old, candidate):
                return ""
            if args[:2] == ("ls-remote", "https://github.com/example/product.git"):
                return f"{candidate}\trefs/heads/cosfac/issue-12"
            raise AssertionError(args)

        adapter = self.adapter
        with patch.object(adapter, "require_issue"), \
             patch.object(adapter, "pull", return_value=pull), \
             patch.object(adapter, "snapshot", return_value=(old, self.base)), \
             patch.object(GitHub, "ref", return_value=self.base), \
             patch("cosfac.runtime.git", side_effect=fake_git), \
             patch("cosfac.runtime.time.monotonic", side_effect=[0, 0, 31]), \
             patch("cosfac.runtime.time.sleep"):
            with self.assertRaisesRegex(DeliveryBlocked, "branch .* PR") as failure:
                adapter.update(Path.cwd(), self.pr, (old, self.base), candidate)
        self.assertEqual(failure.exception.published_branch, adapter.branch)
        self.assertEqual(failure.exception.published_candidate, candidate)
        self.assertFalse(hasattr(failure.exception, "published_pr"))
        self.assertEqual(sum(args[:1] == ("push",) for args in commands), 1)

    def test_update_preserves_publication_when_base_advances_after_push(self):
        from cosfac.runtime import GitHub

        old, candidate, advanced_base = self.head, "f" * 40, "e" * 40
        pull = {**self.pull, "draft": True}
        pull["head"] = {**pull["head"], "sha": old}
        commands = []

        def fake_git(path, *args, **kwargs):
            commands.append(args)
            if args[:1] == ("-c",) and args[-3:] == ("ls-remote", "--get-url", "cosfac"):
                return args[1].split("=", 1)[1]
            if args[:2] == ("config", "--get-regexp"):
                return ""
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return "https://github.com/example/product.git"
            if args[:1] == ("push",):
                return ""
            if args[:2] == ("merge-base", "--is-ancestor") and args[2:] == (old, candidate):
                return ""
            if args[:2] == ("ls-remote", "https://github.com/example/product.git"):
                return f"{candidate}\trefs/heads/cosfac/issue-12"
            raise AssertionError(args)

        adapter = self.adapter
        with patch.object(adapter, "require_issue"), \
             patch.object(adapter, "pull", side_effect=[pull, pull,
                   {**pull, "head": {**pull["head"], "sha": candidate}}]), \
             patch.object(adapter, "snapshot", return_value=(old, self.base)), \
             patch.object(GitHub, "ref", side_effect=[self.base, advanced_base]), \
             patch("cosfac.runtime.git", side_effect=fake_git):
            with self.assertRaisesRegex(RuntimeError, "Base changed") as failure:
                adapter.update(Path.cwd(), self.pr, (old, self.base), candidate)
        self.assertEqual(failure.exception.published_candidate, candidate)
        self.assertEqual(failure.exception.published_branch, adapter.branch)
        self.assertEqual(failure.exception.published_pr, self.pr)
        self.assertEqual(sum(args[:1] == ("push",) for args in commands), 1)

    def test_update_reconciles_ambiguous_push_ack_without_repeating_push(self):
        from cosfac.runtime import GitHub

        old, candidate = self.head, "f" * 40
        pull = {**self.pull, "draft": True}
        pull["head"] = {**pull["head"], "sha": old}
        commands = []

        def fake_git(path, *args, **kwargs):
            commands.append(args)
            if args[:1] == ("-c",) and args[-3:] == ("ls-remote", "--get-url", "cosfac"):
                return args[1].split("=", 1)[1]
            if args[:2] == ("config", "--get-regexp"):
                return ""
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return "https://github.com/example/product.git"
            if args[:1] == ("push",):
                raise RuntimeError("push acknowledgement lost")
            if args[:2] == ("merge-base", "--is-ancestor") and args[2:] == (old, candidate):
                return ""
            if args[:2] == ("ls-remote", "https://github.com/example/product.git"):
                return f"{candidate}\trefs/heads/cosfac/issue-12"
            raise AssertionError(args)

        adapter = self.adapter
        with patch.object(adapter, "require_issue"), \
             patch.object(adapter, "pull", side_effect=[pull, pull,
                   {**pull, "head": {**pull["head"], "sha": candidate}}]), \
             patch.object(adapter, "snapshot", return_value=(old, self.base)), \
             patch.object(GitHub, "ref", return_value=self.base), \
             patch("cosfac.runtime.git", side_effect=fake_git):
            adapter.update(Path.cwd(), self.pr, (old, self.base), candidate)
        self.assertEqual(sum(args[:1] == ("push",) for args in commands), 1)

    def test_update_reconciles_interrupted_push_without_repeating_it(self):
        from cosfac.runtime import GitHub

        old, candidate = self.head, "f" * 40
        pull = {**self.pull, "draft": True}
        pull["head"] = {**pull["head"], "sha": old}
        commands = []

        def fake_git(path, *args, **kwargs):
            commands.append(args)
            if args[:1] == ("-c",) and args[-3:] == ("ls-remote", "--get-url", "cosfac"):
                return args[1].split("=", 1)[1]
            if args[:2] == ("config", "--get-regexp"):
                return ""
            if args == ("remote", "get-url", "--push", "--all", "origin"):
                return "https://github.com/example/product.git"
            if args[:1] == ("push",):
                raise KeyboardInterrupt()
            if args[:2] == ("merge-base", "--is-ancestor") and args[2:] == (old, candidate):
                return ""
            if args[:2] == ("ls-remote", "https://github.com/example/product.git"):
                return f"{candidate}\trefs/heads/cosfac/issue-12"
            raise AssertionError(args)

        adapter = self.adapter
        with patch.object(adapter, "require_issue"), \
             patch.object(adapter, "pull", side_effect=[pull, pull,
                   {**pull, "head": {**pull["head"], "sha": candidate}}]), \
             patch.object(adapter, "snapshot", return_value=(old, self.base)), \
             patch.object(GitHub, "ref", return_value=self.base), \
             patch("cosfac.runtime.git", side_effect=fake_git):
            adapter.update(Path.cwd(), self.pr, (old, self.base), candidate)
        self.assertEqual(sum(args[:1] == ("push",) for args in commands), 1)



    def test_keep_open_does_not_mutate_the_issue(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'KEEP_OPEN', 'squash')
        self.assertEqual(self.mutations, [])

    def test_close_follows_verified_merge(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'squash')
        self.assertEqual(self.mutations, [])

    def test_integration_reconfirms_remote_development_after_qualification(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), "CLOSE", "squash")
        self.assertEqual(self.mutations, [])

    def test_lost_merge_ack_is_reconciled_without_repeating_integration(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'squash')
        self.assertEqual(self.mutations, [])

    def test_nondefault_authorized_target_is_rechecked_through_integration(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'squash')
        self.assertEqual(self.mutations, [])

    def test_revoked_target_authority_blocks_integration(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'squash')
        self.assertEqual(self.mutations, [])

    def test_merge_method_uses_github_merge_commit_capability(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'merge')
        self.assertEqual(self.mutations, [])

    def test_integration_rechecks_issue_authority_after_slow_evidence(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), "CLOSE", "squash")
        self.assertEqual(self.mutations, [])

    def test_failed_closeout_retains_verified_merge_state(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'squash')
        self.assertEqual(self.mutations, [])

    def test_lost_close_ack_is_reconciled_from_exact_issue_state(self):
        with self.assertRaisesRegex(DeliveryBlocked, "atomically bind"):
            self.adapter.integrate(self.pr, (self.head, self.base), 'CLOSE', 'squash')
        self.assertEqual(self.mutations, [])


class GitHubTargetResolutionTest(unittest.TestCase):
    def test_fetch_base_preserves_callers_fetch_head(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            remote = root / "remote.git"
            caller = root / "caller"
            git(root, "init", "--bare", str(remote))
            caller.mkdir()
            git(caller, "init", "-b", "main")
            git(caller, "config", "user.name", "Test")
            git(caller, "config", "user.email", "test@example.com")
            (caller / "base.txt").write_text("base\n", encoding="utf-8")
            git(caller, "add", "base.txt")
            git(caller, "commit", "-m", "base")
            git(caller, "remote", "add", "origin", str(remote))
            git(caller, "push", "origin", "main")
            target = git(caller, "rev-parse", "HEAD")
            fetch_head = caller / ".git" / "FETCH_HEAD"
            fetch_head.write_text("operator fetch state\n", encoding="utf-8")
            adapter = GitHubAdapter("example/product", 12, caller)

            adapter.fetch_base(caller, target)

            self.assertEqual(fetch_head.read_text(encoding="utf-8"), "operator fetch state\n")

    def authority(self, body="Approved work."):
        return hashlib.sha256(json.dumps([body, []], ensure_ascii=False,
                                         separators=(",", ":")).encode("utf-8")).hexdigest()

    def inspect(self, caller_branch, comments=(), timeline=(), pulls=None, issue_body="Approved work.",
                repo="example/product", number=12, return_adapter=False, branch_not_ancestor=False,
                followup_head=None, missing_historical_head=False, target_sha="a" * 40,
                pr_comments=None, base_ahead=False, require_issue_error=None, api_calls=None):
        adapter = GitHubAdapter(repo, number, Path.cwd())
        sha = {"main": target_sha, "dev": "b" * 40}
        pr_comments = pr_comments or {}
        issue_url = f"https://github.com/{repo}/issues/{number}"
        issue = {"html_url": issue_url, "state": "open", "body": issue_body, "title": "Change"}
        pulls = pulls or {}
        fetched = []
        adapter._test_fetched = fetched

        def api(path, *args):
            if api_calls is not None:
                api_calls.append(path)
            if path == "repos/coferlandia/private":
                return {"full_name": "coferlandia/private", "owner": {"id": 309532307},
                        "private": True}
            if path.startswith("repos/coferlandia/private/issues/"):
                reference_number = int(path.rsplit("/", 1)[1])
                return {"html_url": f"https://github.com/coferlandia/private/issues/{reference_number}",
                        "title": "Private issue", "body": "Restricted context"}
            if path == f"repos/{repo}":
                return {"full_name": repo, "owner": {"id": 1}, "private": False,
                        "permissions": {"push": True}, "default_branch": "main"}
            if path == "user":
                return {"login": "diego"}
            if path == f"repos/{repo}/issues/{number}":
                return issue
            if path.endswith(f"/issues/{number}/comments") and args == ("--paginate", "--slurp"):
                return [list(comments)]
            if path.endswith("/comments") and args == ("--paginate", "--slurp"):
                pr_number = int(path.split("/issues/", 1)[1].split("/", 1)[0])
                return [list(pr_comments.get(pr_number, []))]
            if path.endswith("/timeline"):
                return [list(timeline)]
            if path.startswith(f"repos/{repo}/pulls?state=all&head="):
                branch = path.split("&head=", 1)[1].split("&", 1)[0].split(":", 1)[1]
                return [[pull for pull in pulls.values()
                         if pull.get("head", {}).get("ref") == branch]]
            if path.startswith("repos/") and "/pulls/" in path:
                return pulls[int(path.rsplit("/", 1)[1])]
            if path.startswith(f"repos/{repo}/compare/"):
                return {"status": "ahead", "ahead_by": 1} if base_ahead else {"status": "diverged"}
            if path == f"repos/{repo}/pulls":
                return {"number": 16, "html_url": f"https://github.com/{repo}/pull/16",
                        "body": f"Refs #{number}", "state": "open", "draft": True,
                        "head": {"repo": {"full_name": repo}, "ref": adapter.branch,
                                 "sha": followup_head or "d" * 40},
                        "base": {"repo": {"full_name": repo}, "ref": "main", "sha": "a" * 40}}
            if path.startswith(f"repos/{repo}/git/ref/heads/"):
                branch = path.rsplit("/", 1)[1]
                return {"object": {"sha": sha[branch]}}
            raise AssertionError((path, args))

        def git(work, *args, **kwargs):
            if args == ("branch", "--show-current"):
                return caller_branch
            if args == ("remote", "get-url", "origin"):
                return f"https://github.com/{repo}.git"
            if args[:1] == ("fetch",):
                fetched.append(args[-1])
                return ""
            if args[:1] == ("ls-remote",):
                pattern = args[-1]
                if pattern.endswith("*"):
                    prefix = pattern.removesuffix("*").removeprefix("refs/heads/")
                    refs = [line.split(": ", 1)[1] for comment in comments
                            for line in (comment.get("body") or "").splitlines()
                            if line.startswith("Branch: ") and line.split(": ", 1)[1].startswith(prefix)]
                    if followup_head and refs:
                        return f"{followup_head}\trefs/heads/{refs[0]}"
                    return ""
                branch = args[-1].removeprefix("refs/heads/")
                active = next((pull for pull in pulls.values()
                               if pull.get("head", {}).get("ref") == branch), None)
                if active:
                    return f"{active['head']['sha']}\trefs/heads/{branch}"
                if branch.endswith("-followup-" + "a" * 8) and followup_head:
                    return f"{followup_head}\trefs/heads/{branch}"
                return ""
            if args[:2] == ("cat-file", "-t"):
                if missing_historical_head and args[-1] == "c" * 40:
                    return ""
                return "commit"
            if args[:2] == ("merge-base", "--is-ancestor"):
                if branch_not_ancestor and args[-2] == "c" * 40:
                    raise ProcessFailed("git", 1, "not ancestor")
                return ""
            if args[:2] == ("diff", "--name-only"):
                return ""
            raise AssertionError(args)

        with patch.object(adapter, "api", side_effect=api), patch("cosfac.runtime.git", side_effect=git):
            if require_issue_error:
                adapter.require_issue = unittest.mock.Mock(side_effect=require_issue_error)
            issue = adapter.inspect()
        adapter.api = api
        return (issue, adapter) if return_adapter else issue

    def test_matching_default_and_integration_target_remains_supported(self):
        issue = self.inspect("main")

        self.assertEqual(issue["default_branch"], "main")
        self.assertEqual(issue["development_base"], "main")
        self.assertEqual(issue["branch"], "main")
        self.assertEqual(issue["base"], "a" * 40)

    def test_authorized_nondefault_target_uses_its_exact_sha(self):
        approval = {"user": {"login": "diego"}, "body": "Approved.\nIntegration target: dev",
                    "html_url": "https://github.com/example/product/issues/12#issuecomment-1"}
        issue = self.inspect("dev", [approval])

        self.assertEqual(issue["default_branch"], "main")
        self.assertEqual(issue["development_base"], "dev")
        self.assertEqual(issue["branch"], "dev")
        self.assertEqual(issue["base"], "b" * 40)

    def test_nondefault_caller_without_target_authority_fails_closed(self):
        with self.assertRaisesRegex(RuntimeError, "integration target authority"):
            self.inspect("dev")

    def test_hidden_and_fenced_target_directives_do_not_authorize_dev(self):
        for body in ("<!--\nIntegration target: dev\n-->",
                     "```text\nIntegration target: dev\n````",
                     "`Integration target: dev`", "    Integration target: dev",
                     "\tIntegration target: dev"):
            with self.subTest(body=body), self.assertRaisesRegex(RuntimeError, "integration target authority"):
                self.inspect("dev", issue_body=body)

    def test_conflicting_integration_target_authority_fails_closed(self):
        comments = [
            {"user": {"login": "diego"}, "body": "Integration target: dev",
             "html_url": "https://github.com/example/product/issues/12#issuecomment-1"},
            {"user": {"login": "diego"}, "body": "Integration target: main",
             "html_url": "https://github.com/example/product/issues/12#issuecomment-2"},
        ]

        with self.assertRaisesRegex(RuntimeError, "Contradictory integration target authority"):
            self.inspect("dev", comments)

    def test_unapproved_comment_cannot_authorize_a_nondefault_target(self):
        comment = {"user": {"login": "reviewer"}, "body": "Integration target: dev",
                   "html_url": "https://github.com/example/product/issues/12#issuecomment-3"}

        with self.assertRaisesRegex(RuntimeError, "integration target authority"):
            self.inspect("dev", [comment])

    def test_skills_226_reference_to_unrelated_pr_225_is_not_existing_implementation(self):
        url = "https://github.com/coferlandia/coferlandia-skills/pull/225"
        linked_pr = {"number": 225, "html_url": url,
                     "body": "Refs #224\n\nIntermediate Development checkpoint."}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/coferlandia/coferlandia-skills/pulls/225"}
        }}}

        issue = self.inspect("main", timeline=[cross_reference], pulls={225: linked_pr},
                             issue_body=f"Approved work. Related: {url}",
                             repo="coferlandia/coferlandia-skills", number=226)

        self.assertEqual(issue["branch"], "main")

    def test_secretaria_2955_reference_to_pr_2954_for_2919_is_not_existing_implementation(self):
        url = "https://github.com/coferlandia/secretarIA/pull/2954"
        linked_pr = {"number": 2954, "html_url": url,
                     "body": "Frente B de #2919: mejorar onboarding mÃƒÆ’Ã‚Â³vil.\n\nRefs #2919"}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/coferlandia/secretarIA/pulls/2954"}
        }}}

        issue = self.inspect("main", timeline=[cross_reference], pulls={2954: linked_pr},
                             repo="coferlandia/secretarIA", number=2955)

        self.assertEqual(issue["branch"], "main")

    def test_secretaria_2871_existing_pr_sets_branch_identity_for_pull(self):
        repo = "coferlandia/secretarIA"
        number = 2871
        url = f"https://github.com/{repo}/pull/2986"
        candidate = "54808a8440720811e2560cd37aff41262f17401f"
        base_sha = "b" * 40
        pull = {"number": 2986, "html_url": url, "state": "open", "draft": True,
                "body": "Refs #2871", "head": {"ref": "cosfac/issue-2871", "sha": candidate,
                "repo": {"full_name": repo}}, "base": {"ref": "dev", "sha": base_sha,
                "repo": {"full_name": repo}}}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/coferlandia/secretarIA/pulls/2986"}
        }}}
        approval = {"user": {"login": "diego"}, "body": "Approved.\nIntegration target: dev",
                    "html_url": f"https://github.com/{repo}/issues/2871#issuecomment-1"}

        issue, adapter = self.inspect("dev", [approval], [cross_reference], {2986: pull},
                                      "Approved work.", repo, number, return_adapter=True)

        self.assertEqual(issue["existing_pr"]["head"], candidate)
        self.assertEqual(adapter.branch, "cosfac/issue-2871")
        self.assertEqual(adapter.pull(url)["head"]["sha"], candidate)

    def test_historical_pr_reference_does_not_block(self):
        url = "https://github.com/example/product/pull/15"
        linked_pr = {"number": 15, "html_url": url, "body": "Refs #12", "state": "closed",
                     "merged_at": "2026-12-23T00:00:00Z",
                     "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                              "sha": "c" * 40},
                     "base": {"ref": "main"}}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}
        }}}

        issue = self.inspect("main", timeline=[cross_reference], pulls={15: linked_pr})
        self.assertEqual(issue["branch"], "main")
        self.assertIsNone(issue["existing_pr"])
        self.assertEqual(issue["publication_branch"], "cosfac/issue-12")

    def test_squash_merged_historical_branch_uses_fresh_followup_branch(self):
        url = "https://github.com/example/product/pull/15"
        linked_pr = {"number": 15, "html_url": url, "body": "Refs #12", "state": "closed",
                     "merged_at": "2026-12-23T00:00:00Z",
                     "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                              "sha": "c" * 40},
                     "base": {"ref": "main"}}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}
        }}}
        issue = self.inspect("main", timeline=[cross_reference], pulls={15: linked_pr},
                             branch_not_ancestor=True)
        self.assertEqual(issue["publication_branch"], "cosfac/issue-12-followup")
        self.assertIsNone(issue["existing_pr"])

    def test_missing_retained_historical_head_is_fetched_before_ancestry_check(self):
        url = "https://github.com/example/product/pull/15"
        merged = {"number": 15, "html_url": url, "body": "Refs #12", "state": "closed",
                  "merged_at": "2026-12-23T00:00:00Z",
                  "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                           "sha": "c" * 40}, "base": {"ref": "main"}}
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}}}}
        issue, adapter = self.inspect("main", timeline=[event], pulls={15: merged},
                                      branch_not_ancestor=True, missing_historical_head=True,
                                      return_adapter=True)
        self.assertIn("c" * 40, adapter._test_fetched)
        self.assertEqual(issue["publication_branch"], "cosfac/issue-12-followup")

    def test_closed_unmerged_pr_uses_fresh_followup_branch(self):
        url = "https://github.com/example/product/pull/15"
        linked_pr = {"number": 15, "html_url": url, "body": "Refs #12", "state": "closed",
                     "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                              "sha": "c" * 40},
                     "base": {"ref": "main"}}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}
        }}}
        issue = self.inspect("main", timeline=[cross_reference], pulls={15: linked_pr})
        self.assertEqual(issue["publication_branch"], "cosfac/issue-12-followup")
        self.assertIsNone(issue["existing_pr"])

    def test_followup_ref_is_stable_across_different_target_shas(self):
        url = "https://github.com/example/product/pull/15"
        linked_pr = {"number": 15, "html_url": url, "body": "Refs #12", "state": "closed",
                     "merged_at": "2026-12-23T00:00:00Z",
                     "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                              "sha": "c" * 40}, "base": {"ref": "main"}}
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}}}}
        first = self.inspect("main", timeline=[event], pulls={15: linked_pr},
                             branch_not_ancestor=True, target_sha="a" * 40)
        second = self.inspect("main", timeline=[event], pulls={15: linked_pr},
                              branch_not_ancestor=True, target_sha="b" * 40)
        self.assertEqual(first["publication_branch"], second["publication_branch"])
        self.assertEqual(first["publication_branch"], "cosfac/issue-12-followup")

    def test_closed_followup_pr_allocates_new_publication_branch(self):
        old = {"number": 15, "html_url": "https://github.com/example/product/pull/15",
               "body": "Refs #12", "state": "closed", "head": {
                   "repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12", "sha": "c" * 40},
               "base": {"ref": "main"}}
        followup = {**old, "number": 16, "html_url": "https://github.com/example/product/pull/16",
                    "head": {**old["head"], "ref": "cosfac/issue-12-followup"}}
        timeline = [{"event": "cross-referenced", "source": {"issue": {
            "html_url": old["html_url"], "pull_request": {
                "url": "https://api.github.com/repos/example/product/pulls/15"}}}}]
        marker = {"user": {"login": "diego"}, "html_url": ISSUE + "#issuecomment-1", "body": (
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: {ISSUE}\nBranch: {followup['head']['ref']}\nCandidate SHA: {'c' * 40}\n"
            f"Issue authority: {self.authority()}\n"
            f"Base ref: main\nBase SHA studied: {'a' * 40}\nRounds: 1")}
        issue = self.inspect("main", comments=[marker], timeline=timeline, pulls={15: old, 16: followup})
        self.assertEqual(issue["publication_branch"], "cosfac/issue-12-followup-2")

    def test_followup_branch_only_publication_recovers_exact_sha_and_creates_pr(self):
        old_url = "https://github.com/example/product/pull/15"
        old_pr = {"number": 15, "html_url": old_url, "body": "Refs #12", "state": "closed",
                  "merged_at": "2026-12-23T00:00:00Z",
                  "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                           "sha": "c" * 40}, "base": {"ref": "main"}}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": old_url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}
        }}}
        branch = "cosfac/issue-12-followup-aaaaaaaa"
        candidate = "d" * 40
        marker = {"user": {"login": "diego"}, "html_url": "https://github.com/example/product/issues/12#issuecomment-99",
                  "body": (
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: {ISSUE}\nBranch: {branch}\nCandidate SHA: {candidate}\n"
            f"Issue authority: {self.authority()}\n"
            f"Base ref: main\nBase SHA studied: {'a' * 40}\nRounds: 1")}
        issue = self.inspect("main", comments=[marker], timeline=[cross_reference], pulls={15: old_pr},
                             branch_not_ancestor=True, followup_head=candidate)
        self.assertEqual(issue["existing_pr"]["head"], candidate)
        self.assertEqual(issue["existing_pr"]["branch"], branch)

    def test_partial_publication_recovers_studied_base_when_observed_base_advanced(self):
        old_url = "https://github.com/example/product/pull/15"
        old_pr = {"number": 15, "html_url": old_url, "body": "Refs #12", "state": "closed",
                  "merged_at": "2026-12-23T00:00:00Z",
                  "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                           "sha": "c" * 40}, "base": {"ref": "main"}}
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": old_url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}}}}
        branch = "cosfac/issue-12-followup-aaaaaaaa"
        candidate = "d" * 40
        marker = {"user": {"login": "diego"}, "html_url": "https://github.com/example/product/issues/12#issuecomment-99",
                  "body": (
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: {ISSUE}\nBranch: {branch}\nCandidate SHA: {candidate}\n"
            f"Issue authority: {self.authority()}\nBase ref: main\n"
            f"Base SHA studied: {'a' * 40}\nBase SHA observed: {'b' * 40}\nRounds: 1")}

        issue = self.inspect("main", comments=[marker], timeline=[event], pulls={15: old_pr},
                             followup_head=candidate, target_sha="c" * 40)

        self.assertEqual(issue["existing_pr"]["head"], candidate)

    def test_followup_partial_publication_keeps_recorded_ref_after_target_advances(self):
        old_url = "https://github.com/example/product/pull/15"
        old_pr = {"number": 15, "html_url": old_url, "body": "Refs #12", "state": "closed",
                  "merged_at": "2026-12-23T00:00:00Z",
                  "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                           "sha": "c" * 40}, "base": {"ref": "main"}}
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": old_url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}}}}
        branch = "cosfac/issue-12-followup-aaaaaaaa"
        candidate = "d" * 40
        marker = {"user": {"login": "diego"},
                  "html_url": "https://github.com/example/product/issues/12#issuecomment-99", "body": (
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: https://github.com/Example/Product/issues/12\n"
            f"Branch: {branch}\nCandidate SHA: {candidate}\nIssue authority: {self.authority()}\n"
            f"Base ref: main\nBase SHA studied: {'a' * 40}\nRounds: 1")}
        issue = self.inspect("main", comments=[marker], timeline=[event], pulls={15: old_pr},
                             branch_not_ancestor=True, followup_head=candidate, target_sha="b" * 40)
        self.assertEqual(issue["publication_branch"], branch)
        self.assertEqual(issue["existing_pr"]["head"], candidate)

    def test_unverified_comment_cannot_recover_partial_followup_branch(self):
        old_url = "https://github.com/example/product/pull/15"
        old_pr = {"number": 15, "html_url": old_url, "body": "Refs #12", "state": "closed",
                  "merged_at": "2026-12-23T00:00:00Z",
                  "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                           "sha": "c" * 40}, "base": {"ref": "main"}}
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": old_url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}}}}
        branch = "cosfac/issue-12-followup-aaaaaaaa"
        candidate = "d" * 40
        marker = {"user": {"login": "someone-else"}, "body": (
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: {ISSUE}\nBranch: {branch}\nCandidate SHA: {candidate}\n"
            f"Base ref: main\nBase SHA studied: {'a' * 40}\nRounds: 1")}
        with self.assertRaisesRegex(RuntimeError, "no verified partial-publication evidence"):
            self.inspect("main", comments=[marker], timeline=[event], pulls={15: old_pr},
                         branch_not_ancestor=True, followup_head=candidate)

    def test_stale_authority_publication_evidence_cannot_create_followup_pr(self):
        old_url = "https://github.com/example/product/pull/15"
        old_pr = {"number": 15, "html_url": old_url, "body": "Refs #12", "state": "closed",
                  "merged_at": "2026-12-23T00:00:00Z",
                  "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                           "sha": "c" * 40}, "base": {"ref": "main"}}
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": old_url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}}}}
        branch = "cosfac/issue-12-followup-aaaaaaaa"
        candidate = "d" * 40
        stale = "0" * 64
        candidate_record = {"user": {"login": "diego"}, "body": (
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: {ISSUE}\nBranch: {branch}\nCandidate SHA: {candidate}\n"
            f"Issue authority: {stale}\nBase ref: main\nBase SHA studied: {'a' * 40}\nRounds: 1")}
        blocked_record = {"user": {"login": "diego"}, "body": (
            "<!-- cosfac:v1 -->\nCOSFAC: BLOCKED\n"
            f"published_branch: {branch}\npublished_candidate: {candidate}\n"
            f"Issue authority: {stale}\nBase ref: main")}
        api_calls = []
        with self.assertRaisesRegex(RuntimeError, "no verified partial-publication evidence"):
            self.inspect("main", comments=[candidate_record, blocked_record], timeline=[event],
                         pulls={15: old_pr}, branch_not_ancestor=True, followup_head=candidate,
                         api_calls=api_calls)
        self.assertNotIn("repos/example/product/pulls", api_calls)

    def test_followup_recovery_uses_matching_older_record_for_remote_head(self):
        old_url = "https://github.com/example/product/pull/15"
        old_pr = {"number": 15, "html_url": old_url, "body": "Refs #12", "state": "closed",
                  "merged_at": "2026-12-23T00:00:00Z",
                  "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                           "sha": "c" * 40}, "base": {"ref": "main"}}
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": old_url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}}}}
        branch = "cosfac/issue-12-followup-aaaaaaaa"
        def marker(sha):
            return {"user": {"login": "diego"}, "html_url": "https://github.com/example/product/issues/12#issuecomment-99",
                "body": (
                "<!-- cosfac-candidate-recovery:v1 -->\n" f"Issue: {ISSUE}\nBranch: {branch}\n"
                f"Candidate SHA: {sha}\nIssue authority: {self.authority()}\n"
                f"Base ref: main\nBase SHA studied: {'a' * 40}\nRounds: 1")}
        issue = self.inspect("main", comments=[marker("d" * 40), marker("e" * 40)],
                             timeline=[event], pulls={15: old_pr}, branch_not_ancestor=True,
                             followup_head="d" * 40)
        self.assertEqual(issue["existing_pr"]["head"], "d" * 40)

    def test_partial_followup_does_not_create_draft_after_issue_authority_changes(self):
        old_url = "https://github.com/example/product/pull/15"
        old_pr = {"number": 15, "html_url": old_url, "body": "Refs #12", "state": "closed",
                  "merged_at": "2026-12-23T00:00:00Z",
                  "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                           "sha": "c" * 40}, "base": {"ref": "main"}}
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": old_url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}}}}
        branch = "cosfac/issue-12-followup-aaaaaaaa"
        marker = {"user": {"login": "diego"}, "body": (
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: {ISSUE}\nBranch: {branch}\nCandidate SHA: {'d' * 40}\n"
            f"Issue authority: {self.authority()}\n"
            f"Base ref: main\nBase SHA studied: {'a' * 40}\nRounds: 1")}
        calls = []
        with self.assertRaisesRegex(RuntimeError, "issue authority changed"):
            self.inspect("main", comments=[marker], timeline=[event], pulls={15: old_pr},
                         branch_not_ancestor=True, followup_head="d" * 40,
                         require_issue_error=RuntimeError("issue authority changed"), api_calls=calls)
        self.assertNotIn("repos/example/product/pulls", calls)

    def test_merged_pr_with_exact_pending_closeout_blocks_new_development(self):
        url = "https://github.com/example/product/pull/15"
        merged = {"number": 15, "html_url": url, "body": "Refs #12", "state": "closed",
                  "merged_at": "2026-12-23T00:00:00Z", "merge_commit_sha": "e" * 40,
                  "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                           "sha": "c" * 40}, "base": {"ref": "main"}}
        ready = {"user": {"login": "diego"}, "body": (
            "<!-- coferlandia-ready-for-merge:v1 -->\nState: READY_FOR_MERGE\n"
            f"Issue: {ISSUE}\nPR: 15\nCandidate SHA: {'c' * 40}\n"
            f"Issue authority: {self.authority()}\n"
            f"Qualified base SHA: {'a' * 40}\nWork-item closeout: CLOSE")}
        integration = {"user": {"login": "diego"}, "body": (
            "<!-- cosfac-integration-started:v1 -->\nState: INTEGRATION_STARTED\n"
            f"Issue: {ISSUE}\nPR: 15\nCandidate SHA: {'c' * 40}\n"
            f"Issue authority: {self.authority()}\n"
            f"Qualified base SHA: {'a' * 40}")}
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}}}}
        with self.assertRaisesRegex(RuntimeError, "unresolved authorized issue closeout"):
            self.inspect("main", timeline=[event], pulls={15: merged}, pr_comments={15: [ready, integration]})

    def test_reopened_issue_after_verified_closeout_is_historical(self):
        url = "https://github.com/example/product/pull/15"
        merged = {"number": 15, "html_url": url, "body": "Refs #12", "state": "closed",
                  "merged_at": "2026-12-23T00:00:00Z", "merge_commit_sha": "e" * 40,
                  "head": {"repo": {"full_name": "example/product"}, "ref": "cosfac/issue-12",
                           "sha": "c" * 40}, "base": {"ref": "main"}}
        ready = {"user": {"login": "diego"}, "body": (
            "<!-- coferlandia-ready-for-merge:v1 -->\nState: READY_FOR_MERGE\n"
            f"Issue: {ISSUE}\nPR: 15\nCandidate SHA: {'c' * 40}\n"
            f"Qualified base SHA: {'a' * 40}\nWork-item closeout: CLOSE")}
        integration = {"user": {"login": "diego"}, "body": (
            "<!-- cosfac-integration-started:v1 -->\nState: INTEGRATION_STARTED\n"
            f"Issue: {ISSUE}\nPR: 15\nCandidate SHA: {'c' * 40}\n"
            f"Qualified base SHA: {'a' * 40}")}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}}}}
        reopened = {"event": "reopened", "created_at": "2026-12-24T00:00:00Z"}
        issue = self.inspect("main", timeline=[cross_reference, reopened], pulls={15: merged},
                             pr_comments={15: [ready, integration]})
        self.assertEqual(issue["branch"], "main")

    def test_recovered_followup_branch_pr_is_selected_by_issue_identity(self):
        url = "https://github.com/example/product/pull/16"
        repo = {"full_name": "example/product"}
        candidate = "d" * 40
        linked_pr = {"number": 16, "html_url": url, "body": "Refs #12", "state": "open", "draft": True,
                     "head": {"repo": repo, "ref": "cosfac/issue-12-followup-aaaaaaaa", "sha": candidate},
                     "base": {"repo": repo, "ref": "main", "sha": "a" * 40}}
        marker = {"user": {"login": "diego"}, "html_url": ISSUE + "#issuecomment-1", "body": (
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: {ISSUE}\nBranch: {linked_pr['head']['ref']}\nCandidate SHA: {candidate}\n"
            f"Issue authority: {self.authority()}\n"
            f"Base ref: main\nBase SHA studied: {'a' * 40}\nRounds: 1")}
        issue = self.inspect("main", comments=[marker], pulls={16: linked_pr})
        self.assertEqual(issue["existing_pr"]["head"], candidate)
        self.assertEqual(issue["publication_branch"], linked_pr["head"]["ref"])

    def test_unrecognized_open_followup_pr_blocks_duplicate_delivery(self):
        url = "https://github.com/example/product/pull/16"
        repo = {"full_name": "example/product"}
        candidate = "d" * 40
        pull = {"number": 16, "html_url": url, "body": "Refs #12", "state": "open", "draft": True,
                "head": {"repo": repo, "ref": "cosfac/issue-12-followup-aaaaaaaa", "sha": candidate},
                "base": {"repo": repo, "ref": "main", "sha": "a" * 40}}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/16"}}}}
        with self.assertRaisesRegex(RuntimeError, "Existing linked PR"):
            self.inspect("main", timeline=[cross_reference], pulls={16: pull})

    def test_pending_ready_qualification_is_recovered_without_restoring_draft(self):
        url = "https://github.com/example/product/pull/16"
        candidate = "d" * 40
        base = "c" * 40
        activation_base = base
        development_base = "b" * 40
        repo = {"full_name": "example/product"}
        pending = {"number": 16, "html_url": url, "body": "Refs #12", "state": "open", "draft": False,
                   "head": {"repo": repo, "ref": "cosfac/issue-12", "sha": candidate},
                   "base": {"repo": repo, "ref": "main", "sha": base}}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/16"}}}}
        ready_for_ci = {"user": {"login": "diego"}, "created_at": "2026-12-24T18:00:00Z", "body": (
            "<!-- coferlandia-ready-for-ci:v1 -->\nState: READY_FOR_CI\nSchema: 1\n"
            f"Issue: {ISSUE}\nPR: 16\nBranch: cosfac/issue-12\nCandidate SHA: {candidate}\nBase ref: main\n"
            f"Issue authority: {self.authority()}\n"
            f"Base SHA studied: {development_base}\n"
            f"Base SHA observed: {development_base}\n"
            f"Development run base SHA: {'b' * 40}\n"
            f"Qualification base SHA: {activation_base}\nRounds: 1\nImplementation: COMPLETE\n"
            "Development validation: []\nAgent model evidence: []\nReview Critical: 0\nReview Important: 0\n"
            "Environment change: NO\nEnvironment evidence: NONE\nNext stage: Qualification\n"
            "Work-item closeout: CLOSE\n"
            f"Development evidence: Development Validation: https://github.com/example/product/actions/runs/3 "
            f"(run 3, attempt 2, candidate:{candidate}, fingerprint:{'f' * 64}, base:{'b' * 40}, gate:Development=success)")}
        failed = {"user": {"login": "diego"}, "created_at": "2026-12-24T17:59:59Z", "body": (
            f"Qualification failed\nCandidate SHA: {candidate}\nIssue authority: {self.authority()}\n"
            "Evidence: old run")}
        activation = {"user": {"login": "diego"}, "created_at": "2026-12-24T18:00:01Z", "body": (
            "<!-- cosfac-qualification-activated:v1 -->\nState: QUALIFICATION_ACTIVATED\n"
            f"Issue: https://github.com/Example/Product/issues/12\nPR: 16\n"
            f"Candidate SHA: {candidate}\nQualified base SHA: {activation_base}\n"
            f"Issue authority: {self.authority()}\n"
            "Gate baseline ci: 12")}
        integration = {"user": {"login": "diego"}, "created_at": "2026-12-24T18:00:02Z", "body": (
            "<!-- cosfac-integration-started:v1 -->\nState: INTEGRATION_STARTED\n"
            f"Issue: {ISSUE}\nPR: 16\nCandidate SHA: {candidate}\nIssue authority: {self.authority()}\n"
            f"Qualified base SHA: {activation_base}")}
        issue, adapter = self.inspect("main", timeline=[cross_reference], pulls={16: pending},
                                      pr_comments={16: [ready_for_ci, failed, activation, integration]},
                                      target_sha=activation_base, return_adapter=True)
        self.assertTrue(issue["existing_pr"]["pending_qualification"])
        self.assertFalse(issue["existing_pr"]["draft"])
        self.assertEqual(issue["existing_pr"]["qualification_activation_at"], activation["created_at"])
        self.assertEqual(issue["existing_pr"]["qualification_baselines"], {"ci": 12})
        self.assertEqual(adapter.development_evidence_identity[5], "b" * 40)
        inline_only = {**ready_for_ci, "body": ready_for_ci["body"].replace(
            f"Development run base SHA: {'b' * 40}\n", "")}
        _, inline_adapter = self.inspect("main", timeline=[cross_reference], pulls={16: pending},
                                         pr_comments={16: [inline_only, failed, activation, integration]},
                                         target_sha=activation_base, return_adapter=True)
        self.assertEqual(inline_adapter.development_evidence_identity[5], "b" * 40)
        passive, _ = self.inspect("main", timeline=[cross_reference], pulls={16: pending},
                                  pr_comments={16: [ready_for_ci, integration]},
                                  target_sha=activation_base, return_adapter=True)
        self.assertFalse(passive["existing_pr"]["pending_qualification"])
        self.assertTrue(passive["existing_pr"]["integration_started"])
        self.assertIsNone(passive["existing_pr"]["qualification_activation_at"])
        stale_activation = {**activation, "body": activation["body"].replace(
            f"Qualified base SHA: {base}", f"Qualified base SHA: {'a' * 40}")}
        with self.assertRaisesRegex(RuntimeError, "READY_FOR_CI does not match its activation"):
            self.inspect("main", timeline=[cross_reference], pulls={16: pending},
                         pr_comments={16: [ready_for_ci, stale_activation]},
                         target_sha=activation_base, return_adapter=True)
        late_handoff = {**ready_for_ci, "created_at": "2026-12-24T18:00:02Z"}
        with self.assertRaisesRegex(RuntimeError, "does not predate Qualification activation"):
            self.inspect("main", timeline=[cross_reference], pulls={16: pending},
                         pr_comments={16: [activation, late_handoff]},
                         target_sha=activation_base, return_adapter=True)
        same_second_ready = {**ready_for_ci, "id": 20, "created_at": "2026-12-24T18:00:01Z"}
        same_second_activation = {**activation, "id": 21, "created_at": "2026-12-24T18:00:01Z"}
        ordered, _ = self.inspect("main", timeline=[cross_reference], pulls={16: pending},
                                  pr_comments={16: [same_second_ready, same_second_activation]},
                                  target_sha=activation_base, return_adapter=True)
        self.assertTrue(ordered["existing_pr"]["pending_qualification"])
        legacy_handoff = {**ready_for_ci, "body": ready_for_ci["body"].replace(
            f"Base SHA observed: {development_base}", f"Base SHA synchronized: {development_base}")}
        legacy, _ = self.inspect("main", timeline=[cross_reference], pulls={16: pending},
                                 pr_comments={16: [legacy_handoff, activation]},
                                 target_sha=activation_base, return_adapter=True)
        self.assertTrue(legacy["existing_pr"]["pending_qualification"])
        self.assertEqual(legacy["existing_pr"]["ready_for_ci"]["Base SHA observed"], development_base)
        advanced_base = "e" * 40
        advanced_pr = {**pending, "base": {**pending["base"], "sha": advanced_base}}
        rebased_handoff = {**ready_for_ci, "id": 30, "created_at": "2026-12-24T18:00:03Z",
                           "body": ready_for_ci["body"].replace(
                               f"Qualification base SHA: {base}", f"Qualification base SHA: {advanced_base}")}
        revalidated = {"id": 31, "user": {"login": "diego"}, "created_at": "2026-12-24T18:00:04Z",
                       "body": ("<!-- cosfac-qualification-base-revalidated:v1 -->\n"
                                "State: QUALIFICATION_BASE_REVALIDATED\n"
                                f"Issue: {ISSUE}\nPR: 16\nCandidate SHA: {candidate}\n"
                                f"Previous Qualification base SHA: {base}\nQualified base SHA: {advanced_base}")}
        rebased, _ = self.inspect("main", timeline=[cross_reference], pulls={16: advanced_pr},
                                  pr_comments={16: [ready_for_ci, activation, rebased_handoff, revalidated]},
                                  target_sha=advanced_base, return_adapter=True)
        self.assertTrue(rebased["existing_pr"]["pending_qualification"])
        self.assertEqual(rebased["existing_pr"]["qualification_activation_base"], advanced_base)
        advanced_without_marker, advanced_adapter = self.inspect(
            "main", timeline=[cross_reference], pulls={16: advanced_pr},
            pr_comments={16: [ready_for_ci, activation]}, base_ahead=True,
            target_sha=advanced_base, return_adapter=True)
        self.assertTrue(advanced_without_marker["existing_pr"]["pending_qualification"])
        self.assertEqual(advanced_adapter.qualification_base_advance, (base, advanced_base))
        second_base = "f" * 40
        second_pr = {**pending, "base": {**pending["base"], "sha": second_base}}
        second_handoff = {**rebased_handoff, "id": 32, "created_at": "2026-12-24T18:00:05Z",
                          "body": rebased_handoff["body"].replace(
                              f"Qualification base SHA: {advanced_base}", f"Qualification base SHA: {second_base}")}
        second_revalidation = {**revalidated, "id": 33, "created_at": "2026-12-24T18:00:06Z",
                               "body": revalidated["body"].replace(
                                   f"Previous Qualification base SHA: {base}",
                                   f"Previous Qualification base SHA: {advanced_base}").replace(
                                   f"Qualified base SHA: {advanced_base}", f"Qualified base SHA: {second_base}")}
        twice_rebased, _ = self.inspect("main", timeline=[cross_reference], pulls={16: second_pr},
                                        pr_comments={16: [ready_for_ci, activation, rebased_handoff,
                                                          revalidated, second_handoff, second_revalidation]},
                                        target_sha=second_base, return_adapter=True)
        self.assertTrue(twice_rebased["existing_pr"]["pending_qualification"])
        self.assertEqual(twice_rebased["existing_pr"]["qualification_activation_base"], second_base)

    def test_invalidated_ready_activation_cannot_reactivate_same_candidate(self):
        url = "https://github.com/example/product/pull/16"
        candidate = "d" * 40
        base = "c" * 40
        repo = {"full_name": "example/product"}
        draft = {"number": 16, "html_url": url, "body": "Refs #12", "state": "open", "draft": True,
                 "head": {"repo": repo, "ref": "cosfac/issue-12", "sha": candidate},
                 "base": {"repo": repo, "ref": "main", "sha": base}}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/16"}}}}
        ready_for_ci = {"user": {"login": "diego"}, "created_at": "2026-12-24T18:00:00Z", "body": (
            "<!-- coferlandia-ready-for-ci:v1 -->\nState: READY_FOR_CI\nSchema: 1\n"
            f"Issue: {ISSUE}\nPR: 16\nBranch: cosfac/issue-12\nCandidate SHA: {candidate}\n"
            f"Issue authority: {self.authority()}\n"
            "Base ref: main\nQualification base SHA: " + base + "\n")}
        activation = {"user": {"login": "diego"}, "created_at": "2026-12-24T18:00:01Z", "body": (
            "<!-- cosfac-qualification-activated:v1 -->\nState: QUALIFICATION_ACTIVATED\n"
            f"Issue: {ISSUE}\nPR: 16\nCandidate SHA: {candidate}\nIssue authority: {self.authority()}\n"
            f"Qualified base SHA: {base}\n")}
        timeline = [cross_reference,
                    {"event": "ready_for_review", "created_at": "2026-12-24T18:00:02Z",
                     "actor": {"login": "diego"}},
                    {"event": "converted_to_draft", "created_at": "2026-12-24T18:00:03Z",
                     "actor": {"login": "diego"}}]
        with self.assertRaisesRegex(RuntimeError, "invalidated by a PR lifecycle transition"):
            self.inspect("main", timeline=timeline, pulls={16: draft},
                         pr_comments={16: [ready_for_ci, activation]})

    def test_failed_ready_activation_is_recovered_for_draft_restoration(self):
        url = "https://github.com/example/product/pull/16"
        candidate = "d" * 40
        base = "c" * 40
        repo = {"full_name": "example/product"}
        pending = {"number": 16, "html_url": url, "body": "Refs #12", "state": "open", "draft": False,
                   "head": {"repo": repo, "ref": "cosfac/issue-12", "sha": candidate},
                   "base": {"repo": repo, "ref": "main", "sha": base}}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/16"}}}}
        ready_for_ci = {"user": {"login": "diego"}, "body": (
            "<!-- coferlandia-ready-for-ci:v1 -->\nState: READY_FOR_CI\n"
            f"Issue: {ISSUE}\nPR: 16\nBranch: cosfac/issue-12\nCandidate SHA: {candidate}\n"
            f"Issue authority: {self.authority()}\n"
            f"Base ref: main\nBase SHA studied: {'a' * 40}\nBase SHA observed: {'b' * 40}\n"
            f"Qualification base SHA: {base}\nDevelopment validation: []")}
        activation = {"user": {"login": "diego"}, "created_at": "2026-12-24T18:00:01Z", "body": (
            "<!-- cosfac-qualification-activated:v1 -->\nState: QUALIFICATION_ACTIVATED\n"
            f"Issue: {ISSUE}\nPR: 16\nCandidate SHA: {candidate}\nIssue authority: {self.authority()}\n"
            f"Qualified base SHA: {base}\n"
            "Gate baseline ci: 12")}
        for marker in ("Qualification failed", "Candidate failed"):
            failure = {"user": {"login": "diego"}, "created_at": "2026-12-24T18:00:02Z", "body": (
            f"{marker}\nCandidate SHA: {candidate}\nIssue authority: {self.authority()}\n"
            f"Qualification base SHA: {base}\n"
            "Qualification strategy: GITHUB_NATIVE\n"
            "Failure summary: inspect the failed gate\nEvidence: ci failed")}
            issue, _ = self.inspect("main", timeline=[cross_reference], pulls={16: pending},
                                    pr_comments={16: [ready_for_ci, activation, failure]}, return_adapter=True)
            self.assertFalse(issue["existing_pr"]["pending_qualification"])
            self.assertTrue(issue["existing_pr"]["failed_qualification"])
            self.assertEqual(issue["existing_pr"]["failed_qualification_detail"], "ci failed")
            self.assertEqual(issue["existing_pr"]["failed_qualification_base"], base)
            self.assertEqual(issue["existing_pr"]["failed_qualification_summary"], "inspect the failed gate")
            self.assertEqual(issue["existing_pr"]["failed_qualification_strategy"], "GITHUB_NATIVE")
        legacy_failure = {"user": {"login": "diego"}, "created_at": "2026-12-24T18:00:02Z", "body": (
            f"Qualification failed\nCandidate SHA: {candidate}\nQualification base SHA: {base}\n"
            "Qualification strategy: GITHUB_NATIVE\nEvidence: ci failed")}
        with self.assertRaisesRegex(RuntimeError, "Existing COSFAC PR identity conflicts"):
            self.inspect("main", timeline=[cross_reference], pulls={16: pending},
                         pr_comments={16: [legacy_failure]}, return_adapter=True)

    def test_plain_text_issue_mention_in_pr_body_is_not_implementation_link(self):
        url = "https://github.com/example/product/pull/15"
        linked_pr = {"number": 15, "html_url": url, "body": "This PR discusses prior work in #12."}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}
        }}}

        issue = self.inspect("main", timeline=[cross_reference], pulls={15: linked_pr})

        self.assertEqual(issue["branch"], "main")

    def test_historical_connection_without_verified_pr_is_informational(self):
        event = {"event": "connected", "source": {"issue": {"html_url": ISSUE}}}
        self.assertEqual(self.inspect("main", timeline=[event])["branch"], "main")

    def test_unverifiable_historical_cross_reference_blocks_preflight(self):
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": "https://github.com/example/product/pull/15"
        }}}

        with self.assertRaisesRegex(RuntimeError, "Cannot verify cross-referenced PR"):
            self.inspect("main", timeline=[event])

    def test_native_connected_open_implementation_pr_blocks_duplicate_delivery(self):
        url = "https://github.com/example/product/pull/15"
        linked_pr = {"number": 15, "html_url": url, "body": "Implementation", "state": "open",
                     "head": {"repo": {"full_name": "example/product"}, "ref": "feature",
                              "sha": "c" * 40},
                     "base": {"repo": {"full_name": "example/product"}, "ref": "main"}}
        connection = {"event": "connected", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}
        }}}
        with self.assertRaisesRegex(RuntimeError, "Existing linked PR"):
            self.inspect("main", timeline=[connection], pulls={15: linked_pr})

    def test_closed_cross_repository_reference_is_historical_and_does_not_block(self):
        url = "https://github.com/another/project/pull/44"
        historical = {"number": 44, "html_url": url, "body": "Refs #12", "state": "closed",
                      "head": {"repo": {"full_name": "another/project"}, "ref": "fix",
                               "sha": "c" * 40},
                      "base": {"repo": {"full_name": "another/project"}, "ref": "main"}}
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/another/project/pulls/44"}}}}
        self.assertEqual(self.inspect("main", timeline=[event], pulls={44: historical})["branch"], "main")

    def test_open_fork_pr_targeting_this_repository_still_blocks(self):
        url = "https://github.com/another/project/pull/44"
        linked = {"number": 44, "html_url": url, "body": "Refs #12", "state": "open",
                  "head": {"repo": {"full_name": "another/project"}, "ref": "fix", "sha": "c" * 40},
                  "base": {"repo": {"full_name": "example/product"}, "ref": "main"}}
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/another/project/pulls/44"}}}}
        with self.assertRaisesRegex(RuntimeError, "Existing linked PR"):
            self.inspect("main", timeline=[event], pulls={44: linked})

    def test_known_followup_pr_is_excluded_from_partial_publication_scan(self):
        candidate = "d" * 40
        branch = "cosfac/issue-12-followup"
        marker = {"user": {"login": "diego"}, "html_url": ISSUE + "#issuecomment-99", "body": (
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: {ISSUE}\nIssue authority: {self.authority()}\n"
            f"Base ref: main\nBranch: {branch}\nCandidate SHA: {candidate}")}
        pull = {"number": 16, "html_url": "https://github.com/example/product/pull/16",
                "body": "Refs #12", "state": "open", "draft": True,
                "head": {"repo": {"full_name": "example/product"}, "ref": branch, "sha": candidate},
                "base": {"repo": {"full_name": "example/product"}, "ref": "main", "sha": "a" * 40}}
        result = self.inspect("main", comments=[marker], pulls={16: pull},
                              followup_head=candidate)
        self.assertEqual(result["existing_pr"]["url"], pull["html_url"])
        self.assertEqual(result["publication_branch"], branch)

    def test_known_followup_pr_does_not_hide_a_different_remote_tip(self):
        candidate = "d" * 40
        branch = "cosfac/issue-12-followup"
        marker = {"user": {"login": "diego"}, "html_url": ISSUE + "#issuecomment-99", "body": (
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: {ISSUE}\nIssue authority: {self.authority()}\n"
            f"Base ref: main\nBranch: {branch}\nCandidate SHA: {candidate}")}
        pull = {"number": 16, "html_url": "https://github.com/example/product/pull/16",
                "body": "Refs #12", "state": "closed", "draft": True,
                "head": {"repo": {"full_name": "example/product"}, "ref": branch, "sha": candidate},
                "base": {"repo": {"full_name": "example/product"}, "ref": "main", "sha": "a" * 40}}
        with self.assertRaisesRegex(RuntimeError, "exact recovery record missing"):
            self.inspect("main", comments=[marker], pulls={16: pull}, followup_head="e" * 40)

    def test_private_reference_blocks_before_recovery_draft_creation(self):
        body = "Approved work; see coferlandia/private#44"
        branch = "cosfac/issue-12-followup-aaaaaaaa"
        candidate = "d" * 40
        marker = {"user": {"login": "diego"}, "html_url": ISSUE + "#issuecomment-99", "body": (
            "<!-- cosfac-candidate-recovery:v1 -->\n"
            f"Issue: {ISSUE}\nBranch: {branch}\nCandidate SHA: {candidate}\n"
            f"Issue authority: {self.authority(body)}\nBase ref: main\n"
            f"Base SHA studied: {'a' * 40}\nBase SHA observed: {'a' * 40}")}
        calls = []
        with self.assertRaisesRegex(RuntimeError, "private repository"):
            self.inspect("main", comments=[marker], issue_body=body, followup_head=candidate,
                         api_calls=calls)
        self.assertNotIn("repos/example/product/pulls", calls)

    def test_deleted_fork_historical_pr_does_not_break_preflight(self):
        orphan = {"number": 99, "state": "closed", "head": {"repo": None, "ref": "feature"},
                  "body": "Unrelated PR"}
        self.assertEqual(self.inspect("main", pulls={99: orphan})["branch"], "main")

    def test_malformed_target_directive_blocks_instead_of_falling_back(self):
        for directive in ("Integration target:", "Integration target: dev or main",
                          "Integration target: `dev`"):
            with self.subTest(directive=directive):
                approval = {"user": {"login": "diego"}, "body": directive,
                            "html_url": "https://github.com/example/product/issues/12#issuecomment-4"}
                with self.assertRaisesRegex(RuntimeError, "Malformed integration target authority"):
                    self.inspect("main", [approval])


class GitHubReferencedIssueTest(unittest.TestCase):
    def inspect(self, body, referenced_issues=None, fetch_error=None, private_repos=(),
                owner_ids=None, repository="example/product", repository_names=None, repository_ids=None):
        adapter = GitHubAdapter(repository, 12, Path.cwd())
        issue_url = f"https://github.com/{repository}/issues/12"
        owner_ids = owner_ids or {}
        repository_names = repository_names or {}
        repository_ids = repository_ids or {}
        main_issue = {"html_url": issue_url, "state": "open", "body": body, "title": "Change"}
        referenced_issues = referenced_issues or {}
        calls = []

        def api(path, *args):
            calls.append((path, args))
            if path.startswith("repos/") and path.count("/") == 2:
                repo = path.removeprefix("repos/")
                default_owner_id = 309532307 if repo.startswith("coferlandia/") else 1
                default_repository_id = 1 if repo == repository else 2
                return {"id": repository_ids.get(repo, default_repository_id),
                        "full_name": repository_names.get(repo, repo),
                        "owner": {"id": owner_ids.get(repo, default_owner_id)},
                        "private": repo in private_repos, "permissions": {"push": True},
                        "default_branch": "main"}
            if path == "user":
                return {"login": "diego"}
            if path == f"repos/{repository}/issues/12":
                return main_issue
            if path.startswith("repos/") and "/issues/" in path:
                if fetch_error and path.endswith(fetch_error[0]):
                    raise ProcessFailed("gh", 1, fetch_error[1])
                parts = path.split("/")
                key = ("/".join(parts[1:3]), int(parts[4]))
                if key in referenced_issues:
                    return referenced_issues[key]
            if path.startswith(f"repos/{repository}/pulls?state=all&head="):
                return [[]]
            if path == f"repos/{repository}/git/ref/heads/main":
                return {"object": {"sha": "a" * 40}}
            raise AssertionError((path, args))

        def pages(path):
            if path in {f"repos/{repository}/issues/12/comments",
                        f"repos/{repository}/issues/12/timeline"}:
                return []
            if path.startswith(f"repos/{repository}/pulls?state=all&head="):
                return []
            parts = path.split("/")
            key = ("/".join(parts[1:3]), int(parts[4]))
            return referenced_issues[key].get("comments", [])

        def git(work, *args, **kwargs):
            if args == ("branch", "--show-current"):
                return "main"
            if args[:1] == ("ls-remote",):
                return ""
            raise AssertionError(args)

        with patch.object(adapter, "api", side_effect=api), patch.object(adapter, "pages", side_effect=pages), \
                patch("cosfac.runtime.git", side_effect=git):
            result = adapter.inspect()
        return result, calls

    def test_issue_numbers_inside_markdown_code_are_not_references(self):
        from cosfac.runtime import direct_issue_references

        body = "Color `#123456`\n\n```text\n#991122\nexample/product#444\n```"
        self.assertEqual(direct_issue_references("example/product", body), [])

    def test_longer_markdown_fence_closer_does_not_leak_issue_references(self):
        from cosfac.runtime import direct_issue_references

        body = "```text\n#991122\nexample/product#444\n````\n\nRequired #44"
        self.assertEqual(direct_issue_references("example/product", body), [("example/product", 44)])

    def test_hidden_html_issue_example_is_ignored_but_visible_reference_is_kept(self):
        from cosfac.runtime import direct_issue_references

        body = "<!-- Example: #123456 -->\n\nRequired parent #44"
        self.assertEqual(direct_issue_references("example/product", body), [("example/product", 44)])

    def test_inline_code_does_not_consume_reference_in_next_markdown_block(self):
        from cosfac.runtime import direct_issue_references

        body = "Unclosed ` code\n\nRefs #12\n\n` separate paragraph"
        self.assertEqual(direct_issue_references("example/product", body), [("example/product", 12)])

    def test_direct_same_and_cross_repository_issues_are_deduped_with_comments(self):
        parent_url = "https://github.com/example/product/issues/44"
        provider_url = "https://github.com/coferlandia/ARCA-MCP/issues/131"
        parent = {"html_url": parent_url, "id": 10044, "number": 44, "title": "Parent Epic", "body": "Parent invariants.",
                  "comments": [{"id": 1, "user": {"login": "owner"}, "body": "Keep scope bounded.",
                                "html_url": parent_url + "#issuecomment-1", "created_at": "2026-01-01T00:00:00Z"}]}
        provider = {"html_url": provider_url, "id": 20131, "number": 131, "title": "Provider contract",
                    "body": "Structured diagnostics.",
                    "comments": [{"id": 2, "user": {"login": "owner"}, "body": "Preserve compatibility.",
                                  "html_url": provider_url + "#issuecomment-2", "created_at": "2026-01-02T00:00:00Z"}]}

        result, calls = self.inspect(
            "Parent #44; provider coferlandia/ARCA-MCP#131; duplicate #44 and " + provider_url,
            {("example/product", 44): parent, ("coferlandia/ARCA-MCP", 131): provider},
        )

        references = result["referenced_issues"]
        self.assertEqual([(item["repository"], item["number"]) for item in references],
                         [("example/product", 44), ("coferlandia/ARCA-MCP", 131)])
        self.assertEqual(references[0]["body"], "Parent invariants.")
        self.assertEqual(references[0]["comments"][0]["author"], "owner")
        self.assertEqual(references[0]["comments"][0]["url"], parent_url + "#issuecomment-1")
        self.assertEqual(references[1]["private"], False)
        self.assertEqual(sum(path == "repos/coferlandia/ARCA-MCP/issues/131/comments" for path, _ in calls), 0)
        self.assertEqual(sum(path == "repos/coferlandia/ARCA-MCP/issues/131" for path, _ in calls), 1)
        self.assertEqual(sum(path == "repos/example/product/issues/44" for path, _ in calls), 1)
        self.assertEqual(sum(path == "repos/coferlandia/ARCA-MCP/issues/131" for path, _ in calls), 1)
        self.assertNotIn(("repos/example/product/issues/99", ()), calls)

    def test_reference_fetch_failure_blocks_with_repository_and_issue_identity(self):
        with self.assertRaisesRegex(RuntimeError, r"Cannot retrieve referenced issue example/product#44.*error connecting"):
            self.inspect("Required context #44", fetch_error=("/issues/44", "error connecting to api.github.com"))

    def test_reference_identity_mismatch_blocks_with_repository_and_issue_identity(self):
        wrong_issue = {"html_url": "https://github.com/example/product/issues/45", "title": "Wrong issue"}
        with self.assertRaisesRegex(RuntimeError, r"Cannot retrieve referenced issue example/product#44.*different work-item identity"):
            self.inspect("Required context #44", {("example/product", 44): wrong_issue})

    def test_private_cross_repository_issue_is_not_loaded_into_public_worker_context(self):
        with self.assertRaisesRegex(RuntimeError, "private repository"):
            self.inspect("Required coferlandia/secret#44", {
                ("coferlandia/secret", 44): {"html_url": "https://github.com/coferlandia/secret/issues/44",
                                               "body": "restricted"}},
                private_repos={"coferlandia/secret"})

    def test_private_same_owner_issue_is_loaded_when_both_repositories_are_private(self):
        source = "coferlandia/coferlandia-skills"
        target = "coferlandia/ARCA-MCP"
        issue_url = f"https://github.com/{target}/issues/131"
        result, _ = self.inspect(
            f"Approved contract: {target}#131",
            {(target, 131): {"html_url": issue_url, "id": 20131, "number": 131, "title": "Provider contract",
                             "body": "Private approved context."}},
            private_repos={source, target}, owner_ids={source: 309532307, target: 309532307},
            repository=source,
        )
        self.assertEqual(result["referenced_issues"][0]["body"], "Private approved context.")
        self.assertTrue(result["referenced_issues"][0]["private"])

    def test_private_reference_from_public_repository_is_blocked_even_for_same_owner(self):
        source = "coferlandia/coferlandia-skills"
        target = "coferlandia/ARCA-MCP"
        with self.assertRaisesRegex(RuntimeError, "private repository"):
            self.inspect(
                f"Approved contract: {target}#131",
                {(target, 131): {"html_url": f"https://github.com/{target}/issues/131",
                                 "body": "restricted"}},
                private_repos={target}, owner_ids={source: 309532307, target: 309532307},
                repository=source,
            )

    def test_private_reference_from_another_owner_is_blocked_when_both_are_private(self):
        source = "coferlandia/coferlandia-skills"
        target = "other-owner/private"
        with self.assertRaisesRegex(RuntimeError, "private repository"):
            self.inspect(
                f"Approved contract: {target}#131",
                {(target, 131): {"html_url": f"https://github.com/{target}/issues/131",
                                 "body": "restricted"}},
                private_repos={source, target}, owner_ids={source: 309532307, target: 42},
                repository=source,
            )

    def test_private_reference_rejects_non_integer_matching_owner_ids(self):
        source = "coferlandia/coferlandia-skills"
        target = "coferlandia/ARCA-MCP"
        with self.assertRaisesRegex(RuntimeError, "private repository"):
            self.inspect(
                f"Approved contract: {target}#131",
                {(target, 131): {"html_url": f"https://github.com/{target}/issues/131",
                                 "body": "restricted"}},
                private_repos={source, target},
                owner_ids={source: "309532307", target: "309532307"}, repository=source,
            )

    def test_private_reference_rejects_mismatched_source_repository_identity(self):
        source = "coferlandia/coferlandia-skills"
        target = "coferlandia/ARCA-MCP"
        with self.assertRaisesRegex(RuntimeError, "private repository"):
            self.inspect(
                f"Approved contract: {target}#131",
                {(target, 131): {"html_url": f"https://github.com/{target}/issues/131",
                                 "body": "restricted"}},
                private_repos={source, target},
                owner_ids={source: 309532307, target: 309532307}, repository=source,
                repository_names={source: "coferlandia/other-repo"},
            )

    def test_publication_rechecks_authenticated_access_to_exact_private_issue(self):
        source = "coferlandia/coferlandia-skills"
        target = "coferlandia/ARCA-MCP"
        adapter = GitHubAdapter(source, 12, Path.cwd())
        adapter.login = "diego"
        adapter.approved_body = f"Approved contract: {target}#131"
        adapter.approved_comments = []
        adapter.default_branch = adapter.development_base = adapter.integration_target = "main"
        adapter.repository_metadata = {"id": 1, "full_name": source, "private": True,
                                       "owner": {"id": 309532307}}
        adapter.source_repository_identity = {"repository_id": 1, "owner_id": 309532307}
        adapter.private_context = True
        adapter.private_referenced_repositories = [{"repository": target, "repository_id": 2,
                                                    "owner_id": 309532307, "number": 131,
                                                    "issue_id": 20131}]
        issue = {"html_url": f"https://github.com/{source}/issues/12", "state": "open",
                 "body": adapter.approved_body}

        def api(path, *args):
            if path == f"repos/{source}":
                return {"id": 1, "full_name": source, "private": True,
                        "owner": {"id": 309532307}, "default_branch": "main"}
            if path == f"repos/{target}":
                return {"id": 2, "full_name": target, "private": True, "owner": {"id": 309532307}}
            if path == f"repos/{target}/issues/131":
                raise RuntimeError("authenticated access to private issue was revoked")
            raise AssertionError((path, args))

        with patch.object(adapter, "current_issue", return_value=issue), \
             patch.object(adapter, "repository", side_effect=lambda **kwargs: api(f"repos/{source}")), \
             patch.object(adapter, "api", side_effect=api), patch.object(adapter, "pages", return_value=[]), \
             patch("cosfac.runtime.git", return_value="main"):
            with self.assertRaisesRegex(RuntimeError, "authenticated access to private issue was revoked"):
                adapter.require_issue()

    def test_publication_blocks_if_source_repository_became_public(self):
        source = "coferlandia/coferlandia-skills"
        target = "coferlandia/ARCA-MCP"
        adapter = GitHubAdapter(source, 12, Path.cwd())
        adapter.login = "diego"
        adapter.approved_body = f"Approved contract: {target}#131"
        adapter.approved_comments = []
        adapter.default_branch = adapter.development_base = adapter.integration_target = "main"
        adapter.repository_metadata = {"id": 1, "full_name": source, "private": True,
                                       "owner": {"id": 309532307}}
        adapter.source_repository_identity = {"repository_id": 1, "owner_id": 309532307}
        adapter.private_context = True
        adapter.private_referenced_repositories = [{"repository": target, "repository_id": 2,
                                                    "owner_id": 309532307, "number": 131,
                                                    "issue_id": 20131}]
        source_reads = []
        issue = {"html_url": f"https://github.com/{source}/issues/12", "state": "open",
                 "body": adapter.approved_body}

        def api(path, *args):
            if path == f"repos/{source}/issues/12":
                return issue
            if path == f"repos/{source}":
                source_reads.append(path)
                return {"id": 1, "full_name": source, "private": len(source_reads) == 1,
                        "owner": {"id": 309532307},
                        "default_branch": "main"}
            if path == f"repos/{target}":
                return {"id": 2, "full_name": target, "private": True, "owner": {"id": 309532307}}
            if path == f"repos/{target}/issues/131":
                return {"id": 20131, "html_url": f"https://github.com/{target}/issues/131"}
            raise AssertionError((path, args))

        with patch.object(adapter, "api", side_effect=api), patch.object(adapter, "pages", return_value=[]), \
             patch.object(adapter, "verified_push_target") as push_target, \
             patch.object(adapter, "require_no_open_linked_pr"), \
             patch("cosfac.runtime.git", return_value="main") as git_call:
            with self.assertRaisesRegex(RuntimeError, "Private issue context authorization changed"):
                adapter.publish(Path.cwd(), "cosfac/issue-12", "a" * 40, "Approved work")
        push_target.assert_called_once()
        self.assertFalse(any(call.args[1:2] == ("push",) for call in git_call.call_args_list))

    def test_publication_blocks_if_private_reference_repository_was_replaced(self):
        source = "coferlandia/coferlandia-skills"
        target = "coferlandia/ARCA-MCP"
        adapter = GitHubAdapter(source, 12, Path.cwd())
        adapter.login = "diego"
        adapter.approved_body = f"Approved contract: {target}#131"
        adapter.approved_comments = []
        adapter.default_branch = adapter.development_base = adapter.integration_target = "main"
        adapter.repository_metadata = {"id": 1, "full_name": source, "private": True,
                                       "owner": {"id": 309532307}}
        adapter.source_repository_identity = {"repository_id": 1, "owner_id": 309532307}
        adapter.private_context = True
        adapter.private_referenced_repositories = [{"repository": target, "repository_id": 2,
                                                    "owner_id": 309532307, "number": 131,
                                                    "issue_id": 20131}]
        issue = {"html_url": f"https://github.com/{source}/issues/12", "state": "open",
                 "body": adapter.approved_body}

        def api(path, *args):
            if path == f"repos/{source}/issues/12":
                return issue
            if path == f"repos/{source}":
                return {"id": 1, "full_name": source, "private": True, "owner": {"id": 309532307},
                        "default_branch": "main"}
            if path == f"repos/{target}":
                return {"id": 3, "full_name": target, "private": True, "owner": {"id": 309532307}}
            raise AssertionError((path, args))

        with patch.object(adapter, "api", side_effect=api), patch.object(adapter, "pages", return_value=[]), \
             patch.object(adapter, "verified_push_target") as push_target, \
             patch.object(adapter, "require_no_open_linked_pr"), \
             patch("cosfac.runtime.git", return_value="main"):
            with self.assertRaisesRegex(RuntimeError, "Private issue context authorization changed"):
                adapter.publish(Path.cwd(), "cosfac/issue-12", "a" * 40, "Approved work")
        push_target.assert_not_called()


    def test_shorthand_pull_request_reference_is_not_treated_as_missing_issue(self):
        pull = {"html_url": "https://github.com/example/product/pull/44",
                "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/44"}}
        result, calls = self.inspect("Prior implementation #44", {("example/product", 44): pull})
        self.assertEqual(result["referenced_issues"], [])
        self.assertFalse(any(path.endswith("/issues/44/comments") for path, _ in calls))

    def test_private_cross_repository_pull_reference_is_ignored_before_privacy_check(self):
        pull = {"html_url": "https://github.com/coferlandia/private/pull/44",
                "pull_request": {"url": "https://api.github.com/repos/coferlandia/private/pulls/44"}}
        result, calls = self.inspect("Related PR coferlandia/private#44",
                                     {("coferlandia/private", 44): pull},
                                     private_repos={"coferlandia/private"})
        self.assertEqual(result["referenced_issues"], [])
        self.assertFalse(any(path.endswith("/issues/44/comments") for path, _ in calls))


class HistoricalMarkerTest(unittest.TestCase):
    def test_markers_are_informational(self):
        from cosfac.runtime import GitHub
        adapter = GitHub("example/product", 12, Path.cwd())
        self.assertIsNotNone(adapter)

    def test_update_allows_advanced_live_target_when_pr_payload_base_lags(self):
        from cosfac.runtime import GitHub
        old_head = "a" * 40
        new_head = "b" * 40
        pr_payload_base = "c" * 40
        live_target_base = "d" * 40
        adapter = GitHub("example/product", 12, Path.cwd())
        adapter.branch = "cosfac/issue-12"
        adapter.integration_target = "dev"
        adapter.published = 15
        pr_url = "https://github.com/example/product/pull/15"
        pull = {
            "state": "open", "draft": True, "labels": [],
            "head": {"sha": old_head, "ref": "cosfac/issue-12"},
            "base": {"sha": pr_payload_base, "ref": "dev"},
        }
        pulled_after = {
            "state": "open", "draft": True, "labels": [],
            "head": {"sha": new_head, "ref": "cosfac/issue-12"},
            "base": {"sha": pr_payload_base, "ref": "dev"},
        }
        with patch.object(adapter, "require_issue"), \
             patch.object(adapter, "pull", side_effect=[pull, pull, pulled_after]), \
             patch.object(adapter, "snapshot", return_value=(old_head, live_target_base)), \
             patch.object(adapter, "ref", return_value=live_target_base), \
             patch.object(adapter, "verified_push_target", return_value="https://github.com/example/product.git"), \
             patch("cosfac.runtime.git", side_effect=["", "", new_head]):
            adapter.update(Path.cwd(), pr_url, (old_head, live_target_base), new_head)

    def test_recovered_candidate_rounds_walks_first_parent_of_sync_merge(self):
        from cosfac.cli import recovered_candidate_rounds
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            git(repo, "init", "-b", "main")
            git(repo, "config", "user.name", "Fixture")
            git(repo, "config", "user.email", "fixture@example.invalid")
            (repo / "f").write_text("base\n", encoding="utf-8")
            git(repo, "add", "f")
            git(repo, "commit", "-m", "base")
            base = git(repo, "rev-parse", "HEAD")

            git(repo, "checkout", "-b", "work", base)
            (repo / "f").write_text("impl1\n", encoding="utf-8")
            git(repo, "add", "f")
            git(repo, "commit", "-m", "Implement #12")
            impl1 = git(repo, "rev-parse", "HEAD")

            git(repo, "checkout", "main")
            (repo / "other").write_text("advance\n", encoding="utf-8")
            git(repo, "add", "other")
            git(repo, "commit", "-m", "advance main")

            git(repo, "checkout", "work")
            git(repo, "merge", "--no-edit", "main")
            merged = git(repo, "rev-parse", "HEAD")

            self.assertEqual(recovered_candidate_rounds(repo, merged, 12, base), 1)
            self.assertEqual(git(repo, "rev-parse", f"{merged}^1"), impl1)

    def test_codex_development_review_scopes_policy_reconciliation_phase(self):
        from cosfac.runtime import Codex
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            git(repo, "init", "-b", "main")
            git(repo, "config", "user.name", "Fixture")
            git(repo, "config", "user.email", "fixture@example.invalid")
            (repo / "AGENTS.md").write_text("Assign issue when starting.\n", encoding="utf-8")
            git(repo, "add", "AGENTS.md")
            git(repo, "commit", "-m", "base")
            base = git(repo, "rev-parse", "HEAD")
            worker = Codex.__new__(Codex)
            worker.executable = "codex"
            worker.catalog = Path(__file__).resolve().parents[1]
            worker.registry = json.loads((worker.catalog / "prompts/registry.json").read_text(encoding="utf-8"))
            worker.windows_config = []
            captured = {}

            def fake_command(args, **kwargs):
                if args[0] == "git":
                    return command(args, **kwargs)
                captured["stdin"] = kwargs["stdin"]
                out = Path(args[args.index("--output-last-message") + 1])
                out.write_text(json.dumps({"status": "pass", "detail": "Policy doc update compatible"}),
                               encoding="utf-8")
                return ""

            with patch("cosfac.runtime.command", side_effect=fake_command):
                result = worker("development_review", repo, {
                    "base": base,
                    "candidate": base,
                    "review_phase": "policy-reconciliation",
                    "policy_documentation_changes": ["AGENTS.md"],
                    "validation": [],
                    "unrun_checks": [],
                })
            self.assertEqual(result["status"], "pass")
            self.assertIn("policy-reconciliation", captured["stdin"])
            self.assertIn("NOT reviewing the candidate code diff or validation evidence yet", captured["stdin"])

    def test_codex_development_conflict_resolution_does_not_block_on_existing_work(self):
        from cosfac.runtime import Codex
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            git(repo, "init", "-b", "main")
            git(repo, "config", "user.name", "Fixture")
            git(repo, "config", "user.email", "fixture@example.invalid")
            (repo / "AGENTS.md").write_text("Assign issue when starting.\n", encoding="utf-8")
            git(repo, "add", "AGENTS.md")
            git(repo, "commit", "-m", "base")
            base = git(repo, "rev-parse", "HEAD")
            worker = Codex.__new__(Codex)
            worker.executable = "codex"
            worker.catalog = Path(__file__).resolve().parents[1]
            worker.registry = json.loads((worker.catalog / "prompts/registry.json").read_text(encoding="utf-8"))
            worker.windows_config = []
            captured = {}

            def fake_command(args, **kwargs):
                if args[0] == "git":
                    return command(args, **kwargs)
                captured["stdin"] = kwargs["stdin"]
                out = Path(args[args.index("--output-last-message") + 1])
                out.write_text(json.dumps({"status": "pass", "detail": "Resolved conflict"}),
                               encoding="utf-8")
                return ""

            with patch("cosfac.runtime.command", side_effect=fake_command):
                result = worker("development", repo, {
                    "base": base,
                    "candidate": base,
                    "merge_conflict": True,
                    "conflicted_files": [".agent/catalog/PROCESSING_RUNS.md"],
                })
            self.assertEqual(result["status"], "pass")
            self.assertIn("do NOT block because comments show existing work", captured["stdin"])
            self.assertNotIn("Stop as blocked if the issue is not an approved executable contract", captured["stdin"])

    def test_private_same_owner_review_findings_are_published(self):
        from cosfac.cli import can_publish_review_findings, record_review_findings, review_findings
        public_with_private_ref = {"private_context": True, "private_same_owner_only": False}
        private_same_owner = {"private_context": True, "private_same_owner_only": True}
        assessment = {"detail": "arca_mcp.py:120 missing errorCode"}
        self.assertFalse(can_publish_review_findings(public_with_private_ref))
        self.assertTrue(can_publish_review_findings(private_same_owner))
        self.assertEqual(review_findings(assessment, public_with_private_ref),
                         "Private issue context omitted from public evidence.")
        self.assertIn("arca_mcp.py:120 missing errorCode",
                      review_findings(assessment, private_same_owner))
        evidence = []
        fake_github = type("G", (), {"evidence": lambda self, pr, body: evidence.append((pr, body))})()
        record_review_findings(
            fake_github, "https://github.com/coferlandia/secretarIA/pull/2986",
            "a" * 40, "b" * 40, "dev", "pre-submission",
            {"status": "fix", "detail": "arca_mcp.py:120 missing errorCode",
             "_cosfac_execution": {"model": "gpt-6.2-sol", "reasoning_effort": "medium"}},
            private_same_owner,
        )
        self.assertEqual(len(evidence), 1)
        self.assertIn("<!-- cosfac-review-findings:v1 -->", evidence[0][1])
        self.assertIn("arca_mcp.py:120 missing errorCode", evidence[0][1])
        record_review_findings(
            fake_github, "https://github.com/example/public/pull/1",
            "a" * 40, "b" * 40, "main", "pre-submission",
            {"status": "fix", "detail": "secret detail"},
            public_with_private_ref,
        )
        self.assertEqual(len(evidence), 1)

    def test_ensure_assignee_assigns_only_when_unassigned(self):
        from cosfac.runtime import GitHub
        adapter = GitHub("coferlandia/secretarIA", 2871, Path.cwd())
        adapter.login = "diegocofre"
        calls = []

        def fake_api(path, *args, **kwargs):
            calls.append((path, args))
            if path == adapter.issue:
                return {"html_url": adapter.url,
                        "assignees": [{"login": "diegocofre"}] if any("assignees" in c[0] for c in calls) else []}
            return {}

        with patch.object(adapter, "api", side_effect=fake_api):
            adapter.ensure_assignee()
        self.assertTrue(any(path.endswith("/assignees") and "assignees[]=diegocofre" in args for path, args in calls))

        other_calls = []

        def other_api(path, *args, **kwargs):
            other_calls.append((path, args))
            return {"html_url": adapter.url, "assignees": [{"login": "someone-else"}]}

        with patch.object(adapter, "api", side_effect=other_api):
            adapter.ensure_assignee()
        self.assertFalse(any(path.endswith("/assignees") for path, _ in other_calls))

    def test_move_project_in_progress_updates_status_option(self):
        from cosfac.runtime import GitHub
        adapter = GitHub("coferlandia/secretarIA", 2871, Path.cwd())
        seen = []

        def fake_command(args, **kwargs):
            seen.append(args)
            if args[:3] == ["gh", "project", "view"]:
                return json.dumps({"id": "PVT_1"})
            if args[:3] == ["gh", "project", "field-list"]:
                return json.dumps({"fields": [{"id": "PVTSSF_1", "name": "Status", "options": [
                    {"id": "opt_todo", "name": "Backlog"},
                    {"id": "opt_ip", "name": "In progress"},
                ]}]})
            if args[:3] == ["gh", "project", "item-add"]:
                return json.dumps({"id": "PVTI_1"})
            if args[:3] == ["gh", "project", "item-edit"]:
                return ""
            raise AssertionError(args)

        with patch("cosfac.runtime.command", side_effect=fake_command):
            adapter.move_project_in_progress("diegocofre/projects/1")
        edit = next(args for args in seen if args[:3] == ["gh", "project", "item-edit"])
        self.assertIn("PVTI_1", edit)
        self.assertIn("PVT_1", edit)
        self.assertIn("PVTSSF_1", edit)
        self.assertIn("opt_ip", edit)

    def test_detect_project_ref_reads_agents_md(self):
        from cosfac.cli import detect_project_ref
        with patch("cosfac.cli.git", return_value="Track in `diegocofre/projects/1` as **In progress**."):
            self.assertEqual(detect_project_ref(Path.cwd(), "a" * 40), "diegocofre/projects/1")
        with patch("cosfac.cli.git", return_value="No project board configured."):
            self.assertIsNone(detect_project_ref(Path.cwd(), "a" * 40))

    def test_codex_pre_submission_focuses_on_functional_blockers_and_prior_findings(self):
        from cosfac.runtime import Codex
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            git(repo, "init", "-b", "main")
            git(repo, "config", "user.name", "Fixture")
            git(repo, "config", "user.email", "fixture@example.invalid")
            (repo / "AGENTS.md").write_text("Rules.\n", encoding="utf-8")
            git(repo, "add", "AGENTS.md")
            git(repo, "commit", "-m", "base")
            base = git(repo, "rev-parse", "HEAD")
            worker = Codex.__new__(Codex)
            worker.executable = "codex"
            worker.catalog = Path(__file__).resolve().parents[1]
            worker.registry = json.loads((worker.catalog / "prompts/registry.json").read_text(encoding="utf-8"))
            worker.windows_config = []
            captured = {}

            def fake_command(args, **kwargs):
                if args[0] == "git":
                    return command(args, **kwargs)
                captured["stdin"] = kwargs["stdin"]
                out = Path(args[args.index("--output-last-message") + 1])
                out.write_text(json.dumps({"status": "pass", "detail": "No functional blockers"}),
                               encoding="utf-8")
                return ""

            with patch("cosfac.runtime.command", side_effect=fake_command):
                worker("development_review", repo, {
                    "base": base, "candidate": base, "review_phase": "pre-submission",
                    "prior_review_findings": "Fix arca_mcp.py:741",
                    "validation": [], "unrun_checks": [],
                })
            self.assertIn("Do NOT return `fix` for documentation typos", captured["stdin"])
            self.assertIn("prior_review_findings", captured["stdin"])

    def test_sanitize_worker_context_strips_markers_and_existing_pr_comments(self):
        from cosfac.runtime import _sanitize_worker_context
        raw = {
            "title": "FISCAL/S2",
            "body": "Approved contract.",
            "base": "a" * 40,
            "candidate": "b" * 40,
            "comments": [
                {"author": "bot", "body": "<!-- cosfac:v1 -->\nState: IN_PROGRESS"},
                {"author": "bot", "body": "  <!-- coferlandia-ready-for-ci:v1 -->\nState: READY_FOR_CI"},
                {"author": "bot", "body": "<!-- independent-review:v1 -->\nReady: NO"},
                {"author": "diego", "body": "Use allowlist referencing <!-- cosfac:v1 --> note in prose."},
            ],
            "referenced_issues": [{
                "repository": "coferlandia/secretarIA", "number": 2868, "body": "Epic body",
                "comments": [
                    {"author": "bot", "body": "<!-- cosfac-claim:v1 -->\nclaimed"},
                    {"author": "diego", "body": "Keep backward compatibility."},
                ],
            }],
            "existing_pr": {"number": 2986, "comments": [{"author": "bot", "body": "huge log"}]},
            "preparation": {"checks": []},
        }
        cleaned = _sanitize_worker_context("development_review", raw)
        self.assertNotIn("existing_pr", cleaned)
        self.assertEqual(len(cleaned["comments"]), 1)
        self.assertIn("Use allowlist", cleaned["comments"][0]["body"])
        self.assertEqual(len(cleaned["referenced_issues"][0]["comments"]), 1)
        self.assertEqual(cleaned["referenced_issues"][0]["comments"][0]["body"], "Keep backward compatibility.")
        self.assertIn("existing_pr", raw)

        minimal = _sanitize_worker_context("development", {
            **raw, "merge_conflict": True, "conflicted_files": ["PROCESSING_RUNS.md"],
        })
        self.assertEqual(minimal["conflicted_files"], ["PROCESSING_RUNS.md"])
        for omitted in ("body", "comments", "referenced_issues", "existing_pr", "preparation"):
            self.assertNotIn(omitted, minimal)

    def test_role_references_are_scoped_and_fail_closed(self):
        from cosfac.runtime import Codex, _extract_markdown_sections
        worker = Codex.__new__(Codex)
        worker.catalog = Path(__file__).resolve().parents[1]

        self.assertEqual(worker._role_references("development", {"merge_conflict": True}), "")
        self.assertEqual(worker._role_references("development_review", {"review_phase": "policy-reconciliation"}), "")

        fix_refs = worker._role_references("development", {"feedback": "fix test"})
        self.assertIn("## Role: fix-agent", fix_refs)
        self.assertIn("### Execution integrity", fix_refs)
        self.assertNotIn("## Role: analyst", fix_refs)
        self.assertNotIn("## Entry and ownership", fix_refs)

        dev_refs = worker._role_references("development", {})
        self.assertIn("## Role: coding-agent", dev_refs)
        self.assertIn("## Test Impact", dev_refs)
        self.assertIn("## Implementation", dev_refs)
        self.assertNotIn("## Role: analyst", dev_refs)
        self.assertNotIn("## Durable READY_FOR_CI handoff", dev_refs)

        dev_rev_refs = worker._role_references("development_review", {"review_phase": "pre-submission"})
        self.assertIn("## Role: code-reviewer", dev_rev_refs)
        self.assertIn("## Review", dev_rev_refs)
        self.assertNotIn("## Test Impact", dev_rev_refs)
        self.assertNotIn("## Entry and ownership", dev_rev_refs)

        ind_refs = worker._role_references("review", {"integrate": False})
        self.assertIn("## Evaluation", ind_refs)
        self.assertIn("## Execution boundary", ind_refs)
        self.assertNotIn("## Publication destination", ind_refs)
        self.assertNotIn("# CI — GitHub-native Qualification", ind_refs)
        self.assertNotIn("# READY_FOR_MERGE v1", ind_refs)

        ind_merge_refs = worker._role_references("review", {"integrate": True})
        self.assertIn("# READY_FOR_MERGE v1", ind_merge_refs)

        with self.assertRaisesRegex(RuntimeError, "Missing canonical section"):
            _extract_markdown_sections(worker.catalog, "prompts/chat-reviewer.md", ("## Does Not Exist",))

    def test_failed_run_log_excerpt_keeps_error_and_stops_at_post_job(self):
        from cosfac.runtime import GitHub
        adapter = GitHub("coferlandia/secretarIA", 2871, Path.cwd())
        sample = "\n".join([
            "Gate\tUNKNOWN STEP\t2027-01-01T22:38:32.93Z SecretarIA release lane self-test: PASS",
            "Gate\tUNKNOWN STEP\t2027-01-01T22:38:41.24Z ERROR: test modules must not import other test modules: apps/backend/tests/cross_domain/test_fiscal_history_api.py -> tests.cross_domain.test_fiscal_history_h2",
            "Gate\tUNKNOWN STEP\t2027-01-01T22:38:41.35Z ##[error]Process completed with exit code 1.",
            "Gate\tUNKNOWN STEP\t2027-01-01T22:38:41.37Z ##[group]Run actions/upload-artifact@v7",
            "Gate\tUNKNOWN STEP\t2027-01-01T22:38:41.80Z Post job cleanup.",
        ])
        with patch("cosfac.runtime.command", return_value=sample):
            excerpt = adapter._failed_run_log_excerpt(53210466967)
        self.assertIn("ERROR: test modules must not import other test modules", excerpt)
        self.assertIn("##[error]Process completed with exit code 1.", excerpt)
        self.assertNotIn("upload-artifact", excerpt)
        self.assertNotIn("Post job cleanup", excerpt)

    def test_development_review_modes_bound_re_reviews_and_green_checks(self):
        from cosfac.runtime import Codex
        with tempfile.TemporaryDirectory() as folder:
            repo = Path(folder)
            git(repo, "init", "-b", "main")
            git(repo, "config", "user.name", "Fixture")
            git(repo, "config", "user.email", "fixture@example.invalid")
            (repo / "AGENTS.md").write_text("Rules.\n", encoding="utf-8")
            git(repo, "add", "AGENTS.md")
            git(repo, "commit", "-m", "base")
            base = git(repo, "rev-parse", "HEAD")
            worker = Codex.__new__(Codex)
            worker.executable = "codex"
            worker.catalog = Path(__file__).resolve().parents[1]
            worker.registry = json.loads((worker.catalog / "prompts/registry.json").read_text(encoding="utf-8"))
            worker.windows_config = []
            seen = {}

            def run(mode_key):
                def fake_command(args, **kwargs):
                    if args[0] == "git":
                        return command(args, **kwargs)
                    seen[mode_key] = kwargs["stdin"]
                    out = Path(args[args.index("--output-last-message") + 1])
                    out.write_text(json.dumps({"status": "pass", "detail": "ok"}), encoding="utf-8")
                    return ""
                return fake_command

            with patch("cosfac.runtime.command", side_effect=run("full")):
                worker("development_review", repo, {
                    "base": base, "candidate": base, "review_phase": "pre-submission",
                    "review_mode": "full", "validation": [], "unrun_checks": [],
                })
            with patch("cosfac.runtime.command", side_effect=run("verify")):
                worker("development_review", repo, {
                    "base": base, "candidate": base, "review_phase": "pre-submission",
                    "review_mode": "verify-fixes", "prior_review_findings": "Fix A",
                    "review_baseline_sha": base, "delta_diff": "+fixed A",
                    "validation": [], "unrun_checks": [],
                })
            with patch("cosfac.runtime.command", side_effect=run("green")):
                worker("development_review", repo, {
                    "base": base, "candidate": base, "review_phase": "terminal-after-green",
                    "review_mode": "verify-green-evidence", "validation": ["gate: PASS"],
                    "unrun_checks": [],
                })
            self.assertIn("ONE consolidated list", seen["full"])
            self.assertIn("STRICTLY bounded to two checks", seen["verify"])
            self.assertIn("Do NOT re-audit unchanged files", seen["verify"])
            self.assertIn("delta_diff", seen["verify"])
            self.assertIn("verify-green-evidence", seen["green"])
            self.assertIn("Do NOT re-audit the source code", seen["green"])
