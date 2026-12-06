import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROMPTS = ROOT / "prompts"


class ChatReviewerContractTests(unittest.TestCase):
    def setUp(self):
        self.text = (PROMPTS / "chat-reviewer.md").read_text(encoding="utf-8")
        self.registry = json.loads((PROMPTS / "registry.json").read_text(encoding="utf-8"))
        self.contract = (ROOT / "_protocol" / "delivery" / "INDEPENDENT_REVIEW.md").read_text(encoding="utf-8")
        self.guide = (ROOT / "SKILLS-GUIDE.md").read_text(encoding="utf-8")

    def test_reviewer_is_registered_as_explicit_review_stage(self):
        reviewer = next(item for item in self.registry["prompts"] if item["id"] == "chat-reviewer")
        self.assertEqual(reviewer["stage"], "review")
        self.assertEqual(reviewer["aliases"], ["chat reviewer", "chat-reviewer"])
        self.assertNotIn("chat reviewer", self.registry["composition"]["standalone_defaults"])
        self.assertNotIn("chat-reviewer", self.registry["composition"]["standalone_defaults"])

    def test_reviewer_is_read_only_and_does_not_create_validation_evidence(self):
        self.assertIn("Operate read-only on repository contents and Git state", self.text)
        self.assertIn("The only allowed side effect is publishing the review", self.text)
        self.assertIn("does not create new validation evidence", self.text)
        self.assertIn("Do not modify code, documentation, Git state, or implementation artifacts", self.text)

    def test_reviewer_binds_verdict_to_exact_delta_and_contract(self):
        self.assertIn("authoritative work contract", self.text)
        self.assertIn("exact head and base identities", self.text)
        for token in (
            "<!-- independent-review:v1 -->",
            "Head reviewed:",
            "Base reviewed:",
            "Critical:",
            "Important:",
            "Completeness: COMPLETE | INCOMPLETE",
            "Ready: YES | NO",
        ):
            self.assertIn(token, self.contract)

    def test_reviewer_requires_zero_blockers_and_complete_scope(self):
        self.assertIn("Critical = 0", self.text)
        self.assertIn("Important = 0", self.text)
        self.assertIn("complete declared scope", self.text)
        self.assertIn("no contradiction with the current authoritative contract", self.text)
        self.assertIn("Missing evidence required to establish completeness", self.text)

    def test_reviewer_audits_contract_code_and_evidence_in_both_directions(self):
        for token in (
            "contract-to-code",
            "code-to-contract",
            "evidence-to-claims",
            "omission",
            "authoritative contract",
        ):
            self.assertIn(token, self.text)
        self.assertIn("does not create new validation evidence", self.text)

    def test_reviewer_checks_deterministic_control_and_semantic_delegation(self):
        text = self.text.lower()
        for token in (
            "formally decidable",
            "open-ended semantic",
            "closed formal contract",
            "verified execution context",
            "simpler boundary",
        ):
            self.assertIn(token, text)
        self.assertIn("deterministic", self.contract.lower())
        self.assertIn("semantic", self.contract.lower())

    def test_reviewer_resolves_canonical_publication_destination_in_order(self):
        ordered = (
            "explicitly requested publication destination",
            "explicit inline-only instruction",
            "resolved GitHub Issue work item",
            "GitHub pull request identified as the review target",
            "branch-only or local review",
        )
        positions = [self.text.index(token) for token in ordered]
        self.assertEqual(positions, sorted(positions))
        self.assertIn("even when the exact reviewed delta is a linked pull request", self.text)
        self.assertIn("Do not guess", self.text)
        self.assertIn("Do not publish to multiple destinations", self.text)
        self.assertIn("ambiguous GitHub repository, work item, candidate, or publication destination is a publication blocker", self.text)
        self.assertIn("do not fall through to another GitHub target or to the branch/local inline case", self.text)
        self.assertIn("Review = PUBLICATION_BLOCKED: <precise reason>", self.text)

    def test_reviewer_publishes_exactly_one_marked_verdict_when_destination_resolves(self):
        self.assertIn("Publish exactly one", self.text)
        self.assertIn("READY and NOT_READY", self.text)
        self.assertIn("<!-- independent-review:v1 -->", self.text)
        self.assertIn("actual published reference", self.text)

    def test_reviewer_fails_closed_when_resolved_destination_cannot_be_written(self):
        self.assertIn("publication blocker", self.text)
        self.assertIn("not a successful inline fallback", self.text)
        self.assertIn("without claiming durable publication", self.text)

    def test_reviewer_rechecks_exact_identity_before_publication(self):
        self.assertIn("Immediately before publication", self.text)
        self.assertIn("recheck", self.text.lower())
        self.assertIn("head and base", self.text.lower())

    def test_inline_review_keeps_canonical_marker_and_body(self):
        self.assertIn("inline review", self.text.lower())
        self.assertIn("canonical marker", self.text.lower())
        self.assertIn("canonical review body", self.text.lower())

    def test_skills_guide_describes_resolved_publication_not_optional_requested_publication(self):
        self.assertNotIn("optionally published to the requested canonical destination", self.guide)
        self.assertIn("resolved canonical destination", self.guide)

    def test_reviewer_stays_generic(self):
        for token in ("SecretarIA", "Flow Platform", "Sim-native", "cofer-vm-admin", "projects/2"):
            self.assertNotIn(token, self.text)


if __name__ == "__main__":
    unittest.main()
