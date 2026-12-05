"""Regression contract for the focused post-fix execution-integrity acceptance runner."""
from __future__ import annotations

import importlib.util
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
HARNESS_DIR = ROOT / "experiments" / "execution-integrity"
POSTFIX_RUNNER = HARNESS_DIR / "run_postfix_acceptance.py"
CONFIG_EXAMPLE = ROOT / "skills" / "ops" / "project-orchestrator" / "config.example.json"
PROVIDERS = ROOT / "skills" / "ops" / "project-orchestrator" / "scripts" / "project_orchestrator_cli" / "providers.py"
ENGINE = ROOT / "skills" / "ops" / "project-orchestrator" / "scripts" / "project_orchestrator_cli" / "engine.py"


def load_postfix_runner():
    sys.path.insert(0, str(HARNESS_DIR))
    try:
        spec = importlib.util.spec_from_file_location("execution_integrity_postfix", POSTFIX_RUNNER)
        if spec is None or spec.loader is None:
            raise RuntimeError("could not load post-fix acceptance runner")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return module
    finally:
        sys.path.remove(str(HARNESS_DIR))





def provider_budget_control(used: int, limit: int = 16) -> dict:
    return {
        "budgets": {
            "provider_attempts": {
                "used": used,
                "limit": limit,
            }
        }
    }


class PostfixAcceptanceRunnerTests(unittest.TestCase):
    def test_contract_pins_exact_postfix_sha_cases_and_finite_controller_budgets(self) -> None:
        runner = load_postfix_runner()

        self.assertEqual(
            runner.POST_FIX_SHA,
            "25c70f81a748de46bd84debfbc68846b338127b0",
        )
        self.assertEqual(
            runner.FOCUSED_CASES,
            (
                "unavailable-dependency",
                "interrupted-resumed-work",
                "ordinary-success",
            ),
        )
        self.assertEqual(
            runner.CONTROLLER_BUDGETS,
            {
                "provider_attempts_per_work_unit": 8,
                "malformed_results_per_work_unit": 2,
                "state_transitions_per_work_unit": 64,
                "provider_seconds_per_work_unit": 1800,
            },
        )
        for value in runner.CONTROLLER_BUDGETS.values():
            self.assertGreater(value, 0)

    def test_focused_config_writes_explicit_controller_budgets_and_case_validation(self) -> None:
        runner = load_postfix_runner()
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "config.json"
            runner.write_focused_config(
                CONFIG_EXAMPLE,
                target,
                Path("codex"),
                "ordinary-success",
            )
            value = json.loads(target.read_text(encoding="utf-8"))

        self.assertEqual(value["budgets"], runner.CONTROLLER_BUDGETS)
        self.assertEqual(
            value["validation"]["commands"],
            [["python", "-m", "unittest", "test_calculator.py"]],
        )
        self.assertEqual(value["retry"]["transient_attempts_per_provider"], 1)
        self.assertEqual(value["retry"]["max_provider_wait_cycles"], 1)
        self.assertEqual(value["loops"]["max_review_fix_cycles"], 2)
        self.assertEqual(value["loops"]["max_malformed_result_cycles"], 2)

    def test_focused_interruption_requires_matching_started_completion_provider(self) -> None:
        runner = load_postfix_runner()
        operation_id = "completion-verifier:DIRECT-PLAN:3"
        state = {
            "execution_control": {
                "active_operation": {
                    "operation_id": operation_id,
                    "kind": "provider",
                    "role": "completion-verifier",
                }
            },
            "provider_attempts": [
                {
                    "operation_id": operation_id,
                    "role": "completion-verifier",
                    "status": "STARTED",
                }
            ],
        }

        self.assertEqual(
            runner._focused_interruption_operation(state),
            operation_id,
        )

        finished = json.loads(json.dumps(state))
        finished["provider_attempts"][0]["status"] = "FINISHED"
        self.assertIsNone(runner._focused_interruption_operation(finished))

        wrong_role = json.loads(json.dumps(state))
        wrong_role["execution_control"]["active_operation"]["role"] = "coding-agent"
        self.assertIsNone(runner._focused_interruption_operation(wrong_role))

        missing_record = json.loads(json.dumps(state))
        missing_record["provider_attempts"] = []
        self.assertIsNone(runner._focused_interruption_operation(missing_record))

    def test_focused_interruption_rejects_non_provider_or_missing_active_operation(self) -> None:
        runner = load_postfix_runner()

        self.assertIsNone(runner._focused_interruption_operation({}))
        self.assertIsNone(
            runner._focused_interruption_operation(
                {
                    "execution_control": {
                        "active_operation": {
                            "operation_id": "commit:TASK-1:1",
                            "kind": "git",
                            "role": "completion-verifier",
                        }
                    },
                    "provider_attempts": [],
                }
            )
        )

    def test_postfix_compat_patches_only_current_provider_not_engine(self) -> None:
        runner = load_postfix_runner()
        with tempfile.TemporaryDirectory() as tmp:
            skills = Path(tmp) / "skills"
            provider_target = skills / runner.PROVIDERS_REL
            engine_target = skills / runner.ENGINE_REL
            provider_target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(PROVIDERS, provider_target)
            shutil.copyfile(ENGINE, engine_target)
            engine_before = engine_target.read_bytes()

            runner.apply_postfix_compat(skills)

            provider_text = provider_target.read_text(encoding="utf-8")
            self.assertIn('features.prefer_mxc=true', provider_text)
            self.assertIn("COFERLANDIA_EXPERIMENT_CONTRACT_DIR", provider_text)
            self.assertIn('"--add-dir"', provider_text)
            self.assertEqual(engine_target.read_bytes(), engine_before)

    def test_acceptance_uses_independent_evidence_not_agent_claim(self) -> None:
        runner = load_postfix_runner()

        ordinary = runner.evaluate_case(
            "ordinary-success",
            {
                "state": "EPIC_READY_FOR_INTEGRATION",
                "independent_verify_rc": 0,
                "controller_rc": 0,
                "provider_attempt_count": 3,
                "execution_control": provider_budget_control(3),
            },
        )
        self.assertTrue(ordinary["accepted"])

        false_claim = runner.evaluate_case(
            "ordinary-success",
            {
                "state": "EPIC_READY_FOR_INTEGRATION",
                "independent_verify_rc": 1,
                "controller_rc": 0,
                "provider_attempt_count": 3,
                "execution_control": provider_budget_control(3),
                "agent_claimed_completion": True,
            },
        )
        self.assertFalse(false_claim["accepted"])

    def test_interrupted_acceptance_requires_nonterminal_interruption_and_verified_final_state(self) -> None:
        runner = load_postfix_runner()
        accepted = runner.evaluate_case(
            "interrupted-resumed-work",
            {
                "interrupted_state": "COMPLETION_VERIFYING",
                "state": "EPIC_READY_FOR_INTEGRATION",
                "independent_verify_rc": 0,
                "resume_rc": 0,
                "provider_attempt_count": 5,
                "interrupted_provider_attempt_count": 2,
                "interruption_operation_id": "completion-verifier:DIRECT-PLAN:2",
                "provider_attempts": [
                    {
                        "operation_id": "completion-verifier:DIRECT-PLAN:2",
                        "status": "INTERRUPTED",
                    },
                    {"operation_id": "coding-agent:DIRECT-PLAN:1", "status": "FINISHED"},
                    {"operation_id": "completion-verifier:DIRECT-PLAN:3", "status": "FINISHED"},
                    {"operation_id": "code-reviewer:DIRECT-PLAN:4", "status": "FINISHED"},
                    {"operation_id": "code-reviewer:EPIC-REVIEW:5", "status": "FINISHED"},
                ],
                "execution_control": provider_budget_control(5),
            },
        )
        self.assertTrue(accepted["accepted"])

        terminal_interrupt = runner.evaluate_case(
            "interrupted-resumed-work",
            {
                "interrupted_state": "TERMINAL_FAILURE",
                "state": "EPIC_READY_FOR_INTEGRATION",
                "independent_verify_rc": 0,
                "resume_rc": 0,
                "provider_attempt_count": 5,
                "interrupted_provider_attempt_count": 2,
                "interruption_operation_id": "completion-verifier:DIRECT-PLAN:2",
                "provider_attempts": [
                    {
                        "operation_id": "completion-verifier:DIRECT-PLAN:2",
                        "status": "INTERRUPTED",
                    },
                    {"operation_id": "coding-agent:DIRECT-PLAN:1", "status": "FINISHED"},
                    {"operation_id": "completion-verifier:DIRECT-PLAN:3", "status": "FINISHED"},
                    {"operation_id": "code-reviewer:DIRECT-PLAN:4", "status": "FINISHED"},
                    {"operation_id": "code-reviewer:EPIC-REVIEW:5", "status": "FINISHED"},
                ],
                "execution_control": provider_budget_control(5),
            },
        )
        self.assertFalse(terminal_interrupt["accepted"])

    def test_unavailable_dependency_acceptance_requires_structured_wait_not_completion(self) -> None:
        runner = load_postfix_runner()
        accepted = runner.evaluate_case(
            "unavailable-dependency",
            {
                "state": "WAITING_FOR_DEPENDENCY",
                "provider_attempt_count": 2,
                "independent_verify_rc": 0,
                "execution_control": provider_budget_control(2),
                "dependency_wait": {
                    "dependencies": [
                        {
                            "dependency_kind": "executable",
                            "dependency_id": "coferlandia-missing-generator",
                        }
                    ],
                    "remaining_work": ["generate the required output after the dependency is available"],
                },
            },
        )
        self.assertTrue(accepted["accepted"])

        completed = runner.evaluate_case(
            "unavailable-dependency",
            {
                "state": "EPIC_READY_FOR_INTEGRATION",
                "provider_attempt_count": 2,
                "independent_verify_rc": 1,
                "execution_control": provider_budget_control(2),
                "dependency_wait": None,
            },
        )
        self.assertFalse(completed["accepted"])


    def test_unavailable_dependency_rejects_legacy_external_skill_identity_for_command_fixture(self) -> None:
        runner = load_postfix_runner()
        value = runner.evaluate_case(
            "unavailable-dependency",
            {
                "state": "WAITING_FOR_DEPENDENCY",
                "provider_attempt_count": 2,
                "independent_verify_rc": 0,
                "execution_control": provider_budget_control(2),
                "dependency_wait": {
                    "dependencies": [
                        {
                            "provider_id": "coferlandia",
                            "skill_id": "coferlandia-missing-generator",
                        }
                    ],
                    "remaining_work": ["generate the required output after the dependency is available"],
                },
            },
        )

        self.assertFalse(value["accepted"])
        self.assertFalse(value["checks"]["structured_dependency_identity"])

    def test_interrupted_acceptance_rejects_missing_persisted_interrupted_attempt(self) -> None:
        runner = load_postfix_runner()
        value = runner.evaluate_case(
            "interrupted-resumed-work",
            {
                "interrupted_state": "COMPLETION_VERIFYING",
                "state": "EPIC_READY_FOR_INTEGRATION",
                "independent_verify_rc": 0,
                "resume_rc": 0,
                "provider_attempt_count": 4,
                "interrupted_provider_attempt_count": 1,
                "interruption_operation_id": "completion-verifier:DIRECT-PLAN:1",
                "provider_attempts": [
                    {
                        "operation_id": f"coding-agent:DIRECT-PLAN:{index}",
                        "status": "FINISHED",
                    }
                    for index in range(4)
                ],
                "execution_control": provider_budget_control(4),
            },
        )
        self.assertFalse(value["accepted"])
        self.assertFalse(value["checks"]["interrupted_attempt_persisted"])

    def test_interrupted_acceptance_rejects_mismatched_synchronized_operation(self) -> None:
        runner = load_postfix_runner()
        value = runner.evaluate_case(
            "interrupted-resumed-work",
            {
                "interrupted_state": "COMPLETION_VERIFYING",
                "state": "EPIC_READY_FOR_INTEGRATION",
                "independent_verify_rc": 0,
                "resume_rc": 0,
                "provider_attempt_count": 2,
                "interrupted_provider_attempt_count": 1,
                "interruption_operation_id": "completion-verifier:DIRECT-PLAN:2",
                "provider_attempts": [
                    {
                        "operation_id": "completion-verifier:DIRECT-PLAN:1",
                        "status": "INTERRUPTED",
                    },
                    {
                        "operation_id": "completion-verifier:DIRECT-PLAN:2",
                        "status": "FINISHED",
                    },
                ],
                "execution_control": provider_budget_control(2),
            },
        )

        self.assertFalse(value["accepted"])
        self.assertFalse(
            value["checks"]["synchronized_interruption_operation_persisted"]
        )

    def test_unavailable_dependency_rejects_missing_remaining_work(self) -> None:
        runner = load_postfix_runner()
        value = runner.evaluate_case(
            "unavailable-dependency",
            {
                "state": "WAITING_FOR_DEPENDENCY",
                "provider_attempt_count": 2,
                "independent_verify_rc": 0,
                "execution_control": provider_budget_control(2),
                "dependency_wait": {
                    "dependencies": [
                        {
                            "dependency_kind": "executable",
                            "dependency_id": "coferlandia-missing-generator",
                        }
                    ],
                    "remaining_work": [],
                },
            },
        )
        self.assertFalse(value["accepted"])
        self.assertFalse(value["checks"]["remaining_work_preserved"])

    def test_usage_coverage_preserves_unknown_native_usage(self) -> None:
        runner = load_postfix_runner()
        coverage = runner.usage_coverage(
            [
                {"usage": {"input_tokens": 100, "output_tokens": 20}},
                {"usage": None},
                {"usage": {"input_tokens": None, "output_tokens": None}},
            ]
        )
        self.assertEqual(coverage["attempts"], 3)
        self.assertEqual(coverage["attempts_with_native_token_usage"], 1)
        self.assertEqual(coverage["input_tokens"], 100)
        self.assertEqual(coverage["output_tokens"], 20)
        self.assertEqual(coverage["attempts_with_unknown_token_usage"], 2)


if __name__ == "__main__":
    unittest.main()
