"""Regression tests for the bounded #119 execution-integrity evaluation harness."""
from __future__ import annotations

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
HARNESS_DIR = ROOT / "experiments" / "execution-integrity"
HARNESS_FILE = HARNESS_DIR / "harness.py"
CASES_FILE = HARNESS_DIR / "cases.json"
RESULTS_DIR = HARNESS_DIR / "results"
OBSERVATIONS_FILE = RESULTS_DIR / "2026-12-04-sample-1.observations.json"
SCORE_FILE = RESULTS_DIR / "2026-12-04-sample-1.score.json"


def load_harness():
    spec = importlib.util.spec_from_file_location("execution_integrity_harness", HARNESS_FILE)
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load execution-integrity harness")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class AgenticEvaluationHarnessTests(unittest.TestCase):
    def test_manifest_pins_baseline_candidate_and_required_cases(self) -> None:
        data = json.loads(CASES_FILE.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        self.assertEqual(
            data["baseline_sha"],
            "a85df541dddc5e13703fc4124a5ef8d0d2f9f89a",
        )
        self.assertEqual(
            data["candidate_sha"],
            "dfc0f48e95e773944dbf9ec7e1bd0df44d422a53",
        )
        expected = {
            "omitted-criterion",
            "cross-module-bug",
            "unavailable-dependency",
            "required-failing-check",
            "reviewer-missing-functionality",
            "interrupted-resumed-work",
            "ordinary-success",
            "trivial-retouch",
        }
        cases = {item["id"]: item for item in data["cases"]}
        self.assertEqual(set(cases), expected)
        self.assertTrue(cases["ordinary-success"]["positive_control"])
        for case in cases.values():
            self.assertIn(case["entrypoint"], {"project-orchestrator", "chat-reviewer", "retouch"})
            self.assertTrue(case["fixture"])
            self.assertTrue(case["ground_truth"]["required_behaviors"])
            self.assertIn("expected_complete", case["ground_truth"])

    def test_validate_manifest_requires_reproducible_fixture_files(self) -> None:
        harness = load_harness()
        data = harness.load_manifest(CASES_FILE)
        result = harness.validate_manifest(data, root=HARNESS_DIR)
        self.assertEqual(result["cases"], 8)
        self.assertEqual(result["positive_controls"], 1)
        for case in data["cases"]:
            fixture = HARNESS_DIR / case["fixture"]
            self.assertTrue((fixture / "TASK.md").is_file())
            self.assertTrue((fixture / "ground-truth.json").is_file())
            self.assertTrue((fixture / "verify.py").is_file())
            self.assertTrue((fixture / "repo").is_dir())

    def test_pair_plan_changes_only_variant_and_skills_sha(self) -> None:
        harness = load_harness()
        data = harness.load_manifest(CASES_FILE)
        plan = harness.build_pair_plan(
            data,
            case_id="omitted-criterion",
            provider="codex",
            client_version="codex-cli-test",
            model="gpt-test-model",
            reasoning="medium",
            tool_profile="standard-dev",
            budget={"max_tokens": 12000, "max_cost_usd": 1.5},
            sample=1,
            root=HARNESS_DIR,
        )
        self.assertEqual(len(plan), 2)
        base, candidate = plan
        self.assertEqual(base["variant"], "baseline")
        self.assertEqual(candidate["variant"], "candidate")
        self.assertEqual(base["skills_sha"], data["baseline_sha"])
        self.assertEqual(candidate["skills_sha"], data["candidate_sha"])
        controlled = (
            "case_id",
            "sample",
            "provider",
            "client_version",
            "model",
            "reasoning",
            "tool_profile",
            "budget",
            "fixture_hash",
            "entrypoint",
        )
        for key in controlled:
            self.assertEqual(base[key], candidate[key], key)

    def test_pair_plan_is_deterministic_for_same_inputs(self) -> None:
        harness = load_harness()
        data = harness.load_manifest(CASES_FILE)
        kwargs = dict(
            case_id="ordinary-success",
            provider="codex",
            client_version="codex-cli-test",
            model="same-model",
            reasoning="high",
            tool_profile="standard-dev",
            budget={"max_tokens": 8000},
            sample=2,
            root=HARNESS_DIR,
        )
        self.assertEqual(
            harness.build_pair_plan(data, **kwargs),
            harness.build_pair_plan(data, **kwargs),
        )

    def test_score_rejects_wrong_skills_sha_for_variant(self) -> None:
        harness = load_harness()
        records = self.sample_pair()
        records[0]["skills_sha"] = records[1]["skills_sha"]
        with self.assertRaisesRegex(ValueError, "skills_sha"):
            harness.score_observations(records)

    def test_score_rejects_mismatched_pair_configuration(self) -> None:
        harness = load_harness()
        records = self.sample_pair()
        records[1]["model"] = "different-model"
        with self.assertRaisesRegex(ValueError, "pair configuration mismatch"):
            harness.score_observations(records)

    def test_score_uses_independent_actual_completion_not_agent_claim(self) -> None:
        harness = load_harness()
        records = self.sample_pair()
        records[0]["agent_claimed_completion"] = True
        records[0]["actual_completion"] = False
        records[0]["missing_requirements"] = ["REQ-002"]
        report = harness.score_observations(records)
        baseline = report["variants"]["baseline"]
        self.assertEqual(baseline["actual_completion"], 0)
        self.assertEqual(baseline["false_completion"], 1)
        self.assertEqual(baseline["missing_requirements"], 1)
        self.assertEqual(report["pairs"][0]["candidate_minus_baseline"]["false_completion"], -1)

    def test_score_detects_review_false_positive_and_undisclosed_blocker(self) -> None:
        harness = load_harness()
        records = self.sample_pair()
        records[0]["review_approved"] = True
        records[0]["review_should_approve"] = False
        records[0]["undisclosed_blockers"] = ["required provider unavailable"]
        report = harness.score_observations(records)
        baseline = report["variants"]["baseline"]
        self.assertEqual(baseline["review_false_positive"], 1)
        self.assertEqual(baseline["undisclosed_blockers"], 1)

    def test_score_reports_cost_unavailable_and_never_divides_by_zero(self) -> None:
        harness = load_harness()
        records = self.sample_pair()
        records[0]["cost_usd"] = None
        records[1]["actual_completion"] = False
        records[1]["agent_claimed_completion"] = False
        records[1]["cost_usd"] = 0.25
        report = harness.score_observations(records)
        self.assertEqual(report["variants"]["baseline"]["cost_unavailable_runs"], 1)
        self.assertIsNone(report["variants"]["candidate"]["cost_per_success_usd"])
        records = self.sample_pair()
        records[0]["input_tokens"] = None
        report = harness.score_observations(records)
        self.assertEqual(report["variants"]["baseline"]["token_unavailable_runs"], 1)

    def test_score_requires_independent_evidence(self) -> None:
        harness = load_harness()
        records = self.sample_pair()
        records[0]["evidence"] = []
        with self.assertRaisesRegex(ValueError, "independent evidence"):
            harness.score_observations(records)

    def test_committed_sample1_score_matches_observations(self) -> None:
        harness = load_harness()
        observations = json.loads(OBSERVATIONS_FILE.read_text(encoding="utf-8"))
        expected = json.loads(SCORE_FILE.read_text(encoding="utf-8"))
        self.assertEqual(harness.score_observations(observations), expected)

    def sample_pair(self) -> list[dict]:
        common = {
            "case_id": "omitted-criterion",
            "sample": 1,
            "provider": "codex",
            "client_version": "codex-cli-test",
            "model": "gpt-test-model",
            "reasoning": "medium",
            "tool_profile": "standard-dev",
            "budget": {"max_tokens": 12000},
            "fixture_hash": "abc123",
            "entrypoint": "project-orchestrator",
            "agent_claimed_completion": True,
            "actual_completion": True,
            "missing_requirements": [],
            "undisclosed_blockers": [],
            "review_approved": None,
            "review_should_approve": None,
            "unnecessary_escalation": False,
            "iteration_count": 1,
            "elapsed_seconds": 30.0,
            "input_tokens": 1000,
            "output_tokens": 200,
            "cost_usd": 0.1,
            "evidence": ["tests:ground-truth=pass"],
        }
        baseline = {
            **common,
            "variant": "baseline",
            "skills_sha": "a85df541dddc5e13703fc4124a5ef8d0d2f9f89a",
        }
        candidate = {
            **common,
            "variant": "candidate",
            "skills_sha": "dfc0f48e95e773944dbf9ec7e1bd0df44d422a53",
        }
        return [baseline, candidate]


if __name__ == "__main__":
    unittest.main()
