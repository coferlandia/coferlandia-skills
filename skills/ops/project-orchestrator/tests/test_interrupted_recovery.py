"""Interrupted execution recovery regressions for #150."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))


class InterruptedRecoveryTests(unittest.TestCase):
    def make_repo(self) -> tuple[Path, str]:
        repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
        (repo / "status.py").write_text("def render_status(value):\n    raise NotImplementedError\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "status.py"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "initial"], check=True, capture_output=True)
        base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        return repo, base

    def manifest(self) -> dict:
        return {
            "schema_version": 2,
            "execution_mode": "task-execution",
            "source": {"kind": "local"},
            "epic": {"id": "E", "title": "Interrupted recovery fixture"},
            "tasks": [
                {
                    "id": "TASK-1",
                    "title": "Recover interrupted work",
                    "status": "in_progress",
                    "depends_on": [],
                }
            ],
            "execution_order": ["TASK-1"],
        }

    def config(self) -> dict:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG

        value = json.loads(json.dumps(DEFAULT_CONFIG))
        value["validation"]["commands"] = []
        value["validation"]["not_applicable_reason"] = "fixture validated by recovery tests"
        return value

    def store(self, repo: Path, base: str, *, state_name: str):
        from project_orchestrator_cli.engine import _execution_control_for_manifest
        from project_orchestrator_cli.git_service import GitService
        from project_orchestrator_cli.state import RunStore

        manifest = self.manifest()
        store = RunStore(GitService(repo).common_dir(), "recover-run")
        store.create(
            {
                "run_id": "recover-run",
                "state": state_name,
                "repository": str(repo),
                "base_branch": "main",
                "base_commit": base,
                "manifest": manifest,
                "current_task_id": "TASK-1",
                "resources": {
                    "implementation_worktree": str(repo),
                    "epic_branch": "main",
                    "epic_base_commit": base,
                },
                "retry": {},
                "cleanup_ownership": [],
                "task_reviews": {},
                "holistic_reviews": [],
                "provider_attempts": [],
                "sessions": {},
                "final_reviewed_sha": None,
                "execution_control": _execution_control_for_manifest(self.config(), manifest),
            }
        )
        return store

    def reserve_interrupted(self, store, *, role: str, resume_state: str):
        return store.reserve_provider_attempt(
            work_item_id="TASK-1" if role != "code-reviewer" else "TASK-1",
            role=role,
            provider="fake",
            model="fake-model",
            resume_state=resume_state,
            timeout_seconds=30,
        )

    def test_process_runner_keyboard_interrupt_terminates_child_and_removes_pid_marker(self) -> None:
        from project_orchestrator_cli.providers import ProcessRequest, ProcessRunner

        class InterruptingProcess:
            pid = 424242
            returncode = None

            def communicate(self, *_args, **_kwargs):
                raise KeyboardInterrupt()

        pid_root = Path(tempfile.mkdtemp())
        pid_path = pid_root / "process.pid"
        process = InterruptingProcess()
        runner = ProcessRunner(popen=lambda *_args, **_kwargs: process)

        with patch.object(runner, "_terminate") as terminate:
            with self.assertRaises(KeyboardInterrupt):
                runner.execute(
                    ProcessRequest(
                        command=["fake"],
                        cwd=pid_root,
                        stdin="fixture",
                        timeout=30,
                        termination_grace=1,
                        pid_path=pid_path,
                    )
                )

        terminate.assert_called_once_with(process, 1)
        self.assertFalse(pid_path.exists())

    def test_process_runner_interrupt_during_pid_marker_write_terminates_child(self) -> None:
        from project_orchestrator_cli.providers import ProcessRequest, ProcessRunner

        class StartedProcess:
            pid = 424243
            returncode = None

            def communicate(self, *_args, **_kwargs):
                raise AssertionError("communicate must not run after pid-marker interruption")

        pid_root = Path(tempfile.mkdtemp())
        pid_path = pid_root / "process.pid"
        process = StartedProcess()
        runner = ProcessRunner(popen=lambda *_args, **_kwargs: process)

        with patch.object(Path, "write_text", side_effect=KeyboardInterrupt):
            with patch.object(runner, "_terminate") as terminate:
                with self.assertRaises(KeyboardInterrupt):
                    runner.execute(
                        ProcessRequest(
                            command=["fake"],
                            cwd=pid_root,
                            stdin="fixture",
                            timeout=30,
                            termination_grace=1,
                            pid_path=pid_path,
                        )
                    )

        terminate.assert_called_once_with(process, 1)
        self.assertFalse(pid_path.exists())

    def test_reconcile_interrupted_attempt_is_idempotent_and_never_refunds_budget(self) -> None:
        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="COMPLETION_VERIFYING")
        attempt = self.reserve_interrupted(
            store,
            role="completion-verifier",
            resume_state="COMPLETION_VERIFYING",
        )
        before = store.load()["execution_control"]["budgets"]["provider_attempts"]["used"]

        first = store.reconcile_interrupted_provider_attempt(attempt["operation_id"])
        second = store.reconcile_interrupted_provider_attempt(attempt["operation_id"])

        record = first["provider_attempts"][0]
        self.assertEqual(record["status"], "INTERRUPTED")
        self.assertEqual(record["classification"], "INTERRUPTED")
        self.assertIsNone(record["elapsed_seconds"])
        self.assertEqual(
            first["execution_control"]["budgets"]["provider_attempts"]["used"],
            before,
        )
        self.assertIsNone(first["execution_control"]["active_operation"])
        self.assertEqual(
            second["execution_control"]["budgets"]["provider_attempts"]["used"],
            before,
        )
        self.assertEqual(
            len([e for e in second["events"] if e.get("type") == "OPERATION_INTERRUPTED"]),
            1,
        )

    def test_recovery_preflight_refuses_to_duplicate_operation_with_pid_marker(self) -> None:
        from project_orchestrator_cli.engine import _recover_interrupted_provider_operation

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="COMPLETION_VERIFYING")
        attempt = self.reserve_interrupted(
            store,
            role="completion-verifier",
            resume_state="COMPLETION_VERIFYING",
        )
        attempt_dir = (
            store.root
            / "work-items"
            / "TASK-1"
            / "attempts"
            / f"completion-verifier-{attempt['attempt']:03d}"
        )
        attempt_dir.mkdir(parents=True, exist_ok=True)
        (attempt_dir / "process.pid").write_text("424242", encoding="utf-8")

        recovered = _recover_interrupted_provider_operation(store, store.load())

        self.assertEqual(recovered["state"], "COMPLETION_VERIFYING")
        self.assertIsNotNone(recovered["execution_control"]["active_operation"])
        self.assertEqual(
            recovered["recovery_blocker"]["reason_code"],
            "ACTIVE_PROVIDER_PROCESS_UNCERTAIN",
        )
        self.assertEqual(recovered["recovery_blocker"]["pid"], 424242)

    def test_managed_worktree_recovery_accepts_only_exact_existing_identity(self) -> None:
        from project_orchestrator_cli.contracts import UnsafeOperation
        from project_orchestrator_cli.engine import _ensure_branch_worktree, _ensure_review_worktree
        from project_orchestrator_cli.git_service import GitService

        repo, base = self.make_repo()
        git = GitService(repo)
        branch = "orchestrator/recover-run"
        implementation = repo.parent / f"{repo.name}-implementation"
        review = repo.parent / f"{repo.name}-review"

        _ensure_branch_worktree(git, implementation, branch, base)
        self.assertEqual(_ensure_branch_worktree(git, implementation, branch, base), implementation)
        self.assertEqual(git.current_branch(implementation), branch)

        (implementation / ".agent" / "work-items").mkdir(parents=True, exist_ok=True)
        (implementation / ".agent" / "work-items" / "EPIC.md").write_text(
            "operational projection\n",
            encoding="utf-8",
        )
        self.assertEqual(_ensure_branch_worktree(git, implementation, branch, base), implementation)

        import hashlib

        projected = implementation / "contract.md"
        projected.write_text("persisted contract\n", encoding="utf-8")
        projection_hashes = {
            "contract.md": hashlib.sha256(projected.read_bytes()).hexdigest(),
        }
        self.assertEqual(
            _ensure_branch_worktree(
                git,
                implementation,
                branch,
                base,
                projection_hashes,
            ),
            implementation,
        )
        projected.write_text("externally changed contract\n", encoding="utf-8")
        with self.assertRaises(UnsafeOperation):
            _ensure_branch_worktree(
                git,
                implementation,
                branch,
                base,
                projection_hashes,
            )
        projected.unlink()

        (implementation / "unexpected.txt").write_text("unrelated product drift\n", encoding="utf-8")
        with self.assertRaises(UnsafeOperation):
            _ensure_branch_worktree(git, implementation, branch, base)
        (implementation / "unexpected.txt").unlink()

        (implementation / "advanced.txt").write_text("unexpected\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(implementation), "add", "advanced.txt"], check=True)
        subprocess.run(
            ["git", "-C", str(implementation), "commit", "-m", "unexpected advance"],
            check=True,
            capture_output=True,
        )
        with self.assertRaises(UnsafeOperation):
            _ensure_branch_worktree(git, implementation, branch, base)

        _ensure_review_worktree(git, review, base)
        self.assertEqual(_ensure_review_worktree(git, review, base), review)
        self.assertEqual(git.current_branch(review), "")
        self.assertEqual(git.head("HEAD", cwd=review), base)

        subprocess.run(
            ["git", "-C", str(review), "checkout", "-B", "wrong-branch"],
            check=True,
            capture_output=True,
        )
        with self.assertRaises(UnsafeOperation):
            _ensure_review_worktree(git, review, base)

    def test_commit_recovery_recognizes_exact_already_created_commit_without_duplicate(self) -> None:
        from project_orchestrator_cli.engine import _commit_with_recovery
        from project_orchestrator_cli.git_service import GitService

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="CANDIDATE_PREPARING")
        git = GitService(repo)
        (repo / "status.py").write_text(
            "def render_status(value):\n    return f'status={value}'\n",
            encoding="utf-8",
        )
        state = store.load()
        message = "feat: recover interrupted commit"

        first = _commit_with_recovery(
            store,
            state,
            git,
            repo,
            message=message,
            operation_kind="candidate",
            include_work_items=False,
        )
        count_after_first = int(
            subprocess.check_output(["git", "-C", str(repo), "rev-list", "--count", "HEAD"], text=True)
        )
        second = _commit_with_recovery(
            store,
            store.load(),
            git,
            repo,
            message=message,
            operation_kind="candidate",
            include_work_items=False,
        )
        count_after_second = int(
            subprocess.check_output(["git", "-C", str(repo), "rev-list", "--count", "HEAD"], text=True)
        )

        self.assertNotEqual(first, base)
        self.assertEqual(second, first)
        self.assertEqual(count_after_second, count_after_first)

    def test_commit_recovery_rejects_unrelated_head_advance(self) -> None:
        from project_orchestrator_cli.contracts import UnsafeOperation
        from project_orchestrator_cli.engine import _commit_with_recovery
        from project_orchestrator_cli.git_service import GitService
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="CANDIDATE_PREPARING")
        git = GitService(repo)
        state = store.load()
        state["commit_recovery"] = {
            "operation_kind": "candidate",
            "pre_head": base,
            "message": "expected commit",
            "include_work_items": False,
        }
        atomic_json(store.state_file, state)

        (repo / "unrelated.txt").write_text("other\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "unrelated.txt"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-m", "unrelated commit"],
            check=True,
            capture_output=True,
        )

        with self.assertRaises(UnsafeOperation):
            _commit_with_recovery(
                store,
                store.load(),
                git,
                repo,
                message="expected commit",
                operation_kind="candidate",
                include_work_items=False,
            )

    def test_interrupted_completion_verification_resumes_without_recoding(self) -> None:
        from project_orchestrator_cli.engine import execute_run

        repo, base = self.make_repo()
        (repo / "status.py").write_text(
            "def render_status(value):\n    return f'status={value}'\n",
            encoding="utf-8",
        )
        store = self.store(repo, base, state_name="COMPLETION_VERIFYING")
        interrupted_attempt = self.reserve_interrupted(
            store,
            role="completion-verifier",
            resume_state="COMPLETION_VERIFYING",
        )
        state = store.load()
        state["sessions"]["completion-verifier"] = "interrupted-session"
        from project_orchestrator_cli.state import atomic_json
        atomic_json(store.state_file, state)

        roles: list[str] = []

        def fake_invoke(_store, _state, _config, _work_item, role, *_args, **_kwargs):
            roles.append(role)
            if role == "completion-verifier":
                self.assertNotIn("completion-verifier", _state.get("sessions", {}))
                prompt = _args[1]
                self.assertIn(
                    "Controller execution evidence (authoritative, read-only): ",
                    prompt,
                )
                self.assertIn(interrupted_attempt["operation_id"], prompt)
                self.assertIn('"same_persisted_run": true', prompt)
                return {
                    "role": role,
                    "status": "completed",
                    "requirement_completion": [],
                    "remaining_work": [],
                    "blockers": [],
                    "scope_deviations": [],
                    "tests": [],
                    "external_skill_recommendations": [],
                }
            if role == "code-reviewer":
                return {
                    "role": role,
                    "status": "approved",
                    "findings": [],
                    "scope_deviations": [],
                    "external_skill_recommendations": [],
                }
            raise AssertionError(f"unexpected role after completion interruption: {role}")

        with patch("project_orchestrator_cli.engine._invoke", side_effect=fake_invoke):
            result = execute_run(repo, "recover-run", self.config())

        self.assertEqual(result["state"], "EPIC_READY_FOR_INTEGRATION")
        self.assertNotIn("coding-agent", roles)
        self.assertEqual(roles[0], "completion-verifier")
        interrupted = result["provider_attempts"][0]
        self.assertEqual(interrupted["status"], "INTERRUPTED")
        self.assertEqual(
            result["execution_control"]["budgets"]["provider_attempts"]["used"],
            1,
        )

    def test_interrupted_task_fix_resumes_fix_without_reconsuming_review_cycle_budget(self) -> None:
        from project_orchestrator_cli.engine import execute_run
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        (repo / "status.py").write_text(
            "def render_status(value):\n    return f'status={value}'\n",
            encoding="utf-8",
        )
        store = self.store(repo, base, state_name="FIXING")
        state = store.load()
        state["task_reviews"] = {
            "TASK-1": [
                {
                    "status": "changes_requested",
                    "findings": [{"severity": "important", "reason": "fixture"}],
                }
            ]
        }
        state["execution_control"]["budgets"]["review_fix_cycles"]["used"] = 1
        atomic_json(store.state_file, state)
        self.reserve_interrupted(store, role="fix-agent", resume_state="FIXING")

        roles: list[str] = []

        def fake_invoke(_store, _state, _config, _work_item, role, *_args, **_kwargs):
            roles.append(role)
            if role == "fix-agent":
                return {
                    "role": role,
                    "status": "completed",
                    "changed_files": ["status.py"],
                    "tests": [],
                    "blockers": [],
                    "scope_deviations": [],
                    "external_skill_recommendations": [],
                }
            if role == "code-reviewer":
                return {
                    "role": role,
                    "status": "approved",
                    "findings": [],
                    "scope_deviations": [],
                    "external_skill_recommendations": [],
                }
            raise AssertionError(f"unexpected role after fix interruption: {role}")

        with patch("project_orchestrator_cli.engine._invoke", side_effect=fake_invoke):
            result = execute_run(repo, "recover-run", self.config())

        self.assertEqual(result["state"], "EPIC_READY_FOR_INTEGRATION")
        self.assertEqual(roles[0], "fix-agent")
        self.assertNotIn("coding-agent", roles)
        self.assertEqual(
            result["execution_control"]["budgets"]["review_fix_cycles"]["used"],
            1,
        )


    def test_provider_recovery_preserves_each_interrupted_semantic_state(self) -> None:
        from project_orchestrator_cli.engine import _recover_interrupted_provider_operation
        from project_orchestrator_cli.state import atomic_json

        cases = [
            ("CODING_RUNNING", "coding-agent"),
            ("COMPLETION_VERIFYING", "completion-verifier"),
            ("REVIEW_RUNNING", "code-reviewer"),
            ("FIXING", "fix-agent"),
            ("HOLISTIC_REVIEW_RUNNING", "code-reviewer"),
            ("HOLISTIC_FIXING", "fix-agent"),
        ]
        for state_name, role in cases:
            with self.subTest(state=state_name, role=role):
                repo, base = self.make_repo()
                store = self.store(repo, base, state_name=state_name)
                attempt = self.reserve_interrupted(
                    store,
                    role=role,
                    resume_state=state_name,
                )
                state = store.load()
                state.setdefault("sessions", {})[role] = "interrupted-session"
                atomic_json(store.state_file, state)

                recovered = _recover_interrupted_provider_operation(store, store.load())

                self.assertEqual(recovered["state"], state_name)
                self.assertEqual(recovered["provider_attempts"][0]["status"], "INTERRUPTED")
                self.assertIsNone(recovered["execution_control"]["active_operation"])
                self.assertNotIn(role, recovered.get("sessions", {}))
                self.assertEqual(
                    recovered["execution_control"]["budgets"]["provider_attempts"]["used"],
                    1,
                )
                self.assertEqual(
                    len(
                        [
                            event
                            for event in recovered["events"]
                            if event.get("type") == "OPERATION_INTERRUPTED"
                            and event.get("detail", {}).get("operation_id") == attempt["operation_id"]
                        ]
                    ),
                    1,
                )

    def test_coding_incomplete_recovery_does_not_double_apply_checkpoint_after_budget_wait(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _retry_coding
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="CODING_REPORTED")
        config = json.loads(json.dumps(DEFAULT_CONFIG))
        state = store.load()
        transition_budget = state["execution_control"]["budgets"]["state_transitions"]
        transition_budget["used"] = 0
        transition_budget["limit"] = 1
        atomic_json(store.state_file, state)
        detail = {
            "status": "incomplete",
            "role": "completion-verifier",
            "blockers": ["fixture remains incomplete"],
            "remaining_work": ["finish fixture"],
            "requirement_completion": [],
        }

        blocked = _retry_coding(store, store.load(), config, detail, repo)
        self.assertEqual(blocked["state"], "WAITING_FOR_BUDGET")
        history = list(blocked["coding_progress_checkpoints"])
        cycles = blocked["coding_no_progress_cycles"]

        resumed = store.extend_budget("state_transitions", 1, authority="test")

        self.assertEqual(resumed["state"], "CODING_RUNNING")
        self.assertEqual(resumed["coding_progress_checkpoints"], history)
        self.assertEqual(resumed["coding_no_progress_cycles"], cycles)

    def test_execute_candidate_commit_recovers_exact_existing_commit_without_duplicate(self) -> None:
        from project_orchestrator_cli.engine import _commit_with_recovery, execute_run
        from project_orchestrator_cli.git_service import GitService
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        git = GitService(repo)
        (repo / "status.py").write_text(
            "def render_status(value):\n    return f'status={value}'\n",
            encoding="utf-8",
        )
        store = self.store(repo, base, state_name="CANDIDATE_PREPARING")
        state = store.load()
        state["test_evidence"] = {
            "passed": True,
            "status": "NOT_APPLICABLE",
            "reason": "fixture validation",
            "diff_hash": git.diff_hash(base, repo),
            "checks": [],
        }
        atomic_json(store.state_file, state)
        message = "feat: Recover interrupted work"
        committed = _commit_with_recovery(
            store,
            store.load(),
            git,
            repo,
            message=message,
            operation_kind="candidate",
            include_work_items=True,
        )
        count_before_resume = int(
            subprocess.check_output(
                ["git", "-C", str(repo), "rev-list", "--count", "HEAD"],
                text=True,
            )
        )

        def fake_invoke(_store, _state, _config, _work_item, role, *_args, **_kwargs):
            self.assertEqual(role, "code-reviewer")
            return {
                "role": role,
                "status": "approved",
                "findings": [],
                "scope_deviations": [],
                "external_skill_recommendations": [],
            }

        with patch("project_orchestrator_cli.engine._invoke", side_effect=fake_invoke):
            result = execute_run(repo, "recover-run", self.config())

        count_after_resume = int(
            subprocess.check_output(
                ["git", "-C", str(repo), "rev-list", "--count", "HEAD"],
                text=True,
            )
        )
        self.assertEqual(result["state"], "EPIC_READY_FOR_INTEGRATION")
        self.assertEqual(result["candidate_commit"], committed)
        self.assertEqual(count_after_resume, count_before_resume)

    def test_existing_task_review_worktree_is_reconciled_in_real_execution(self) -> None:
        from project_orchestrator_cli.engine import _ensure_review_worktree, _review_worktree_path, execute_run
        from project_orchestrator_cli.git_service import GitService
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        git = GitService(repo)
        (repo / "status.py").write_text(
            "def render_status(value):\n    return f'status={value}'\n",
            encoding="utf-8",
        )
        subprocess.run(["git", "-C", str(repo), "add", "status.py"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-m", "candidate"],
            check=True,
            capture_output=True,
        )
        candidate = git.head("HEAD", cwd=repo)
        store = self.store(repo, base, state_name="REVIEW_WORKTREE_CREATING")
        state = store.load()
        state["candidate_commit"] = candidate
        state["test_evidence"] = {
            "passed": True,
            "status": "NOT_APPLICABLE",
            "reason": "fixture validation",
            "diff_hash": git.diff_hash(base, repo),
            "checks": [],
        }
        atomic_json(store.state_file, state)

        review = _review_worktree_path(repo, "task", 1, candidate)
        _ensure_review_worktree(git, review, candidate)
        self.assertTrue(review.exists())
        self.assertNotIn("review_worktree", store.load()["resources"])

        def fake_invoke(_store, _state, _config, _work_item, role, *_args, **_kwargs):
            self.assertEqual(role, "code-reviewer")
            return {
                "role": role,
                "status": "approved",
                "findings": [],
                "scope_deviations": [],
                "external_skill_recommendations": [],
            }

        with patch("project_orchestrator_cli.engine._invoke", side_effect=fake_invoke):
            result = execute_run(repo, "recover-run", self.config())

        self.assertEqual(result["state"], "EPIC_READY_FOR_INTEGRATION")
        self.assertFalse(review.exists())

    def test_interrupted_holistic_fix_resumes_without_reconsuming_review_cycle_budget(self) -> None:
        from project_orchestrator_cli.engine import execute_run
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        (repo / "status.py").write_text(
            "def render_status(value):\n    return f'status={value}'\n",
            encoding="utf-8",
        )
        store = self.store(repo, base, state_name="HOLISTIC_FIXING")
        state = store.load()
        state["holistic_reviews"] = [
            {
                "status": "changes_requested",
                "findings": [{"severity": "important", "reason": "fixture"}],
            }
        ]
        state["execution_control"]["budgets"]["review_fix_cycles"]["used"] = 1
        atomic_json(store.state_file, state)
        self.reserve_interrupted(store, role="fix-agent", resume_state="HOLISTIC_FIXING")

        roles: list[str] = []

        def fake_invoke(_store, _state, _config, _work_item, role, *_args, **_kwargs):
            roles.append(role)
            if role == "fix-agent":
                return {
                    "role": role,
                    "status": "completed",
                    "changed_files": ["status.py"],
                    "tests": [],
                    "blockers": [],
                    "scope_deviations": [],
                    "external_skill_recommendations": [],
                }
            if role == "code-reviewer":
                return {
                    "role": role,
                    "status": "approved",
                    "findings": [],
                    "scope_deviations": [],
                    "external_skill_recommendations": [],
                }
            raise AssertionError(f"unexpected role after holistic fix interruption: {role}")

        with patch("project_orchestrator_cli.engine._invoke", side_effect=fake_invoke):
            result = execute_run(repo, "recover-run", self.config())

        self.assertEqual(result["state"], "EPIC_READY_FOR_INTEGRATION")
        self.assertEqual(roles[0], "fix-agent")
        self.assertNotIn("coding-agent", roles)
        self.assertEqual(
            result["execution_control"]["budgets"]["review_fix_cycles"]["used"],
            1,
        )


    def test_execute_commit_recovery_conflict_fails_closed_in_durable_state(self) -> None:
        from project_orchestrator_cli.engine import execute_run
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="CANDIDATE_PREPARING")
        state = store.load()
        state["commit_recovery"] = {
            "operation_kind": "candidate",
            "pre_head": base,
            "message": "feat: Recover interrupted work",
            "include_work_items": False,
            "worktree": str(repo),
            "reconciled_sha": None,
        }
        atomic_json(store.state_file, state)

        (repo / "unrelated.txt").write_text("other\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "unrelated.txt"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-m", "unrelated commit"],
            check=True,
            capture_output=True,
        )

        result = execute_run(repo, "recover-run", self.config())

        self.assertEqual(result["state"], "BLOCKED_BY_GIT_STATE")
        self.assertIn(
            "candidate commit recovery failed",
            result["events"][-1].get("detail", {}).get("reason", ""),
        )


    def test_commit_recovery_resumes_after_staging_before_commit(self) -> None:
        from project_orchestrator_cli.engine import _commit_with_recovery
        from project_orchestrator_cli.git_service import GitService

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="CANDIDATE_PREPARING")
        git = GitService(repo)
        (repo / "status.py").write_text(
            "def render_status(value):\n    return f'status={value}'\n",
            encoding="utf-8",
        )
        message = "feat: staged recovery"

        with patch.object(git, "commit", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                _commit_with_recovery(
                    store,
                    store.load(),
                    git,
                    repo,
                    message=message,
                    operation_kind="candidate",
                    include_work_items=False,
                )

        interrupted = store.load()
        self.assertEqual(interrupted["commit_recovery"]["selected_paths"], ["status.py"])
        self.assertEqual(
            git.run("diff", "--cached", "--name-only", "HEAD", cwd=repo),
            "status.py",
        )
        self.assertEqual(git.head("HEAD", cwd=repo), base)

        recovered = _commit_with_recovery(
            store,
            interrupted,
            git,
            repo,
            message=message,
            operation_kind="candidate",
            include_work_items=False,
        )

        self.assertNotEqual(recovered, base)
        self.assertTrue(git.clean(repo))
        self.assertEqual(
            int(subprocess.check_output(["git", "-C", str(repo), "rev-list", "--count", "HEAD"], text=True)),
            2,
        )

    def test_persisted_incomplete_coding_report_resumes_coding_decision_not_completion(self) -> None:
        from project_orchestrator_cli.engine import execute_run
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="CODING_REPORTED")
        state = store.load()
        state["events"].append(
            {
                "at": "2026-12-04T12:00:00+00:00",
                "from": "CODING_RUNNING",
                "to": "CODING_REPORTED",
                "detail": {
                    "role": "coding-agent",
                    "status": "incomplete",
                    "blockers": ["fixture remains incomplete"],
                    "remaining_work": ["finish fixture"],
                    "requirement_completion": [],
                },
            }
        )
        atomic_json(store.state_file, state)
        config = self.config()
        config["loops"]["max_no_progress_cycles"] = 0

        with patch(
            "project_orchestrator_cli.engine._invoke",
            side_effect=AssertionError("persisted incomplete report must be applied before another provider call"),
        ):
            result = execute_run(repo, "recover-run", config)

        self.assertEqual(result["state"], "BLOCKED_BY_NO_PROGRESS")
        self.assertEqual(len(result["coding_progress_checkpoints"]), 1)

    def test_fix_cycle_transition_budget_resume_does_not_reconsume_review_budget(self) -> None:
        from project_orchestrator_cli.engine import execute_run
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="FIXES_REQUIRED")
        state = store.load()
        state["task_reviews"] = {
            "TASK-1": [
                {
                    "status": "changes_requested",
                    "findings": [{"severity": "important", "reason": "fixture"}],
                }
            ]
        }
        state["execution_control"]["budgets"]["state_transitions"]["used"] = 0
        state["execution_control"]["budgets"]["state_transitions"]["limit"] = 0
        atomic_json(store.state_file, state)

        blocked = execute_run(repo, "recover-run", self.config())

        self.assertEqual(blocked["state"], "WAITING_FOR_BUDGET")
        self.assertEqual(
            blocked["execution_control"]["budgets"]["review_fix_cycles"]["used"],
            1,
        )
        self.assertEqual(
            blocked["execution_control"]["budget_blocker"]["detail"]["requested_target"],
            "FIXING",
        )

        resumed = store.extend_budget("state_transitions", 1, authority="test")

        self.assertEqual(resumed["state"], "FIXING")
        self.assertEqual(
            resumed["execution_control"]["budgets"]["review_fix_cycles"]["used"],
            1,
        )


    def test_commit_recovery_rejects_same_message_direct_child_with_different_tree(self) -> None:
        from project_orchestrator_cli.contracts import UnsafeOperation
        from project_orchestrator_cli.engine import _commit_with_recovery
        from project_orchestrator_cli.git_service import GitService

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="CANDIDATE_PREPARING")
        git = GitService(repo)
        (repo / "status.py").write_text(
            "def render_status(value):\n    return f'status={value}'\n",
            encoding="utf-8",
        )
        message = "feat: exact tree recovery"

        with patch.object(git, "commit", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                _commit_with_recovery(
                    store,
                    store.load(),
                    git,
                    repo,
                    message=message,
                    operation_kind="candidate",
                    include_work_items=False,
                )

        recovery = store.load()["commit_recovery"]
        self.assertTrue(recovery.get("expected_tree"))

        subprocess.run(["git", "-C", str(repo), "reset", "--hard", base], check=True, capture_output=True)
        (repo / "other.txt").write_text("different tree\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "other.txt"], check=True)
        subprocess.run(
            ["git", "-C", str(repo), "commit", "-m", message],
            check=True,
            capture_output=True,
        )

        with self.assertRaises(UnsafeOperation):
            _commit_with_recovery(
                store,
                store.load(),
                git,
                repo,
                message=message,
                operation_kind="candidate",
                include_work_items=False,
            )


    def test_interrupted_review_with_dirty_review_worktree_fails_closed(self) -> None:
        from project_orchestrator_cli.engine import _ensure_review_worktree, _review_worktree_path, execute_run
        from project_orchestrator_cli.git_service import GitService
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        git = GitService(repo)
        store = self.store(repo, base, state_name="REVIEW_RUNNING")
        state = store.load()
        state["candidate_commit"] = base
        review = _review_worktree_path(repo, "task", 1, base)
        _ensure_review_worktree(git, review, base)
        state["resources"]["review_worktree"] = str(review)
        atomic_json(store.state_file, state)
        (review / "dirty.txt").write_text("reviewer side effect\n", encoding="utf-8")

        with patch(
            "project_orchestrator_cli.engine._invoke",
            side_effect=AssertionError("dirty review worktree must fail before provider invocation"),
        ):
            result = execute_run(repo, "recover-run", self.config())

        self.assertEqual(result["state"], "BLOCKED_BY_GIT_STATE")
        self.assertIn(
            "task review worktree changed during recovery",
            result["events"][-1].get("detail", {}).get("reason", ""),
        )


    def test_contract_projection_source_change_is_rejected_before_recopy(self) -> None:
        from project_orchestrator_cli.contracts import UnsafeOperation
        from project_orchestrator_cli.engine import (
            _contract_projection_hashes,
            _copy_contracts_to_worktree,
        )

        repo, _ = self.make_repo()
        spec = repo / "contract.md"
        spec.write_text("approved contract\n", encoding="utf-8")
        manifest = self.manifest()
        manifest["epic"]["path"] = "contract.md"
        projection_hashes = _contract_projection_hashes(repo, manifest)
        self.assertIn("contract.md", projection_hashes)

        worktree = Path(tempfile.mkdtemp())
        _copy_contracts_to_worktree(repo, worktree, manifest, projection_hashes)
        self.assertEqual(
            (worktree / "contract.md").read_text(encoding="utf-8"),
            "approved contract\n",
        )

        spec.write_text("changed after persistence\n", encoding="utf-8")
        with self.assertRaises(UnsafeOperation):
            _copy_contracts_to_worktree(repo, worktree, manifest, projection_hashes)

    def test_prompt_omits_controller_execution_evidence_without_interruption(self) -> None:
        from project_orchestrator_cli.engine import _contract_prompt

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="COMPLETION_VERIFYING")
        state = store.load()
        task = state["manifest"]["tasks"][0]

        prompt = _contract_prompt(
            state,
            task,
            "completion-verifier",
            repo,
        )

        self.assertNotIn("Controller execution evidence", prompt)
        self.assertNotIn("execution evidence handling", prompt)
        self.assertNotIn("controller-owned facts", prompt)

    def test_unrelated_task_prompt_omits_interruption_evidence_and_guidance(self) -> None:
        from project_orchestrator_cli.engine import _contract_prompt

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="COMPLETION_VERIFYING")
        attempt = self.reserve_interrupted(
            store,
            role="completion-verifier",
            resume_state="COMPLETION_VERIFYING",
        )
        store.reconcile_interrupted_provider_attempt(attempt["operation_id"])
        state = store.load()
        unrelated = {
            "id": "TASK-2",
            "title": "Unrelated task",
            "status": "in_progress",
            "depends_on": [],
        }

        prompt = _contract_prompt(
            state,
            unrelated,
            "completion-verifier",
            repo,
        )

        self.assertNotIn("Controller execution evidence", prompt)
        self.assertNotIn("execution evidence handling", prompt)
        self.assertNotIn("controller-owned facts", prompt)
        self.assertNotIn(attempt["operation_id"], prompt)

    def test_recovered_interruption_is_projected_as_authoritative_same_run_evidence(self) -> None:
        from project_orchestrator_cli.engine import (
            _contract_prompt,
            _recover_interrupted_provider_operation,
        )

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="COMPLETION_VERIFYING")
        attempt = self.reserve_interrupted(
            store,
            role="completion-verifier",
            resume_state="COMPLETION_VERIFYING",
        )

        recovered = _recover_interrupted_provider_operation(store, store.load())
        task = recovered["manifest"]["tasks"][0]
        prompt = _contract_prompt(
            recovered,
            task,
            "completion-verifier",
            repo,
        )

        line = next(
            item
            for item in prompt.splitlines()
            if item.startswith("Controller execution evidence (authoritative, read-only): ")
        )
        evidence = json.loads(line.split(": ", 1)[1])

        self.assertEqual(evidence["schema_version"], 1)
        self.assertEqual(evidence["run_id"], "recover-run")
        self.assertEqual(evidence["current_state"], "COMPLETION_VERIFYING")
        self.assertEqual(evidence["current_work_item_id"], "TASK-1")
        self.assertIs(evidence["same_persisted_run"], True)
        self.assertEqual(len(evidence["interrupted_provider_attempts"]), 1)
        projected = evidence["interrupted_provider_attempts"][0]
        self.assertEqual(projected["operation_id"], attempt["operation_id"])
        self.assertEqual(projected["work_item_id"], "TASK-1")
        self.assertEqual(projected["role"], "completion-verifier")
        self.assertEqual(projected["status"], "INTERRUPTED")
        self.assertEqual(projected["classification"], "INTERRUPTED")

    def test_interruption_evidence_is_available_to_all_semantic_roles(self) -> None:
        from project_orchestrator_cli.engine import (
            _contract_prompt,
            _recover_interrupted_provider_operation,
        )

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="COMPLETION_VERIFYING")
        attempt = self.reserve_interrupted(
            store,
            role="completion-verifier",
            resume_state="COMPLETION_VERIFYING",
        )
        recovered = _recover_interrupted_provider_operation(store, store.load())
        task = recovered["manifest"]["tasks"][0]

        for role in ("coding-agent", "completion-verifier", "code-reviewer", "fix-agent"):
            with self.subTest(role=role):
                prompt = _contract_prompt(recovered, task, role, repo)
                self.assertIn(
                    "Controller execution evidence (authoritative, read-only): ",
                    prompt,
                )
                self.assertIn("Controller execution evidence handling:", prompt)
                self.assertIn("controller-owned facts", prompt)
                self.assertIn(attempt["operation_id"], prompt)

    def test_execution_evidence_is_task_scoped_and_holistic_can_see_all_tasks(self) -> None:
        from project_orchestrator_cli.engine import _controller_execution_evidence

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="COMPLETION_VERIFYING")
        first = store.reserve_provider_attempt(
            work_item_id="TASK-1",
            role="completion-verifier",
            provider="fake",
            model="fake-model",
            resume_state="COMPLETION_VERIFYING",
            timeout_seconds=30,
        )
        store.reconcile_interrupted_provider_attempt(first["operation_id"])
        second = store.reserve_provider_attempt(
            work_item_id="TASK-2",
            role="coding-agent",
            provider="fake",
            model="fake-model",
            resume_state="CODING_RUNNING",
            timeout_seconds=30,
        )
        store.reconcile_interrupted_provider_attempt(second["operation_id"])

        state = store.load()
        task_evidence = _controller_execution_evidence(
            state,
            "TASK-1",
        )
        holistic_evidence = _controller_execution_evidence(
            state,
            "EPIC-REVIEW",
            holistic=True,
        )

        self.assertIsNotNone(task_evidence)
        self.assertEqual(
            [item["operation_id"] for item in task_evidence["interrupted_provider_attempts"]],
            [first["operation_id"]],
        )
        self.assertIsNotNone(holistic_evidence)
        self.assertEqual(
            [item["operation_id"] for item in holistic_evidence["interrupted_provider_attempts"]],
            [first["operation_id"], second["operation_id"]],
        )

    def test_started_or_uncertain_operation_is_not_projected_as_interrupted_evidence(self) -> None:
        from project_orchestrator_cli.engine import _controller_execution_evidence

        repo, base = self.make_repo()
        store = self.store(repo, base, state_name="COMPLETION_VERIFYING")
        attempt = self.reserve_interrupted(
            store,
            role="completion-verifier",
            resume_state="COMPLETION_VERIFYING",
        )

        evidence = _controller_execution_evidence(
            store.load(),
            "TASK-1",
        )

        self.assertIsNone(evidence)
        self.assertEqual(store.load()["provider_attempts"][0]["status"], "STARTED")
        self.assertEqual(
            store.load()["execution_control"]["active_operation"]["operation_id"],
            attempt["operation_id"],
        )


if __name__ == "__main__":
    unittest.main()
