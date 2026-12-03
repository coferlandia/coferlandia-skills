"""Focused regression coverage for #51 semantic GitHub audit chronology."""
from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

from project_orchestrator_cli.integration import _ensure_semantic_traceability


class FakeGitHub:
    def __init__(self, _repo: Path) -> None:
        self.comments_by_issue: dict[int, list[dict]] = {}

    def ensure_issue_comment(self, ref, marker: str, body: str) -> dict:
        comments = self.comments_by_issue.setdefault(ref.number, [])
        existing = next((item for item in comments if item["marker"] == marker), None)
        if existing is not None:
            return existing
        value = {"marker": marker, "body": body}
        comments.append(value)
        return value


def github_state() -> dict:
    return {
        "run_id": "run-51",
        "manifest": {
            "source": {"kind": "github", "repository": "acme/repo", "epic_issue": 1},
            "tasks": [
                {
                    "id": "TASK-2",
                    "issue": 2,
                    "title": "Implement classification",
                    "commits": [{"sha": "candidate-1", "kind": "candidate"}],
                }
            ],
        },
        "events": [
            {
                "at": "2026-12-02T12:00:00+00:00",
                "type": "TASK_CLAIM_ACQUIRED",
                "detail": {"task": "TASK-2", "claim_key": "task:github:acme/repo#2"},
            },
            {
                "at": "2026-12-02T12:01:00+00:00",
                "from": "COMPLETION_VERIFYING",
                "to": "CANDIDATE_PREPARING",
                "detail": {
                    "task": "TASK-2",
                    "test_evidence": {
                        "passed": True,
                        "status": "PASSED",
                        "diff_hash": "sha256:abc",
                        "checks": [
                            {"command": ["python", "-m", "unittest"], "returncode": 0}
                        ],
                    },
                },
            },
            {
                "at": "2026-12-02T12:02:00+00:00",
                "from": "CODING_RUNNING",
                "to": "CODING_REPORTED",
                "detail": {
                    "phase_id": "TASK-2",
                    "role": "coding-agent",
                    "status": "incomplete",
                    "scope_deviations": [
                        {
                            "material": True,
                            "reason": "Public compatibility decision requires escalation.",
                        }
                    ],
                },
            },
        ],
        "task_reviews": {
            "TASK-2": [
                {
                    "candidate_commit": "candidate-1",
                    "status": "approved",
                    "findings": [],
                }
            ]
        },
        "holistic_reviews": [
            {
                "candidate_commit": "candidate-1",
                "status": "changes_requested",
                "findings": [{"severity": "important", "reason": "cross-task mismatch"}],
            },
            {
                "candidate_commit": "candidate-2",
                "status": "approved",
                "findings": [],
            },
        ],
    }


class SemanticTraceabilityTests(unittest.TestCase):
    def test_retry_resume_is_idempotent_and_only_adds_missing_semantic_events(self) -> None:
        state = github_state()
        service = FakeGitHub(Path.cwd())

        with patch("project_orchestrator_cli.integration.GitHubService", return_value=service):
            _ensure_semantic_traceability(Path.cwd(), state, {})
            first = copy.deepcopy(service.comments_by_issue)
            _ensure_semantic_traceability(Path.cwd(), state, {})

        self.assertEqual(service.comments_by_issue, first)
        self.assertEqual(len(service.comments_by_issue[2]), 3)
        self.assertEqual(len(service.comments_by_issue[1]), 2)
        markers = [
            item["marker"]
            for comments in service.comments_by_issue.values()
            for item in comments
        ]
        self.assertTrue(any(":started:TASK-2" in marker for marker in markers))
        self.assertTrue(any(":validation:TASK-2:" in marker for marker in markers))
        self.assertTrue(any(":deviation:TASK-2:" in marker for marker in markers))
        self.assertEqual(sum(":holistic:" in marker for marker in markers), 2)
        self.assertFalse(any(":commit:" in marker for marker in markers))
        self.assertFalse(any(":ready:" in marker for marker in markers))

    def test_later_material_decision_appends_without_mutating_prior_evidence(self) -> None:
        state = github_state()
        service = FakeGitHub(Path.cwd())

        with patch("project_orchestrator_cli.integration.GitHubService", return_value=service):
            _ensure_semantic_traceability(Path.cwd(), state, {})
            before = copy.deepcopy(service.comments_by_issue[2])
            state["events"].append(
                {
                    "at": "2026-12-02T12:03:00+00:00",
                    "from": "CODING_RUNNING",
                    "to": "CODING_REPORTED",
                    "detail": {
                        "phase_id": "TASK-2",
                        "role": "coding-agent",
                        "status": "incomplete",
                        "scope_deviations": [
                            {
                                "material": True,
                                "reason": "A second reserved decision requires escalation.",
                            }
                        ],
                    },
                }
            )
            _ensure_semantic_traceability(Path.cwd(), state, {})

        self.assertEqual(service.comments_by_issue[2][: len(before)], before)
        self.assertEqual(len(service.comments_by_issue[2]), len(before) + 1)

    def test_local_mode_remains_github_independent(self) -> None:
        state = github_state()
        state["manifest"]["source"] = {"kind": "local"}

        with patch("project_orchestrator_cli.integration.GitHubService") as github:
            _ensure_semantic_traceability(Path.cwd(), state, {})

        github.assert_not_called()


if __name__ == "__main__":
    unittest.main()
