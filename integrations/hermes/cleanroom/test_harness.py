from __future__ import annotations

import importlib.util
import json
import os
import sys
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path


HARNESS_PATH = Path(__file__).with_name("harness.py")
SPEC = importlib.util.spec_from_file_location("hermes_cleanroom_harness", HARNESS_PATH)
assert SPEC and SPEC.loader
harness = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = harness
SPEC.loader.exec_module(harness)


class CleanroomHarnessTests(unittest.TestCase):
    def test_synthetic_run_slug_accepts_digits_only(self):
        self.assertEqual(harness.synthetic_run_slug("12345"), "cleanroom-12345")
        for bad in ("", "../1", "abc", "1/main", "1 2"):
            with self.assertRaises(ValueError):
                harness.synthetic_run_slug(bad)

    def test_owned_branch_name_accepts_only_run_owned_fixture_branches(self):
        self.assertTrue(harness.owned_branch_name("cleanroom/123/base", "123"))
        self.assertTrue(harness.owned_branch_name("cleanroom/123/work", "123"))
        self.assertFalse(harness.owned_branch_name("main", "123"))
        self.assertFalse(harness.owned_branch_name("cleanroom/124/work", "123"))
        self.assertFalse(harness.owned_branch_name("cleanroom/123/extra", "123"))

    def test_safe_child_rejects_path_escape(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self.assertTrue(harness.safe_child(root, root / "owned" / "file"))
            self.assertFalse(harness.safe_child(root, root.parent / "other"))

    def test_redaction_removes_all_known_secret_values(self):
        text = "alpha TOKEN_A beta TOKEN_B"
        redacted = harness.redact_text(text, ["TOKEN_A", "TOKEN_B"])
        self.assertNotIn("TOKEN_A", redacted)
        self.assertNotIn("TOKEN_B", redacted)
        self.assertEqual(redacted.count("[REDACTED]"), 2)

    def test_command_runner_never_records_secret_output(self):
        report = harness.EvidenceReport(mode="controller-supervised")
        secret = "cleanroom-secret-123"
        runner = harness.CommandRunner(report, [secret], dict(os.environ))
        runner.run(
            "secret-output-probe",
            [sys.executable, "-c", f"print({secret!r})"],
            record_output=True,
        )
        self.assertNotIn(secret, report.events[-1].detail)
        self.assertIn("[REDACTED]", report.events[-1].detail)

    def test_dotenv_line_rejects_multiline_secret(self):
        with self.assertRaises(ValueError):
            harness.dotenv_line("TOKEN", "one\ntwo")
        self.assertEqual(harness.dotenv_line("TOKEN", "abc"), 'TOKEN="abc"\n')

    def test_required_unverified_property_blocks_pass(self):
        report = harness.EvidenceReport(mode="controller-supervised")
        for prop in harness.PROPERTY_IDS:
            report.set_property(prop, "PASS")
        report.set_property("P08", "UNVERIFIED")
        report.cleanroom_code = "CLEANROOM_PASS"
        report.cleanup = "PASS"
        payload = report.to_json_obj()
        self.assertEqual(payload["conformance_status"], "UNVERIFIED")
        self.assertEqual(payload["cleanroom_code"], "CLEANROOM_CONFORMANCE_FAILED")
        self.assertFalse(harness.report_can_pass(report.properties, harness.CONTROLLER_REQUIRED))

    def test_all_required_pass_allows_cleanroom_pass(self):
        report = harness.EvidenceReport(mode="controller-supervised")
        for prop in harness.PROPERTY_IDS:
            report.set_property(prop, "PASS")
        report.cleanroom_code = "CLEANROOM_PASS"
        report.cleanup = "PASS"
        payload = report.to_json_obj()
        self.assertEqual(payload["conformance_status"], "PASS")
        self.assertEqual(payload["cleanroom_code"], "CLEANROOM_PASS")

    def test_write_report_refuses_secret_leak(self):
        report = harness.EvidenceReport(mode="controller-supervised")
        report.events.append(harness.Event("bad-event", "FAIL", detail="leak-me"))
        with tempfile.TemporaryDirectory() as td:
            with self.assertRaises(RuntimeError):
                harness.write_report(report, Path(td), ["leak-me"])

    def test_write_report_is_deterministic_and_sanitized(self):
        report = harness.EvidenceReport(
            mode="controller-supervised",
            coferlandia_revision="a" * 40,
            provider="custom",
            model="synthetic-model",
            repository="example-org/example-repo",
        )
        report.cleanup = "PASS"
        report.events.append(harness.Event("probe", "PASS", returncode=0, detail="safe"))
        with tempfile.TemporaryDirectory() as td:
            out = Path(td)
            harness.write_report(report, out, ["not-present-secret"])
            first_json = (out / "hermes-cleanroom.json").read_bytes()
            first_md = (out / "hermes-cleanroom.md").read_bytes()
            harness.write_report(report, out, ["not-present-secret"])
            self.assertEqual(first_json, (out / "hermes-cleanroom.json").read_bytes())
            self.assertEqual(first_md, (out / "hermes-cleanroom.md").read_bytes())

    def test_validate_inputs_fails_closed_for_wrong_hermes_commit(self):
        report = harness.EvidenceReport(mode="controller-supervised")
        args = Namespace(
            mode="controller-supervised",
            confirm_disposable_writes="true",
            coferlandia_revision="a" * 40,
            hermes_commit="b" * 40,
            provider="custom",
            model="model",
            base_url="https://example.invalid/v1",
        )
        with self.assertRaises(harness.CleanroomFailed) as caught:
            harness.validate_inputs(args, report)
        self.assertEqual(caught.exception.code, "CLEANROOM_INSTALL_FAILED")

    def test_validate_inputs_requires_custom_base_url(self):
        report = harness.EvidenceReport(mode="controller-supervised")
        args = Namespace(
            mode="controller-supervised",
            confirm_disposable_writes="true",
            coferlandia_revision="a" * 40,
            hermes_commit=harness.HERMES_COMMIT,
            provider="custom",
            model="model",
            base_url="",
        )
        with self.assertRaises(harness.CleanroomBlocked) as caught:
            harness.validate_inputs(args, report)
        self.assertEqual(caught.exception.code, "CLEANROOM_BLOCKED_MODEL_CREDENTIAL")

    def test_validate_inputs_requires_https_custom_endpoint(self):
        report = harness.EvidenceReport(mode="controller-supervised")
        args = Namespace(
            mode="controller-supervised",
            confirm_disposable_writes="true",
            coferlandia_revision="a" * 40,
            hermes_commit=harness.HERMES_COMMIT,
            provider="custom",
            model="model",
            base_url="http://example.invalid/v1",
        )
        with self.assertRaises(harness.CleanroomFailed) as caught:
            harness.validate_inputs(args, report)
        self.assertEqual(caught.exception.code, "CLEANROOM_CONFORMANCE_FAILED")

    def test_validate_inputs_rejects_private_or_query_endpoint(self):
        for base_url in (
            "https://localhost/v1",
            "https://127.0.0.1/v1",
            "https://service.internal/v1",
            "https://api.example.com/v1?token=secret",
        ):
            report = harness.EvidenceReport(mode="controller-supervised")
            args = Namespace(
                mode="controller-supervised",
                confirm_disposable_writes="true",
                coferlandia_revision="a" * 40,
                hermes_commit=harness.HERMES_COMMIT,
                provider="custom",
                model="model",
                base_url=base_url,
            )
            with self.assertRaises(harness.CleanroomFailed):
                harness.validate_inputs(args, report)

    def test_validate_inputs_rejects_credentials_embedded_in_base_url(self):
        report = harness.EvidenceReport(mode="controller-supervised")
        args = Namespace(
            mode="controller-supervised",
            confirm_disposable_writes="true",
            coferlandia_revision="a" * 40,
            hermes_commit=harness.HERMES_COMMIT,
            provider="custom",
            model="model",
            base_url="https://user:secret@example.invalid/v1",
        )
        with self.assertRaises(harness.CleanroomFailed) as caught:
            harness.validate_inputs(args, report)
        self.assertEqual(caught.exception.code, "CLEANROOM_CONFORMANCE_FAILED")

    def test_cleanroom_workflow_is_manual_read_only_and_secret_late(self):
        root = Path(__file__).resolve().parents[3]
        workflow = (root / ".github" / "workflows" / "hermes-cleanroom.yml").read_text(encoding="utf-8")
        self.assertIn("on:\n  workflow_dispatch:", workflow)
        for forbidden in ("\n  push:", "\n  pull_request:", "\n  schedule:", "\n  repository_dispatch:"):
            self.assertNotIn(forbidden, workflow)
        self.assertIn("permissions:\n  contents: read", workflow)
        before_execute, after_execute = workflow.split("- name: Execute clean-room acceptance", 1)
        before_harness_validation, after_harness_validation = workflow.split(
            "- name: Validate clean-room harness mechanics", 1
        )
        self.assertNotIn("HERMES_CLEANROOM_MODEL_API_KEY", before_execute)
        self.assertNotIn("HERMES_CLEANROOM_GITHUB_APP_PRIVATE_KEY", before_harness_validation)
        self.assertNotIn("secrets.HERMES_CLEANROOM_GITHUB_TOKEN", workflow)
        self.assertIn(
            "actions/create-github-app-token@64ab729a6294000f5aa4a4bc0b73d1f32bc45510 # v3.3.0",
            after_harness_validation,
        )
        self.assertIn(
            "client-id: ${{ vars.HERMES_CLEANROOM_GITHUB_APP_CLIENT_ID }}",
            after_harness_validation,
        )
        self.assertIn(
            "private-key: ${{ secrets.HERMES_CLEANROOM_GITHUB_APP_PRIVATE_KEY }}",
            after_harness_validation,
        )
        for required_permission in (
            "permission-actions: read",
            "permission-checks: read",
            "permission-contents: write",
            "permission-issues: write",
            "permission-metadata: read",
            "permission-pull-requests: write",
            "permission-statuses: read",
        ):
            self.assertIn(required_permission, after_harness_validation)
        self.assertIn("continue-on-error: true", after_harness_validation)
        self.assertIn("HERMES_CLEANROOM_MODEL_API_KEY: ${{ secrets.HERMES_CLEANROOM_MODEL_API_KEY }}", after_execute)
        self.assertIn("HERMES_CLEANROOM_GITHUB_TOKEN: ${{ steps.app-token.outputs.token }}", after_execute)
        self.assertIn('if [[ "$DISPATCH_REF" != "$DEFAULT_BRANCH" ]]', workflow)
        self.assertIn('if [[ -n "$REQUESTED_REVISION" && "$REQUESTED_REVISION" != "$TRUSTED_REVISION" ]]', workflow)
        self.assertIn(
            "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4.6.2",
            workflow,
        )

    def test_app_installation_token_scope_without_user_role(self):
        repository = "example-org/example-repo"
        report = harness.EvidenceReport(mode="controller-supervised")
        ctx = Namespace(args=Namespace(repository=repository))

        class AppRunner:
            def run(self, name, args, **kwargs):
                if args[:3] == ["gh", "api", "graphql"]:
                    payload = {"data": {"repository": {"viewerPermission": None}}}
                elif args == ["gh", "api", f"repos/{repository}"]:
                    payload = {"full_name": repository, "permissions": {"push": True, "admin": False, "maintain": False}}
                elif args == ["gh", "api", "installation/repositories"]:
                    payload = {"total_count": 1, "repositories": [{"full_name": repository}]}
                else:
                    raise AssertionError(f"unexpected command: {args}")
                return Namespace(returncode=0, stdout=json.dumps(payload), stderr="")

        runner = AppRunner()
        runner.report = report
        self.assertTrue(harness.verify_github_token_scope(ctx, runner, "synthetic-app-token"))

    def test_fixture_allowlist_has_only_cleanroom_paths(self):
        prefix = "integrations/hermes/cleanroom-fixture/"
        self.assertEqual(
            harness.ALLOWED_FIXTURE_PATHS,
            {
                "integrations/hermes/cleanroom-fixture/result.txt",
                "integrations/hermes/cleanroom-fixture/test_result.py",
            },
        )
        self.assertTrue(all(path.startswith(prefix) for path in harness.ALLOWED_FIXTURE_PATHS))


if __name__ == "__main__":
    unittest.main()
