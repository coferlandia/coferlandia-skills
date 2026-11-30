"""Contract coverage for risk-proportionate security architecture decisions."""
from __future__ import annotations

import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
ARCHITECT = ROOT / "skills" / "engineering" / "the-architect"


class SecurityProportionalityContractTests(unittest.TestCase):
    def text(self, relative: str) -> str:
        return (ARCHITECT / relative).read_text(encoding="utf-8")

    def test_architect_owns_proportional_security_without_parallel_gate(self) -> None:
        skill = self.text("SKILL.md")
        policy = self.text("references/security-proportionality.md")
        gate = self.text("references/architecture-gate.md")
        method = self.text("references/assessment-method.md")

        self.assertIn("security-proportionality.md", skill)
        self.assertIn("security-proportionality.md", gate)
        self.assertIn("security-proportionality.md", method)

        for token in (
            "concrete risk",
            "simplest sufficient",
            "lifecycle cost",
            "new failure modes",
            "Before → After → Removed",
            "residual risk",
            "review trigger",
            "act-now",
            "plan-soon",
            "monitor",
            "accept",
            "no-action",
        ):
            self.assertIn(token, policy)

        for guarantee in (
            "authorization",
            "isolation",
            "least privilege",
            "privacy",
            "integrity",
            "recoverability",
            "fail-closed",
        ):
            self.assertIn(guarantee, policy)

        self.assertIn("No new security gate", policy)
        self.assertIn("No scoring system", policy)
        self.assertIn("No compliance engine", policy)
        self.assertIn("consumer-owned", policy)
        self.assertIn("evidence", policy)

    def test_policy_reuses_existing_architecture_gate_states(self) -> None:
        gate = self.text("references/architecture-gate.md")
        self.assertIn("Status: required | passed | blocked | not-required", gate)
        self.assertNotIn("security-required | security-passed", gate)


if __name__ == "__main__":
    unittest.main()
