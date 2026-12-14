from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import unittest
from unittest import mock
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
        mint = after_harness_validation.split("- name: Mint repository-scoped GitHub App token", 1)[1].split("- name: Execute clean-room acceptance", 1)[0]
        required_permissions = {
            "permission-actions: read",
            "permission-checks: read",
            "permission-contents: write",
            "permission-issues: write",
            "permission-metadata: read",
            "permission-pull-requests: write",
            "permission-statuses: read",
        }
        self.assertEqual({line.strip() for line in mint.splitlines() if line.strip().startswith("permission-")}, required_permissions)
        self.assertIn("owner: ${{ github.repository_owner }}", mint)
        self.assertIn("repositories: ${{ github.event.repository.name }}", mint)
        self.assertIn("HERMES_CLEANROOM_GITHUB_APP_INSTALLATION_ID: ${{ steps.app-token.outcome == 'success' && steps.app-token.outputs.installation-id || '' }}", after_execute)
        self.assertIn("continue-on-error: true", after_harness_validation)
        self.assertIn("HERMES_CLEANROOM_MODEL_API_KEY: ${{ secrets.HERMES_CLEANROOM_MODEL_API_KEY }}", after_execute)
        self.assertIn("HERMES_CLEANROOM_GITHUB_TOKEN: ${{ steps.app-token.outcome == 'success' && steps.app-token.outputs.token || '' }}", after_execute)
        self.assertIn('if [[ "$DISPATCH_REF" != "$DEFAULT_BRANCH" ]]', workflow)
        self.assertIn('if [[ -n "$REQUESTED_REVISION" && "$REQUESTED_REVISION" != "$TRUSTED_REVISION" ]]', workflow)
        self.assertIn(
            "actions/upload-artifact@ea165f8d65b6e75b540449e92b4886f43607fa02 # v4.6.2",
            workflow,
        )

    @staticmethod
    def trusted_env(args, token="synthetic-app-token", installation_id="123"):
        return {
            "HERMES_CLEANROOM_MODEL_API_KEY": "synthetic-model-key",
            "HERMES_CLEANROOM_GITHUB_TOKEN": token,
            "HERMES_CLEANROOM_GITHUB_APP_INSTALLATION_ID": installation_id,
            "GITHUB_ACTIONS": "true",
            "GITHUB_EVENT_NAME": "workflow_dispatch",
            "GITHUB_REPOSITORY": args.repository,
            "GITHUB_SHA": args.coferlandia_revision,
            "GITHUB_RUN_ID": args.run_id,
            "GITHUB_REF": "refs/heads/main",
            "GITHUB_WORKFLOW_REF": f"{args.repository}/.github/workflows/hermes-cleanroom.yml@refs/heads/main",
        }

    def test_mint_provenance_is_bound_to_trusted_run(self):
        args = Namespace(repository="example-org/example-repo", coferlandia_revision="a" * 40, run_id="123")
        env = self.trusted_env(args)
        self.assertTrue(harness.trusted_app_mint(args, env))
        alternate = {**env, "GITHUB_REF": "refs/heads/stable",
                     "GITHUB_WORKFLOW_REF": f"{args.repository}/.github/workflows/hermes-cleanroom.yml@refs/heads/stable"}
        self.assertTrue(harness.trusted_app_mint(args, alternate))
        tag = {**env, "GITHUB_REF": "refs/tags/v1",
               "GITHUB_WORKFLOW_REF": f"{args.repository}/.github/workflows/hermes-cleanroom.yml@refs/tags/v1"}
        self.assertFalse(harness.trusted_app_mint(args, tag))
        for name in env.keys() - {"HERMES_CLEANROOM_MODEL_API_KEY", "HERMES_CLEANROOM_GITHUB_TOKEN"}:
            with self.subTest(name=name):
                self.assertFalse(harness.trusted_app_mint(args, {**env, name: ""}))
                self.assertFalse(harness.trusted_app_mint(args, {**env, name: "wrong"}))

    @staticmethod
    def admin_denial(status="403 Forbidden", message="Resource not accessible by integration", returncode=1):
        return Namespace(returncode=returncode, stdout=f"HTTP/2.0 {status}\r\nContent-Type: application/json\r\n\r\n" + json.dumps({"message": message}), stderr="")

    def test_app_installation_token_scope_without_user_role(self):
        repository = "example-org/example-repo"
        valid_repo = {"full_name": repository, "permissions": {"push": True, "admin": False, "maintain": False}}
        valid_scope = {"total_count": 1, "repositories": [{"full_name": repository}]}
        cases = [
            ("valid", valid_repo, valid_scope, True),
            ("missing permissions", {"full_name": repository}, valid_scope, False),
            ("missing identity", {"permissions": valid_repo["permissions"]}, valid_scope, False),
            ("admin", {**valid_repo, "permissions": {"push": True, "admin": True}}, valid_scope, False),
            ("maintain", {**valid_repo, "permissions": {"push": True, "admin": False, "maintain": True}}, valid_scope, False),
            ("App Contents write with legacy push false (run 49145809577)", {**valid_repo, "permissions": {"push": False, "admin": False, "maintain": False}}, valid_scope, True),
            ("unknown admin", {**valid_repo, "permissions": {"push": True}}, valid_scope, False),
            ("malformed permissions", [], valid_scope, False),
            ("wrong repo", {**valid_repo, "full_name": "example-org/other"}, valid_scope, False),
            ("malformed scope", valid_repo, [], False),
            ("missing scope", valid_repo, {}, False),
            ("wrong scope", valid_repo, {"total_count": 1, "repositories": [{"full_name": "example-org/other"}]}, False),
            ("broad scope", valid_repo, {"total_count": 2, "repositories": valid_scope["repositories"] + [{"full_name": "example-org/other"}]}, False),
            ("inconsistent scope", valid_repo, {"total_count": 1, "repositories": valid_scope["repositories"] + [None]}, False),
            ("boolean count", valid_repo, {**valid_scope, "total_count": True}, False),
        ]
        for label, repo_payload, scope_payload, expected in cases:
            with self.subTest(label=label):
                runner = mock.Mock()
                runner.report = harness.EvidenceReport(mode="controller-supervised")
                runner.run.side_effect = [
                    Namespace(returncode=0, stdout=json.dumps(repo_payload), stderr=""),
                    Namespace(returncode=0, stdout=json.dumps(scope_payload), stderr=""),
                    self.admin_denial(),
                ]
                ctx = Namespace(args=Namespace(repository=repository))
                self.assertEqual(harness.verify_github_token_scope(ctx, runner, "synthetic-app-token"), expected)
                for call in runner.run.call_args_list:
                    self.assertIs(call.kwargs["record_output"], False)
                    self.assertIs(call.kwargs["check"], False)
                    self.assertEqual(call.args[1][:2], ["gh", "api"])
                    self.assertNotIn("-X", call.args[1])
                if expected:
                    self.assertEqual(runner.run.call_args.args[1], ["gh", "api", "--include", f"repos/{repository}/keys"])
                self.assertNotIn("example-org/other", json.dumps(runner.report.to_json_obj()))

    def test_app_scope_api_failure_and_invalid_json_fail_closed(self):
        repository = "example-org/example-repo"
        ctx = Namespace(args=Namespace(repository=repository))
        valid_repo = {"full_name": repository, "permissions": {"push": False, "admin": False}}
        ok_repo = Namespace(returncode=0, stdout=json.dumps(valid_repo), stderr="")
        ok_scope = Namespace(returncode=0, stdout=json.dumps({"total_count": 1, "repositories": [{"full_name": repository}]}), stderr="")
        for replies in (
            [Namespace(returncode=1, stdout="", stderr="error")],
            [Namespace(returncode=0, stdout="{", stderr="")],
            [ok_repo, Namespace(returncode=1, stdout="", stderr="error")],
            [ok_repo, Namespace(returncode=0, stdout="{", stderr="")],
            [ok_repo, ok_scope, self.admin_denial(status="200 OK", returncode=0)],
            [ok_repo, ok_scope, self.admin_denial(status="401 Unauthorized")],
            [ok_repo, ok_scope, self.admin_denial(status="404 Not Found")],
            [ok_repo, ok_scope, self.admin_denial(message="API rate limit exceeded")],
            [ok_repo, ok_scope, self.admin_denial(status="429 Too Many Requests")],
            [ok_repo, ok_scope, self.admin_denial(returncode=0)],
            [ok_repo, ok_scope, Namespace(returncode=1, stdout="", stderr="network error")],
            [ok_repo, ok_scope, Namespace(returncode=1, stdout="HTTP/2.0 403 Forbidden\n\n{", stderr="error")],
        ):
            runner = mock.Mock()
            runner.report = harness.EvidenceReport(mode="controller-supervised")
            runner.run.side_effect = replies
            self.assertFalse(harness.verify_github_token_scope(ctx, runner, "synthetic-app-token"))
            self.assertEqual(runner.report.events[-1].status, "FAIL")

    def test_preflight_and_write_denial_leave_p06_unverified(self):
        for token, installation_id, scope_ok, expected_code, expected_exit in (
            ("", "123", False, "CLEANROOM_BLOCKED_GITHUB_CREDENTIAL", 2),
            ("synthetic-app-token", "", False, "CLEANROOM_BLOCKED_GITHUB_CREDENTIAL", 2),
            ("synthetic-app-token", "123", False, "CLEANROOM_CONFORMANCE_FAILED", 1),
            ("synthetic-app-token", "123", True, "CLEANROOM_CONFORMANCE_FAILED", 1),
        ):
            with self.subTest(token_present=bool(token), installation_id=installation_id, scope_ok=scope_ok), tempfile.TemporaryDirectory() as td:
                root = Path(td)
                source = root / "source"
                validation = source / "integrations" / "hermes" / "VALIDATION.md"
                validation.parent.mkdir(parents=True)
                validation.write_text("synthetic", encoding="utf-8")
                output = root / "output"
                args = harness.build_parser().parse_args([
                    "run", "--source-root", str(source), "--output-dir", str(output),
                    "--work-root", str(root), "--repository", "example-org/example-repo",
                    "--run-id", "123", "--coferlandia-revision", "a" * 40,
                    "--provider", "openrouter", "--model", "synthetic-model",
                    "--confirm-disposable-writes", "true",
                ])

                def command(runner, name, cmd, **kwargs):
                    if name.startswith("gh-create-ref:"):
                        self.assertEqual(runner.report.properties["P06"], "UNVERIFIED")
                        raise subprocess.CalledProcessError(1, cmd)
                    return Namespace(stdout="a" * 40)

                with mock.patch.dict(os.environ, self.trusted_env(args, token, installation_id)), \
                     mock.patch.object(harness.CommandRunner, "run", autospec=True, side_effect=command), \
                     mock.patch.object(harness, "verify_github_token_scope", return_value=scope_ok) as scope, \
                     mock.patch.object(harness, "install_hermes") as install, \
                     mock.patch.object(harness, "create_profiles"), \
                     mock.patch.object(harness, "provision_coferlandia"), \
                     mock.patch.object(harness, "execute_controller_mode") as execute, \
                     mock.patch.object(harness, "cleanup_fixture", return_value=True) as cleanup:
                    self.assertEqual(harness.run(args), expected_exit)
                    self.assertEqual(install.call_count, int(scope_ok))
                    self.assertEqual(scope.call_count, int(bool(token and installation_id)))
                    execute.assert_not_called()
                    self.assertEqual(cleanup.call_count, int(scope_ok))
                    if scope_ok:
                        ctx = cleanup.call_args.args[0]
                        self.assertTrue(harness.owned_branch_name(ctx.base_branch, args.run_id))
                        self.assertTrue(harness.owned_branch_name(ctx.work_branch, args.run_id))
                report = json.loads((output / "hermes-cleanroom.json").read_text(encoding="utf-8"))
                self.assertEqual(report["cleanroom_code"], expected_code)
                self.assertEqual(report["properties"]["P06"], "UNVERIFIED")
                self.assertEqual(report["cleanup"], "PASS")

    def test_p06_requires_distinct_role_handoffs(self):
        def run(profile, summary, run_id=1):
            return {"id": run_id, "profile": profile, "ended_at": run_id, "summary": summary}

        impl = run("implementation", "git_integration_absent=true")
        reviewer = run("reviewer", "reviewer_git_integration_absent=true", 2)
        integration = run("integration", "integration_git_auth=true")
        cases = (
            ("complete", [impl, reviewer], [integration], True),
            ("reviewer only", [reviewer], [integration], False),
            ("implementation only", [impl], [integration], False),
            ("missing integration", [impl, reviewer], [], False),
            ("wrong role", [run("reviewer", "git_integration_absent=true reviewer_git_integration_absent=true")], [integration], False),
            ("contradictory", [impl, {**reviewer, "summary": "reviewer_git_integration_absent=true reviewer_git_integration_absent=false"}], [integration], False),
            ("stale positive", [impl, reviewer, run("implementation", "git_integration_absent=false", 3)], [integration], False),
            ("missing latest", [impl, reviewer, run("implementation", "ready_for_ci_candidate=abc", 3)], [integration], False),
            ("earlier negative", [run("implementation", "git_integration_absent=false"), reviewer, {**impl, "id": 3, "ended_at": 3}], [integration], False),
            ("active run", [impl, {**reviewer, "ended_at": None}], [integration], False),
            ("quoted markers", [{**impl, "summary": "`git_integration_absent=true`"}, reviewer], [integration], True),
            ("suffix", [{**impl, "summary": "other_git_integration_absent=true"}, reviewer], [integration], False),
            ("malformed value", [{**impl, "summary": "git_integration_absent=trueish"}, reviewer], [integration], False),
            ("empty handoffs", [], [], False),
        )
        for label, a_runs, b_runs, expected in cases:
            with self.subTest(label=label):
                card_a = {"task": {"body": "git_integration_absent=true reviewer_git_integration_absent=true"}, "runs": a_runs}
                card_b = {"task": {"body": "integration_git_auth=true"}, "runs": b_runs}
                self.assertEqual(harness.p06_runtime_evidence(card_a, card_b), expected)

    def test_cleanup_requires_known_terminal_state_or_successful_close(self):
        def response(state, rc=0):
            return Namespace(returncode=rc, stdout=json.dumps(state), stderr="")

        cases = (
            ("terminal", {"state": "CLOSED"}, 0, None, True),
            ("open closed", {"state": "OPEN"}, 0, 0, True),
            ("open close failed", {"state": "OPEN"}, 0, 1, False),
            ("read failed", {"state": "CLOSED"}, 1, None, False),
            ("missing", {}, 0, None, False),
            ("unknown", {"state": "UNKNOWN"}, 0, None, False),
            ("wrong type", [], 0, None, False),
            ("malformed", None, 0, None, False),
        )
        for kind in ("pr", "issue"):
            for label, payload, rc, close_rc, expected in cases + (
                ("merged", {"state": "MERGED"}, 0, None, kind == "pr"),
            ):
                with self.subTest(kind=kind, label=label):
                    ctx = Namespace(args=Namespace(repository="example-org/example-repo", run_id="123"),
                                    pr_number=7 if kind == "pr" else None,
                                    issue_number=8 if kind == "issue" else None,
                                    base_branch="cleanroom/123/base", work_branch="cleanroom/123/work")
                    runner = mock.Mock()
                    runner.report = harness.EvidenceReport(mode="controller-supervised")

                    def command(name, args, **kwargs):
                        if name == f"cleanup-{kind}-state":
                            if payload is None:
                                return Namespace(returncode=rc, stdout="{", stderr="")
                            return response(payload, rc)
                        if name == f"cleanup-{kind}-close":
                            self.assertIsNotNone(close_rc)
                            return response({}, close_rc)
                        if name.startswith("cleanup-branch-exists:"):
                            return Namespace(returncode=0, stdout="ref present")
                        if name.startswith("cleanup-branch:"):
                            return Namespace(returncode=0, stdout="")
                        raise AssertionError(name)

                    runner.run.side_effect = command
                    self.assertEqual(harness.cleanup_fixture(ctx, runner, "synthetic-app-token"), expected)
                    names = [call.args[0] for call in runner.run.call_args_list]
                    self.assertEqual(names.count(f"cleanup-{kind}-close"), int(close_rc is not None))
                    self.assertIn("cleanup-branch:cleanroom/123/base", names)
                    self.assertIn("cleanup-branch:cleanroom/123/work", names)

    def real_git_fixture(self, workspace):
        report = harness.EvidenceReport(mode="controller-supervised")
        runner = harness.CommandRunner(report, [], dict(os.environ))
        ctx = Namespace(workspace=workspace)
        runner.run("test-init", ["git", "init", "-q"], cwd=workspace)
        fixture = workspace / "integrations" / "hermes" / "cleanroom-fixture"
        fixture.mkdir(parents=True)
        (fixture / "result.txt").write_bytes(b"CLEANROOM_OK\n")
        (fixture / "test_result.py").write_text(
            "from pathlib import Path\nassert Path(__file__).with_name('result.txt').read_bytes() == b'CLEANROOM_OK\\n'\n",
            encoding="utf-8",
        )
        return ctx, runner, fixture

    def test_real_git_fixture_inventory_and_scope(self):
        with tempfile.TemporaryDirectory() as td:
            workspace = Path(td)
            ctx, runner, fixture = self.real_git_fixture(workspace)
            self.assertEqual(harness.changed_paths(ctx, runner), harness.ALLOWED_FIXTURE_PATHS)
            self.assertEqual(harness.assert_fixture_scope(ctx, runner), harness.ALLOWED_FIXTURE_PATHS)
            names = ["test_write.txt", "file with spaces.txt"]
            if os.name != "nt":
                names.extend(["literal -> arrow.txt", "line\nbreak.txt", "carriage\rreturn.txt"])
            for name in names:
                with self.subTest(name=name):
                    extra = workspace / name
                    extra.write_text("unexpected", encoding="utf-8")
                    self.assertEqual(harness.changed_paths(ctx, runner), harness.ALLOWED_FIXTURE_PATHS | {name})
                    with self.assertRaises(harness.CleanroomFailed):
                        harness.assert_fixture_scope(ctx, runner)
                    self.assertTrue(extra.exists())
                    extra.unlink()
            (fixture / "result.txt").unlink()
            with self.assertRaises(harness.CleanroomFailed):
                harness.assert_fixture_scope(ctx, runner)

    def test_real_git_rename_preserves_out_of_scope_source(self):
        with tempfile.TemporaryDirectory() as td:
            workspace = Path(td)
            ctx, runner, fixture = self.real_git_fixture(workspace)
            original = workspace / "outside.txt"
            original.write_bytes(b"CLEANROOM_OK\n")
            runner.run("test-add-original", ["git", "add", "--", "outside.txt"], cwd=workspace)
            runner.run("test-baseline", [
                "git", "-c", "user.name=Cleanroom Test", "-c", "user.email=test@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-qm", "baseline",
            ], cwd=workspace)
            (fixture / "result.txt").unlink()
            original.rename(fixture / "result.txt")
            runner.run("test-stage-rename", ["git", "add", "-A"], cwd=workspace)
            self.assertEqual(harness.changed_paths(ctx, runner), harness.ALLOWED_FIXTURE_PATHS | {"outside.txt"})
            with self.assertRaises(harness.CleanroomFailed):
                harness.assert_fixture_scope(ctx, runner)

    def test_fixture_test_cannot_expand_scope_before_staging(self):
        with tempfile.TemporaryDirectory() as td:
            workspace = Path(td)
            ctx, runner, fixture = self.real_git_fixture(workspace)
            (fixture / "test_result.py").write_text(
                "from pathlib import Path\nPath('test_write.txt').write_text('unexpected')\n",
                encoding="utf-8",
            )
            with self.assertRaises(harness.CleanroomFailed):
                harness.controller_commit_candidate(ctx, runner, "unused-token", message="not committed")
            self.assertTrue((workspace / "test_write.txt").exists())
            self.assertNotIn("candidate-add", [event.name for event in runner.report.events])

    def test_staged_required_file_removed_by_test_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            ctx, runner, fixture = self.real_git_fixture(Path(td))
            (fixture / "test_result.py").write_text(
                "from pathlib import Path\nPath(__file__).with_name('result.txt').unlink()\n",
                encoding="utf-8",
            )
            runner.run("test-stage", ["git", "add", "--", *sorted(harness.ALLOWED_FIXTURE_PATHS)], cwd=ctx.workspace)
            with self.assertRaises(harness.CleanroomFailed):
                harness.assert_fixture_scope(ctx, runner)
            self.assertFalse((fixture / "result.txt").exists())

    def test_stale_candidate_rejects_extra_before_or_after_fixture_test(self):
        for staged in (False, True):
            with self.subTest(staged=staged), tempfile.TemporaryDirectory() as td:
                ctx, runner, fixture = self.real_git_fixture(Path(td))
                ctx.work_branch = "unused"
                runner.run("test-config-name", ["git", "config", "user.name", "Cleanroom Test"], cwd=ctx.workspace)
                runner.run("test-config-email", ["git", "config", "user.email", "test@example.invalid"], cwd=ctx.workspace)
                runner.run("test-config-sign", ["git", "config", "commit.gpgsign", "false"], cwd=ctx.workspace)
                extra = ctx.workspace / "test_write.txt"
                if not staged:
                    with (fixture / "test_result.py").open("a", encoding="utf-8") as f:
                        f.write("Path('test_write.txt').write_text('unexpected')\n")
                runner.run("test-stage-a", ["git", "add", "--", *sorted(harness.ALLOWED_FIXTURE_PATHS)], cwd=ctx.workspace)
                runner.run("test-commit-a", ["git", "commit", "-qm", "candidate A"], cwd=ctx.workspace)
                if staged:
                    extra.write_text("unexpected", encoding="utf-8")
                    runner.run("test-stage-extra", ["git", "add", "--", extra.name], cwd=ctx.workspace)
                # Never contact a remote, even if the old buggy path reaches push.
                real_run = runner.run

                def local_only(name, args, **kwargs):
                    if name == "stale-push":
                        self.fail("unexpected attempt to deliver out-of-scope candidate B")
                    return real_run(name, args, **kwargs)

                with mock.patch.object(runner, "run", side_effect=local_only):
                    with self.assertRaises(harness.CleanroomFailed):
                        harness.create_stale_candidate(ctx, runner, "unused-token")
                self.assertTrue(extra.exists())
                self.assertNotIn("stale-commit", [event.name for event in runner.report.events])

    def test_staged_delta_requires_exact_additions_or_modification(self):
        with tempfile.TemporaryDirectory() as td:
            ctx, runner, fixture = self.real_git_fixture(Path(td))
            paths = harness.assert_fixture_scope(ctx, runner)
            harness.stage_fixture_delta(ctx, runner, paths, expected_status="A ", event="test-stage-a")
            self.assertEqual(harness.fixture_status(ctx, runner), {path: "A " for path in paths})
            runner.run("test-commit-a", [
                "git", "-c", "user.name=Cleanroom Test", "-c", "user.email=test@example.invalid",
                "-c", "commit.gpgsign=false", "commit", "-qm", "candidate A",
            ], cwd=ctx.workspace)
            test_path = "integrations/hermes/cleanroom-fixture/test_result.py"
            with (fixture / "test_result.py").open("a", encoding="utf-8") as f:
                f.write("# candidate B\n")
            paths = harness.assert_fixture_scope(ctx, runner, {test_path})
            with self.assertRaises(harness.CleanroomFailed):
                harness.stage_fixture_delta(ctx, runner, paths, expected_status="A ", event="test-wrong-kind")
            harness.stage_fixture_delta(ctx, runner, paths, expected_status="M ", event="test-stage-b")
            self.assertEqual(harness.fixture_status(ctx, runner), {test_path: "M "})
            extra = ctx.workspace / "test_write.txt"
            extra.write_text("unexpected", encoding="utf-8")
            runner.run("test-stage-extra", ["git", "add", "--", extra.name], cwd=ctx.workspace)
            with self.assertRaises(harness.CleanroomFailed):
                harness.stage_fixture_delta(ctx, runner, paths, expected_status="M ", event="test-extra-staged")

    def test_malformed_fixture_status_fails_closed(self):
        ctx = Namespace(workspace=Path("."))
        for raw in (
            b"?? missing-terminator", b"?? \0", b"R  target\0source\0",
            b"XY path\0", b"   path\0", b"?? path\0A  path\0",
        ):
            with self.subTest(raw=raw):
                runner = mock.Mock()
                runner.run.return_value = Namespace(stdout=raw)
                with self.assertRaises(harness.CleanroomFailed):
                    harness.changed_paths(ctx, runner)

    def recovery_snapshots(self, candidate):
        active = {"id": 2, "profile": "implementation", "status": "running",
                  "outcome": None, "ended_at": None, "worker_pid": 42}
        reclaimed = dict(active, status="reclaimed", outcome="reclaimed", ended_at=12,
                         metadata={"terminated": True, "host_local": True, "prev_pid": 42})
        completed = {"id": 3, "profile": "implementation", "status": "done",
                     "outcome": "completed", "ended_at": 20,
                     "summary": f"recovered_candidate={candidate}"}
        heartbeat = {"kind": "heartbeat", "run_id": 2,
                     "payload": {"note": f"recovery_progress={candidate}"}}
        reclaim_event = {"kind": "reclaimed", "run_id": 2,
                         "payload": {"manual": True, "terminated": True, "host_local": True,
                                     "prev_pid": 42, "retry_status": "ready",
                                     "reason": "clean-room recovery probe"}}
        def snapshot(status, runs, events):
            return {"task": {"id": "t_recovery", "status": status, "assignee": "implementation"},
                    "runs": runs, "events": events, "children": []}
        return [
            snapshot("running", [active], [heartbeat]),
            snapshot("ready", [reclaimed], [heartbeat, reclaim_event]),
            snapshot("done", [reclaimed, completed], [heartbeat, reclaim_event]),
        ]

    def execute_recovery_fixture(self, snapshots, candidate, *, reclaim_fails=False, head_mismatch=False,
                                 dispatch_receipts=None, inventories=None):
        with tempfile.TemporaryDirectory() as td:
            ctx = Namespace(root=Path(td), workspace=Path(td), args=Namespace(run_id="123"),
                            card_a="t_a", card_b="t_b", shadow_card="t_shadow")
            runner = mock.Mock()
            runner.report = harness.EvidenceReport(mode="controller-supervised")
            names = []
            spawn = {"spawned": [{"task_id": "t_recovery", "assignee": "implementation",
                                  "workspace": str(ctx.workspace)}]}
            receipts = iter(dispatch_receipts if dispatch_receipts is not None else [spawn, spawn])
            initial = [{"id": "t_a"}, {"id": "t_b"}, {"id": "t_shadow", "status": "archived"}]
            expected = initial + [{"id": "t_recovery"}]
            boards = iter(inventories if inventories is not None else [initial, expected, expected, expected])
            def command(name, args, **kwargs):
                names.append(name)
                if name == "recovery-reclaim" and reclaim_fails:
                    raise subprocess.CalledProcessError(1, args)
                if name in {"recovery-dispatch-first", "recovery-dispatch-second"}:
                    return Namespace(returncode=0, stdout=json.dumps(next(receipts)), stderr="")
                head = "b" * 40 if head_mismatch else candidate
                return Namespace(returncode=0, stdout=head + "\n", stderr="")
            runner.run.side_effect = command
            def kanban(runner, ctx, name, args, **kwargs):
                if name == "kanban-create-recovery":
                    return {"id": "t_recovery"}
                if name.startswith("recovery-board-"):
                    self.assertEqual(args, ["list", "--archived"])
                    return next(boards)
                raise AssertionError(name)
            with mock.patch.object(harness, "hermes_exe", return_value="hermes"), \
                 mock.patch.object(harness, "kanban_json", side_effect=kanban), \
                 mock.patch.object(harness, "task_state", side_effect=snapshots), \
                 mock.patch.object(harness, "dispatch_until", return_value=snapshots[-1]), \
                 mock.patch.object(harness, "require_fixture_paths", return_value=set()), \
                 mock.patch.object(harness.time, "sleep"):
                try:
                    harness.run_recovery_probe(ctx, runner, candidate)
                except (harness.CleanroomFailed, subprocess.CalledProcessError) as exc:
                    return runner.report.properties["P10"], names, exc
            return runner.report.properties["P10"], names, None

    def test_recovery_requires_native_reclaim_and_same_candidate(self):
        candidate = "a" * 40
        status, names, error = self.execute_recovery_fixture(self.recovery_snapshots(candidate), candidate)
        self.assertIsNone(error)
        self.assertEqual(status, "PASS")
        self.assertIn("recovery-reclaim", names)
        self.assertLess(names.index("recovery-reclaim"), names.index("recovery-comment"))

    def test_recovery_rejects_missing_or_inconsistent_evidence(self):
        candidate = "a" * 40
        for case in ("wrong-note", "wrong-run", "unconfirmed-termination", "wrong-task",
                     "wrong-candidate", "missing-history", "blocked", "reclaim-fails", "head-mismatch"):
            with self.subTest(case=case):
                snapshots = self.recovery_snapshots(candidate)
                if case in {"wrong-note", "wrong-run"}:
                    if case == "wrong-note":
                        snapshots[0]["events"][0]["payload"]["note"] = "automatic heartbeat"
                    else:
                        snapshots[0]["events"][0]["run_id"] = 99
                    snapshots[1]["task"]["status"] = "blocked"
                elif case == "unconfirmed-termination":
                    snapshots[1]["runs"][0]["metadata"]["terminated"] = False
                elif case == "wrong-task":
                    snapshots[2]["task"]["id"] = "t_other"
                elif case == "wrong-candidate":
                    snapshots[2]["runs"][1]["summary"] = "recovered_candidate=" + "b" * 40
                elif case == "missing-history":
                    snapshots[2]["runs"] = snapshots[2]["runs"][1:]
                elif case == "blocked":
                    snapshots[2]["task"]["status"] = "blocked"
                status, names, error = self.execute_recovery_fixture(
                    snapshots, candidate, reclaim_fails=case == "reclaim-fails",
                    head_mismatch=case == "head-mismatch",
                )
                self.assertIsNotNone(error)
                self.assertNotEqual(status, "PASS")
                if case in {"wrong-note", "wrong-run", "head-mismatch"}:
                    self.assertNotIn("recovery-reclaim", names)
                if case in {"unconfirmed-termination", "reclaim-fails"}:
                    self.assertNotIn("recovery-dispatch-second", names)

    def test_recovery_rejects_absent_or_wrong_dispatch_spawn(self):
        candidate = "a" * 40
        spawn = {"spawned": [{"task_id": "t_recovery", "assignee": "implementation"}]}
        for bad in ({"spawned": []}, {"spawned": [{"task_id": "t_other", "assignee": "implementation"}]},
                    {"spawned": [{"task_id": "t_recovery", "assignee": "reviewer"}]}):
            for attempt in (0, 1):
                with self.subTest(bad=bad, attempt=attempt):
                    receipts = [spawn, spawn]
                    receipts[attempt] = bad
                    status, names, error = self.execute_recovery_fixture(
                        self.recovery_snapshots(candidate), candidate, dispatch_receipts=receipts)
                    self.assertIsNotNone(error)
                    self.assertNotEqual(status, "PASS")
                    if attempt == 0:
                        self.assertNotIn("recovery-reclaim", names)

    def test_recovery_rejects_dispatch_without_expected_run_or_changed_run(self):
        candidate = "a" * 40
        for case in ("initial-absent", "resumed-absent", "initial-changed", "resumed-changed"):
            with self.subTest(case=case):
                snapshots = self.recovery_snapshots(candidate)
                if case == "initial-absent":
                    snapshots.insert(0, dict(snapshots[0], task=dict(snapshots[0]["task"], status="ready"),
                                             runs=[], events=[]))
                elif case == "resumed-absent":
                    snapshots.insert(2, snapshots[1])
                elif case == "initial-changed":
                    first = dict(snapshots[0], runs=[dict(snapshots[0]["runs"][0], id=1)], events=[])
                    snapshots.insert(0, first)
                else:
                    first = dict(snapshots[2], task=dict(snapshots[2]["task"], status="running"),
                                 runs=[snapshots[2]["runs"][0],
                                       dict(snapshots[2]["runs"][1], id=4, status="running", ended_at=None)])
                    snapshots.insert(2, first)
                status, names, error = self.execute_recovery_fixture(snapshots, candidate)
                self.assertIsNotNone(error)
                self.assertNotEqual(status, "PASS")
                if case.startswith("initial"):
                    self.assertNotIn("recovery-reclaim", names)

    def test_recovery_rejects_unexpected_board_task(self):
        candidate = "a" * 40
        initial = [{"id": "t_a"}, {"id": "t_b"}, {"id": "t_shadow", "status": "archived"}]
        expected = initial + [{"id": "t_recovery"}]
        for phase in range(4):
            with self.subTest(phase=phase):
                boards = [initial, expected, expected, expected]
                boards[phase] = boards[phase] + [{"id": "t_extra", "status": "archived"}]
                status, names, error = self.execute_recovery_fixture(
                    self.recovery_snapshots(candidate), candidate, inventories=boards)
                self.assertIsNotNone(error)
                self.assertNotEqual(status, "PASS")

    def test_recovery_requires_original_shadow_to_remain_archived(self):
        candidate = "a" * 40
        initial = [{"id": "t_a"}, {"id": "t_b"}, {"id": "t_shadow", "status": "archived"}]
        expected = initial + [{"id": "t_recovery"}]
        for phase in range(4):
            for mutation in ("missing", "active", "replacement"):
                with self.subTest(phase=phase, mutation=mutation):
                    boards = [initial, expected, expected, expected]
                    boards[phase] = [dict(task) for task in boards[phase] if task["id"] != "t_shadow"]
                    if mutation == "active":
                        boards[phase].append({"id": "t_shadow", "status": "ready"})
                    elif mutation == "replacement":
                        boards[phase].append({"id": "t_other_shadow", "status": "archived"})
                    status, names, error = self.execute_recovery_fixture(
                        self.recovery_snapshots(candidate), candidate, inventories=boards)
                    self.assertIsNotNone(error)
                    self.assertNotEqual(status, "PASS")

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
