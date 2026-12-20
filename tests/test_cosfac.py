import json
import subprocess
import tempfile
import unittest
from pathlib import Path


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

    def inspect(self):
        if not self.write:
            raise RuntimeError("GitHub write permission required")
        if self.previous:
            raise RuntimeError(self.previous)
        return {"title": "Correct the value", "body": "Approved: set value to 2. Keep open for phase two development.",
                "comments": [], "branch": "main", "base": self.base}

    def start(self):
        self.events.append("IN_PROGRESS")
        return 77

    def finish(self, comment, result):
        assert comment == 77
        self.events.append(result["status"])

    def publish(self, work, branch, candidate, base, title):
        assert git(work, "rev-parse", "HEAD") == candidate
        self.candidate = candidate
        self.events.append("draft")
        return "https://github.com/example/product/pull/15"

    def snapshot(self, pr):
        return self.candidate, self.base

    def evidence(self, pr, body):
        self.events.append(body.splitlines()[1])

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

    def worker(self, role, cwd, context):
        if role == "development":
            self.developments += 1
            if self.invalid:
                return {"status": "made-up"}
            (cwd / "value").write_text("0" if self.bad_value else "2", encoding="utf-8")
            (cwd / "round").write_text(str(self.developments), encoding="utf-8")
            return {"status": "pass", "detail": "implemented"}
        self.reviews.append(git(cwd, "rev-parse", "HEAD"))
        assert "implemented" not in str(context)
        if self.drift == "base":
            self.github.base = "changed"
        if self.drift == "candidate":
            (cwd / "value").write_text("reviewer edit", encoding="utf-8")
        return {"status": "fix" if len(self.reviews) <= self.reject else "pass",
                "detail": "Check exact candidate", "environment": "NO",
                "closeout": self.closeout, "authority": "Keep open for phase two development.",
                "strategy": "LOCAL", "merge_method": "squash", "integration_policy": "AGENTS.md",
                "integration_target": "main", "integration_evidence": "Use direct squash integration into main."}

    def delivery(self, integrate=False):
        from cosfac.cli import deliver

        result = deliver(ISSUE, integrate, self.repo, self.github, self.worker, self.root)
        self.assertEqual((self.repo / "value").read_text(encoding="utf-8"), "user edit")
        self.assertEqual(git(self.repo, "branch", "--show-current"), "main")
        return result

    def test_default_publishes_reviewed_candidate_without_merge(self):
        result = self.delivery()
        self.assertEqual(result["status"], "PR_READY")
        self.assertEqual(result["candidate"], self.reviews[0])
        self.assertEqual(self.github.events, ["IN_PROGRESS", "draft", "Target: PR #15", "State: READY_FOR_CI",
                                              "State: READY_FOR_MERGE", "PR_READY"])
        self.assertEqual(self.github.state, "open")

    def test_review_correction_gets_a_fresh_candidate(self):
        self.reject = 1
        result = self.delivery()
        self.assertEqual(result["status"], "PR_READY")
        self.assertEqual(len(set(self.reviews)), 2)
        self.assertEqual(result["candidate"], self.reviews[-1])

    def test_failed_validation_is_not_published(self):
        self.bad_value = True
        self.assertEqual(self.delivery()["status"], "BLOCKED")
        self.assertEqual(self.reviews, [])
        self.assertNotIn("draft", self.github.events)

    def test_invalid_result_cannot_advance(self):
        self.invalid = True
        self.assertEqual(self.delivery()["status"], "BLOCKED")
        self.assertEqual(self.github.events, ["IN_PROGRESS", "BLOCKED"])

    def test_corrections_end_after_three_rounds(self):
        self.reject = 10
        self.assertEqual(self.delivery()["status"], "BLOCKED")
        self.assertEqual(self.developments, 4)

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
        self.assertEqual(self.delivery(integrate=True)["status"], "BLOCKED")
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
