"""Contract-coverage regression tests for project-orchestrator."""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))


class ContractCoverageTests(unittest.TestCase):
    def manifest(self) -> dict:
        return {
            "schema_version": 2,
            "execution_mode": "task-execution",
            "source": {"kind": "local", "tracking": "local", "contract_revision": 2},
            "epic": {"id": "EPIC-1", "path": "EPIC.md"},
            "tasks": [
                {"id": "TASK-A", "path": "TASK-A.md", "depends_on": []},
                {"id": "TASK-B", "path": "TASK-B.md", "depends_on": ["TASK-A"]},
            ],
        }

    def coverage(self) -> dict:
        return {
            "version": 1,
            "requirements": [
                {
                    "id": "REQ-001",
                    "source": "Preserve protected-path security behavior.",
                    "disposition": "assigned",
                    "tasks": ["TASK-A"],
                },
                {
                    "id": "REQ-002",
                    "source": "Preserve the cross-task compatibility invariant.",
                    "disposition": "assigned",
                    "tasks": ["TASK-A", "TASK-B"],
                },
                {
                    "id": "REQ-003",
                    "source": "Migration verification does not apply to this non-migration.",
                    "disposition": "not-applicable",
                    "tasks": [],
                    "reason": "Source contract explicitly says no migration is involved.",
                },
            ],
        }

    def test_task_execution_requires_contract_coverage(self) -> None:
        from project_orchestrator_cli.contracts import ValidationError
        from project_orchestrator_cli.work_items import validate_manifest

        with self.assertRaisesRegex(ValidationError, "contract coverage"):
            validate_manifest(self.manifest())

    def test_contract_coverage_rejects_duplicate_or_unknown_assignments(self) -> None:
        from project_orchestrator_cli.contracts import ValidationError
        from project_orchestrator_cli.work_items import validate_manifest

        duplicate = self.manifest()
        coverage = self.coverage()
        coverage["requirements"].append(dict(coverage["requirements"][0]))
        duplicate["contract_coverage"] = coverage
        with self.assertRaisesRegex(ValidationError, "duplicate requirement"):
            validate_manifest(duplicate)

        unknown = self.manifest()
        coverage = self.coverage()
        coverage["requirements"][0]["tasks"] = ["TASK-MISSING"]
        unknown["contract_coverage"] = coverage
        with self.assertRaisesRegex(ValidationError, "unknown task"):
            validate_manifest(unknown)

    def test_authorized_not_applicable_requirement_is_valid(self) -> None:
        from project_orchestrator_cli.work_items import validate_manifest

        value = self.manifest()
        value["contract_coverage"] = self.coverage()
        result = validate_manifest(value)
        self.assertEqual(result["tasks"][0]["requirement_ids"], ["REQ-001", "REQ-002"])
        self.assertEqual(result["tasks"][1]["requirement_ids"], ["REQ-002"])
        self.assertEqual(
            result["contract_coverage"]["requirements"][2]["disposition"],
            "not-applicable",
        )

    def test_completion_result_rejects_duplicate_masking_omission_and_missing_evidence(self) -> None:
        from project_orchestrator_cli.engine import _role_result_errors

        expected = [
            {"id": "REQ-001", "source": "one", "disposition": "assigned", "tasks": ["TASK-A"]},
            {"id": "REQ-002", "source": "two", "disposition": "assigned", "tasks": ["TASK-A"]},
        ]
        result = {
            "status": "completed",
            "remaining_work": [],
            "blockers": [],
            "tests": [],
            "requirement_completion": [
                {"criterion": "REQ-001", "status": "satisfied", "evidence": ["test:a"]},
                {"criterion": "REQ-001", "status": "satisfied", "evidence": ["test:a"]},
            ],
        }
        errors = _role_result_errors(
            "completion-verifier",
            result,
            expected_requirements=expected,
        )
        self.assertTrue(any("duplicate" in item for item in errors), errors)
        self.assertTrue(any("missing" in item for item in errors), errors)

        result["requirement_completion"] = [
            {"criterion": "REQ-001", "status": "satisfied", "evidence": []},
            {"criterion": "REQ-002", "status": "satisfied", "evidence": ["test:b"]},
        ]
        errors = _role_result_errors(
            "completion-verifier",
            result,
            expected_requirements=expected,
        )
        self.assertTrue(any("evidence" in item for item in errors), errors)

        result["requirement_completion"] = [
            {"criterion": "REQ-001", "status": "satisfied", "evidence": ["test:a"]},
            {"criterion": "REQ-999", "status": "satisfied", "evidence": ["test:invented"]},
        ]
        errors = _role_result_errors(
            "completion-verifier",
            result,
            expected_requirements=expected,
        )
        self.assertTrue(any("unknown" in item for item in errors), errors)
        self.assertTrue(any("missing" in item for item in errors), errors)

    def test_completion_result_accepts_exact_satisfied_contract(self) -> None:
        from project_orchestrator_cli.engine import _role_result_errors

        expected = [
            {"id": "REQ-001", "source": "one", "disposition": "assigned", "tasks": ["TASK-A"]},
            {"id": "REQ-002", "source": "two", "disposition": "assigned", "tasks": ["TASK-A"]},
        ]
        result = {
            "status": "completed",
            "remaining_work": [],
            "blockers": [],
            "tests": [],
            "requirement_completion": [
                {"criterion": "REQ-001", "status": "satisfied", "evidence": ["test:a"]},
                {"criterion": "REQ-002", "status": "satisfied", "evidence": ["file:src/a.py"]},
            ],
        }
        self.assertEqual(
            _role_result_errors(
                "completion-verifier",
                result,
                expected_requirements=expected,
            ),
            [],
        )

    def test_materialization_parses_bounded_contract_coverage_marker(self) -> None:
        from project_orchestrator_cli.materialization import (
            CONTRACT_COVERAGE_MARKER,
            _contract_coverage_from_analysis,
        )

        coverage = self.coverage()
        analysis = (
            "# Analysis\n\n## Traceability\n\n"
            + CONTRACT_COVERAGE_MARKER
            + "\n" + ("`" * 3) + "json\n"
            + json.dumps(coverage)
            + "\n" + ("`" * 3) + "\n"
        )
        self.assertEqual(_contract_coverage_from_analysis(analysis), coverage)
        with self.assertRaisesRegex(Exception, "exactly one contract coverage marker"):
            _contract_coverage_from_analysis(
                analysis + "\n" + CONTRACT_COVERAGE_MARKER
            )

    def test_reviewer_prompt_includes_assigned_and_holistic_coverage(self) -> None:
        from project_orchestrator_cli.engine import _contract_prompt

        manifest = self.manifest()
        manifest["contract_coverage"] = self.coverage()
        state = {"manifest": manifest}
        task_prompt = _contract_prompt(
            state,
            manifest["tasks"][0],
            "code-reviewer",
            Path("/tmp/worktree"),
            candidate="abc",
        )
        self.assertIn("REQ-001", task_prompt)
        self.assertIn("REQ-002", task_prompt)
        self.assertNotIn("REQ-003", task_prompt)
        self.assertIn("verify requirement evidence", task_prompt.lower())

        holistic_prompt = _contract_prompt(
            state,
            {"id": "EPIC-REVIEW", "title": "Epic", "path": "EPIC.md"},
            "code-reviewer",
            Path("/tmp/worktree"),
            candidate="abc",
            holistic=True,
        )
        self.assertIn("REQ-001", holistic_prompt)
        self.assertIn("REQ-002", holistic_prompt)
        self.assertIn("REQ-003", holistic_prompt)
        self.assertIn("TASK-A", holistic_prompt)
        self.assertIn("TASK-B", holistic_prompt)

    def test_analyst_contract_requires_source_to_task_coverage(self) -> None:
        skills_root = SKILL.parents[1]
        skill = (skills_root / "engineering" / "software-development" / "SKILL.md").read_text(encoding="utf-8")
        cases = (skills_root / "engineering" / "software-development" / "tests" / "cases.json").read_text(encoding="utf-8")
        self.assertIn("coferlandia-contract-coverage:v1", skill)
        self.assertIn("mandatory source obligation", skill.lower())
        self.assertIn("analyst-contract-coverage", cases)
        self.assertIn("reviewer-contract-coverage-evidence", cases)


if __name__ == "__main__":
    unittest.main()
