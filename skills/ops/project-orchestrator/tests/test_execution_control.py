"""Deterministic execution-control regressions for #152."""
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


class ExecutionControlTests(unittest.TestCase):
    def manifest(self, count: int = 1) -> dict:
        return {
            "schema_version": 2,
            "execution_mode": "task-execution",
            "source": {"kind": "local"},
            "epic": {"id": "E"},
            "tasks": [
                {"id": f"TASK-{index}", "status": "pending", "depends_on": []}
                for index in range(1, count + 1)
            ],
            "execution_order": [f"TASK-{index}" for index in range(1, count + 1)],
        }

    def store(self, *, transition_limit: int | None = None, attempt_limit: int | None = None, state_name: str = "INITIALIZED"):
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _execution_control_for_manifest
        from project_orchestrator_cli.state import RunStore

        root = Path(tempfile.mkdtemp())
        store = RunStore(root, "run-test")
        control = _execution_control_for_manifest(DEFAULT_CONFIG, self.manifest())
        if transition_limit is not None:
            control["budgets"]["state_transitions"]["limit"] = transition_limit
        if attempt_limit is not None:
            control["budgets"]["provider_attempts"]["limit"] = attempt_limit
        store.create(
            {
                "run_id": "run-test",
                "state": state_name,
                "repository": str(root),
                "base_branch": "main",
                "base_commit": "base",
                "manifest": self.manifest(),
                "current_task_id": "TASK-1",
                "resources": {},
                "retry": {},
                "cleanup_ownership": [],
                "task_reviews": {},
                "holistic_reviews": [],
                "provider_attempts": [],
                "sessions": {},
                "final_reviewed_sha": None,
                "execution_control": control,
            }
        )
        return store

    def make_repo(self) -> Path:
        repo = Path(tempfile.mkdtemp())
        subprocess.run(["git", "init", "-b", "main", str(repo)], check=True, capture_output=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.email", "test@example.invalid"], check=True)
        subprocess.run(["git", "-C", str(repo), "config", "user.name", "Test"], check=True)
        (repo / "README.md").write_text("fixture\n", encoding="utf-8")
        subprocess.run(["git", "-C", str(repo), "add", "README.md"], check=True)
        subprocess.run(["git", "-C", str(repo), "commit", "-m", "initial"], check=True, capture_output=True)
        return repo

    def test_default_execution_limits_are_finite_and_scale_with_work(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _execution_control_for_manifest

        self.assertIsInstance(DEFAULT_CONFIG["retry"]["max_provider_wait_cycles"], int)
        self.assertGreater(DEFAULT_CONFIG["retry"]["max_provider_wait_cycles"], 0)
        self.assertIsInstance(DEFAULT_CONFIG["loops"]["max_review_fix_cycles"], int)
        self.assertGreater(DEFAULT_CONFIG["loops"]["max_review_fix_cycles"], 0)

        one = _execution_control_for_manifest(DEFAULT_CONFIG, self.manifest(1))
        three = _execution_control_for_manifest(DEFAULT_CONFIG, self.manifest(3))
        for name in ("provider_attempts", "malformed_results", "state_transitions", "provider_seconds"):
            self.assertIsInstance(one["budgets"][name]["limit"], (int, float))
            self.assertGreater(one["budgets"][name]["limit"], 0)
            self.assertGreater(three["budgets"][name]["limit"], one["budgets"][name]["limit"])

    def test_provider_attempt_is_reserved_before_execution_and_survives_reload(self) -> None:
        store = self.store()
        attempt = store.reserve_provider_attempt(
            work_item_id="TASK-1",
            role="coding-agent",
            provider="fake",
            model="fake-model",
            resume_state="CODING_RUNNING",
            timeout_seconds=5,
        )

        persisted = store.load()
        self.assertEqual(len(persisted["provider_attempts"]), 1)
        self.assertEqual(persisted["provider_attempts"][0]["operation_id"], attempt["operation_id"])
        self.assertEqual(persisted["provider_attempts"][0]["status"], "STARTED")
        self.assertEqual(persisted["execution_control"]["budgets"]["provider_attempts"]["used"], 1)
        self.assertEqual(
            persisted["execution_control"]["active_operation"]["operation_id"],
            attempt["operation_id"],
        )

    def test_provider_attempt_reservation_interrupted_before_atomic_replace_persists_nothing(self) -> None:
        store = self.store()

        with patch("project_orchestrator_cli.state.atomic_json", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                store.reserve_provider_attempt(
                    work_item_id="TASK-1",
                    role="coding-agent",
                    provider="fake",
                    model="fake-model",
                    resume_state="CODING_RUNNING",
                    timeout_seconds=5,
                )

        persisted = store.load()
        self.assertEqual(persisted["provider_attempts"], [])
        self.assertEqual(
            persisted["execution_control"]["budgets"]["provider_attempts"]["used"],
            0,
        )
        self.assertEqual(
            persisted["execution_control"]["budgets"]["provider_attempts"]["by_work_item"],
            {},
        )
        self.assertIsNone(persisted["execution_control"]["active_operation"])
        self.assertFalse(
            any(event.get("type") == "OPERATION_STARTED" for event in persisted["events"])
        )

    def test_provider_attempt_reservation_interrupted_after_atomic_replace_persists_everything(self) -> None:
        from project_orchestrator_cli import state as state_module

        store = self.store()
        real_atomic_json = state_module.atomic_json

        def persist_then_interrupt(path, value):
            real_atomic_json(path, value)
            raise KeyboardInterrupt()

        with patch(
            "project_orchestrator_cli.state.atomic_json",
            side_effect=persist_then_interrupt,
        ):
            with self.assertRaises(KeyboardInterrupt):
                store.reserve_provider_attempt(
                    work_item_id="TASK-1",
                    role="coding-agent",
                    provider="fake",
                    model="fake-model",
                    resume_state="CODING_RUNNING",
                    timeout_seconds=5,
                )

        persisted = store.load()
        self.assertEqual(len(persisted["provider_attempts"]), 1)
        record = persisted["provider_attempts"][0]
        self.assertEqual(record["attempt"], 1)
        self.assertEqual(record["status"], "STARTED")
        self.assertEqual(record["classification"], None)
        self.assertEqual(
            persisted["execution_control"]["budgets"]["provider_attempts"]["used"],
            1,
        )
        self.assertEqual(
            persisted["execution_control"]["budgets"]["provider_attempts"]["by_work_item"],
            {"TASK-1": 1},
        )
        self.assertEqual(
            persisted["execution_control"]["active_operation"]["operation_id"],
            record["operation_id"],
        )
        started = [
            event
            for event in persisted["events"]
            if event.get("type") == "OPERATION_STARTED"
        ]
        self.assertEqual(len(started), 1)
        self.assertEqual(
            started[0]["detail"]["operation_id"],
            record["operation_id"],
        )

    def test_provider_attempt_completion_reconciles_same_record_and_keeps_unknown_usage_null(self) -> None:
        store = self.store()
        attempt = store.reserve_provider_attempt(
            work_item_id="TASK-1",
            role="coding-agent",
            provider="fake",
            model="fake-model",
            resume_state="CODING_RUNNING",
            timeout_seconds=5,
        )
        store.finish_provider_attempt(
            attempt["operation_id"],
            classification="SUCCESS",
            session_id=None,
            elapsed_seconds=1.25,
            usage=None,
        )

        persisted = store.load()
        self.assertEqual(len(persisted["provider_attempts"]), 1)
        record = persisted["provider_attempts"][0]
        self.assertEqual(record["status"], "FINISHED")
        self.assertEqual(record["classification"], "SUCCESS")
        self.assertEqual(record["elapsed_seconds"], 1.25)
        self.assertEqual(
            record["usage"],
            {
                "input_tokens": None,
                "output_tokens": None,
                "cached_input_tokens": None,
                "actual_cost_usd": None,
                "equivalent_api_cost_usd": None,
                "source": None,
                "unit": None,
            },
        )
        self.assertIsNone(persisted["execution_control"]["active_operation"])
        self.assertEqual(persisted["execution_control"]["budgets"]["provider_seconds"]["used"], 1.25)

    def test_budget_exhaustion_safe_stops_and_explicit_extension_is_audited(self) -> None:
        from project_orchestrator_cli.state import ExecutionBudgetExceeded

        store = self.store(attempt_limit=1)
        attempt = store.reserve_provider_attempt(
            work_item_id="TASK-1",
            role="coding-agent",
            provider="fake",
            model="fake-model",
            resume_state="CODING_RUNNING",
            timeout_seconds=5,
        )
        store.finish_provider_attempt(
            attempt["operation_id"],
            classification="SUCCESS",
            session_id=None,
            elapsed_seconds=0.1,
            usage=None,
        )

        with self.assertRaises(ExecutionBudgetExceeded):
            store.reserve_provider_attempt(
                work_item_id="TASK-1",
                role="coding-agent",
                provider="fake",
                model="fake-model",
                resume_state="CODING_RUNNING",
                timeout_seconds=5,
            )

        blocked = store.load()
        self.assertEqual(blocked["state"], "WAITING_FOR_BUDGET")
        self.assertEqual(blocked["execution_control"]["budget_blocker"]["budget"], "provider_attempts")
        self.assertEqual(blocked["execution_control"]["budgets"]["provider_attempts"]["used"], 1)

        resumed = store.extend_budget("provider_attempts", 1, authority="test-authority")
        self.assertEqual(resumed["state"], "CODING_RUNNING")
        self.assertEqual(resumed["execution_control"]["budgets"]["provider_attempts"]["limit"], 2)
        self.assertEqual(resumed["execution_control"]["budgets"]["provider_attempts"]["used"], 1)
        self.assertTrue(any(event.get("type") == "BUDGET_EXTENDED" for event in resumed["events"]))

    def test_transition_budget_stops_before_unbounded_state_churn(self) -> None:
        store = self.store(transition_limit=1)
        first = store.transition("CONFIG_VALIDATED")
        self.assertEqual(first["state"], "CONFIG_VALIDATED")
        blocked = store.transition("CONTRACT_RESOLVED")
        self.assertEqual(blocked["state"], "WAITING_FOR_BUDGET")
        self.assertEqual(blocked["execution_control"]["budget_blocker"]["budget"], "state_transitions")

    def test_transition_budget_extension_replays_exact_pending_transition(self) -> None:
        store = self.store(transition_limit=0)
        blocked = store.transition("CONFIG_VALIDATED", {"source": "fixture"})

        self.assertEqual(blocked["state"], "WAITING_FOR_BUDGET")
        blocker = blocked["execution_control"]["budget_blocker"]
        self.assertEqual(blocker["detail"]["requested_target"], "CONFIG_VALIDATED")
        self.assertEqual(blocker["detail"]["requested_detail"], {"source": "fixture"})

        resumed = store.extend_budget("state_transitions", 1, authority="test-authority")

        self.assertEqual(resumed["state"], "CONFIG_VALIDATED")
        self.assertEqual(
            resumed["execution_control"]["budgets"]["state_transitions"]["used"],
            1,
        )
        semantic = [
            event
            for event in resumed["events"]
            if event.get("to") == "CONFIG_VALIDATED" and "type" not in event
        ]
        self.assertEqual(len(semantic), 1)
        self.assertEqual(semantic[0]["detail"], {"source": "fixture"})

    def test_interrupted_transition_replay_remains_durable_after_budget_extension(self) -> None:
        store = self.store(transition_limit=0)
        blocked = store.transition("CONFIG_VALIDATED", {"source": "fixture"})
        self.assertEqual(blocked["state"], "WAITING_FOR_BUDGET")

        with patch.object(store, "transition", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                store.extend_budget("state_transitions", 1, authority="test-authority")

        interrupted = store.load()
        self.assertEqual(interrupted["state"], "INITIALIZED")
        self.assertEqual(
            interrupted["execution_control"]["pending_transition"],
            {
                "source_state": "INITIALIZED",
                "target_state": "CONFIG_VALIDATED",
                "detail": {"source": "fixture"},
            },
        )

        resumed = store.replay_pending_transition()

        self.assertEqual(resumed["state"], "CONFIG_VALIDATED")
        self.assertIsNone(resumed["execution_control"]["pending_transition"])
        self.assertEqual(
            resumed["execution_control"]["budgets"]["state_transitions"]["used"],
            1,
        )

    def test_retry_coding_does_not_continue_after_transition_budget_safe_stop(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _retry_coding
        from project_orchestrator_cli.state import atomic_json

        store = self.store(transition_limit=0, state_name="CODING_REPORTED")
        state = store.load()
        atomic_json(store.state_file, state)

        blocked = _retry_coding(
            store,
            state,
            json.loads(json.dumps(DEFAULT_CONFIG)),
            {"status": "incomplete", "blockers": ["fixture"]},
        )

        self.assertEqual(blocked["state"], "WAITING_FOR_BUDGET")
        self.assertEqual(blocked["execution_control"]["budget_blocker"]["budget"], "state_transitions")
        self.assertNotIn("coding_progress_signatures", blocked)

    def test_invoke_reserves_attempt_before_provider_execution_can_be_interrupted(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _invoke

        store = self.store(state_name="CODING_RUNNING")
        state = store.load()
        state["requested_provider"] = "codex"
        worktree = Path(tempfile.mkdtemp())

        class InterruptingAdapter:
            def probe(self):
                return SimpleNamespace(available=True)

            def resolve_model(self, requested):
                return requested or "fake-model"

            def build_command(self, **_kwargs):
                return ["fake-provider"]

            def execute(self, _request):
                raise KeyboardInterrupt()

            def classify_failure(self, _execution):
                return "SUCCESS"

        with patch("project_orchestrator_cli.engine.provider", return_value=InterruptingAdapter()):
            with self.assertRaises(KeyboardInterrupt):
                _invoke(
                    store,
                    state,
                    json.loads(json.dumps(DEFAULT_CONFIG)),
                    {"id": "TASK-1"},
                    "coding-agent",
                    worktree,
                    "fixture prompt",
                )

        persisted = store.load()
        self.assertEqual(len(persisted["provider_attempts"]), 1)
        self.assertEqual(persisted["provider_attempts"][0]["status"], "STARTED")
        self.assertEqual(persisted["execution_control"]["budgets"]["provider_attempts"]["used"], 1)
        self.assertIsNotNone(persisted["execution_control"]["active_operation"])

    def test_successful_invoke_persists_structured_provider_usage(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _invoke

        store = self.store(state_name="CODING_RUNNING")
        state = store.load()
        state["requested_provider"] = "codex"
        worktree = Path(tempfile.mkdtemp())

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
                            "type": "turn.completed",
                            "usage": {
                                "input_tokens": 50,
                                "cached_input_tokens": 10,
                                "output_tokens": 7,
                            },
                        },
                        {
                            "result": {
                                "status": "completed",
                                "remaining_work": [],
                                "changed_files": [],
                                "tests": [],
                                "blockers": [],
                                "scope_deviations": [],
                            }
                        },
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
                worktree,
                "fixture prompt",
            )

        self.assertEqual(result["status"], "completed")
        usage = store.load()["provider_attempts"][0]["usage"]
        self.assertEqual(usage["input_tokens"], 50)
        self.assertEqual(usage["cached_input_tokens"], 10)
        self.assertEqual(usage["output_tokens"], 7)
        self.assertEqual(usage["source"], "provider_events")

    def test_provider_wait_cycles_are_cumulative_and_safe_stop_on_limit(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _wait_for_provider
        from project_orchestrator_cli.state import atomic_json

        store = self.store(state_name="CODING_RUNNING")
        state = store.load()
        state["execution_control"]["budgets"]["provider_wait_cycles"]["limit"] = 1
        atomic_json(store.state_file, state)
        config = json.loads(json.dumps(DEFAULT_CONFIG))

        first = _wait_for_provider(store, store.load(), config, "CODING_RUNNING", RuntimeError("offline"))
        self.assertEqual(first["state"], "WAITING_FOR_PROVIDER")
        resumed = store.transition("CODING_RUNNING")
        second = _wait_for_provider(store, resumed, config, "CODING_RUNNING", RuntimeError("offline"))
        self.assertEqual(second["state"], "WAITING_FOR_BUDGET")
        self.assertEqual(second["execution_control"]["budget_blocker"]["budget"], "provider_wait_cycles")

    def test_operational_snapshot_is_deterministic_compact_and_explicit_about_unknowns(self) -> None:
        from project_orchestrator_cli.engine import _operational_snapshot

        store = self.store()
        state = store.load()
        one = _operational_snapshot(state)
        two = _operational_snapshot(state)
        self.assertEqual(one, two)
        self.assertEqual(one["run_id"], "run-test")
        self.assertEqual(one["state"], "INITIALIZED")
        self.assertEqual(one["current_task"], "TASK-1")
        self.assertIn("next_operation", one)
        self.assertIn("budgets", one)
        self.assertIn("evidence", one)
        self.assertIn("resources", one)
        self.assertIsNone(one["candidate"])
        self.assertIsNone(one["blocker"])

    def test_provider_usage_uses_structured_event_keys_and_keeps_cost_unknown(self) -> None:
        from project_orchestrator_cli.providers import extract_provider_usage

        usage = extract_provider_usage(
            [
                {
                    "type": "turn.completed",
                    "usage": {
                        "input_tokens": 120,
                        "cached_input_tokens": 40,
                        "output_tokens": 30,
                    },
                }
            ]
        )

        self.assertEqual(usage["input_tokens"], 120)
        self.assertEqual(usage["cached_input_tokens"], 40)
        self.assertEqual(usage["output_tokens"], 30)
        self.assertEqual(usage["source"], "provider_events")
        self.assertEqual(usage["unit"], "tokens")
        self.assertIsNone(usage["actual_cost_usd"])
        self.assertIsNone(usage["equivalent_api_cost_usd"])

    def test_operational_usage_never_presents_partial_tokens_as_exact_totals(self) -> None:
        from project_orchestrator_cli.engine import _operational_snapshot
        from project_orchestrator_cli.state import atomic_json

        store = self.store()
        state = store.load()
        state["provider_attempts"] = [
            {
                "usage": {
                    "input_tokens": 100,
                    "output_tokens": 20,
                    "cached_input_tokens": 10,
                    "actual_cost_usd": None,
                    "equivalent_api_cost_usd": None,
                    "source": "provider_events",
                    "unit": "tokens",
                }
            },
            {
                "usage": {
                    "input_tokens": None,
                    "output_tokens": None,
                    "cached_input_tokens": None,
                    "actual_cost_usd": None,
                    "equivalent_api_cost_usd": None,
                    "source": None,
                    "unit": None,
                }
            },
        ]
        atomic_json(store.state_file, state)

        usage = _operational_snapshot(store.load())["usage"]
        self.assertIsNone(usage["input_tokens"])
        self.assertIsNone(usage["output_tokens"])
        self.assertIsNone(usage["cached_input_tokens"])
        self.assertEqual(usage["token_coverage"], "partial")

    def test_success_closeout_report_is_a_deterministic_projection(self) -> None:
        from project_orchestrator_cli.engine import _write_reports
        from project_orchestrator_cli.state import atomic_json

        store = self.store(state_name="PROJECT_COMPLETED")
        state = store.load()
        state["candidate_commit"] = "candidate-sha"
        state["test_evidence"] = {
            "passed": True,
            "status": "PASSED",
            "diff_hash": "sha256:fixture",
            "checks": [{"command": ["fixture"], "returncode": 0}],
        }
        atomic_json(store.state_file, state)

        _write_reports(store, store.load())
        first = (store.root / "FINAL-REPORT.md").read_text(encoding="utf-8")
        _write_reports(store, store.load())

        self.assertEqual(first, (store.root / "FINAL-REPORT.md").read_text(encoding="utf-8"))
        self.assertIn("candidate-sha", first)
        self.assertIn("Deterministic validation", first)
        self.assertIn("Budgets", first)
        self.assertIn("Usage", first)

    def test_reports_are_deterministic_projections_and_incident_is_actionable(self) -> None:
        from project_orchestrator_cli.engine import _write_reports
        from project_orchestrator_cli.state import atomic_json

        store = self.store(state_name="WAITING_FOR_BUDGET")
        state = store.load()
        state["execution_control"]["budget_blocker"] = {
            "budget": "provider_attempts",
            "limit": 2,
            "used": 2,
            "resume_state": "CODING_RUNNING",
            "detail": {"role": "coding-agent"},
            "at": "2026-12-04T12:00:00+00:00",
        }
        atomic_json(store.state_file, state)
        before = store.state_file.read_text(encoding="utf-8")

        _write_reports(store, store.load())
        first_status = (store.root / "CURRENT-STATUS.md").read_text(encoding="utf-8")
        first_incident = (store.root / "INCIDENT.md").read_text(encoding="utf-8")
        _write_reports(store, store.load())

        self.assertEqual(before, store.state_file.read_text(encoding="utf-8"))
        self.assertEqual(first_status, (store.root / "CURRENT-STATUS.md").read_text(encoding="utf-8"))
        self.assertEqual(first_incident, (store.root / "INCIDENT.md").read_text(encoding="utf-8"))
        self.assertIn("Next operation", first_status)
        self.assertIn("provider_attempts", first_status)
        self.assertIn("provider_attempts", first_incident)
        self.assertIn("Recovery", first_incident)
        self.assertIn("Deterministic facts", first_incident)

    def test_unhandled_active_state_fails_visibly_instead_of_spinning(self) -> None:
        from project_orchestrator_cli.engine import DEFAULT_CONFIG, _execution_control_for_manifest, execute_run
        from project_orchestrator_cli.git_service import GitService
        from project_orchestrator_cli.state import RunStore

        repo = self.make_repo()
        git = GitService(repo)
        base = git.head("main")
        store = RunStore(git.common_dir(), "unhandled")
        store.create(
            {
                "run_id": "unhandled",
                "state": "CODING_INCOMPLETE",
                "repository": str(repo),
                "base_branch": "main",
                "base_commit": base,
                "manifest": self.manifest(),
                "current_task_id": "TASK-1",
                "resources": {},
                "retry": {},
                "cleanup_ownership": [],
                "task_reviews": {},
                "holistic_reviews": [],
                "provider_attempts": [],
                "sessions": {},
                "final_reviewed_sha": None,
                "execution_control": _execution_control_for_manifest(DEFAULT_CONFIG, self.manifest()),
            }
        )

        result = execute_run(repo, "unhandled", json.loads(json.dumps(DEFAULT_CONFIG)))
        self.assertEqual(result["state"], "TERMINAL_FAILURE")
        self.assertEqual(result["events"][-1]["detail"]["reason_code"], "UNHANDLED_ACTIVE_STATE")


if __name__ == "__main__":
    unittest.main()
