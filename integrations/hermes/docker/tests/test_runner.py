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


class Result:
    def __init__(self, returncode=0, stdout="", stderr=""):
        self.returncode = returncode
        self.stdout = stdout
        self.stderr = stderr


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
            self.assertEqual(restart[1][-4:], ["up", "-d", "--force-recreate", "--remove-orphans"])

    def test_cli_executes_hermes_in_supervisor_service(self):
        with tempfile.TemporaryDirectory() as tmp:
            runner, ctx = self.context(tmp)
            command = runner.compose_command(ctx, "cli", ["profile", "list"])
            self.assertEqual(command[-5:], ["exec", "supervisor", "hermes", "profile", "list"])

    def test_source_settings_use_compose_environment_and_exact_revision(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            _, ctx = self.context(tmp)
            source = Path(tmp) / "source"
            skills = Path(tmp) / "skills"
            revision = "a" * 40
            calls = []
            def fake_run(command, **kwargs):
                calls.append(list(command))
                return Result(stdout=(
                    f"COFERLANDIA_SOURCE_REVISION={revision}\n"
                    f"HERMES_SOURCE_DIR={source}\n"
                    f"HERMES_SKILLS_DIR={skills}\n"
                ))
            settings = runner.source_settings(ctx, run=fake_run)
            self.assertEqual(settings.revision, revision)
            self.assertEqual(settings.source_dir, source.resolve())
            self.assertEqual(settings.skills_dir, skills.resolve())
            self.assertEqual(calls[0][-2:], ["config", "--environment"])

    def test_existing_source_at_other_revision_fails_without_checkout_mutation(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            (source / ".git").mkdir(parents=True)
            settings = runner.SourceSettings("b" * 40, source, Path(tmp) / "skills")
            calls = []
            def fake_run(command, **kwargs):
                calls.append(list(command))
                if command[-3:] == ["remote", "get-url", "origin"]:
                    return Result(stdout=runner.SOURCE_REPOSITORY + "\n")
                if command[-3:] == ["rev-parse", "--verify", "HEAD"]:
                    return Result(stdout="c" * 40 + "\n")
                return Result()
            with self.assertRaisesRegex(ValueError, "different revision"):
                runner.provision_source(settings, run=fake_run)
            self.assertFalse(any("checkout" in command for command in calls))

    def test_interrupted_unborn_checkout_resumes_exact_revision_and_installs(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            skills = Path(tmp) / "skills"
            revision = "d" * 40
            (source / ".git").mkdir(parents=True)
            (source / "_protocol" / "scripts").mkdir(parents=True)
            (source / "_protocol" / "scripts" / "install_global_skills.py").write_text("", encoding="utf-8")
            skill = source / "skills" / "engineering" / "demo"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("demo\n", encoding="utf-8")
            settings = runner.SourceSettings(revision, source, skills)
            state = {"head": None}
            calls = []
            def fake_run(command, **kwargs):
                calls.append(list(command))
                if command[-3:] == ["remote", "get-url", "origin"]:
                    return Result(stdout=runner.SOURCE_REPOSITORY + "\n")
                if command[-3:] == ["rev-parse", "--verify", "HEAD"]:
                    if state["head"] is None:
                        return Result(returncode=128, stderr="unborn")
                    return Result(stdout=state["head"] + "\n")
                if command[-2:] == ["status", "--porcelain"]:
                    return Result()
                if "checkout" in command:
                    state["head"] = revision
                    return Result()
                if command and command[0] == sys.executable:
                    target = skills / "demo"
                    target.mkdir(parents=True, exist_ok=True)
                    (target / "SKILL.md").write_text("demo\n", encoding="utf-8")
                    return Result()
                return Result()
            runner.provision_source(settings, run=fake_run)
            self.assertEqual(state["head"], revision)
            self.assertTrue(any("fetch" in command for command in calls))
            self.assertTrue(any(command and command[0] == sys.executable for command in calls))

    def test_runtime_skill_drift_fails_check(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "source"
            target = Path(tmp) / "skills"
            skill = source / "skills" / "engineering" / "demo"
            skill.mkdir(parents=True)
            (skill / "SKILL.md").write_text("canonical\n", encoding="utf-8")
            (target / "demo").mkdir(parents=True)
            (target / "demo" / "SKILL.md").write_text("drifted\n", encoding="utf-8")
            settings = runner.SourceSettings("e" * 40, source, target)
            with self.assertRaisesRegex(ValueError, "drift"):
                runner.verify_runtime_skills(settings)

    def test_preflight_checks_compose_and_resolved_image_before_mutation(self):
        runner = load_runner()
        good = "nousresearch/hermes-agent:v0.23.6@sha256:" + "c" * 64
        with tempfile.TemporaryDirectory() as tmp:
            _, ctx = self.context(tmp)
            calls = []
            def fake_run(command, **kwargs):
                calls.append(list(command))
                return Result(stdout=good + "\n" if command[-2:] == ["config", "--images"] else "")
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

    def test_execute_provisions_source_before_up_and_verifies_on_check(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            _, ctx = self.context(tmp)
            settings = runner.SourceSettings("f" * 40, Path(tmp) / "source", Path(tmp) / "skills")
            image = "nousresearch/hermes-agent:v0.23.6@sha256:" + "d" * 64
            order = []
            outcome = runner.execute(
                ctx,
                "up",
                source_settings_fn=lambda _ctx: (order.append("settings") or settings),
                provision_source_fn=lambda _settings: order.append("provision"),
                verify_source_fn=lambda _settings: order.append("verify"),
                preflight_fn=lambda _ctx: (order.append("preflight") or [image]),
                run=lambda _command: (order.append("compose") or 0),
            )
            self.assertEqual(outcome.status, "ok")
            self.assertEqual(order[:3], ["settings", "provision", "preflight"])
            check_order = []
            runner.execute(
                ctx,
                "check",
                source_settings_fn=lambda _ctx: settings,
                provision_source_fn=lambda _settings: check_order.append("provision"),
                verify_source_fn=lambda _settings: check_order.append("verify"),
                preflight_fn=lambda _ctx: [image],
                run=lambda _command: 0,
            )
            self.assertEqual(check_order, ["verify"])

    def test_execute_returns_structured_outcome_for_future_callers(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            _, ctx = self.context(tmp)
            settings = runner.SourceSettings("f" * 40, Path(tmp) / "source", Path(tmp) / "skills")
            image = "nousresearch/hermes-agent:v0.23.6@sha256:" + "d" * 64
            outcome = runner.execute(
                ctx, "check",
                source_settings_fn=lambda _ctx: settings,
                verify_source_fn=lambda _settings: None,
                preflight_fn=lambda _ctx: [image],
                run=lambda _cmd: 0,
            )
        self.assertEqual((outcome.status, outcome.returncode, outcome.images), ("ok", 0, (image,)))

    def test_compose_template_preserves_portable_isolation_contract(self):
        text = COMPOSE.read_text(encoding="utf-8")
        for forbidden in ("container_name:", "depends_on:", "docker.sock", '["kanban", "daemon"'):
            self.assertNotIn(forbidden, text)
        self.assertIn("COFERLANDIA_SOURCE_REVISION", text)
        self.assertIn('"127.0.0.1:${HERMES_DASHBOARD_PORT:-9119}:9119"'.replace("\\", ""), text)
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
