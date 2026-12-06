"""Contract tests for effective execution-integrity worker prompts."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

from project_orchestrator_cli.engine import _contract_prompt


class ExecutionIntegrityPromptTests(unittest.TestCase):
    def prompt(
        self,
        role: str,
        *,
        candidate: str = "abc123",
        findings: list[dict[str, str]] | None = None,
        holistic: bool = False,
    ) -> str:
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
            candidate=candidate,
            findings=findings,
            holistic=holistic,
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

    def test_coding_agent_converges_and_returns_without_review_coordination(self) -> None:
        prompt = self.prompt("coding-agent")
        for token in (
            "Role assignment is final for this invocation",
            "simplest valid option",
            "materially new evidence",
            "Escalate material ambiguity or contradiction",
            "return the required agent-result.json protocol to the controller and terminate",
            "Do not select, invoke, or coordinate a reviewer",
        ):
            self.assertIn(token, prompt)

        for reviewer_only in (
            "contract-to-code",
            "code-to-contract",
            "evidence-to-claims",
            "Holistic Epic review:",
            "Candidate:",
            "Findings:",
        ):
            self.assertNotIn(reviewer_only, prompt)

    def test_fix_agent_receives_findings_but_not_reviewer_responsibility(self) -> None:
        prompt = self.prompt(
            "fix-agent",
            findings=[{"severity": "important", "summary": "Fix me"}],
        )
        self.assertIn("Fix scope: assigned work item", prompt)
        self.assertIn("Fix me", prompt)
        self.assertIn("return the required agent-result.json protocol to the controller and terminate", prompt)
        self.assertIn("Do not select, invoke, or coordinate a reviewer", prompt)
        self.assertNotIn("contract-to-code", prompt)
        self.assertNotIn("evidence-to-claims", prompt)

    def test_completion_verifier_omits_review_only_context(self) -> None:
        prompt = self.prompt("completion-verifier")
        for reviewer_only in (
            "Holistic Epic review:",
            "Candidate:",
            "Findings:",
            "contract-to-code",
            "code-to-contract",
            "evidence-to-claims",
        ):
            self.assertNotIn(reviewer_only, prompt)
        for required in (
            "Contract coverage:",
            "For coding/completion only:",
            "Return the required agent-result.json protocol as the final JSON object.",
        ):
            self.assertIn(required, prompt)
        self.assertNotIn("Role assignment is final for this invocation", prompt)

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
        ):
            self.assertIn(token, prompt)
        self.assertNotIn("responsibility-placement finding", prompt)

    def test_effective_reviewer_prompt_is_read_only_and_checks_three_relations(self) -> None:
        prompt = self.prompt("code-reviewer")
        for token in (
            "contract-to-code",
            "code-to-contract",
            "evidence-to-claims",
            "omissions",
            "read-only",
            "Holistic Epic review: no",
            "Candidate: abc123",
            "responsibility-placement finding",
        ):
            self.assertIn(token, prompt)


if __name__ == "__main__":
    unittest.main()
