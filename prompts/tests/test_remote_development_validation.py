import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROMPT = ROOT / "prompts" / "chat-coder.md"
PROTOCOL = ROOT / "_protocol" / "delivery" / "DEVELOPMENT_VALIDATION.md"
READY = ROOT / "_protocol" / "delivery" / "READY_FOR_CI.md"


class ChatCoderRemoteDevelopmentTests(unittest.TestCase):
    def test_chat_coder_prefers_local_then_repository_owned_remote_development(self):
        text = PROMPT.read_text(encoding="utf-8")
        self.assertIn("### Execution backends for Development validation", text)
        self.assertIn("Prefer direct execution", text)
        self.assertIn(".coferlandia/development/validation.json", text)
        self.assertIn("coferlandia-ci-adapter", text)
        self.assertIn("delegate only the minimum bootstrap", text)
        self.assertIn("exact current PR head SHA", text)
        self.assertIn("current Development contract fingerprint", text)
        self.assertIn("Block only when no authorized Development execution backend", text)

    def test_remote_bootstrap_requires_separate_repository_need_and_approval(self):
        text = PROMPT.read_text(encoding="utf-8")
        protocol = PROTOCOL.read_text(encoding="utf-8")
        self.assertIn("explicit control-authority approval for a repository-owned need", text)
        self.assertIn("unavailable execution environment alone does not authorize adaptation", text)
        self.assertIn("separately from ordinary work-item implementation authority", protocol)
        self.assertIn("existing authorized local/dedicated execution cannot satisfy", protocol)
        self.assertIn("stable capability boundary", protocol)
        self.assertIn("demonstrated cross-project need and separate approval", protocol)

    def test_exact_head_dispatch_is_bounded_fallback_not_qualification(self):
        text = PROMPT.read_text(encoding="utf-8")
        protocol = PROTOCOL.read_text(encoding="utf-8")
        self.assertIn("exact-head dispatch fallback", text)
        self.assertIn("repository-declared trusted control ref", text)
        self.assertIn("workflow-dispatch-exact-head", protocol)
        self.assertIn("current PR head equals the requested candidate SHA", protocol)
        self.assertIn("normal PR-event path remains preferred", protocol)
        self.assertIn("candidate branch as the workflow control ref", protocol)

    def test_remote_development_never_substitutes_for_qualification(self):
        text = PROMPT.read_text(encoding="utf-8")
        protocol = PROTOCOL.read_text(encoding="utf-8")
        ready = READY.read_text(encoding="utf-8")
        self.assertIn("Remote Development validation is still **Development**", text)
        self.assertIn("must not invoke or reuse Qualification merely as a workaround", text)
        self.assertIn("It is **not Qualification**", protocol)
        self.assertIn("Remote Development validation", ready)
        self.assertIn("exact Candidate SHA", ready)

    def test_remote_gate_does_not_implicitly_cover_required_adjuncts(self):
        protocol = " ".join(PROTOCOL.read_text(encoding="utf-8").split())
        ready = READY.read_text(encoding="utf-8")
        for token in (
            "not automatically every applicable repository-owned Development obligation",
            "approved repository/work contract requires additional checks",
            "exact workflow/job/check or command identity",
            "candidate binding, accepted result and authorized execution route",
            "Missing or ambiguous applicability/evidence fails closed",
            "do not infer obligations solely from observed workflows or branch-protection contexts",
            "do not substitute Qualification evidence for Development",
        ):
            self.assertIn(token, protocol)
        self.assertIn("every applicable cheap deterministic development check", ready)
        self.assertIn("no applicable required development check is failing, skipped, unknown", ready)

    def test_label_lifecycle_respects_repository_pre_submission_review(self):
        prompt = " ".join(PROMPT.read_text(encoding="utf-8").split())
        protocol = " ".join(PROTOCOL.read_text(encoding="utf-8").split())
        for phrase in (
            "repository-declared pre-submission review",
            "freeze the exact candidate",
            "current Development-controller review before submission",
            "rerun_on_synchronize: false",
            "remove the label before publishing a correction",
            "rerun_on_synchronize: true",
            "keep the label through bounded, atomically published correction candidates",
            "remove the label before writing READY_FOR_CI",
        ):
            self.assertIn(phrase, protocol)
        self.assertIn("follow the canonical label lifecycle", prompt)
        self.assertNotIn("Keep the label through bounded, atomically published correction candidates", prompt)

    def test_remote_workflow_authority_is_fail_closed(self):
        protocol = PROTOCOL.read_text(encoding="utf-8")
        for token in (
            "github.event.pull_request.head.sha",
            "contents: read",
            "never writes the durable `READY_FOR_CI`",
            "stale",
            "superseded",
            "Development fingerprint",
            "self-hosted runners",
        ):
            self.assertIn(token, protocol)


if __name__ == "__main__":
    unittest.main()
