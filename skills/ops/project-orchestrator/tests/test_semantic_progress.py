"""Semantic/objective no-progress regressions for #146."""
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


class SemanticProgressTests(unittest.TestCase):
    def make_repo(self) -> tuple[Path, str]:
        repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
        (repo / "README.md").write_text("fixture\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "initial"], check=True, capture_output=True)
        base = subprocess.check_output(["git", "-C", str(repo), "rev-parse", "HEAD"], text=True).strip()
        return repo, base

    def make_store(self, repo: Path, base: str, *, state_name: str = "CODING_REPORTED"):
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _execution_control_for_manifest
        from project_orchestrator_cli.state import RunStore

        manifest = {
            "schema_version": 2,
            "execution_mode": "task-execution",
            "source": {"kind": "local"},
            "epic": {"id": "E"},
            "tasks": [{"id": "TASK-1", "status": "in_progress", "depends_on": []}],
            "execution_order": ["TASK-1"],
        }
        store = RunStore(repo / ".git", "semantic-progress")
        store.create(
            {
                "run_id": "semantic-progress",
                "state": state_name,
                "repository": str(repo),
                "base_branch": "main",
                "base_commit": base,
                "manifest": manifest,
                "current_task_id": "TASK-1",
                "resources": {
                    "implementation_worktree": str(repo),
                    "epic_base_commit": base,
                },
                "retry": {},
                "cleanup_ownership": [],
                "task_reviews": {},
                "holistic_reviews": [],
                "provider_attempts": [],
                "sessions": {},
                "final_reviewed_sha": None,
                "execution_control": _execution_control_for_manifest(DEFAULT_CONFIG, manifest),
            }
        )
        return store

    def test_checkpoint_ignores_free_form_paraphrase_and_producer_claims(self) -> None:
        from project_orchestrator_cli.engine import _coding_progress_checkpoint

        repo, base = self.make_repo()
        state = {
            "current_task_id": "TASK-1",
            "resources": {"epic_base_commit": base},
        }
        first = _coding_progress_checkpoint(
            state,
            repo,
            {
                "status": "incomplete",
                "remaining_work": ["Generate the required artifact"],
                "changed_files": ["claimed-a.txt"],
                "tests": [{"summary": "not run"}],
                "blockers": ["coferlandia-missing-generator is unavailable"],
            },
        )
        second = _coding_progress_checkpoint(
            state,
            repo,
            {
                "status": "blocked",
                "remaining_work": ["Still need to create output"],
                "changed_files": ["claimed-b.txt"],
                "tests": [{"summary": "cannot execute yet"}],
                "blockers": ["Required generator cannot currently be used"],
            },
        )
        self.assertEqual(first, second)

    def test_checkpoint_changes_only_for_actual_worktree_or_stable_evidence_change(self) -> None:
        from project_orchestrator_cli.engine import _coding_progress_checkpoint

        repo, base = self.make_repo()
        state = {
            "current_task_id": "TASK-1",
            "resources": {"epic_base_commit": base},
        }
        initial = _coding_progress_checkpoint(state, repo, {})
        (repo / "README.md").write_text("fixture\nreal change\n", encoding="utf-8")
        changed = _coding_progress_checkpoint(state, repo, {})
        self.assertNotEqual(initial["hash"], changed["hash"])

        evidence_a = _coding_progress_checkpoint(
            state,
            repo,
            {
                "test_evidence": {
                    "status": "FAILED",
                    "checks": [
                        {
                            "command": ["python", "verify.py"],
                            "returncode": 1,
                            "failure": "NONZERO_EXIT",
                            "stdout": "wording one",
                        }
                    ],
                }
            },
        )
        evidence_same = _coding_progress_checkpoint(
            state,
            repo,
            {
                "test_evidence": {
                    "status": "FAILED",
                    "checks": [
                        {
                            "command": ["python", "verify.py"],
                            "returncode": 1,
                            "failure": "NONZERO_EXIT",
                            "stdout": "different diagnostic prose",
                        }
                    ],
                }
            },
        )
        evidence_b = _coding_progress_checkpoint(
            state,
            repo,
            {
                "test_evidence": {
                    "status": "FAILED",
                    "checks": [
                        {
                            "command": ["python", "verify.py"],
                            "returncode": 2,
                            "failure": "NONZERO_EXIT",
                        }
                    ],
                }
            },
        )
        self.assertEqual(evidence_a, evidence_same)
        self.assertNotEqual(evidence_a["hash"], evidence_b["hash"])

    def test_checkpoint_uses_stable_requirement_dispositions_not_reason_prose(self) -> None:
        from project_orchestrator_cli.engine import _coding_progress_checkpoint

        repo, base = self.make_repo()
        state = {
            "current_task_id": "TASK-1",
            "resources": {"epic_base_commit": base},
        }
        blocked_a = _coding_progress_checkpoint(
            state,
            repo,
            {
                "requirement_completion": [
                    {"criterion": "REQ-1", "status": "incomplete", "reason": "first wording"}
                ]
            },
        )
        blocked_b = _coding_progress_checkpoint(
            state,
            repo,
            {
                "requirement_completion": [
                    {"criterion": "REQ-1", "status": "incomplete", "reason": "second wording"}
                ]
            },
        )
        improved = _coding_progress_checkpoint(
            state,
            repo,
            {
                "requirement_completion": [
                    {"criterion": "REQ-1", "status": "satisfied", "reason": "done"}
                ]
            },
        )
        self.assertEqual(blocked_a, blocked_b)
        self.assertNotEqual(blocked_a["hash"], improved["hash"])

    def test_paraphrases_and_alternating_seen_checkpoints_cannot_reset_forever(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _retry_coding

        repo, base = self.make_repo()
        store = self.make_store(repo, base)
        config = json.loads(json.dumps(DEFAULT_CONFIG))
        config["loops"]["max_no_progress_cycles"] = 3

        details = [
            {"blockers": ["wording A"], "requirement_completion": [{"criterion": "REQ-1", "status": "incomplete"}]},
            {"blockers": ["wording B"], "requirement_completion": [{"criterion": "REQ-1", "status": "blocked"}]},
            {"blockers": ["wording C"], "requirement_completion": [{"criterion": "REQ-1", "status": "incomplete"}]},
            {"blockers": ["wording D"], "requirement_completion": [{"criterion": "REQ-1", "status": "blocked"}]},
            {"blockers": ["wording E"], "requirement_completion": [{"criterion": "REQ-1", "status": "incomplete"}]},
        ]
        state = store.load()
        for index, detail in enumerate(details):
            state = _retry_coding(store, state, config, detail, repo)
            if state["state"] == "BLOCKED_BY_NO_PROGRESS":
                break
            self.assertEqual(state["state"], "CODING_RUNNING")
            state = store.transition("CODING_REPORTED", {"round": index})

        self.assertEqual(state["state"], "BLOCKED_BY_NO_PROGRESS")
        self.assertLessEqual(len(state["coding_progress_checkpoints"]), len(details))

    def test_stale_dependency_history_does_not_force_a_new_wait(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _retry_coding
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        store = self.make_store(repo, base)
        state = store.load()
        state["required_dependency_observations"] = {
            "TASK-1": {
                "role": "coding-agent",
                "dependencies": [
                    {
                        "provider_id": "coferlandia",
                        "skill_id": "previously-missing",
                    }
                ],
            }
        }
        atomic_json(store.state_file, state)

        state = _retry_coding(
            store,
            store.load(),
            json.loads(json.dumps(DEFAULT_CONFIG)),
            {"status": "incomplete", "blockers": ["current blocker has no structured dependency"]},
            repo,
        )

        self.assertEqual(state["state"], "CODING_RUNNING")
        self.assertNotIn("dependency_wait", state)

    def test_completion_verifier_dependency_wait_resumes_verification(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _retry_coding

        repo, base = self.make_repo()
        store = self.make_store(repo, base, state_name="COMPLETION_VERIFYING")
        detail = {
            "role": "completion-verifier",
            "status": "incomplete",
            "remaining_work": ["verify generated artifact"],
            "external_skill_recommendations": [
                {
                    "provider_id": "coferlandia",
                    "skill_id": "coferlandia-missing-generator",
                    "level": "required",
                    "reason": "verification requires generated output",
                }
            ],
        }

        state = _retry_coding(
            store,
            store.load(),
            json.loads(json.dumps(DEFAULT_CONFIG)),
            detail,
            repo,
        )

        self.assertEqual(state["state"], "WAITING_FOR_DEPENDENCY")
        self.assertEqual(state["dependency_wait"]["resume_state"], "COMPLETION_VERIFYING")

    def test_controller_dependency_identity_is_not_persisted_in_agent_result(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _invoke

        repo, base = self.make_repo()
        store = self.make_store(repo, base, state_name="COMPLETION_VERIFYING")
        state = store.load()
        state["requested_provider"] = "codex"

        class SuccessfulAdapter:
            def probe(self):
                return SimpleNamespace(available=True)

            def resolve_model(self, requested):
                return requested or "fake-model"

            def build_command(self, **_kwargs):
                return ["fake-provider"]

            def execute(self, _request):
                return SimpleNamespace(
                    returncode=0,
                    stdout="",
                    stderr="",
                    events=[
                        {
                            "result": {
                                "status": "incomplete",
                                "requirement_completion": [],
                                "remaining_work": ["generate required artifact"],
                                "blockers": ["dependency unavailable"],
                                "scope_deviations": [],
                                "tests": [],
                                "external_skill_recommendations": [
                                    {
                                        "provider_id": "coferlandia",
                                        "skill_id": "coferlandia-missing-generator",
                                        "level": "required",
                                        "reason": "required by task",
                                    }
                                ],
                            }
                        }
                    ],
                    session_id=None,
                    timed_out=False,
                    failure_class="SUCCESS",
                )

            def classify_failure(self, _execution):
                return "SUCCESS"

        with patch("project_orchestrator_cli.engine.provider", return_value=SuccessfulAdapter()):
            result = _invoke(
                store,
                state,
                json.loads(json.dumps(DEFAULT_CONFIG)),
                {"id": "TASK-1"},
                "completion-verifier",
                repo,
                "fixture prompt",
            )

        self.assertEqual(
            result["controller_required_dependencies"],
            [{"provider_id": "coferlandia", "skill_id": "coferlandia-missing-generator"}],
        )
        attempt = (
            store.root
            / "work-items"
            / "TASK-1"
            / "attempts"
            / "completion-verifier-001"
            / "agent-result.json"
        )
        persisted = json.loads(attempt.read_text(encoding="utf-8"))
        self.assertNotIn("controller_required_dependencies", persisted)

    def test_dependency_resume_preserves_wait_if_transition_budget_blocks(self) -> None:
        from project_orchestrator_cli.cli import _resume_dependency_wait
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        store = self.make_store(repo, base, state_name="WAITING_FOR_DEPENDENCY")
        state = store.load()
        state["dependency_wait"] = {
            "dependencies": [
                {
                    "provider_id": "coferlandia",
                    "skill_id": "coferlandia-missing-generator",
                }
            ],
            "remaining_work": ["verify artifact"],
            "resume_state": "COMPLETION_VERIFYING",
            "source_role": "completion-verifier",
            "work_item_id": "TASK-1",
        }
        state["execution_control"]["budgets"]["state_transitions"]["limit"] = 0
        atomic_json(store.state_file, state)

        blocked = _resume_dependency_wait(store, store.load())
        self.assertEqual(blocked["state"], "WAITING_FOR_BUDGET")
        self.assertIsNone(blocked["dependency_wait"])
        self.assertEqual(len(blocked["dependency_wait_history"]), 1)
        self.assertEqual(
            blocked["dependency_wait_history"][0]["resume_state"],
            "COMPLETION_VERIFYING",
        )
        blocker = blocked["execution_control"]["budget_blocker"]
        self.assertEqual(blocker["detail"]["requested_target"], "COMPLETION_VERIFYING")
        self.assertEqual(
            blocker["detail"]["requested_detail"]["dependencies"],
            [
                {
                    "provider_id": "coferlandia",
                    "skill_id": "coferlandia-missing-generator",
                }
            ],
        )

        resumed = store.extend_budget("state_transitions", 1, authority="test")

        self.assertEqual(resumed["state"], "COMPLETION_VERIFYING")
        self.assertIsNone(resumed["dependency_wait"])
        self.assertEqual(len(resumed["dependency_wait_history"]), 1)

    def test_dependency_incident_report_is_actionable_and_structured(self) -> None:
        from project_orchestrator_cli.engine import _write_reports
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        store = self.make_store(repo, base, state_name="WAITING_FOR_DEPENDENCY")
        state = store.load()
        state["dependency_wait"] = {
            "dependencies": [
                {
                    "provider_id": "coferlandia",
                    "skill_id": "coferlandia-missing-generator",
                }
            ],
            "remaining_work": ["generate artifact"],
            "resume_state": "CODING_RUNNING",
            "work_item_id": "TASK-1",
        }
        atomic_json(store.state_file, state)

        _write_reports(store, store.load())
        incident = (store.root / "INCIDENT.md").read_text(encoding="utf-8")

        self.assertIn("coferlandia-missing-generator", incident)
        self.assertIn(
            "resume semantic-progress after the external dependency changes",
            incident,
        )

    def test_required_structured_dependency_waits_without_parsing_blocker_text(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _retry_coding

        repo, base = self.make_repo()
        store = self.make_store(repo, base)
        config = json.loads(json.dumps(DEFAULT_CONFIG))
        detail = {
            "status": "incomplete",
            "remaining_work": ["Generate artifact after dependency is restored"],
            "blockers": ["arbitrary prose that controller must not parse"],
            "external_skill_recommendations": [
                {
                    "provider_id": "coferlandia",
                    "skill_id": "coferlandia-missing-generator",
                    "level": "required",
                    "reason": "required by task",
                }
            ],
        }

        state = _retry_coding(store, store.load(), config, detail, repo)

        self.assertEqual(state["state"], "WAITING_FOR_DEPENDENCY")
        wait = state["dependency_wait"]
        self.assertEqual(
            wait["dependencies"],
            [{"provider_id": "coferlandia", "skill_id": "coferlandia-missing-generator"}],
        )
        self.assertEqual(wait["resume_state"], "CODING_RUNNING")
        self.assertEqual(state["execution_control"]["budgets"]["provider_attempts"]["used"], 0)

    def test_generic_dependency_checkpoint_ignores_reason_paraphrase(self) -> None:
        from project_orchestrator_cli.engine import _coding_progress_checkpoint

        repo, base = self.make_repo()
        state = {
            "current_task_id": "TASK-1",
            "resources": {"epic_base_commit": base},
        }
        first = _coding_progress_checkpoint(
            state,
            repo,
            {
                "required_dependencies": [
                    {
                        "dependency_kind": "executable",
                        "dependency_id": "coferlandia-missing-generator",
                        "reason": "first explanation",
                    }
                ]
            },
        )
        paraphrased = _coding_progress_checkpoint(
            state,
            repo,
            {
                "required_dependencies": [
                    {
                        "dependency_kind": "executable",
                        "dependency_id": "coferlandia-missing-generator",
                        "reason": "same dependency with different prose",
                    }
                ]
            },
        )
        different = _coding_progress_checkpoint(
            state,
            repo,
            {
                "required_dependencies": [
                    {
                        "dependency_kind": "service",
                        "dependency_id": "coferlandia-missing-generator",
                        "reason": "identity kind changed",
                    }
                ]
            },
        )
        different_id = _coding_progress_checkpoint(
            state,
            repo,
            {
                "required_dependencies": [
                    {
                        "dependency_kind": "executable",
                        "dependency_id": "another-generator",
                        "reason": "identity id changed",
                    }
                ]
            },
        )

        self.assertEqual(first, paraphrased)
        self.assertNotEqual(first["hash"], different["hash"])
        self.assertNotEqual(first["hash"], different_id["hash"])

    def test_required_generic_dependency_waits_without_parsing_blocker_text(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _retry_coding

        repo, base = self.make_repo()
        store = self.make_store(repo, base)
        detail = {
            "status": "incomplete",
            "remaining_work": ["Generate artifact after dependency is restored"],
            "blockers": ["arbitrary prose that controller must not parse"],
            "required_dependencies": [
                {
                    "dependency_kind": "executable",
                    "dependency_id": "coferlandia-missing-generator",
                    "reason": "the task requires this exact generator",
                }
            ],
        }

        state = _retry_coding(
            store,
            store.load(),
            json.loads(json.dumps(DEFAULT_CONFIG)),
            detail,
            repo,
        )

        self.assertEqual(state["state"], "WAITING_FOR_DEPENDENCY")
        self.assertEqual(
            state["dependency_wait"]["dependencies"],
            [
                {
                    "dependency_kind": "executable",
                    "dependency_id": "coferlandia-missing-generator",
                }
            ],
        )
        self.assertEqual(
            state["dependency_wait"]["remaining_work"],
            ["Generate artifact after dependency is restored"],
        )
        self.assertEqual(state["dependency_wait"]["resume_state"], "CODING_RUNNING")

    def test_completion_verifier_generic_dependency_wait_resumes_verification(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _retry_coding

        repo, base = self.make_repo()
        store = self.make_store(repo, base, state_name="COMPLETION_VERIFYING")
        detail = {
            "role": "completion-verifier",
            "status": "incomplete",
            "remaining_work": ["verify generated artifact"],
            "required_dependencies": [
                {
                    "dependency_kind": "service",
                    "dependency_id": "artifact-registry",
                    "reason": "verification requires registry access",
                }
            ],
        }

        state = _retry_coding(
            store,
            store.load(),
            json.loads(json.dumps(DEFAULT_CONFIG)),
            detail,
            repo,
        )

        self.assertEqual(state["state"], "WAITING_FOR_DEPENDENCY")
        self.assertEqual(
            state["dependency_wait"]["dependencies"],
            [{"dependency_kind": "service", "dependency_id": "artifact-registry"}],
        )
        self.assertEqual(
            state["dependency_wait"]["resume_state"],
            "COMPLETION_VERIFYING",
        )

    def test_generic_dependency_persists_agent_result_but_controller_copy_does_not(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _invoke

        repo, base = self.make_repo()
        store = self.make_store(repo, base, state_name="COMPLETION_VERIFYING")
        state = store.load()
        state["requested_provider"] = "codex"

        class SuccessfulAdapter:
            def probe(self):
                return SimpleNamespace(available=True)

            def resolve_model(self, requested):
                return requested or "fake-model"

            def build_command(self, **_kwargs):
                return ["fake-provider"]

            def execute(self, _request):
                return SimpleNamespace(
                    returncode=0,
                    stdout="",
                    stderr="",
                    events=[
                        {
                            "result": {
                                "status": "incomplete",
                                "requirement_completion": [],
                                "remaining_work": ["generate required artifact"],
                                "blockers": ["dependency unavailable"],
                                "scope_deviations": [],
                                "tests": [],
                                "required_dependencies": [
                                    {
                                        "dependency_kind": "executable",
                                        "dependency_id": "coferlandia-missing-generator",
                                        "reason": "required by task",
                                    }
                                ],
                            }
                        }
                    ],
                    session_id=None,
                    timed_out=False,
                    failure_class="SUCCESS",
                )

            def classify_failure(self, _execution):
                return "SUCCESS"

        with patch("project_orchestrator_cli.engine.provider", return_value=SuccessfulAdapter()):
            result = _invoke(
                store,
                state,
                json.loads(json.dumps(DEFAULT_CONFIG)),
                {"id": "TASK-1"},
                "completion-verifier",
                repo,
                "fixture prompt",
            )

        self.assertEqual(
            result["controller_required_dependencies"],
            [
                {
                    "dependency_kind": "executable",
                    "dependency_id": "coferlandia-missing-generator",
                }
            ],
        )
        attempt = (
            store.root
            / "work-items"
            / "TASK-1"
            / "attempts"
            / "completion-verifier-001"
            / "agent-result.json"
        )
        persisted = json.loads(attempt.read_text(encoding="utf-8"))
        self.assertEqual(
            persisted["required_dependencies"],
            [
                {
                    "dependency_kind": "executable",
                    "dependency_id": "coferlandia-missing-generator",
                    "reason": "required by task",
                }
            ],
        )
        self.assertNotIn("controller_required_dependencies", persisted)

    def test_completed_result_cannot_leave_required_generic_dependency(self) -> None:
        from project_orchestrator_cli.engine import _role_result_errors

        errors = _role_result_errors(
            "coding-agent",
            {
                "status": "completed",
                "remaining_work": [],
                "blockers": [],
                "required_dependencies": [
                    {
                        "dependency_kind": "data",
                        "dependency_id": "required-input",
                        "reason": "still unavailable",
                    }
                ],
            },
        )

        self.assertIn("completed result contains required dependencies", errors)


    def test_inbound_controller_dependency_metadata_is_stripped_from_coding_result(self) -> None:
        from project_orchestrator_cli.engine import (
            DEFAULT_CONFIG,
            _invoke,
            _required_dependency_identities,
        )

        repo, base = self.make_repo()
        store = self.make_store(repo, base)
        state = store.load()
        state["requested_provider"] = "opencode"

        class SuccessfulAdapter:
            def probe(self):
                return SimpleNamespace(available=True)

            def resolve_model(self, requested):
                return requested or "fake-model"

            def build_command(self, **_kwargs):
                return ["fake-provider"]

            def execute(self, _request):
                return SimpleNamespace(
                    returncode=0,
                    stdout="",
                    stderr="",
                    events=[
                        {
                            "result": {
                                "status": "incomplete",
                                "remaining_work": ["keep working"],
                                "changed_files": [],
                                "tests": [],
                                "blockers": ["arbitrary blocker"],
                                "scope_deviations": [],
                                "controller_required_dependencies": [
                                    {
                                        "dependency_kind": "EXECUTABLE",
                                        "dependency_id": "untrusted-generator",
                                    }
                                ],
                            }
                        }
                    ],
                    session_id=None,
                    timed_out=False,
                    failure_class="SUCCESS",
                )

            def classify_failure(self, _execution):
                return "SUCCESS"

        with patch("project_orchestrator_cli.engine.provider", return_value=SuccessfulAdapter()):
            result = _invoke(
                store,
                state,
                json.loads(json.dumps(DEFAULT_CONFIG)),
                {"id": "TASK-1"},
                "coding-agent",
                repo,
                "fixture prompt",
            )

        self.assertNotIn("controller_required_dependencies", result)
        self.assertEqual(_required_dependency_identities(result), [])
        attempt = (
            store.root
            / "work-items"
            / "TASK-1"
            / "attempts"
            / "coding-agent-001"
            / "agent-result.json"
        )
        persisted = json.loads(attempt.read_text(encoding="utf-8"))
        self.assertNotIn("controller_required_dependencies", persisted)

    def test_generic_dependency_requires_remaining_work_for_incomplete_result(self) -> None:
        from project_orchestrator_cli.engine import _role_result_errors

        for role in ("coding-agent", "completion-verifier"):
            with self.subTest(role=role):
                errors = _role_result_errors(
                    role,
                    {
                        "status": "blocked",
                        "remaining_work": [],
                        "blockers": ["dependency unavailable"],
                        "required_dependencies": [
                            {
                                "dependency_kind": "service",
                                "dependency_id": "required-service",
                                "reason": "required by contract",
                            }
                        ],
                    },
                )
                self.assertIn(
                    "required generic dependency result lacks remaining work",
                    errors,
                )

    def test_generic_dependency_explicit_resume_preserves_budgets_and_history(self) -> None:
        from project_orchestrator_cli.cli import _resume_dependency_wait
        from project_orchestrator_cli.state import atomic_json

        repo, base = self.make_repo()
        store = self.make_store(repo, base, state_name="WAITING_FOR_DEPENDENCY")
        state = store.load()
        state["dependency_wait_history"] = [
            {
                "dependencies": [
                    {"dependency_kind": "data", "dependency_id": "previous-input"}
                ],
                "remaining_work": ["previous work"],
                "resume_state": "CODING_RUNNING",
                "work_item_id": "TASK-1",
            }
        ]
        state["dependency_wait"] = {
            "dependencies": [
                {
                    "dependency_kind": "executable",
                    "dependency_id": "coferlandia-missing-generator",
                }
            ],
            "remaining_work": ["generate artifact"],
            "resume_state": "CODING_RUNNING",
            "source_role": "coding-agent",
            "work_item_id": "TASK-1",
        }
        provider_budget = state["execution_control"]["budgets"]["provider_attempts"]
        provider_budget["used"] = 2
        provider_budget["by_work_item"] = {"TASK-1": 2}
        atomic_json(store.state_file, state)

        resumed = _resume_dependency_wait(store, store.load())

        self.assertEqual(resumed["state"], "CODING_RUNNING")
        self.assertIsNone(resumed["dependency_wait"])
        self.assertEqual(
            resumed["execution_control"]["budgets"]["provider_attempts"]["used"],
            2,
        )
        self.assertEqual(
            resumed["execution_control"]["budgets"]["provider_attempts"]["by_work_item"],
            {"TASK-1": 2},
        )
        self.assertEqual(len(resumed["dependency_wait_history"]), 2)
        self.assertEqual(
            resumed["dependency_wait_history"][-1]["dependencies"],
            [
                {
                    "dependency_kind": "executable",
                    "dependency_id": "coferlandia-missing-generator",
                }
            ],
        )


if __name__ == "__main__":
    unittest.main()
