from __future__ import annotations

import importlib.util
import json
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

    def source_tree(self, root: Path, runner, revision: str):
        source = root / "source"
        (source / ".git").mkdir(parents=True)
        (source / "_protocol" / "scripts").mkdir(parents=True)
        (source / "_protocol" / "distribution").mkdir(parents=True)
        (source / ".claude-plugin").mkdir(parents=True)
        (source / "_protocol" / "scripts" / "install_global_skills.py").write_text("", encoding="utf-8")
        (source / "_protocol" / "distribution" / "vendor_manifest.py").write_text("", encoding="utf-8")
        (source / ".claude-plugin" / "plugin.json").write_text(
            json.dumps({"version": "9.9.9"}) + "\n", encoding="utf-8"
        )
        skill = source / "skills" / "engineering" / "demo"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("demo\n", encoding="utf-8")
        return runner.SourceSettings(revision, source, root / "skills", root / "manifests" / f"{revision}.json")

    def git_run(self, runner, settings, revision, calls, *, head=None):
        effective_head = revision if head is None else head
        def fake(command, **kwargs):
            calls.append(list(command))
            if command[-3:] == ["remote", "get-url", "origin"]:
                return Result(stdout=runner.SOURCE_REPOSITORY + "\n")
            if command[-3:] == ["rev-parse", "--verify", "HEAD"]:
                if effective_head == "UNBORN":
                    return Result(returncode=128, stderr="fatal: Needed a single revision")
                return Result(stdout=effective_head + "\n")
            if command[-2:] == ["status", "--porcelain"]:
                return Result()
            return Result()
        return fake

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
            manifest = Path(tmp) / "manifest.json"
            revision = "a" * 40
            def fake_run(command, **kwargs):
                return Result(stdout=(
                    f"COFERLANDIA_SOURCE_REVISION={revision}\n"
                    f"HERMES_SOURCE_DIR={source}\n"
                    f"HERMES_SKILLS_DIR={skills}\n"
                    f"COFERLANDIA_MANIFEST_FILE={manifest}\n"
                ))
            settings = runner.source_settings(ctx, run=fake_run)
            self.assertEqual(settings, runner.SourceSettings(
                revision, source.resolve(), skills.resolve(), manifest.resolve()
            ))

    def test_existing_unborn_checkout_fails_closed_without_recovery_mutation(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = self.source_tree(root, runner, "b" * 40)
            calls = []
            fake = self.git_run(runner, settings, settings.revision, calls, head="UNBORN")
            with self.assertRaises(ValueError):
                runner.provision_source(settings, run=fake)
            self.assertFalse(any("fetch" in command or "checkout" in command for command in calls))

    def test_existing_source_at_other_revision_fails_without_checkout_mutation(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = self.source_tree(root, runner, "b" * 40)
            calls = []
            fake = self.git_run(runner, settings, settings.revision, calls, head="c" * 40)
            with self.assertRaisesRegex(ValueError, "declared exact revision"):
                runner.provision_source(settings, run=fake)
            self.assertFalse(any("fetch" in command or "checkout" in command for command in calls))

    def test_manifest_generation_is_immediately_checked(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = self.source_tree(root, runner, "d" * 40)
            _, manifest_tool, release = runner._source_tools(settings)
            calls = []
            def fake(command, **kwargs):
                calls.append(list(command))
                if "generate" in command:
                    settings.manifest_file.parent.mkdir(parents=True, exist_ok=True)
                    settings.manifest_file.write_text("{}\n", encoding="utf-8")
                return Result()
            runner._generate_manifest(settings, manifest_tool, release, run=fake)
            self.assertTrue(any("generate" in command for command in calls))
            self.assertTrue(any("check-source" in command for command in calls))

    def test_existing_staged_revision_is_verified_without_reinstall(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            revision = "e" * 40
            settings = self.source_tree(root, runner, revision)
            settings.manifest_file.parent.mkdir(parents=True)
            settings.manifest_file.write_text("{}\n", encoding="utf-8")
            target = settings.skills_dir / "demo"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("demo\n", encoding="utf-8")
            calls = []
            fake = self.git_run(runner, settings, revision, calls)
            runner.provision_source(settings, run=fake)
            self.assertTrue(any("check-source" in command for command in calls))
            self.assertFalse(any("install_global_skills.py" in " ".join(command) for command in calls))

    def test_runtime_skill_set_rejects_extra_or_drifted_content(self):
        runner = load_runner()
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            settings = self.source_tree(root, runner, "f" * 40)
            target = settings.skills_dir / "demo"
            target.mkdir(parents=True)
            (target / "SKILL.md").write_text("demo\n", encoding="utf-8")
            (settings.skills_dir / "stale").mkdir()
            with self.assertRaisesRegex(ValueError, "skill set drift"):
                runner.verify_runtime_skills(settings)
            (settings.skills_dir / "stale").rmdir()
            (target / "SKILL.md").write_text("drifted\n", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "skill drift"):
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
            self.assertEqual(calls[1][-2:], ["config", "--environment"])
            self.assertEqual(calls[2][-2:], ["config", "--images"])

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
            settings = runner.SourceSettings(
                "f" * 40, Path(tmp) / "source", Path(tmp) / "skills", Path(tmp) / "manifest.json"
            )
            image = "nousresearch/hermes-agent:v0.23.6@sha256:" + "d" * 64
            order = []
            outcome = runner.execute(
                ctx, "up",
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
                ctx, "check",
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
            settings = runner.SourceSettings(
                "f" * 40, Path(tmp) / "source", Path(tmp) / "skills", Path(tmp) / "manifest.json"
            )
            image = "nousresearch/hermes-agent:v0.23.6@sha256:" + "d" * 64
            outcome = runner.execute(
                ctx, "check",
                source_settings_fn=lambda _ctx: settings,
                verify_source_fn=lambda _settings: None,
                preflight_fn=lambda _ctx: [image],
                run=lambda _cmd: 0,
            )
        self.assertEqual((outcome.status, outcome.returncode, outcome.images), ("ok", 0, (image,)))

    def test_bootstrap_preserves_worker_uid_gid_for_in_container_shell_expansion(self):
        text = COMPOSE.read_text(encoding="utf-8")
        self.assertIn('chown -R "$${HERMES_WORKER_UID}:$${HERMES_WORKER_GID}" /state/developer /state/reviewer', text)
        self.assertNotIn('chown -R "$HERMES_WORKER_UID:$HERMES_WORKER_GID" /state/developer /state/reviewer', text)

    def test_developer_has_inert_remote_reviewer_identity_for_native_handoff(self):
        text = COMPOSE.read_text(encoding="utf-8")
        bootstrap = text.split("\n  bootstrap:", 1)[1].split("\n  supervisor:", 1)[0]
        developer = text.split("\n  developer:", 1)[1].split("\n  reviewer:", 1)[0]

        self.assertIn(
            "mkdir -p /state/developer/profiles/reviewer /state/developer/profiles_run_elsewhere",
            text,
        )
        self.assertIn(
            "cp /bootstrap/peer-source/reviewer-SOUL.md /bootstrap/peer/reviewer/SOUL.md",
            bootstrap,
        )
        self.assertIn(
            "cp /bootstrap/peer-source/reviewer-run-elsewhere.json "
            "/bootstrap/peer/profiles_run_elsewhere/reviewer.json",
            bootstrap,
        )
        self.assertIn("developer-peer-reviewer:/bootstrap/peer/reviewer:rw", bootstrap)
        self.assertIn(
            "developer-peer-run-elsewhere:/bootstrap/peer/profiles_run_elsewhere:rw",
            bootstrap,
        )
        self.assertIn(
            "source: ./peer/reviewer/SOUL.md\n"
            "        target: /bootstrap/peer-source/reviewer-SOUL.md\n"
            "        read_only: true",
            bootstrap,
        )
        self.assertIn(
            "source: ./peer/profiles_run_elsewhere/reviewer.json\n"
            "        target: /bootstrap/peer-source/reviewer-run-elsewhere.json\n"
            "        read_only: true",
            bootstrap,
        )
        self.assertIn(
            "developer-peer-reviewer:/opt/worker/profiles/reviewer:ro",
            developer,
        )
        self.assertIn(
            "developer-peer-run-elsewhere:/opt/worker/profiles_run_elsewhere:ro",
            developer,
        )
        self.assertNotIn("source: ./peer/reviewer", developer)
        self.assertNotIn("source: ./peer/profiles_run_elsewhere", developer)
        self.assertNotIn("HERMES_REVIEWER_ENV_FILE", developer)
        self.assertIn("  developer-peer-reviewer:\n", text)
        self.assertIn("  developer-peer-run-elsewhere:\n", text)

        peer = ROOT / "integrations" / "hermes" / "docker" / "peer"
        identity = peer / "reviewer" / "SOUL.md"
        marker = json.loads(
            (peer / "profiles_run_elsewhere" / "reviewer.json").read_text(encoding="utf-8")
        )
        self.assertTrue(identity.read_text(encoding="utf-8").strip())
        self.assertEqual(marker, {"plugin": "coferlandia-docker-peer"})
        for secret_bearing in ("config.yaml", ".env", "auth.json", "state.db"):
            self.assertFalse((identity.parent / secret_bearing).exists())


    def test_reviewer_reuses_exact_developer_workspace_read_only(self):
        text = COMPOSE.read_text(encoding="utf-8")
        env_example = (COMPOSE.parent / "instance.env.example").read_text(encoding="utf-8")
        developer = text.split("\n  developer:", 1)[1].split("\n  reviewer:", 1)[0]
        reviewer = text.split("\n  reviewer:", 1)[1].split("\n  analyst:", 1)[0]

        developer_workspace = (
            "source: ${HERMES_DEVELOPER_WORKSPACE:?HERMES_DEVELOPER_WORKSPACE is required}\n"
            "        target: /workspace"
        )
        reviewer_workspace = developer_workspace + "\n        read_only: true"

        self.assertIn(developer_workspace, developer)
        self.assertNotIn("read_only: true\n        bind:\n          create_host_path: false", developer.split(developer_workspace, 1)[1].split("\n      - ", 1)[0])
        self.assertIn(reviewer_workspace, reviewer)
        self.assertNotIn("HERMES_REVIEWER_WORKSPACE", text)
        self.assertNotIn("HERMES_REVIEWER_WORKSPACE", env_example)
        self.assertIn("HERMES_DEVELOPER_WORKSPACE=", env_example)
        self.assertIn("target: /review-output", reviewer)

    def test_kanban_contract_uses_shared_native_default_board(self):
        text = COMPOSE.read_text(encoding="utf-8")
        env_example = (COMPOSE.parent / "instance.env.example").read_text(encoding="utf-8")
        worker = text.split("  environment: &worker-environment\n", 1)[1].split("\n\nservices:", 1)[0]
        supervisor = text.split("\n  supervisor:", 1)[1].split("\n  developer:", 1)[0]

        self.assertEqual(text.count("HERMES_KANBAN_HOME: /kanban"), 2)
        self.assertIn("HERMES_KANBAN_DB: /kanban/kanban.db", worker)
        self.assertIn("HERMES_KANBAN_BOARD: ${HERMES_BOARD:-default}", worker)
        self.assertIn("HERMES_KANBAN_HOME: /kanban", supervisor)
        self.assertIn("HERMES_KANBAN_DB: /kanban/kanban.db", supervisor)
        self.assertIn("HERMES_KANBAN_BOARD: ${HERMES_BOARD:-default}", supervisor)
        self.assertIn("HERMES_BOARD=default", env_example)
        self.assertNotIn("HERMES_BOARD=example-dev", env_example)

    def test_preflight_rejects_non_default_kanban_board(self):
        runner = load_runner()
        good = "nousresearch/hermes-agent:v0.23.6@sha256:" + "9" * 64
        with tempfile.TemporaryDirectory() as tmp:
            _, ctx = self.context(tmp)

            def fake_run(command, **kwargs):
                if command[-2:] == ["config", "--quiet"]:
                    return Result()
                if command[-2:] == ["config", "--environment"]:
                    return Result(stdout="HERMES_BOARD=unexpected-board\n")
                if command[-2:] == ["config", "--images"]:
                    return Result(stdout=good + "\n")
                return Result()

            with self.assertRaisesRegex(ValueError, "HERMES_BOARD.*default"):
                runner.preflight(ctx, run=fake_run)

    def test_compose_template_preserves_portable_isolation_contract(self):
        text = COMPOSE.read_text(encoding="utf-8")
        for forbidden in ("container_name:", "depends_on:", "docker.sock", '["kanban", "daemon"'):
            self.assertNotIn(forbidden, text)
        self.assertIn("COFERLANDIA_SOURCE_REVISION", text)
        self.assertIn("COFERLANDIA_MANIFEST_FILE", text)
        self.assertIn('"127.0.0.1:${HERMES_DASHBOARD_PORT:-9119}:9119"'.replace("\\", ""), text)
        self.assertIn("worker-skills-guard:/opt/data/skills:ro", text)
        self.assertEqual(text.count("worker-skills-guard:/opt/worker/skills:ro"), 3)
        for mount in (
            "supervisor-skills-hub:/opt/data/skills/.hub:rw",
            "developer-root-skills-hub:/opt/worker/skills/.hub:rw",
            "developer-profile-skills-hub:/opt/worker/profiles/developer/skills/.hub:rw",
            "reviewer-root-skills-hub:/opt/worker/skills/.hub:rw",
            "reviewer-profile-skills-hub:/opt/worker/profiles/reviewer/skills/.hub:rw",
        ):
            self.assertIn(mount, text)
        for volume in (
            "supervisor-skills-hub",
            "developer-root-skills-hub",
            "developer-profile-skills-hub",
            "reviewer-root-skills-hub",
            "reviewer-profile-skills-hub",
            "developer-peer-reviewer",
            "developer-peer-run-elsewhere",
        ):
            self.assertIn(f"  {volume}:\n", text)
        self.assertIn("worker-skills-guard:/bootstrap/skills-guard:rw", text)
        for mount in (
            "supervisor-skills-hub:/bootstrap/skills-hub/supervisor:rw",
            "developer-root-skills-hub:/bootstrap/skills-hub/developer-root:rw",
            "developer-profile-skills-hub:/bootstrap/skills-hub/developer-profile:rw",
            "reviewer-root-skills-hub:/bootstrap/skills-hub/reviewer-root:rw",
            "reviewer-profile-skills-hub:/bootstrap/skills-hub/reviewer-profile:rw",
        ):
            self.assertIn(mount, text)
        self.assertIn("mkdir -p /bootstrap/skills-guard/.hub", text)
        self.assertIn("kanban:/bootstrap/kanban:rw", text)
        dollar = chr(36)
        expected_kanban_chown = (
            'chown -R "' + dollar * 2 + '{HERMES_WORKER_UID}:' + dollar * 2
            + '{HERMES_WORKER_GID}" /bootstrap/kanban'
        )
        self.assertIn(expected_kanban_chown, text)
        dollar = chr(36)
        expected_hub_chown = (
            'chown -R "' + dollar * 2 + '{HERMES_WORKER_UID}:' + dollar * 2
            + '{HERMES_WORKER_GID}" /bootstrap/skills-hub'
        )
        self.assertIn(expected_hub_chown, text)
        self.assertEqual(text.count('profiles: ["controller"]'), 2)
        self.assertEqual(text.count('["gateway", "run", "--no-supervise"]'), 3)
        self.assertEqual(text.count('HERMES_KANBAN_DISPATCH_IN_GATEWAY: "1"'), 1)
        self.assertEqual(text.count('HERMES_KANBAN_DISPATCH_IN_GATEWAY: "0"'), 1)
        self.assertIn("read_only: true", text)
        self.assertIn("cap_drop:\n    - ALL", text)
        self.assertIn('"host.docker.internal:host-gateway"', text)
        self.assertGreaterEqual(text.count("create_host_path: false"), 10)


    def test_worker_launcher_state_is_private_and_ephemeral(self):
        text = COMPOSE.read_text(encoding="utf-8")
        common, services = text.split("\nservices:\n", 1)
        env = common.split("  environment: &worker-environment\n", 1)[1]
        self.assertIn("    HERMES_INSTALL_STATE_DIR: /tmp/hermes-runtime/install-state\n", env)
        self.assertIn(
            "    - /tmp/hermes-runtime:rw,nosuid,nodev,noexec,size=16m,mode=0700,"
            "uid=${HERMES_WORKER_UID:-10000},gid=${HERMES_WORKER_GID:-10000}\n",
            common,
        )
        supervisor, workers = services.split("\n  developer:\n", 1)
        self.assertNotIn("HERMES_INSTALL_STATE_DIR", supervisor)
        developer, reviewer = workers.split("\n  reviewer:\n", 1)
        reviewer, analyst = reviewer.split("\n  analyst:\n", 1)
        analyst = analyst.split("\nvolumes:\n", 1)[0]
        for role in (developer, reviewer, analyst):
            self.assertIn("    <<: *worker-common\n", role)
            self.assertIn("      <<: *worker-environment\n", role)
            self.assertNotIn("HERMES_INSTALL_STATE_DIR", role)
            self.assertNotIn("target: /tmp/hermes-runtime", role)
        self.assertEqual(text.count("HERMES_INSTALL_STATE_DIR:"), 1)

    def test_worker_dispatcher_lock_namespace_is_private_but_native_board_paths_stay_shared(self):
        text = COMPOSE.read_text(encoding="utf-8")
        bootstrap = text.split("\n  bootstrap:", 1)[1].split("\n  supervisor:", 1)[0]
        developer = text.split("\n  developer:", 1)[1].split("\n  reviewer:", 1)[0]
        reviewer = text.split("\n  reviewer:", 1)[1].split("\n  analyst:", 1)[0]

        for role, section in (("developer", developer), ("reviewer", reviewer)):
            self.assertIn("kanban:/kanban:rw", section)
            self.assertIn("kanban:/kanban-shared:rw", section)
            self.assertIn("{}-dispatcher-control:/kanban/kanban:rw".format(role), section)

        self.assertIn("kanban:/bootstrap/kanban:rw", bootstrap)
        self.assertIn(
            "developer-dispatcher-control:/bootstrap/dispatcher-control/developer:rw",
            bootstrap,
        )
        self.assertIn(
            "reviewer-dispatcher-control:/bootstrap/dispatcher-control/reviewer:rw",
            bootstrap,
        )
        self.assertIn("mkdir -p /bootstrap/dispatcher-control/$${role}", bootstrap)
        for shared_path in ("attachments", "logs", "boards", "workspaces"):
            self.assertIn(
                "mkdir -p /bootstrap/kanban/kanban/{}".format(shared_path),
                bootstrap,
            )
            self.assertIn(
                "ln -sfn /kanban-shared/kanban/{0} "
                "/bootstrap/dispatcher-control/$${{role}}/{0}".format(shared_path),
                bootstrap,
            )
        self.assertIn(
            "ln -sfn /kanban-shared/kanban/current "
            "/bootstrap/dispatcher-control/$${role}/current",
            bootstrap,
        )
        self.assertIn("  developer-dispatcher-control:\n", text)
        self.assertIn("  reviewer-dispatcher-control:\n", text)

    def test_optional_analyst_inputs_and_isolation(self):
        runner = load_runner()
        runner.validate_optional_analyst_environment({"COMPOSE_PROFILES": "controller"})
        with self.assertRaisesRegex(ValueError, "requires the controller"):
            runner.validate_optional_analyst_environment({"COMPOSE_PROFILES": "analyst"})
        with self.assertRaisesRegex(ValueError, "HERMES_ANALYST_ROOT_CONFIG"):
            runner.validate_optional_analyst_environment({"COMPOSE_PROFILES": "controller,analyst"})
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            values = {"COMPOSE_PROFILES": "controller,analyst"}
            for key in ("ROOT_CONFIG", "PROFILE_CONFIG", "ENV_FILE"):
                path = root / key
                path.touch()
                values["HERMES_ANALYST_" + key] = str(path)
            workspace = root / "workspace"
            workspace.mkdir()
            values["HERMES_ANALYST_WORKSPACE"] = str(workspace)
            runner.validate_optional_analyst_environment(values)
            values["HERMES_REVIEWER_ENV_FILE"] = values["HERMES_ANALYST_ENV_FILE"]
            with self.assertRaisesRegex(ValueError, "separate role env file"):
                runner.validate_optional_analyst_environment(values)
        text = COMPOSE.read_text(encoding="utf-8")
        analyst = text.split("\n  analyst:", 1)[1].split("\nvolumes:", 1)[0]
        bootstrap = text.split("\n  bootstrap:", 1)[1].split("\n  supervisor:", 1)[0]
        self.assertIn('profiles: ["analyst"]', analyst)
        for mount in (
            "analyst-home:/opt/worker:rw",
            "kanban:/kanban:rw",
            "kanban:/kanban-shared:rw",
            "analyst-dispatcher-control:/kanban/kanban:rw",
            "worker-skills-guard:/opt/worker/profiles/analyst/skills:ro",
            "analyst-root-skills-hub:/opt/worker/skills/.hub:rw",
            "analyst-profile-skills-hub:/opt/worker/profiles/analyst/skills/.hub:rw",
            "target: /workspace\n        read_only: true",
        ):
            self.assertIn(mount, analyst)
        for forbidden in ("developer-home:", "reviewer-home:", "toolchain", "docker.sock", "review-output", "HERMES_REVIEWER_ENV_FILE", "HERMES_DEVELOPER_ENV_FILE"):
            self.assertNotIn(forbidden, analyst)
        self.assertIn("for role in developer reviewer analyst; do", bootstrap)
        self.assertIn("analyst-home:/state/analyst:rw", bootstrap)
        self.assertIn("analyst-dispatcher-control:/bootstrap/dispatcher-control/analyst:rw", bootstrap)

    def test_specialized_worker_toolset_contract_is_minimal_native_cli_config(self):
        fragment = (
            COMPOSE.parent / "specialized-worker-toolsets.yaml"
        ).read_text(encoding="utf-8")
        self.assertEqual(
            fragment,
            "# Native Hermes profile fragment for specialized Developer and Reviewer roles.\n"
            "# no_mcp is a resolver sentinel and adds no tool schema.\n"
            "platform_toolsets:\n"
            "  cli:\n"
            "    - terminal\n"
            "    - file\n"
            "    - skills\n"
            "    - no_mcp\n",
        )

        docker_readme = (COMPOSE.parent / "README.md").read_text(encoding="utf-8")
        workflow = (ROOT / "integrations" / "hermes" / "WORKFLOW.md").read_text(encoding="utf-8")
        validation = (ROOT / "integrations" / "hermes" / "VALIDATION.md").read_text(encoding="utf-8")

        for document in (docker_readme, workflow, validation):
            self.assertIn("platform_toolsets.cli", document)
            self.assertIn("terminal", document)
            self.assertIn("file", document)
            self.assertIn("skills", document)
            self.assertIn("no_mcp", document)

        self.assertIn("HERMES_KANBAN_TASK", workflow)
        self.assertIn("kanban", workflow.lower())
        self.assertIn("tools --summary", validation)
        self.assertIn("prompt-size --platform cli --json", validation)
        self.assertIn("unexpected", validation.lower())


if __name__ == "__main__":
    unittest.main()
