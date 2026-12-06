"""Deterministic regressions for fail-closed orchestration (#117)."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
CLI = SKILL / "scripts" / "project-orchestrator-cli.py"
sys.path.insert(0, str(SKILL / "scripts"))


def run_cli(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run([sys.executable, str(CLI), *args], cwd=repo, text=True, capture_output=True)


class FailClosedOrchestrationTests(unittest.TestCase):
    def make_repo(self) -> Path:
        repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "core.autocrlf", "false"], check=True)
        (repo / "README.md").write_text("test\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "initial"], check=True, capture_output=True)
        return repo

    def test_completion_normalization_preserves_native_requirement_completion(self) -> None:
        from project_orchestrator_cli.engine import normalize_provider_result

        native = [{"criterion": "A", "status": "completed"}]
        result = normalize_provider_result(
            "completion-verifier",
            {"status": "completed", "requirement_completion": native},
        )
        self.assertEqual(result["requirement_completion"], native)

    def test_normalization_does_not_manufacture_missing_semantic_fields(self) -> None:
        from project_orchestrator_cli.engine import normalize_provider_result

        completion = normalize_provider_result("completion-verifier", {"status": "completed"})
        review = normalize_provider_result("code-reviewer", {"status": "approved"})
        fix = normalize_provider_result("fix-agent", {"status": "completed"})

        self.assertNotIn("requirement_completion", completion)
        self.assertNotIn("remaining_work", completion)
        self.assertNotIn("findings", review)
        self.assertNotIn("scope_deviations", review)
        self.assertNotIn("blockers", fix)

    def test_completion_verifier_can_wait_and_resume_same_verification(self) -> None:
        from project_orchestrator_cli.state import TRANSITIONS

        self.assertIn("WAITING_FOR_PROVIDER", TRANSITIONS["COMPLETION_VERIFYING"])
        self.assertIn("COMPLETION_VERIFYING", TRANSITIONS["WAITING_FOR_PROVIDER"])

    def test_deterministic_validation_missing_policy_fails_closed(self) -> None:
        from project_orchestrator_cli.engine import deterministic_checks

        repo = self.make_repo()
        base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        evidence = deterministic_checks(
            repo,
            repo,
            {"validation": {"commands": []}, "timeouts": {"test_seconds": 1}},
            base,
        )
        self.assertFalse(evidence["passed"])
        self.assertEqual(evidence["status"], "MISSING")

    def test_deterministic_validation_allows_explicit_justified_not_applicable(self) -> None:
        from project_orchestrator_cli.engine import deterministic_checks

        repo = self.make_repo()
        base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        evidence = deterministic_checks(
            repo,
            repo,
            {
                "validation": {
                    "commands": [],
                    "not_applicable_reason": "This fixture has no repository validation command.",
                },
                "timeouts": {"test_seconds": 1},
            },
            base,
        )
        self.assertTrue(evidence["passed"])
        self.assertEqual(evidence["status"], "NOT_APPLICABLE")
        self.assertIn("fixture", evidence["reason"])

    def test_skipped_required_validation_command_cannot_pass(self) -> None:
        from project_orchestrator_cli.engine import deterministic_checks

        repo = self.make_repo()
        base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        evidence = deterministic_checks(
            repo,
            repo,
            {"validation": {"commands": [[]]}, "timeouts": {"test_seconds": 1}},
            base,
        )
        self.assertFalse(evidence["passed"])
        self.assertEqual(evidence["status"], "FAILED")
        self.assertEqual(evidence["checks"][0]["failure"], "SKIPPED_REQUIRED")

    def test_success_status_with_unresolved_evidence_is_contradictory(self) -> None:
        from project_orchestrator_cli.engine import _role_result_errors

        coding_errors = _role_result_errors(
            "coding-agent",
            {
                "status": "completed",
                "remaining_work": ["still open"],
                "blockers": [],
                "scope_deviations": [],
            },
        )
        completion_errors = _role_result_errors(
            "completion-verifier",
            {
                "status": "completed",
                "requirement_completion": [{"criterion": "A", "status": "failed"}],
                "remaining_work": [],
                "blockers": [],
                "scope_deviations": [],
            },
        )
        fix_errors = _role_result_errors(
            "fix-agent",
            {"status": "completed", "blockers": ["cannot fix"]},
        )

        self.assertTrue(any("remaining work" in item for item in coding_errors))
        self.assertTrue(any("requirement" in item for item in completion_errors))
        self.assertTrue(any("blocker" in item for item in fix_errors))

    def test_approved_review_rejects_blocking_finding_deviation_and_wrong_identity(self) -> None:
        from project_orchestrator_cli.engine import _role_result_errors

        errors = _role_result_errors(
            "code-reviewer",
            {
                "status": "approved",
                "candidate_commit": "wrong-candidate",
                "base_commit": "wrong-base",
                "findings": [{"severity": "important", "reason": "blocking"}],
                "scope_deviations": [{"material": True, "status": "unresolved"}],
            },
            candidate_commit="expected-candidate",
            base_commit="expected-base",
        )
        joined = "\n".join(errors)
        self.assertIn("candidate", joined)
        self.assertIn("base", joined)
        self.assertIn("blocking finding", joined)
        self.assertIn("scope deviation", joined)

    def test_controller_binds_review_identity_before_validation(self) -> None:
        from project_orchestrator_cli.engine import (
            _bind_controller_owned_review_identity,
            _role_result_errors,
        )

        state = {"resources": {"epic_base_commit": "expected-base"}}
        for provider_result in (
            {
                "status": "approved",
                "candidate_commit": "model-candidate",
                "base_commit": "model-base",
                "findings": [],
                "tests": [],
                "scope_deviations": [],
            },
            {
                "status": "approved",
                "findings": [],
                "tests": [],
                "scope_deviations": [],
            },
        ):
            bound = _bind_controller_owned_review_identity(
                "code-reviewer",
                provider_result,
                state,
                "expected-candidate",
            )
            self.assertEqual(bound["candidate_commit"], "expected-candidate")
            self.assertEqual(bound["base_commit"], "expected-base")
            self.assertEqual(
                _role_result_errors(
                    "code-reviewer",
                    bound,
                    candidate_commit="expected-candidate",
                    base_commit="expected-base",
                ),
                [],
            )

        untouched = {"status": "completed"}
        self.assertIs(
            _bind_controller_owned_review_identity(
                "completion-verifier",
                untouched,
                state,
                "expected-candidate",
            ),
            untouched,
        )

    def test_failed_completion_process_waits_then_resumes_without_recoding(self) -> None:
        repo = self.make_repo()
        fake = repo / "fake-provider.py"
        fake.write_text(
            """#!/usr/bin/env python3
import json, pathlib, re, subprocess, sys

if '--version' in sys.argv:
    print('fake-provider 1.0')
    raise SystemExit(0)
if 'login' in sys.argv and 'status' in sys.argv:
    print('Logged in')
    raise SystemExit(0)

prompt = sys.stdin.read()
role = 'code-reviewer' if 'code-reviewer' in prompt else ('completion-verifier' if 'completion-verifier' in prompt else ('fix-agent' if 'fix-agent' in prompt else 'coding-agent'))
candidate = re.search(r'Candidate: ([0-9a-f]+)', prompt)
base = subprocess.check_output(['git', 'merge-base', 'HEAD', 'main'], text=True).strip()
result = {
    'protocol_version': '1.0',
    'role': role,
    'status': 'approved' if role == 'code-reviewer' else 'completed',
    'remaining_work': [],
    'requirement_completion': [{'criterion': 'fixture', 'status': 'completed'}],
    'findings': [],
    'candidate_commit': 'model-owned-wrong-candidate',
    'base_commit': 'model-owned-wrong-base',
    'changed_files': [],
    'tests': [],
    'blockers': [],
    'scope_deviations': [],
}
readme = pathlib.Path('README.md')
if role == 'coding-agent':
    readme.write_text(readme.read_text() + 'coding:DIRECT-PLAN\\n')
    result['changed_files'] = ['README.md']

keys = {
    'coding-agent': ('protocol_version','role','status','remaining_work','changed_files','tests','blockers','scope_deviations'),
    'completion-verifier': ('protocol_version','role','status','requirement_completion','remaining_work','blockers','scope_deviations','tests'),
    'fix-agent': ('protocol_version','role','status','findings','changed_files','tests','blockers'),
    'code-reviewer': ('protocol_version','role','status','candidate_commit','base_commit','findings','tests','scope_deviations'),
}[role]
result = {key: result[key] for key in keys}

if role == 'completion-verifier' and not pathlib.Path('.completion-failed-once').exists():
    pathlib.Path('.completion-failed-once').write_text('yes')
    print(json.dumps(result))
    raise SystemExit(1)

print(json.dumps(result))
""",
            encoding="utf-8",
        )
        fake.chmod(0o755)
        config = {
            "version": 2,
            "git": {
                "base_branch": "main",
                "branch_prefix": "orchestrator",
                "worktree_root": "../.worktrees",
                "require_clean_base_worktree": True,
                "remove_review_worktree_after_review": True,
                "remove_implementation_worktree_after_integration": True,
                "delete_epic_branch_after_integration": True,
            },
            "roles": {
                role: {"primary": {"client": "codex", "model": "fake"}}
                for role in ("orchestrator", "coding_agent", "completion_verifier", "code_reviewer", "fix_agent")
            },
            "providers": {"codex": {"command": str(fake), "enabled": True}, "opencode": {"enabled": False}},
            "retry": {"provider_wait_seconds": 0, "transient_attempts_per_provider": 1},
            "timeouts": {
                "coding_seconds": 5,
                "completion_verification_seconds": 5,
                "review_seconds": 5,
                "fix_seconds": 5,
                "process_termination_grace_seconds": 1,
                "test_seconds": 5,
            },
            "loops": {"max_no_progress_cycles": 3, "max_malformed_result_cycles": 2},
            "protocol": {},
            "validation": {
                "commands": [],
                "not_applicable_reason": "No deterministic command applies to this isolated fixture.",
            },
        }
        config_dir = repo / ".project-orchestrator"
        config_dir.mkdir()
        (config_dir / "config.json").write_text(json.dumps(config), encoding="utf-8")
        spec = repo / "plan.md"
        spec.write_text("Implement the fixture.\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "fixture"], check=True, capture_output=True)

        first = run_cli(repo, "run", "--spec", str(spec), "--run-id", "verifier-recovery", "--json")
        self.assertEqual(first.returncode, 0, first.stderr + first.stdout)
        first_state = json.loads(first.stdout)["result"]
        self.assertEqual(first_state["state"], "WAITING_FOR_PROVIDER")
        self.assertEqual(first_state["resume_state"], "COMPLETION_VERIFYING")
        worktree = Path(first_state["resources"]["implementation_worktree"])
        self.assertEqual((worktree / "README.md").read_text().count("coding:DIRECT-PLAN"), 1)

        second = run_cli(repo, "resume", "verifier-recovery", "--json")
        self.assertEqual(second.returncode, 0, second.stderr + second.stdout)
        second_state = json.loads(second.stdout)["result"]
        self.assertEqual(second_state["state"], "EPIC_READY_FOR_INTEGRATION")
        self.assertEqual((worktree / "README.md").read_text().count("coding:DIRECT-PLAN"), 1)


    def test_missing_completion_semantics_are_bounded_invalid_results(self) -> None:
        repo = self.make_repo()
        fake = repo / "fake-provider.py"
        fake.write_text(
            """#!/usr/bin/env python3
import json, pathlib, re, subprocess, sys

if '--version' in sys.argv:
    print('fake-provider 1.0')
    raise SystemExit(0)
if 'login' in sys.argv and 'status' in sys.argv:
    print('Logged in')
    raise SystemExit(0)

prompt = sys.stdin.read()
role = 'code-reviewer' if 'code-reviewer' in prompt else ('completion-verifier' if 'completion-verifier' in prompt else ('fix-agent' if 'fix-agent' in prompt else 'coding-agent'))
candidate = re.search(r'Candidate: ([0-9a-f]+)', prompt)
base = subprocess.check_output(['git', 'merge-base', 'HEAD', 'main'], text=True).strip()
result = {
    'protocol_version': '1.0',
    'role': role,
    'status': 'approved' if role == 'code-reviewer' else 'completed',
    'remaining_work': [],
    'findings': [],
    'candidate_commit': candidate.group(1) if candidate else '',
    'base_commit': base,
    'changed_files': [],
    'tests': [],
    'blockers': [],
    'scope_deviations': [],
}
readme = pathlib.Path('README.md')
if role == 'coding-agent':
    readme.write_text(readme.read_text() + 'coding:DIRECT-PLAN\\n')
    result['changed_files'] = ['README.md']

keys = {
    'coding-agent': ('protocol_version','role','status','remaining_work','changed_files','tests','blockers','scope_deviations'),
    'completion-verifier': ('protocol_version','role','status','remaining_work','blockers','scope_deviations','tests'),
    'fix-agent': ('protocol_version','role','status','findings','changed_files','tests','blockers'),
    'code-reviewer': ('protocol_version','role','status','candidate_commit','base_commit','findings','tests','scope_deviations'),
}[role]
print(json.dumps({key: result[key] for key in keys}))
""",
            encoding="utf-8",
        )
        fake.chmod(0o755)
        config = {
            "version": 2,
            "git": {
                "base_branch": "main",
                "branch_prefix": "orchestrator",
                "worktree_root": "../.worktrees",
                "require_clean_base_worktree": True,
                "remove_review_worktree_after_review": True,
                "remove_implementation_worktree_after_integration": True,
                "delete_epic_branch_after_integration": True,
            },
            "roles": {
                role: {"primary": {"client": "codex", "model": "fake"}}
                for role in ("orchestrator", "coding_agent", "completion_verifier", "code_reviewer", "fix_agent")
            },
            "providers": {"codex": {"command": str(fake), "enabled": True}, "opencode": {"enabled": False}},
            "retry": {"provider_wait_seconds": 0, "transient_attempts_per_provider": 1},
            "timeouts": {
                "coding_seconds": 5,
                "completion_verification_seconds": 5,
                "review_seconds": 5,
                "fix_seconds": 5,
                "process_termination_grace_seconds": 1,
                "test_seconds": 5,
            },
            "loops": {"max_no_progress_cycles": 3, "max_malformed_result_cycles": 2},
            "protocol": {},
            "validation": {
                "commands": [],
                "not_applicable_reason": "No deterministic command applies to this isolated fixture.",
            },
        }
        config_dir = repo / ".project-orchestrator"
        config_dir.mkdir()
        (config_dir / "config.json").write_text(json.dumps(config), encoding="utf-8")
        spec = repo / "plan.md"
        spec.write_text("Implement the fixture.\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "fixture"], check=True, capture_output=True)

        result = run_cli(repo, "run", "--spec", str(spec), "--run-id", "malformed-completion", "--json")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        state = json.loads(result.stdout)["result"]
        self.assertEqual(state["state"], "TERMINAL_FAILURE")
        completion_attempts = [
            item for item in state["provider_attempts"]
            if item["role"] == "completion-verifier"
        ]
        self.assertEqual(len(completion_attempts), 2)

    def test_post_fix_candidate_reruns_deterministic_validation(self) -> None:
        repo = self.make_repo()
        validation_counter = repo / "validation-count.txt"
        validation_script = repo / "validate.py"
        validation_script.write_text(
            "from pathlib import Path\n"
            "import sys\n"
            "path = Path(sys.argv[1])\n"
            "count = int(path.read_text()) if path.exists() else 0\n"
            "path.write_text(str(count + 1))\n",
            encoding="utf-8",
        )
        fake = repo / "fake-provider.py"
        fake.write_text(
            """#!/usr/bin/env python3
import json, pathlib, re, subprocess, sys

if '--version' in sys.argv:
    print('fake-provider 1.0')
    raise SystemExit(0)
if 'login' in sys.argv and 'status' in sys.argv:
    print('Logged in')
    raise SystemExit(0)

prompt = sys.stdin.read()
role = 'code-reviewer' if 'code-reviewer' in prompt else ('completion-verifier' if 'completion-verifier' in prompt else ('fix-agent' if 'fix-agent' in prompt else 'coding-agent'))
candidate = re.search(r'Candidate: ([0-9a-f]+)', prompt)
base = subprocess.check_output(['git', 'merge-base', 'HEAD', 'main'], text=True).strip()
result = {
    'protocol_version': '1.0',
    'role': role,
    'status': 'approved' if role == 'code-reviewer' else 'completed',
    'remaining_work': [],
    'requirement_completion': [{'criterion': 'fixture', 'status': 'completed'}],
    'findings': [],
    'candidate_commit': candidate.group(1) if candidate else '',
    'base_commit': base,
    'changed_files': [],
    'tests': [],
    'blockers': [],
    'scope_deviations': [],
}
readme = pathlib.Path('README.md')
if role == 'coding-agent':
    readme.write_text(readme.read_text() + 'coding:DIRECT-PLAN\\n')
    result['changed_files'] = ['README.md']
if role == 'code-reviewer' and 'Review scope: assigned work item' in prompt and not pathlib.Path('.fix-applied').exists():
    result['status'] = 'changes-required'
    result['findings'] = [{'severity': 'important', 'reason': 'fixture requests one fix'}]
if role == 'fix-agent':
    readme.write_text(readme.read_text() + 'review-fix\\n')
    pathlib.Path('.fix-applied').write_text('yes')
    result['changed_files'] = ['README.md', '.fix-applied']

keys = {
    'coding-agent': ('protocol_version','role','status','remaining_work','changed_files','tests','blockers','scope_deviations'),
    'completion-verifier': ('protocol_version','role','status','requirement_completion','remaining_work','blockers','scope_deviations','tests'),
    'fix-agent': ('protocol_version','role','status','findings','changed_files','tests','blockers'),
    'code-reviewer': ('protocol_version','role','status','candidate_commit','base_commit','findings','tests','scope_deviations'),
}[role]
print(json.dumps({key: result[key] for key in keys}))
""",
            encoding="utf-8",
        )
        fake.chmod(0o755)
        config = {
            "version": 2,
            "git": {
                "base_branch": "main",
                "branch_prefix": "orchestrator",
                "worktree_root": "../.worktrees",
                "require_clean_base_worktree": True,
                "remove_review_worktree_after_review": True,
                "remove_implementation_worktree_after_integration": True,
                "delete_epic_branch_after_integration": True,
            },
            "roles": {
                role: {"primary": {"client": "codex", "model": "fake"}}
                for role in ("orchestrator", "coding_agent", "completion_verifier", "code_reviewer", "fix_agent")
            },
            "providers": {"codex": {"command": str(fake), "enabled": True}, "opencode": {"enabled": False}},
            "retry": {"provider_wait_seconds": 0, "transient_attempts_per_provider": 1},
            "timeouts": {
                "coding_seconds": 5,
                "completion_verification_seconds": 5,
                "review_seconds": 5,
                "fix_seconds": 5,
                "process_termination_grace_seconds": 1,
                "test_seconds": 5,
            },
            "loops": {"max_no_progress_cycles": 3, "max_malformed_result_cycles": 2},
            "protocol": {},
            "validation": {
                "commands": [[sys.executable, str(validation_script), str(validation_counter)]],
            },
        }
        config_dir = repo / ".project-orchestrator"
        config_dir.mkdir()
        (config_dir / "config.json").write_text(json.dumps(config), encoding="utf-8")
        spec = repo / "plan.md"
        spec.write_text("Implement the fixture.\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "fixture"], check=True, capture_output=True)

        result = run_cli(repo, "run", "--spec", str(spec), "--run-id", "post-fix-validation", "--json")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        state = json.loads(result.stdout)["result"]
        self.assertEqual(state["state"], "EPIC_READY_FOR_INTEGRATION", result.stdout)
        self.assertGreaterEqual(int(validation_counter.read_text()), 2)

    def test_failed_and_timed_out_validation_commands_are_not_success(self) -> None:
        from project_orchestrator_cli.engine import deterministic_checks

        repo = self.make_repo()
        base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()

        failed = deterministic_checks(
            repo,
            repo,
            {
                "validation": {"commands": [[sys.executable, "-c", "raise SystemExit(7)"]]},
                "timeouts": {"test_seconds": 1},
            },
            base,
        )
        timed_out = deterministic_checks(
            repo,
            repo,
            {
                "validation": {
                    "commands": [[sys.executable, "-c", "import time; time.sleep(1)"]],
                },
                "timeouts": {"test_seconds": 0.01},
            },
            base,
        )

        self.assertFalse(failed["passed"])
        self.assertEqual(failed["status"], "FAILED")
        self.assertEqual(failed["checks"][0]["returncode"], 7)
        self.assertFalse(timed_out["passed"])
        self.assertEqual(timed_out["status"], "FAILED")
        self.assertEqual(timed_out["checks"][0]["failure"], "TIMEOUT")


    def test_evidence_identity_is_stable_when_untracked_change_is_committed(self) -> None:
        from project_orchestrator_cli.git_service import GitService

        repo = self.make_repo()
        base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        (repo / "new-evidence.txt").write_text("evidence\n", encoding="utf-8")
        before_commit = GitService(repo).diff_hash(base)

        subprocess.run(["git", "-C", str(repo), "add", "new-evidence.txt"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "track evidence"], check=True, capture_output=True)
        after_commit = GitService(repo).diff_hash(base)

        self.assertEqual(before_commit, after_commit)


    def test_review_identity_is_required_even_when_changes_are_requested(self) -> None:
        from project_orchestrator_cli.engine import _role_result_errors

        errors = _role_result_errors(
            "code-reviewer",
            {
                "status": "changes-required",
                "candidate_commit": "wrong-candidate",
                "base_commit": "wrong-base",
                "findings": [{"severity": "important", "reason": "real finding"}],
                "scope_deviations": [],
            },
            candidate_commit="expected-candidate",
            base_commit="expected-base",
        )

        self.assertTrue(any("candidate" in item for item in errors))
        self.assertTrue(any("base" in item for item in errors))

    def test_legacy_empty_validation_success_is_not_current_evidence(self) -> None:
        from project_orchestrator_cli.engine import _validation_evidence_current
        from project_orchestrator_cli.git_service import GitService

        repo = self.make_repo()
        base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        state = {
            "resources": {"epic_base_commit": base},
            "test_evidence": {
                "passed": True,
                "checks": [],
                "diff_hash": GitService(repo).diff_hash(base),
            },
        }

        self.assertFalse(_validation_evidence_current(state, repo))


if __name__ == "__main__":
    unittest.main()
