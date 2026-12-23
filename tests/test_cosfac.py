import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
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
        self.previous = ""
        self.write = True
        self.state = "open"
        self.events = []
        self.candidate = None
        self.base = git(repo, "rev-parse", "HEAD")
        self.default_branch = "main"
        self.development_base = "main"
        self.integration_target = "main"
        self.notes = []
        self.finish_error = False
        self.advance_on_publish = None
        self.remote_failure = False
        self.existing_pr = None
        self.interrupt_after_publish = False
        self.development_failure = False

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
                "existing_pr": self.existing_pr}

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
        assert git(work, "rev-parse", "HEAD^") == expected[0]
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

    def fetch_base(self, work, sha):
        git(work, "fetch", "--no-tags", str(self.repo), sha)

    def evidence(self, pr, body):
        self.events.append(body.splitlines()[1])
        self.notes.append(body)

    def validate_development_remote(self, pr, contract, fingerprint, expected):
        assert pr.endswith("/15") and self.snapshot(pr) == expected
        assert contract["required_services"] == ["Docker"]
        self.development_label(pr, "development:validate", True)
        self.events.append("remote-development")
        if self.remote_failure:
            raise DeliveryBlocked("Remote Development timed out", "Inspect the pending workflow.")
        return (f"Development Validation: {pr} (attempt 1, candidate:{expected[0]}, "
                f"fingerprint:{fingerprint}, gate:Development=success)")

    def development_label(self, pr, label, enabled):
        self.events.append("development-label-on" if enabled else "development-label-off")

    def qualify(self, pr, config, expected):
        assert self.snapshot(pr) == expected
        raise CandidateFailure("GitHub check failed", "Inspect the failed check.", evidence="run 3")

    def integrate(self, pr, expected, closeout, method):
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
            self.assertTrue(context["unrun_checks"])
            if self.github.development_failure:
                self.github.development_failure = False
                return {"status": "fix", "detail": "Fix arca_mcp.py and service.py findings"}
            return {"status": "pass", "detail": "pre-submission review passed"}
        self.review_bases.append(context["base"])
        self.github.events.append("independent-review")
        self.assertEqual(identity["head_sha"], context["candidate"])
        self.assertEqual(identity["logical_base_sha"], context["base"])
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

    def test_default_publishes_reviewed_candidate_without_merge(self):
        result = self.delivery()
        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual((result["default_branch"], result["development_base"], result["integration_target"]),
                         ("main", "main", "main"))
        self.assertEqual(result["candidate"], self.reviews[0])
        self.assertIn("Minor: 2", self.github.notes[0])
        self.assertEqual(self.github.events, ["IN_PROGRESS", "independent-review", "draft", "Target: PR #15", "State: READY_FOR_CI",
                                              "State: READY_FOR_MERGE", "PR_READY"])
        self.assertEqual(self.github.state, "open")
        self.assertNotIn("preparation", result)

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
            if len(args) >= 3 and args[1] == "-c" and args[2] in {item["command"] for item in entries}:
                sequence.append(args[2])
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
        self.assertEqual(sequence, [entries[0]["command"], entries[1]["command"], "development", "review",
                                    "development", "review"])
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
            if len(args) >= 3 and args[1] == "-c" and args[2] == entries[0]["command"]:
                raise RuntimeError(f"timeout {sentinel}")
            return command(args, **kwargs)

        with patch("cosfac.cli.command", side_effect=runner):
            result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("prepare", result["reason"])
        self.assertIn("did not complete", result["reason"])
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
        self.assertEqual([role for role, _ in received], ["development", "review"])
        self.assertEqual([references for _, references in received], [reference_context, reference_context])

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
        self.assertIn("Candidate or base changed", result["reason"])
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
        from cosfac.cli import contract_module
        contract_path = self.repo / ".coferlandia/development/validation.json"
        contract = json.loads(contract_path.read_text(encoding="utf-8"))
        contract["fingerprint"] = contract_module("development").development_fingerprint(contract)
        contract_path.write_text(json.dumps(contract), encoding="utf-8")
        git(self.repo, "add", ".coferlandia/development/validation.json")
        git(self.repo, "commit", "-m", "fixture remote Development contract")
        self.github.base = git(self.repo, "rev-parse", "HEAD")
        self.github.interrupt_after_publish = True
        interrupted = deliver(ISSUE, False, self.repo, self.github, self.worker, self.root)
        candidate = self.github.existing_pr["head"]

        with patch("cosfac.cli.resumable_workspace", return_value=None):
            result = deliver(ISSUE, False, self.repo, self.github, self.worker, self.root)

        self.assertEqual(result["status"], "PR_READY", result)
        self.assertEqual(result["pr"], self.github.existing_pr["url"])
        self.assertEqual(result["candidate"], candidate)
        self.assertNotEqual(result["workspace"], interrupted["workspace"])
        self.assertEqual(result["preparation"]["candidate"], candidate)
        self.assertEqual(self.developments, 1)
        self.assertEqual(self.github.events.count("draft"), 1)
        self.assertEqual(self.github.events.count("updated"), 0)
        self.assertIn("independent-review", self.github.events)
        self.assertIn("State: READY_FOR_CI", self.github.events)
        resumed_events = self.github.events[self.github.events.index("draft") + 1:]
        self.assertLess(resumed_events.index("remote-development"), resumed_events.index("independent-review"))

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

    def test_base_advance_qualifies_synthetic_candidate_without_source_changes(self):
        base_at_freeze = self.github.base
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
        self.assertIn(f"Base SHA observed: {base_at_freeze}", ready)
        self.assertIn(f"Base reviewed: main@{base_at_freeze}", self.github.notes[0])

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
        self.assertIn(f"Base reviewed: main@{advanced}", self.github.notes[0])

    def test_base_rewrite_does_not_qualify_unreviewed_history(self):
        self.github.advance_on_publish = git(self.repo, "commit-tree", "HEAD^{tree}", "-m", "Rewritten history")
        result = self.delivery()
        self.assertEqual(result["status"], "BLOCKED")
        self.assertIn("non-fast-forward", result["reason"])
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


class ValidationShellTest(unittest.TestCase):
    def test_shell_must_pass_the_local_runtime_probe(self):
        from cosfac.cli import validation_shell

        runner = unittest.mock.Mock(return_value="COSFAC_BASH_OK")
        with patch("cosfac.cli.shutil.which", return_value=str(Path.cwd() / "bash")):
            bash = validation_shell(runner, Path("/candidate"))

        self.assertEqual(bash, str(Path.cwd() / "bash"))
        runner.assert_called_once_with(
            [bash, "-c", "printf COSFAC_BASH_OK"], cwd=Path("/candidate"), validation=True
        )

    def test_broken_shell_probe_blocks_without_fallback(self):
        from cosfac.cli import validation_shell

        runner = unittest.mock.Mock(side_effect=ProcessFailed("bash", 127, "not available"))
        with patch("cosfac.cli.shutil.which", return_value=str(Path.cwd() / "broken-bash.exe")):
            with self.assertRaisesRegex(DeliveryBlocked, "local Bash validation runtime"):
                validation_shell(runner, Path("/candidate"))

        runner.assert_called_once()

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

        def runner(args, *, cwd, validation):
            calls.append((args, cwd, validation))
            return "COSFAC_BASH_OK" if args[2] == "printf COSFAC_BASH_OK" else ""

        config = {"working_directory": ".", "required_services": [], "environment": [],
                  "commands": [{"id": "check", "command": "true"}]}
        with patch("cosfac.cli.shutil.which", return_value=str(Path.cwd() / "bash")):
            validate(self.work, config, "commands", candidate, runner)

        self.assertEqual([item[1] for item in calls], [self.work.resolve(), self.work.resolve()])
        self.assertTrue(all(item[2] for item in calls))
        self.assertEqual(calls[0][0][2], "printf COSFAC_BASH_OK")
        self.assertEqual(calls[1][0][2], "true")

    def test_authoritative_default_branch_ref_is_materialized_at_the_observed_sha(self):
        from cosfac.cli import prepare_base_ref

        tree = git(self.work, "rev-parse", "HEAD^{tree}")
        target = git(self.work, "commit-tree", tree, "-p", "HEAD", "-m", "advanced base")
        prepare_base_ref(self.work, "main", target, lambda work, sha: None)
        self.assertEqual(git(self.work, "rev-parse", "main"), target)


class CodexRoleTest(unittest.TestCase):
    def test_remote_developer_schema_accepts_explicit_unrun_check_ids(self):
        from cosfac.runtime import Codex

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            with patch("cosfac.runtime.shutil.which", return_value="codex"):
                worker = Codex()
            observed = {}

            def run(args, *, cwd, stdin):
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

            def run(args, *, cwd, stdin):
                observed.append((args, stdin))
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    json.dumps({"status": "pass", "detail": "reviewed"}), encoding="utf-8"
                )

            with patch("cosfac.runtime.command", side_effect=run):
                for role in ("development", "review"):
                    worker(role, work, {"integrate": False})

        self.assertEqual(observed[0][0][observed[0][0].index("--sandbox") + 1], "workspace-write")
        self.assertEqual(observed[1][0][observed[1][0].index("--sandbox") + 1], "read-only")
        self.assertIn("Git/GitHub writes", observed[0][1])
        self.assertIn("Git/GitHub writes", observed[1][1])

    def test_developer_is_told_to_check_isolation_policy_before_commands(self):
        from cosfac.runtime import Codex

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            with patch("cosfac.runtime.shutil.which", return_value="codex"):
                worker = Codex()

            def run(args, *, cwd, stdin):
                self.assertIn("before running any focused tests", stdin.lower())
                Path(args[args.index("--output-last-message") + 1]).write_text(
                    json.dumps({"status": "pass", "detail": "policy checked"}), encoding="utf-8"
                )

            with patch("cosfac.runtime.command", side_effect=run):
                worker("development", work, {"integrate": False})

    def test_codex_roles_receive_detached_workspace_identity_rules(self):
        from cosfac.runtime import Codex

        with tempfile.TemporaryDirectory() as folder:
            work = Path(folder)
            with patch("cosfac.runtime.shutil.which", return_value="codex"):
                worker = Codex()

            def run(args, *, cwd, stdin):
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

            def run(args, *, cwd, stdin):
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

            def run(args, *, cwd, stdin):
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
    def test_validation_filters_fake_credentials_without_printing_them(self):
        env_names = ("GH_TOKEN", "GITHUB_TOKEN", "OPENAI_API_KEY", "CODEX_API_KEY")
        with patch.dict(os.environ, {name: "COSFAC_TEST_SENTINEL" for name in env_names}):
            value = command([sys.executable, "-c", "import os; print(','.join('set' if n in os.environ else 'missing' for n in ('GH_TOKEN','GITHUB_TOKEN','OPENAI_API_KEY','CODEX_API_KEY')))"], validation=True)
        self.assertEqual(value, ",".join("missing" for _ in env_names))

    def test_command_timeout_is_reported_without_waiting(self):
        with patch("cosfac.runtime.subprocess.run", side_effect=subprocess.TimeoutExpired("tool", 1800)) as run:
            with self.assertRaisesRegex(RuntimeError, "exceeded the command deadline"):
                command(["tool"])
        self.assertEqual(run.call_args.kwargs["timeout"], 1800)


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
        self.development_base = "main"
        self.run = {"id": 3, "run_attempt": 2, "head_sha": self.head, "status": "completed", "conclusion": "success",
                    "html_url": "https://github.com/example/product/actions/runs/3",
                    "pull_requests": [{"number": 15, "head": {"sha": self.head}, "base": {"sha": self.base}}]}
        self.mutations = []
        self.creation_fails = False
        self.close_fails = False
        self.link = True
        self.failed_steps = True
        self.profile = {"identity": {"base_sensitive": True}, "github": {
            "submission": {"mode": "existing-pr-events"}, "merge_group": {"authoritative_when_present": False},
            "gates": [{"kind": "workflow", "workflow": "ci.yml", "id": "ci", "allowed_conclusions": ["success"]}],
        }}
        transport = patch("cosfac.runtime.command", side_effect=self.transport)
        transport.start()
        self.addCleanup(transport.stop)

    def transport(self, args, **kwargs):
        if args[:4] == ["git", "remote", "get-url", "--push"]:
            return "https://github.com/example/product.git"
        if args[:3] == ["git", "branch", "--show-current"]:
            return self.development_base
        if args[:2] == ["git", "push"]:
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
            assert f"head_sha={self.head}" in path
            result = {"workflow_runs": [self.run]}
        elif path == "/actions/runs/3/attempts/2/jobs?per_page=100":
            assert flags == ["--paginate", "--slurp"]
            steps = [{"number": 3, "name": "Run product tests", "conclusion": "failure"}] if self.failed_steps else []
            result = [{"jobs": [{"run_id": 3, "head_sha": self.head,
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
            result = self.issue
        elif path == "/issues/12/comments":
            assert flags == ["--paginate", "--slurp"]
            result = [self.comments]
        elif path == "/user":
            result = {"login": "diego"}
        elif path == "/issues/12/timeline":
            result = [[{"event": "cross-referenced", "source": {"issue": {"html_url": self.pr}}}]] if self.link else [[]]
        elif path == "/pulls":
            assert "body=Refs #12" in flags
            if self.creation_fails:
                raise RuntimeError("transport ended during create")
            result = {"number": 15, "html_url": self.pr}
        elif path == f"/branches/{self.adapter.integration_target}/protection":
            result = {"required_status_checks": {"strict": True}, "enforce_admins": {"enabled": True}}
        elif path == "/pulls/15/merge":
            assert "PUT" in flags and f"sha={self.head}" in flags
            self.mutations.append("merge")
            self.pull.update(merged=True, state="closed", merge_commit_sha=self.merge)
            result = {"merged": True}
        elif path == f"/compare/{self.merge}...{self.merge}":
            result = {"status": "identical"}
        elif not path:
            result = {"default_branch": "main", "permissions": {"push": True},
                      **getattr(self, "repository_settings", {"allow_squash_merge": True})}
        else:
            raise AssertionError(args)
        return json.dumps(result)

    def test_stale_pr_body_prevents_integration(self):
        self.pull["body"] = "Refs #99"
        with self.assertRaisesRegex(RuntimeError, "PR identity changed"):
            self.adapter.integrate(self.pr, (self.head, self.base), "CLOSE", "squash")
        self.assertEqual(self.mutations, [])

    def test_missing_link_prevents_integration(self):
        self.link = False
        with self.assertRaisesRegex(DeliveryBlocked, "issue timeline"):
            self.adapter.integrate(self.pr, (self.head, self.base), "CLOSE", "squash")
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

    def test_remote_development_uses_only_new_attempt(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {"setup": [], "submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger":
                    {"kind": "pull-request-label", "label": "development:validate", "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        baseline = {"id": 7, "run_attempt": 1, "status": "completed", "conclusion": "success"}
        current = {**self.run, "id": 8, "run_attempt": 1, "name": "Coferlandia Development Validation",
                   "display_title": (f"Development Validation / PR #15 candidate:{self.head} "
                                     f"fingerprint:{'f' * 64}")}
        labels = []
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "development_label", side_effect=lambda pr, name, enabled:
                           labels.append((name, enabled))),
              patch.object(self.adapter, "development_run", side_effect=[baseline, current]),
              patch.object(self.adapter, "pages", return_value=[{
                  "name": "Development Validation / Gate", "head_sha": self.head, "conclusion": "success",
                  "steps": [{"name": "Run development checks", "conclusion": "success"}]}])):
            result = self.adapter.validate_development_remote(
                self.pr, contract, "f" * 64, (self.head, self.base))
        self.assertEqual(labels, [("development:validate", True)])
        self.assertIn("attempt 1", result)
        self.assertIn(f"candidate:{self.head}", result)

    def test_remote_development_rejects_latest_failed_attempt_after_success(self):
        pull = dict(self.pull, draft=True, labels=[])
        contract = {"commands": [{"purpose": "Run development checks"}], "github": {"setup": [], "submission": {"mode": "existing-pr-events", "workflow":
                    ".github/workflows/coferlandia-development-validation.yml", "trigger":
                    {"kind": "pull-request-label", "label": "development:validate", "base_branches": ["main"]}},
                    "gate": {"name": "Development Validation / Gate", "allowed_conclusions": ["success"]}}}
        baseline = {"id": 7, "run_attempt": 1, "status": "completed", "conclusion": "success"}
        failed = {**self.run, "id": 8, "run_attempt": 2, "status": "completed", "conclusion": "failure",
                  "name": "Coferlandia Development Validation", "display_title":
                  f"Development Validation / PR #15 candidate:{self.head} fingerprint:{'f' * 64}"}
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "development_label"),
              patch.object(self.adapter, "development_run", side_effect=[baseline, failed])):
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
        baseline = {"id": 7, "run_attempt": 1, "status": "completed", "conclusion": "success"}
        current = {**self.run, "id": 8, "run_attempt": 1, "name": "Coferlandia Development Validation",
                   "display_title": (f"Development Validation / PR #15 candidate:{self.head} "
                                     f"fingerprint:{'f' * 64}")}
        with (patch.object(self.adapter, "pull", return_value=pull),
              patch.object(self.adapter, "snapshot", return_value=(self.head, self.base)),
              patch.object(self.adapter, "development_label"),
              patch.object(self.adapter, "development_run", side_effect=[baseline, current]),
              patch.object(self.adapter, "pages", return_value=[{
                  "name": "Development Validation / Gate", "head_sha": self.head, "conclusion": "success",
                  "steps": [{"name": "Run development checks", "conclusion": "skipped"}]}])):
            with self.assertRaisesRegex(DeliveryBlocked, "lacks successful declared gate"):
                self.adapter.validate_development_remote(
                    self.pr, contract, "f" * 64, (self.head, self.base))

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
        with patch("cosfac.runtime.time.monotonic", side_effect=[0, 1, 601]), patch("cosfac.runtime.time.sleep"):
            with self.assertRaisesRegex(RuntimeError, "Timed out"):
                self.adapter.qualify(self.pr, self.profile, (self.head, self.base))

    def test_pending_run_timeout_reports_gate_attempt_and_last_status(self):
        self.run["status"] = "queued"
        with patch("cosfac.runtime.time.monotonic", side_effect=[0, 1, 601]), patch("cosfac.runtime.time.sleep"):
            with self.assertRaisesRegex(DeliveryBlocked, r"ci.*actions/runs/3.*attempt 2.*queued"):
                self.adapter.qualify(self.pr, self.profile, (self.head, self.base))

    def test_partial_publication_reports_the_verified_branch(self):
        self.creation_fails = True
        with self.assertRaises(DeliveryBlocked) as failure:
            self.adapter.publish(Path.cwd(), self.adapter.branch, self.head, "Title")
        self.assertEqual(failure.exception.published_branch, self.adapter.branch)
        self.assertEqual(failure.exception.published_candidate, self.head)
        self.assertEqual(self.mutations, ["push"])

    def test_keep_open_does_not_mutate_the_issue(self):
        self.adapter.integrate(self.pr, (self.head, self.base), "KEEP_OPEN", "squash")
        self.assertEqual(self.mutations, ["merge"])
        self.assertEqual(self.issue["state"], "open")

    def test_close_follows_verified_merge(self):
        self.adapter.integrate(self.pr, (self.head, self.base), "CLOSE", "squash")
        self.assertEqual(self.mutations, ["merge", "close"])
        self.assertEqual(self.issue["state"], "closed")

    def test_nondefault_authorized_target_is_rechecked_through_integration(self):
        self.adapter.default_branch = "main"
        self.adapter.development_base = self.development_base = "dev"
        self.adapter.integration_target = "dev"
        self.pull["base"]["ref"] = "dev"
        self.comments = [{"user": {"login": "diego"}, "body": "Integration target: dev"}]

        self.adapter.integrate(self.pr, (self.head, self.base), "CLOSE", "squash")

        self.assertEqual(self.mutations, ["merge", "close"])

    def test_revoked_target_authority_blocks_integration(self):
        self.adapter.default_branch = "main"
        self.adapter.development_base = self.development_base = "dev"
        self.adapter.integration_target = "dev"
        self.pull["base"]["ref"] = "dev"
        self.comments = [{"user": {"login": "diego"}, "body": "Integration target: dev"}]
        self.comments.clear()

        with self.assertRaisesRegex(RuntimeError, "caller development base differs"):
            self.adapter.integrate(self.pr, (self.head, self.base), "CLOSE", "squash")
        self.assertEqual(self.mutations, [])
        self.assertEqual(self.issue["state"], "open")

    def test_merge_method_uses_github_merge_commit_capability(self):
        self.repository_settings = {"allow_merge_commit": True}
        self.adapter.integrate(self.pr, (self.head, self.base), "CLOSE", "merge")
        self.assertEqual(self.mutations, ["merge", "close"])

    def test_failed_closeout_retains_verified_merge_state(self):
        self.close_fails = True
        with self.assertRaises(DeliveryBlocked) as failure:
            self.adapter.integrate(self.pr, (self.head, self.base), "CLOSE", "squash")
        self.assertEqual(failure.exception.last_state, "MERGED")
        self.assertNotIn("private failure output", failure.exception.public_reason)


class GitHubTargetResolutionTest(unittest.TestCase):
    def inspect(self, caller_branch, comments=(), timeline=(), pulls=None, issue_body="Approved work.",
                repo="example/product", number=12, return_adapter=False):
        adapter = GitHubAdapter(repo, number, Path.cwd())
        sha = {"main": "a" * 40, "dev": "b" * 40}
        issue_url = f"https://github.com/{repo}/issues/{number}"
        issue = {"html_url": issue_url, "state": "open", "body": issue_body, "title": "Change"}
        pulls = pulls or {}

        def api(path, *args):
            if path == f"repos/{repo}":
                return {"permissions": {"push": True}, "default_branch": "main"}
            if path == "user":
                return {"login": "diego"}
            if path == f"repos/{repo}/issues/{number}":
                return issue
            if path.endswith(f"/issues/{number}/comments") and args == ("--paginate", "--slurp"):
                return [list(comments)]
            if path.endswith(f"/issues/{number}/timeline"):
                return [list(timeline)]
            if path.endswith(f"/pulls?state=all&head={repo.split('/')[0]}:cosfac/issue-{number}"):
                return [pull for pull in pulls.values()
                        if pull.get("state") == "open"
                        and pull.get("head", {}).get("ref") == f"cosfac/issue-{number}"]
            if path.startswith(f"repos/{repo}/pulls/"):
                return pulls[int(path.rsplit("/", 1)[1])]
            if path.startswith(f"repos/{repo}/git/ref/heads/"):
                branch = path.rsplit("/", 1)[1]
                return {"object": {"sha": sha[branch]}}
            raise AssertionError((path, args))

        def git(work, *args, **kwargs):
            if args == ("branch", "--show-current"):
                return caller_branch
            if args[:1] == ("ls-remote",):
                return ""
            raise AssertionError(args)

        with patch.object(adapter, "api", side_effect=api), patch("cosfac.runtime.git", side_effect=git):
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
                     "body": "Frente B de #2919: mejorar onboarding mÃƒÂ³vil.\n\nRefs #2919"}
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
        linked_pr = {"number": 15, "html_url": url, "body": "Refs #12", "state": "closed"}
        cross_reference = {"event": "cross-referenced", "source": {"issue": {
            "html_url": url, "pull_request": {"url": "https://api.github.com/repos/example/product/pulls/15"}
        }}}

        issue = self.inspect("main", timeline=[cross_reference], pulls={15: linked_pr})
        self.assertEqual(issue["branch"], "main")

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

    def test_unverifiable_historical_cross_reference_is_informational(self):
        event = {"event": "cross-referenced", "source": {"issue": {
            "html_url": "https://github.com/example/product/pull/15"
        }}}

        self.assertEqual(self.inspect("main", timeline=[event])["branch"], "main")

    def test_malformed_target_directive_blocks_instead_of_falling_back(self):
        for directive in ("Integration target:", "Integration target: dev or main",
                          "Integration target: `dev`"):
            with self.subTest(directive=directive):
                approval = {"user": {"login": "diego"}, "body": directive,
                            "html_url": "https://github.com/example/product/issues/12#issuecomment-4"}
                with self.assertRaisesRegex(RuntimeError, "Malformed integration target authority"):
                    self.inspect("main", [approval])


class GitHubReferencedIssueTest(unittest.TestCase):
    def inspect(self, body, referenced_issues=None, fetch_error=None):
        adapter = GitHubAdapter("example/product", 12, Path.cwd())
        main_issue = {"html_url": ISSUE, "state": "open", "body": body, "title": "Change"}
        referenced_issues = referenced_issues or {}
        calls = []

        def api(path, *args):
            calls.append((path, args))
            if path == "repos/example/product":
                return {"permissions": {"push": True}, "default_branch": "main"}
            if path == "user":
                return {"login": "diego"}
            if path == "repos/example/product/issues/12":
                return main_issue
            if path.startswith("repos/") and "/issues/" in path:
                if fetch_error and path.endswith(fetch_error[0]):
                    raise ProcessFailed("gh", 1, fetch_error[1])
                parts = path.split("/")
                key = ("/".join(parts[1:3]), int(parts[4]))
                if key in referenced_issues:
                    return referenced_issues[key]
            if path.endswith("/pulls?state=all&head=example:cosfac/issue-12"):
                return []
            if path == "repos/example/product/git/ref/heads/main":
                return {"object": {"sha": "a" * 40}}
            raise AssertionError((path, args))

        def pages(path):
            if path in {"repos/example/product/issues/12/comments",
                        "repos/example/product/issues/12/timeline"}:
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

    def test_direct_same_and_cross_repository_issues_are_deduped_with_comments(self):
        parent_url = "https://github.com/example/product/issues/44"
        provider_url = "https://github.com/coferlandia/ARCA-MCP/issues/131"
        parent = {"html_url": parent_url, "number": 44, "title": "Parent Epic", "body": "Parent invariants.",
                  "comments": [{"id": 1, "user": {"login": "owner"}, "body": "Keep scope bounded.",
                                "html_url": parent_url + "#issuecomment-1", "created_at": "2026-01-01T00:00:00Z"}]}
        provider = {"html_url": provider_url, "number": 131, "title": "Provider contract",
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


class HistoricalMarkerTest(unittest.TestCase):
    def test_markers_are_informational(self):
        from cosfac.runtime import GitHub
        adapter = GitHub("example/product", 12, Path.cwd())
        self.assertIsNotNone(adapter)
