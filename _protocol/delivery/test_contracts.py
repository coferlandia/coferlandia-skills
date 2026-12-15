import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PROFILE = ROOT / "skills" / "meta" / "coferlandia-ci-adapter" / "scripts" / "coferlandia_ci_adapter_cli" / "profile.py"
FIXTURE = ROOT / "skills" / "meta" / "coferlandia-ci-adapter" / "tests" / "fixtures" / "secretaria-profile.json"


def module():
    spec = importlib.util.spec_from_file_location("ci_profile", PROFILE)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class DeliveryContractTests(unittest.TestCase):
    def test_shared_handoffs_have_required_identity(self):
        ready_ci = (Path(__file__).parent / "READY_FOR_CI.md").read_text(encoding="utf-8")
        for field in ("Issue:", "PR:", "Branch:", "Candidate SHA:", "Base SHA studied:", "Base SHA observed:", "Review Critical: 0", "Review Important: 0"):
            self.assertIn(field, ready_ci)
        ready_merge = (Path(__file__).parent / "READY_FOR_MERGE.md").read_text(encoding="utf-8")
        for field in ("Candidate SHA:", "Qualified base SHA:", "Effective candidate:", "Qualification strategy: LOCAL | GITHUB_NATIVE", "CI profile fingerprint:"):
            self.assertIn(field, ready_merge)
        ready_release = (Path(__file__).parent / "READY_FOR_RELEASE.md").read_text(encoding="utf-8")
        for field in (
            "Source ref:",
            "Source snapshot SHA:",
            "Candidate ref:",
            "Target ref:",
            "Release candidate SHA:",
            "Qualified base SHA:",
            "Effective candidate:",
            "Qualification strategy: LOCAL | GITHUB_NATIVE",
            "CI profile fingerprint:",
            "Included work:",
            "Review Critical: 0",
            "Review Important: 0",
        ):
            self.assertIn(field, ready_release)
        hotfix = (Path(__file__).parent / "HOTFIX.md").read_text(encoding="utf-8")
        for field in (
            "Primary issue:",
            "Resolution strategy: UNRESOLVED | PERMANENT | TEMPORARY_MITIGATION",
            "Permanent fix issue:",
            "Target ref:",
            "Candidate SHA:",
            "READY_FOR_CI evidence:",
            "Reason temporary:",
            "Temporary surfaces:",
            "Removal criteria:",
            "Qualification evidence:",
            "Release:",
        ):
            self.assertIn(field, hotfix)
        self.assertIn("HOTFIX_READY", hotfix)
        self.assertIn("HOTFIX_BLOCKED", hotfix)
        self.assertIn("distinct open follow-up work item", hotfix)
        self.assertIn("`UNRESOLVED` is allowed only", hotfix)
        self.assertIn("must never advance to `HOTFIX_READY` or `HOTFIX_COMPLETE`", hotfix)
        review = (Path(__file__).parent / "INDEPENDENT_REVIEW.md").read_text(encoding="utf-8")
        for field in ("<!-- independent-review:v1 -->", "Target:", "Head reviewed:", "Base reviewed:", "Critical:", "Important:", "Completeness: COMPLETE | INCOMPLETE", "Ready: YES | NO"):
            self.assertIn(field, review)
        self.assertIn("head or base identity change makes the prior verdict stale", review)

    def test_development_and_merge_handoffs_preserve_controlling_work_item_identity(self):
        ready_ci = (Path(__file__).parent / "READY_FOR_CI.md").read_text(encoding="utf-8")
        ready_merge = (Path(__file__).parent / "READY_FOR_MERGE.md").read_text(encoding="utf-8")
        self.assertIn("same controlling work-item identity", ready_ci)
        self.assertIn("before any repository-declared Qualification activation", ready_ci)
        self.assertIn("same controlling work-item identity", ready_merge)

    def test_merge_closeout_supports_authorized_partial_delivery(self):
        ready_merge = (Path(__file__).parent / "READY_FOR_MERGE.md").read_text(encoding="utf-8")
        merge_prompt = (ROOT / "prompts" / "merge.md").read_text(encoding="utf-8")
        ci_prompt = (ROOT / "prompts" / "ci.md").read_text(encoding="utf-8")
        prompt_index = (ROOT / "prompts" / "INDEX.md").read_text(encoding="utf-8")

        self.assertIn("Work-item closeout: CLOSE | KEEP_OPEN", ready_merge)
        self.assertIn("Closeout authority:", ready_merge)
        self.assertIn("absence", ready_merge.lower())
        self.assertIn("KEEP_OPEN", merge_prompt)
        self.assertIn("must remain open", merge_prompt)
        self.assertIn("must not", merge_prompt)
        self.assertIn("Project Done", merge_prompt)
        self.assertIn("CLOSEOUT_POLICY_CONFLICT", merge_prompt)
        self.assertIn("absence means `CLOSE`", merge_prompt)
        self.assertIn("already closed", merge_prompt)
        self.assertIn("already open", merge_prompt)
        self.assertIn("must not infer", ci_prompt)
        self.assertIn("Work-item closeout", ci_prompt)
        self.assertIn("KEEP_OPEN", prompt_index)
        self.assertIn("disposition", prompt_index.lower())

    def test_completed_development_never_waits_for_operational_lifecycle(self):
        protocol = (Path(__file__).parent / "DELIVERY_PROTOCOL.md").read_text(encoding="utf-8")
        ready_merge = (Path(__file__).parent / "READY_FOR_MERGE.md").read_text(encoding="utf-8")
        merge = (ROOT / "prompts" / "merge.md").read_text(encoding="utf-8")
        coder = (ROOT / "prompts" / "chat-coder.md").read_text(encoding="utf-8")
        skill = (ROOT / "skills" / "engineering" / "software-development" / "SKILL.md").read_text(encoding="utf-8")
        hotfix = (ROOT / "prompts" / "hotfix.md").read_text(encoding="utf-8")
        self.assertIn("## Immutable development closure rule", protocol)
        self.assertIn("Never wait for release, deployment, or post-deployment validation", protocol)
        self.assertIn("genuinely unfinished development scope", protocol)
        self.assertIn("independent operational work items", protocol)
        self.assertIn("new bug issue", protocol)
        self.assertIn("release/deploy/post-deploy", ready_merge)
        self.assertIn("release/deploy/post-deploy", merge)
        self.assertIn("Immutable development closure rule", coder)
        self.assertIn("Immutable development closure rule", skill)
        self.assertIn("before release or deployment", hotfix)

    def test_requalification_matrix_is_fail_closed(self):
        text = (Path(__file__).parent / "REQUALIFICATION.md").read_text(encoding="utf-8")
        self.assertIn("Development PR head changes", text)
        self.assertIn("Live-source release source/candidate SHA changes", text)
        self.assertIn("Frozen/materialized release source ref advances while candidate ref/SHA stays unchanged", text)
        self.assertIn("Frozen/materialized release candidate ref/SHA changes or is explicitly refreshed", text)
        self.assertIn("CI profile fingerprint changes", text)
        self.assertIn("Authoritative development base changes while Development head is unchanged", text)
        self.assertIn("READY_FOR_CI remains candidate-valid", text)
        self.assertIn("Qualification re-resolves the current authoritative base and effective/synthetic candidate", text)
        self.assertIn("DEVELOPMENT_RECONCILIATION_REQUIRED", text)
        self.assertIn("Release target/base changes", text)
        self.assertIn("Release manifest/included-work identity changes", text)
        self.assertIn("Old/cancelled/superseded remote run", text)
        self.assertIn("merge.md` never performs requalification", text)
        self.assertIn("`chat-release` and `local-release` also fail closed", text)
        self.assertIn("deliberately decouples the active release from later normal source-ref advancement", text)

    def test_secretaria_fixture_is_representable_without_controller_hardcoding(self):
        mod = module()
        data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        mod.validate_profile(data)
        fp = mod.profile_fingerprint(data)
        self.assertEqual(len(fp), 64)
        generic_controller_text = "\n".join(
            (ROOT / "prompts" / f"{name}.md").read_text(encoding="utf-8")
            for name in ("chat-planner", "chat-coder", "chat-reviewer", "ci", "merge", "chat-release", "hotfix")
        ) + (ROOT / "skills" / "engineering" / "local-ci" / "SKILL.md").read_text(encoding="utf-8")
        for project_specific in ("scripts/validate-all.sh", ".github/workflows/fast-ci.yml", "docs/development/hotfix-lane.md"):
            self.assertNotIn(project_specific, generic_controller_text)
            self.assertIn(project_specific, FIXTURE.read_text(encoding="utf-8"))

    def test_material_profile_changes_change_fingerprint(self):
        mod = module()
        data = json.loads(FIXTURE.read_text(encoding="utf-8"))
        base = mod.profile_fingerprint(data)
        changed = json.loads(json.dumps(data))
        changed["identity"]["base_sensitive"] = False
        self.assertNotEqual(base, mod.profile_fingerprint(changed))
        changed = json.loads(json.dumps(data))
        changed["github"]["gates"][0]["allowed_conclusions"].append("neutral")
        self.assertNotEqual(base, mod.profile_fingerprint(changed))

    def test_authorized_control_authority_contract_is_runtime_neutral(self):
        protocol = (Path(__file__).parent / "DELIVERY_PROTOCOL.md").read_text(encoding="utf-8")
        skill = (ROOT / "skills" / "engineering" / "software-development" / "SKILL.md").read_text(encoding="utf-8")
        manager = (ROOT / "skills" / "ops" / "coferlandia-project-manager" / "SKILL.md").read_text(encoding="utf-8")
        readme = (ROOT / "README.md").read_text(encoding="utf-8")

        for phrase in (
            "Authorized control authority",
            "Human-supervised",
            "Controller-supervised",
            "controller identity or runtime status",
            "plan or scope approval",
            "workspace assignment",
            "Git operations",
            "candidate identity",
            "independent review",
            "Integration authorization",
        ):
            self.assertIn(phrase, protocol)

        self.assertIn("authorized controller", skill)
        self.assertNotIn("In orchestrated mode, `project-orchestrator` owns", skill)
        self.assertNotIn("`project-orchestrator` assigns its own mandatory workspace in orchestrated mode", skill)
        self.assertIn("Execution mode: Human-supervised | Controller-supervised", manager)
        self.assertIn("Controller implementation: Project Orchestrator | <authorized controller identifier> | none", manager)
        self.assertIn("controllers consume the shared SDLC contracts", readme)

    def test_minimum_necessary_role_knowledge_keeps_lifecycle_with_the_caller(self):
        protocol = (Path(__file__).parent / "DELIVERY_PROTOCOL.md").read_text(encoding="utf-8")

        for phrase in (
            "Minimum Necessary Role Knowledge",
            "minimum **sufficient** contract, context, capabilities",
            "returns its own complete, incomplete, blocked, or interrupted result",
            "caller or authorized controller owns lifecycle",
            "transport does not transfer",
            "Prompt minimization is not a security boundary",
        ):
            self.assertIn(phrase, protocol)

    def test_synthetic_external_controller_fails_closed_without_explicit_capabilities(self):
        protocol = (Path(__file__).parent / "DELIVERY_PROTOCOL.md").read_text(encoding="utf-8")
        skill = (ROOT / "skills" / "engineering" / "software-development" / "SKILL.md").read_text(encoding="utf-8")

        for phrase in (
            "Synthetic external-controller conformance example",
            "do not grant commit, push, merge, close, or Integration authority",
            "Missing or ambiguous authority fails closed",
            "assigned workspace does not match",
            "reviewer is not independent",
            "candidate or required evidence is stale",
        ):
            self.assertIn(phrase, protocol)

        normalized_skill = " ".join(skill.replace("**", "").split())
        self.assertIn("Direct human exceptions remain human-only", normalized_skill)
        self.assertIn("never widens authority merely because a controller is external", normalized_skill)

    def test_bounded_analyst_is_optional_and_control_authority_owns_continuation(self):
        skill_root = ROOT / "skills" / "engineering" / "software-development"
        skill = (skill_root / "SKILL.md").read_text(encoding="utf-8")
        analyst = (skill_root / "references" / "bounded-analyst.md").read_text(encoding="utf-8")
        workflow = (ROOT / "integrations" / "hermes" / "WORKFLOW.md").read_text(encoding="utf-8")
        validation = (ROOT / "integrations" / "hermes" / "VALIDATION.md").read_text(encoding="utf-8")
        cases = json.loads((skill_root / "tests" / "cases.json").read_text(encoding="utf-8"))
        self.assertIn("A detailed executable plan still routes directly to `coding-agent`", skill)
        self.assertIn("references/bounded-analyst.md", skill)
        for phrase in (
            "Only the authorized control authority selects the optional Analyst",
            "one grouped",
            "authorized controller owns",
            "do not select or dispatch other roles",
            "reconcile durable state first",
            "Resume the original blocked work only when",
            "explicitly approved revised contract and invalidation",
            "Independent review retains its distinct role",
        ):
            self.assertIn(phrase, analyst)
        self.assertIn("No Analyst is\nrequired by the native lifecycle.", workflow)
        self.assertIn("Done/archived status alone cannot resolve", workflow)
        self.assertIn("explicit authorized\nnative resume", workflow)
        self.assertIn("static contract assertions do not establish runtime PASS", validation)
        ids = {case["id"] for case in cases["evaluations"]}
        self.assertTrue({
            "detailed-plan-routes-to-coding-agent",
            "coding-agent-converges-low-impact-choice",
            "bounded-analyst-existing-blocker",
            "bounded-analyst-semantic-evidence",
            "bounded-analyst-unresolved-or-material-change",
            "bounded-analyst-interrupted-or-duplicate-evidence",
            "bounded-analyst-independent-review-rework",
        }.issubset(ids))

    def test_hermes_protected_review_publication_preserves_native_and_delivery_gates(self):
        workflow = (ROOT / "integrations" / "hermes" / "WORKFLOW.md").read_text(encoding="utf-8")
        validation = (ROOT / "integrations" / "hermes" / "VALIDATION.md").read_text(encoding="utf-8")
        development = workflow.split("### Development execution", 1)[1].split("### Review execution", 1)[0]
        self.assertIn("DEVELOPMENT_VALIDATION.md", development)
        self.assertIn("-> repository-required pre-submission Development review (when declared)", development)
        self.assertLess(development.index("-> repository-required pre-submission Development review"), development.index("-> Development validation"))
        self.assertLess(development.index("-> Development controller's required holistic review/evidence"), development.index("-> durable READY_FOR_CI"))
        self.assertIn("A scheduled request is not readiness", development)
        self.assertIn("verified the actual durable", development)
        self.assertIn("-> durable READY_FOR_CI\n-> Hermes first-class independent review lane", development)
        protected = workflow.split("#### Protected controller publication", 1)[1].split("#### Review accepted", 1)[0]
        for phrase in (
            "explicit inline-only instruction",
            "durable native result",
            "Before the native transition",
            "enforceable continuation",
            "After positive settlement",
            "run claimed from review",
            "exact unchanged canonical body once",
            "authenticated publication and readback",
            "Do not schedule/unblock the Reviewer",
            "Before Qualification or",
            "authorized correction continuation",
            "Missing, foreign, stale, contradictory or uncertain",
            "Native dispatch or Done alone is not authority",
        ):
            self.assertIn(phrase, protected)
        self.assertLess(protected.index("Before the native transition"), protected.index("After positive settlement"))
        accepted = workflow.split("#### Review accepted", 1)[1].split("#### Review requests changes", 1)[0]
        self.assertIn("Publish the canonical review at its required destination", accepted)
        self.assertIn("kanban_complete(", accepted)
        rejected = workflow.split("#### Review requests changes", 1)[1].split("## Card B", 1)[0]
        self.assertIn("kanban_request_changes(", rejected)
        self.assertIn("Before correction execution", rejected)
        self.assertIn("fresh `READY_FOR_CI`", rejected)
        entry = workflow.split("### Delivery entry checks", 1)[1].split("### Qualification and Integration", 1)[0]
        self.assertIn("canonical GitHub publication has been", entry)
        self.assertIn("publication fence is resolved", entry)
        self.assertIn("Card A being `done` is not one of these authority proofs", entry)
        self.assertIn("accepted and changes-requested outcomes", validation)
        self.assertIn("Static contract assertions do not prove", validation)

if __name__ == "__main__":
    unittest.main()
