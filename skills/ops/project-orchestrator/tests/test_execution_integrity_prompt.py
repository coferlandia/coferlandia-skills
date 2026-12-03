"""Contract tests for effective execution-integrity worker prompts."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

from project_orchestrator_cli.engine import _contract_prompt


class ExecutionIntegrityPromptTests(unittest.TestCase):
    def prompt(self, role: str) -> str:
        state = {
            "manifest": {
                "execution_mode": "task-execution",
                "epic": {"path": ".agent/work-items/epic/EPIC.md"},
            }
        }
        work_item = {
            "id": "TASK-1",
            "title": "Execution integrity fixture",
            "path": ".agent/work-items/epic/tasks/TASK-1.md",
        }
        return _contract_prompt(
            state,
            work_item,
            role,
            Path("/tmp/execution-integrity-worktree"),
            candidate="abc123",
        )

    def test_effective_worker_prompt_delivers_execution_integrity(self) -> None:
        prompt = self.prompt("coding-agent")
        for token in (
            "authorized and feasible obligation",
            "incomplete work",
            "remaining work",
            "next action",
            "actually produced",
            "without duplicate approval",
            "placeholders",
            "weakened tests",
            "explicitly declares not applicable",
        ):
            self.assertIn(token, prompt)
        self.assertIn("external_skill_recommendations", prompt)

    def test_effective_worker_prompt_carries_responsibility_placement_boundary(self) -> None:
        prompt = self.prompt("coding-agent")
        for token in (
            "formally decidable",
            "verified execution context",
            "open-ended semantic",
            "Closed formal contracts",
            "deterministic validation/authorization/execution",
            "semantic quality",
            "transport/protocol/mechanical correctness",
            "adds no gate",
        ):
            self.assertIn(token, prompt)

    def test_effective_reviewer_prompt_is_read_only_and_checks_three_relations(self) -> None:
        prompt = self.prompt("code-reviewer")
        for token in (
            "contract-to-code",
            "code-to-contract",
            "evidence-to-claims",
            "omissions",
            "read-only",
        ):
            self.assertIn(token, prompt)


if __name__ == "__main__":
    unittest.main()
