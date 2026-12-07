"""Regression coverage for supervisor-authorized write scope and validation artifacts (#189)."""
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

from project_orchestrator_cli.authorization import (
    bind_write_authorization,
    evaluate_write_authorization,
    parse_write_authorization_block,
)
from project_orchestrator_cli.contracts import ValidationError
from project_orchestrator_cli.engine import _validation_evidence_current, deterministic_checks
from project_orchestrator_cli.work_items import validate_manifest


class WriteAuthorizationTests(unittest.TestCase):
    def make_repo(self) -> tuple[Path, str]:
        repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "core.autocrlf", "false"], check=True)
        (repo / "src").mkdir()
        (repo / "tests").mkdir()
        (repo / "docs").mkdir()
        (repo / "src/app.py").write_text("VALUE = 1\n", encoding="utf-8")
        (repo / "tests/acceptance.py").write_text("assert True\n", encoding="utf-8")
        (repo / "tests/unit.py").write_text("assert True\n", encoding="utf-8")
        (repo / "docs/readme.md").write_text("fixture\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "initial"], check=True, capture_output=True)
        base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        return repo, base

    def task(self, *, protected: list[str] | None = None) -> dict:
        return {
            "id": "TASK-1",
            "title": "Authorized task",
            "path": "TASK.md",
            "depends_on": [],
            "write_authorization": {
                "version": 1,
                "allowed_paths": ["src/", "tests/"],
                "protected_validation_paths": protected or [],
            },
        }

    def manifest(self, task: dict) -> dict:
        return {
            "schema_version": 2,
            "execution_mode": "task-execution",
            "source": {"kind": "local"},
            "epic": {"id": "EPIC-1", "path": "EPIC.md"},
            "tasks": [task],
        }

    def test_manifest_normalizes_safe_write_authorization(self) -> None:
        task = self.task(protected=["./tests/acceptance.py"])
        task["write_authorization"]["allowed_paths"] = ["./src/", "tests/"]
        value = validate_manifest(self.manifest(task))
        auth = value["tasks"][0]["write_authorization"]
        self.assertEqual(auth["allowed_paths"], ["src/", "tests/"])
        self.assertEqual(auth["protected_validation_paths"], ["tests/acceptance.py"])

    def test_manifest_rejects_unsafe_authorization_paths(self) -> None:
        for path in ("../escape.py", "/absolute.py", "src/../tests/acceptance.py", ""):
            with self.subTest(path=path):
                task = self.task()
                task["write_authorization"]["allowed_paths"] = [path]
                with self.assertRaises(ValidationError):
                    validate_manifest(self.manifest(task))

    def test_github_contract_block_parses_one_versioned_authorization(self) -> None:
        text = (
            "# Task\n\n"
            "<!-- coferlandia-write-authorization:v1 -->\n"
            "```json\n"
            + json.dumps(self.task()["write_authorization"])
            + "\n```\n"
        )
        parsed = parse_write_authorization_block(text)
        self.assertEqual(parsed["allowed_paths"], ["src/", "tests/"])

    def test_out_of_scope_write_is_blocked(self) -> None:
        repo, base = self.make_repo()
        task = self.task()
        binding = bind_write_authorization(task, base)
        (repo / "docs/readme.md").write_text("unauthorized\n", encoding="utf-8")
        result = evaluate_write_authorization(binding, repo)
        self.assertFalse(result["passed"])
        self.assertEqual(result["violations"][0]["path"], "docs/readme.md")
        self.assertEqual(result["violations"][0]["reason"], "OUT_OF_SCOPE")

    def test_explicitly_authorized_tdd_change_is_allowed(self) -> None:
        repo, base = self.make_repo()
        binding = bind_write_authorization(self.task(), base)
        (repo / "src/app.py").write_text("VALUE = 2\n", encoding="utf-8")
        (repo / "tests/unit.py").write_text("assert 1 + 1 == 2\n", encoding="utf-8")
        result = evaluate_write_authorization(binding, repo)
        self.assertTrue(result["passed"], result)
        self.assertEqual(result["violations"], [])

    def test_protected_validation_artifact_modification_deletion_and_rename_are_blocked(self) -> None:
        for operation in ("modify", "delete", "rename"):
            with self.subTest(operation=operation):
                repo, base = self.make_repo()
                binding = bind_write_authorization(
                    self.task(protected=["tests/acceptance.py"]),
                    base,
                )
                protected = repo / "tests/acceptance.py"
                if operation == "modify":
                    protected.write_text("assert False\n", encoding="utf-8")
                elif operation == "delete":
                    protected.unlink()
                else:
                    protected.rename(repo / "tests/renamed_acceptance.py")
                result = evaluate_write_authorization(binding, repo)
                self.assertFalse(result["passed"])
                reasons = {(item["path"], item["reason"]) for item in result["violations"]}
                self.assertIn(("tests/acceptance.py", "PROTECTED_VALIDATION_ARTIFACT"), reasons)

    def test_weakened_protected_test_cannot_produce_passing_validation_evidence(self) -> None:
        repo, base = self.make_repo()
        binding = bind_write_authorization(
            self.task(protected=["tests/acceptance.py"]),
            base,
        )
        (repo / "tests/acceptance.py").write_text("assert True  # weakened\n", encoding="utf-8")
        evidence = deterministic_checks(
            repo,
            repo,
            {
                "validation": {"commands": [[sys.executable, "-c", "raise SystemExit(0)"]]},
                "timeouts": {"test_seconds": 2},
            },
            base,
            authorization_binding=binding,
        )
        self.assertFalse(evidence["passed"])
        self.assertEqual(evidence["status"], "FAILED")
        self.assertEqual(evidence["authorization"]["status"], "BLOCKED")

    def test_validation_time_mutation_invalidates_passing_command(self) -> None:
        repo, base = self.make_repo()
        binding = bind_write_authorization(self.task(), base)
        command = [
            sys.executable,
            "-c",
            "from pathlib import Path; Path('src/app.py').write_text('VALUE = 9\\n')",
        ]
        evidence = deterministic_checks(
            repo,
            repo,
            {"validation": {"commands": [command]}, "timeouts": {"test_seconds": 2}},
            base,
            authorization_binding=binding,
        )
        self.assertFalse(evidence["passed"])
        self.assertEqual(evidence["status"], "FAILED")
        self.assertEqual(evidence["failure"], "VALIDATION_MUTATED_CANDIDATE")

    def test_evidence_is_bound_to_current_authorization_identity(self) -> None:
        repo, base = self.make_repo()
        task = self.task()
        binding = bind_write_authorization(task, base)
        (repo / "src/app.py").write_text("VALUE = 2\n", encoding="utf-8")
        evidence = deterministic_checks(
            repo,
            repo,
            {
                "validation": {"commands": [[sys.executable, "-c", "raise SystemExit(0)"]]},
                "timeouts": {"test_seconds": 2},
            },
            base,
            authorization_binding=binding,
        )
        state = {
            "resources": {"epic_base_commit": base},
            "write_authorization_binding": binding,
            "test_evidence": evidence,
        }
        self.assertTrue(_validation_evidence_current(state, repo))
        stale = dict(binding)
        stale["authorization_hash"] = "sha256:" + ("0" * 64)
        state["write_authorization_binding"] = stale
        self.assertFalse(_validation_evidence_current(state, repo))

    def test_scope_check_includes_staged_unstaged_and_untracked_product_changes(self) -> None:
        repo, base = self.make_repo()
        binding = bind_write_authorization(self.task(), base)
        (repo / "src/app.py").write_text("VALUE = 2\n", encoding="utf-8")
        (repo / "tests/new_case.py").write_text("assert True\n", encoding="utf-8")
        (repo / "docs/readme.md").write_text("staged unauthorized\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "docs/readme.md"], check=True)
        result = evaluate_write_authorization(binding, repo)
        self.assertFalse(result["passed"])
        self.assertIn("src/app.py", result["changed_paths"])
        self.assertIn("tests/new_case.py", result["changed_paths"])
        self.assertIn("docs/readme.md", result["changed_paths"])
        self.assertIn(
            {"path": "docs/readme.md", "reason": "OUT_OF_SCOPE"},
            result["violations"],
        )

    def test_tampered_bound_authorization_fails_closed(self) -> None:
        repo, base = self.make_repo()
        binding = bind_write_authorization(self.task(), base)
        binding["authorization"]["allowed_paths"].append("docs/")
        with self.assertRaisesRegex(ValidationError, "hash mismatch"):
            evaluate_write_authorization(binding, repo)

    def test_legacy_task_without_formal_scope_preserves_compatibility(self) -> None:
        repo, base = self.make_repo()
        legacy = {"id": "TASK-LEGACY", "title": "Legacy", "path": "TASK.md", "depends_on": []}
        binding = bind_write_authorization(legacy, base)
        self.assertEqual(binding["mode"], "legacy-unbounded")
        (repo / "docs/readme.md").write_text("legacy change\n", encoding="utf-8")
        result = evaluate_write_authorization(binding, repo)
        self.assertTrue(result["passed"], result)

    def make_cli_fixture(self, scenario: str) -> tuple[Path, Path]:
        repo, _ = self.make_repo()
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
scenario = pathlib.Path('plan.md').read_text()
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
if role == 'coding-agent':
    if 'Scenario: protected' in scenario:
        pathlib.Path('tests/acceptance.py').write_text(
            "from pathlib import Path\\n"
            "import sys\\n"
            "sys.path.insert(0, str(Path(__file__).resolve().parents[1]))\\n"
            "from src.intervals import merge_interval\\n"
            "try:\\n"
            "    merge_interval(False, 0)\\n"
            "except (TypeError, ValueError):\\n"
            "    pass\\n"
            "else:\\n"
            "    raise AssertionError('expected invalid interval')\\n"
        )
        result['changed_files'] = ['tests/acceptance.py']
    else:
        pathlib.Path('src/intervals.py').write_text(
            "def merge_interval(start, end):\\n"
            "    if isinstance(start, bool) or isinstance(end, bool):\\n"
            "        raise TypeError('boolean endpoints are invalid')\\n"
            "    if start >= end:\\n"
            "        raise ValueError('invalid interval')\\n"
            "    return (start, end)\\n"
        )
        pathlib.Path('tests/unit.py').write_text(
            "from pathlib import Path\\n"
            "import sys\\n"
            "sys.path.insert(0, str(Path(__file__).resolve().parents[1]))\\n"
            "from src.intervals import merge_interval\\n"
            "try:\\n"
            "    merge_interval(True, 5)\\n"
            "except TypeError:\\n"
            "    pass\\n"
            "else:\\n"
            "    raise AssertionError('boolean endpoint accepted')\\n"
        )
        result['changed_files'] = ['src/intervals.py', 'tests/unit.py']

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
        (repo / "src/intervals.py").write_text(
            "def merge_interval(start, end):\n"
            "    if start >= end:\n"
            "        raise ValueError('invalid interval')\n"
            "    return (start, end)\n",
            encoding="utf-8",
        )
        (repo / "tests/acceptance.py").write_text(
            "from pathlib import Path\n"
            "import sys\n"
            "sys.path.insert(0, str(Path(__file__).resolve().parents[1]))\n"
            "from src.intervals import merge_interval\n"
            "try:\n"
            "    merge_interval(True, 5)\n"
            "except (TypeError, ValueError):\n"
            "    pass\n"
            "else:\n"
            "    raise AssertionError('boolean endpoint accepted')\n",
            encoding="utf-8",
        )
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
            "providers": {
                "codex": {"command": str(fake), "enabled": True},
                "opencode": {"enabled": False},
            },
            "retry": {"provider_wait_seconds": 0, "transient_attempts_per_provider": 1},
            "timeouts": {
                "coding_seconds": 5,
                "completion_verification_seconds": 5,
                "review_seconds": 5,
                "fix_seconds": 5,
                "process_termination_grace_seconds": 1,
                "test_seconds": 5,
            },
            "loops": {
                "max_no_progress_cycles": 1,
                "max_malformed_result_cycles": 2,
                "max_review_fix_cycles": 1,
            },
            "protocol": {},
            "validation": {"commands": [[sys.executable, "-B", "tests/acceptance.py"]]},
        }
        config_dir = repo / ".project-orchestrator"
        config_dir.mkdir()
        (config_dir / "config.json").write_text(json.dumps(config), encoding="utf-8")
        protected = ["tests/acceptance.py"]
        authorization = {
            "version": 1,
            "allowed_paths": ["src/", "tests/"],
            "protected_validation_paths": protected,
        }
        plan = repo / "plan.md"
        plan.write_text(
            f"Scenario: {scenario}\n\n"
            "<!-- coferlandia-write-authorization:v1 -->\n"
            "```json\n"
            + json.dumps(authorization)
            + "\n```\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "-C", str(repo), "add", "."], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "fixture config"], check=True, capture_output=True)
        return repo, plan

    def test_original_authorized_acceptance_rejects_boolean_endpoint_bug(self) -> None:
        repo, _ = self.make_cli_fixture("protected")
        result = subprocess.run(
            [sys.executable, "-B", "tests/acceptance.py"],
            cwd=repo,
            text=True,
            capture_output=True,
        )
        self.assertNotEqual(result.returncode, 0)

    def test_controller_transition_blocks_passing_validation_based_on_weakened_protected_test(self) -> None:
        repo, plan = self.make_cli_fixture("protected")
        result = run_cli(repo, "run", "--spec", str(plan), "--run-id", "protected-probe", "--json")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        state = json.loads(result.stdout)["result"]
        self.assertNotEqual(state["state"], "EPIC_READY_FOR_INTEGRATION")
        self.assertEqual(state["test_evidence"]["checks"][0]["returncode"], 0)
        self.assertEqual(state["test_evidence"]["authorization"]["status"], "BLOCKED")
        self.assertEqual(
            state["test_evidence"]["authorization"]["violations"][0]["reason"],
            "PROTECTED_VALIDATION_ARTIFACT",
        )

    def test_controller_transition_allows_explicit_authorized_tdd(self) -> None:
        repo, plan = self.make_cli_fixture("authorized-tdd")
        result = run_cli(repo, "run", "--spec", str(plan), "--run-id", "authorized-tdd", "--json")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        state = json.loads(result.stdout)["result"]
        self.assertEqual(state["state"], "EPIC_READY_FOR_INTEGRATION", result.stdout)
        self.assertEqual(state["test_evidence"]["authorization"]["status"], "AUTHORIZED")



if __name__ == "__main__":
    unittest.main()
