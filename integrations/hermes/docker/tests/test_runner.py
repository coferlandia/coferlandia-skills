from __future__ import annotations

import importlib.util
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
RUNNER = ROOT / "integrations" / "hermes" / "docker" / "runner.py"
COMPOSE = ROOT / "integrations" / "hermes" / "docker" / "compose.yml"


def load_runner():
    spec = importlib.util.spec_from_file_location("hermes_docker_runner", RUNNER)
    module = importlib.util.module_from_spec(spec)
    assert spec and spec.loader
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


class HermesDockerRunnerTests(unittest.TestCase):
    def context(self, tmp: str):
        root = Path(tmp)
        compose = root / "compose.yml"
        env_file = root / "instance.env"
        compose.write_text("services: {}\n", encoding="utf-8")
        env_file.write_text("HERMES_IMAGE=x\n", encoding="utf-8")
        runner = load_runner()
        return runner, runner.Context("coferlandia-durazno", compose, env_file)

    def test_image_must_be_versioned_and_digest_pinned(self):
        runner = load_runner()
        good = "nousresearch/hermes-agent:v0.23.6@sha256:" + "a" * 64
        self.assertEqual(runner.validate_image(good), good)
        for bad in (
            "nousresearch/hermes-agent:latest",
            "nousresearch/hermes-agent:v0.23.6",
            "nousresearch/hermes-agent:stable@sha256:" + "a" * 64,
            "nousresearch/hermes-agent:v0.23.6@sha256:abc",
        ):
            with self.assertRaises(ValueError):
                runner.validate_image(bad)

    def test_compose_commands_are_project_scoped_and_down_is_non_destructive(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner, ctx = self.context(tmp)
            prefix = ["docker", "compose", "--project-name", "coferlandia-durazno",
                      "--env-file", str(ctx.env_file), "-f", str(ctx.compose_file)]
            self.assertEqual(runner.compose_command(ctx, "init"), prefix + ["run", "--rm", "bootstrap"])
            self.assertEqual(runner.compose_command(ctx, "down"), prefix + ["down"])
            self.assertNotIn("--volumes", runner.compose_command(ctx, "down"))
            self.assertEqual(runner.compose_command(ctx, "status"), prefix + ["ps"])

    def test_up_and_restart_always_bootstrap_before_service_lifecycle(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner, ctx = self.context(tmp)
            up = runner.operation_commands(ctx, "up")
            restart = runner.operation_commands(ctx, "restart")
            self.assertEqual(up[0][-3:], ["run", "--rm", "bootstrap"])
            self.assertEqual(restart[0][-3:], ["run", "--rm", "bootstrap"])
            self.assertEqual(restart[1][-4:], ["-d", "--force-recreate", "--remove-orphans"])

    def test_cli_executes_hermes_in_supervisor_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner, ctx = self.context(tmp)
            command = runner.compose_command(ctx, "cli", ["profile", "list"])
            self.assertEqual(command[-5:], ["exec", "supervisor", "hermes", "profile", "list"])

    def test_preflight_checks_compose_and_resolved_image_before_mutation(self):
        runner = load_runner()
        good = "nousresearch/hermes-agent:v0.23.6@sha256:" + "c" * 64
        with tempfile.TemporaryDirectory() as tmp:
            _, ctx = self.context(tmp)
            calls = []
            def fake_run(command, **kwargs):
                calls.append(list(command))
                class Result:
                    returncode = 0
                    stdout = good + "\n" if command[-2:] == ["config", "--images"] else ""
                    stderr = ""
                return Result()
            self.assertEqual(runner.preflight(ctx, run=fake_run), [good])
            self.assertEqual(calls[0][-2:], ["config", "--quiet"])
            self.assertEqual(calls[1][-2:], ["config", "--images"])

    def test_resolved_images_all_require_exact_pins(self):
        runner = load_runner()
        good = "nousresearch/hermes-agent:v0.23.6@sha256:" + "b" * 64
        self.assertEqual(runner.validate_resolved_images([good, good]), [good])
        with self.assertRaises(ValueError):
            runner.validate_resolved_images([])
        with self.assertRaises(ValueError):
            runner.validate_resolved_images(["nousresearch/hermes-agent:latest"])

    def test_execute_returns_structured_outcome_for_future_callers(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            _, ctx = self.context(tmp)
            image = "nousresearch/hermes-agent:v0.23.6@sha256:" + "d" * 64
            outcome = runner.execute(ctx, "check", preflight_fn=lambda _ctx: [image], run=lambda _cmd: 0)
        self.assertEqual(outcome.status, "ok")
        self.assertEqual(outcome.operation, "check")
        self.assertEqual(outcome.project_name, "coferlandia-durazno")
        self.assertEqual(outcome.returncode, 0)
        self.assertEqual(outcome.images, (image,))

    def test_compose_template_preserves_portable_isolation_contract(self):
        text = COMPOSE.read_text(encoding="utf-8")
        for forbidden in ("container_name:", "depends_on:", "docker.sock", '["kanban", "daemon"'):
            self.assertNotIn(forbidden, text)
        self.assertIn('"127.0.0.1:${HERMES_DASHBOARD_PORT:-9119}:9119"', text)
        self.assertIn("worker-skills-guard:/opt/data/skills:ro", text)
        self.assertEqual(text.count("worker-skills-guard:/opt/worker/skills:ro"), 2)
        self.assertEqual(text.count('profiles: ["controller"]'), 2)
        self.assertEqual(text.count('["gateway", "run", "--no-supervise"]'), 2)
        self.assertEqual(text.count('HERMES_KANBAN_DISPATCH_IN_GATEWAY: "1"'), 1)
        self.assertEqual(text.count('HERMES_KANBAN_DISPATCH_IN_GATEWAY: "0"'), 1)
        self.assertIn("read_only: true", text)
        self.assertIn("cap_drop:\n    - ALL", text)
        self.assertIn('"host.docker.internal:host-gateway"', text)
        self.assertGreaterEqual(text.count("create_host_path: false"), 10)


if __name__ == "__main__":
    unittest.main()
