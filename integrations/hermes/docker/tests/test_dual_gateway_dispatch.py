"""Linux acceptance regression for two real pinned Hermes gateways on one board."""

from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import tempfile
import time
import unittest
import uuid
from pathlib import Path


HERE = Path(__file__).resolve().parent
DOCKER_DIR = HERE.parent
REPO_ROOT = DOCKER_DIR.parents[2]
COMPOSE = DOCKER_DIR / "compose.yml"
OVERRIDE = HERE / "fixtures" / "dual-gateway.compose.yml"
PYTHON = "/opt/hermes/.venv/bin/python"
HERMES_IMAGE = (
    "nousresearch/hermes-agent:v0.23.6@"
    "sha256:0baca7f8fc79c3cac0b06d3537e8d2e98b5ee1283f2d7d73a763d42cabfa579b"
)


@unittest.skipUnless(platform.system() == "Linux", "real-gateway regression is Linux-only")
class DualGatewaySharedBoardTests(unittest.TestCase):
    def setUp(self):
        if shutil.which("docker") is None:
            self.fail("Docker is required for the real-gateway regression")
        subprocess.run(
            ["docker", "info"],
            check=True,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE,
            text=True,
            timeout=30,
        )

        self._tmp = tempfile.TemporaryDirectory(prefix="coferlandia-hermes-193-")
        self.root = Path(self._tmp.name)
        self.project = "cof193-" + uuid.uuid4().hex[:10]
        self.env = os.environ.copy()
        self.compose_file = COMPOSE
        self._prepare_fixture_files()
        self.addCleanup(self._cleanup)

        rendered = self._compose("config").stdout
        self.assertIn(HERMES_IMAGE, rendered)
        self.assertIn("/opt/hermes/hermes_cli/kanban_worker_client.py", rendered)
        self.assertIn("network_mode: none", rendered)

        self._compose("--profile", "bootstrap", "run", "--rm", "bootstrap", timeout=600)

    def _prepare_fixture_files(self):
        workspace = self.root / "workspace"
        review_output = self.root / "review-output"
        workspace.mkdir()
        review_output.mkdir()
        os.chmod(workspace, 0o777)
        os.chmod(review_output, 0o777)

        def write(name: str, text: str) -> str:
            path = self.root / name
            path.write_text(text, encoding="utf-8")
            path.chmod(0o644)
            return str(path)

        developer_root = write(
            "developer-root.yaml",
            "kanban:\n"
            "  dispatch_profiles:\n"
            "    - developer\n"
            "  dispatch_interval_seconds: 1\n"
            "  max_spawn: 1\n"
            "  max_in_progress: 1\n"
            "  max_in_progress_per_profile: 1\n",
        )
        reviewer_root = write(
            "reviewer-root.yaml",
            "kanban:\n"
            "  dispatch_profiles:\n"
            "    - reviewer\n"
            "  dispatch_interval_seconds: 1\n"
            "  max_spawn: 1\n"
            "  max_in_progress: 1\n"
            "  max_in_progress_per_profile: 1\n",
        )
        empty_config = write("empty-config.yaml", "{}\n")
        empty_env = write("empty.env", "")
        manifest = write("manifest.json", "{}\n")

        self.env.update({
            "HERMES_IMAGE": HERMES_IMAGE,
            "HERMES_PLATFORM": "linux/amd64",
            "HERMES_WORKER_UID": "10000",
            "HERMES_WORKER_GID": "10000",
            "COFERLANDIA_SOURCE_REVISION": "0" * 40,
            "COFERLANDIA_MANIFEST_FILE": manifest,
            "HERMES_SOURCE_DIR": str(REPO_ROOT),
            "HERMES_SKILLS_DIR": str(REPO_ROOT / "skills"),
            "HERMES_SUPERVISOR_CONFIG": empty_config,
            "HERMES_SUPERVISOR_ENV_FILE": empty_env,
            "HERMES_SUPERVISOR_WORKSPACE": str(workspace),
            "HERMES_DEVELOPER_ROOT_CONFIG": developer_root,
            "HERMES_DEVELOPER_PROFILE_CONFIG": empty_config,
            "HERMES_DEVELOPER_ENV_FILE": empty_env,
            "HERMES_DEVELOPER_WORKSPACE": str(workspace),
            "HERMES_REVIEWER_ROOT_CONFIG": reviewer_root,
            "HERMES_REVIEWER_PROFILE_CONFIG": empty_config,
            "HERMES_REVIEWER_ENV_FILE": empty_env,
            "HERMES_REVIEW_OUTPUT_DIR": str(review_output),
            "HERMES_BOARD": "default",
            "COMPOSE_PROFILES": "controller",
        })

    def _compose(self, *args: str, timeout: int = 180) -> subprocess.CompletedProcess:
        cmd = [
            "docker", "compose", "--ansi", "never",
            "-p", self.project,
            "--project-directory", str(DOCKER_DIR),
            "-f", str(self.compose_file),
            "-f", str(OVERRIDE),
            *args,
        ]
        try:
            return subprocess.run(
                cmd,
                env=self.env,
                check=True,
                capture_output=True,
                text=True,
                timeout=timeout,
            )
        except subprocess.CalledProcessError as exc:
            self.fail(
                "command failed: " + " ".join(cmd) +
                f"\nstdout:\n{exc.stdout}\nstderr:\n{exc.stderr}"
            )

    def _cleanup(self):
        try:
            self._compose("down", "-v", "--remove-orphans", timeout=120)
        except Exception:
            pass
        self._tmp.cleanup()

    def _exec_python(self, service: str, code: str) -> str:
        return self._compose(
            "exec", "-T", service, PYTHON, "-c", code, timeout=60
        ).stdout.strip()

    def _create_task(self, title: str) -> str:
        code = (
            "from hermes_cli import kanban_db as kb\n"
            "from hermes_cli.kanban_db_connect import connect\n"
            "conn=connect()\n"
            "try:\n"
            f"    task_id=kb.create_task(conn,title={title!r},assignee=\"developer\",workspace_kind=\"dir\",workspace_path=\"/workspace\",model_override=\"fixture-model\")\n"
            "    print(task_id)\n"
            "finally:\n"
            "    conn.close()\n"
        )
        out = self._compose(
            "run", "--rm", "--no-deps",
            "--entrypoint", PYTHON,
            "developer", "-c", code,
            timeout=120,
        ).stdout.strip()
        return out.splitlines()[-1]

    def _snapshot(self, service: str, task_id: str) -> dict:
        code = (
            "import json\n"
            "from hermes_cli.kanban_db_connect import connect\n"
            "conn=connect()\n"
            "try:\n"
            f"    row=conn.execute(\"SELECT id,status,assignee,current_run_id FROM tasks WHERE id=?\",({task_id!r},)).fetchone()\n"
            f"    runs=conn.execute(\"SELECT id,profile,outcome,started_at,ended_at FROM task_runs WHERE task_id=? ORDER BY id\",({task_id!r},)).fetchall()\n"
            f"    events=conn.execute(\"SELECT id,kind,run_id,payload FROM task_events WHERE task_id=? ORDER BY id\",({task_id!r},)).fetchall()\n"
            "    print(json.dumps({\"task\":dict(row) if row else None,\"runs\":[dict(x) for x in runs],\"events\":[dict(x) for x in events]}))\n"
            "finally:\n"
            "    conn.close()\n"
        )
        return json.loads(self._exec_python(service, code).splitlines()[-1])

    def _path_facts(self, service: str) -> dict:
        code = (
            "import json,os\n"
            "from hermes_cli import kanban_db as kb\n"
            "paths={\"attachments\":\"/kanban/kanban/attachments\",\"logs\":\"/kanban/kanban/logs\",\"boards\":\"/kanban/kanban/boards\",\"workspaces\":\"/kanban/kanban/workspaces\",\"current\":\"/kanban/kanban/current\"}\n"
            "st=os.stat(\"/kanban/kanban.db\")\n"
            "print(json.dumps({\"home\":str(kb.kanban_home()),\"db\":str(kb.kanban_db_path()),\"board\":kb.get_current_board(),\"db_inode\":f\"{st.st_dev}:{st.st_ino}\",\"paths\":{k:os.path.realpath(v) for k,v in paths.items()},\"links\":{k:os.path.islink(v) for k,v in paths.items()}}))\n"
        )
        return json.loads(self._exec_python(service, code).splitlines()[-1])

    def _lock_state(self, service: str) -> str:
        code = (
            "from pathlib import Path\n"
            "from gateway.kanban_watchers_common import _acquire_singleton_lock,_release_singleton_lock\n"
            "h,state=_acquire_singleton_lock(Path(\"/kanban/kanban/.dispatcher.lock\"))\n"
            "print(state)\n"
            "_release_singleton_lock(h)\n"
        )
        return self._exec_python(service, code).splitlines()[-1]

    def _lock_inode(self, service: str) -> str:
        code = (
            "import os\n"
            "s=os.stat(\"/kanban/kanban/.dispatcher.lock\")\n"
            "print(f\"{s.st_dev}:{s.st_ino}\")\n"
        )
        return self._exec_python(service, code).splitlines()[-1]

    def _wait_until(self, predicate, *, timeout: float, label: str):
        deadline = time.monotonic() + timeout
        last_error = None
        while time.monotonic() < deadline:
            try:
                value = predicate()
                if value:
                    return value
            except (subprocess.CalledProcessError, AssertionError, json.JSONDecodeError) as exc:
                last_error = exc
            time.sleep(0.25)
        logs = ""
        try:
            logs = self._compose("logs", "--no-color", "developer", "reviewer", timeout=30).stdout
        except Exception as exc:
            logs = f"<unable to collect logs: {exc}>"
        self.fail(f"timed out waiting for {label}; last_error={last_error}\n{logs}")

    def _wait_task_done(self, task_id: str) -> dict:
        def done_snapshot():
            snap = self._snapshot("developer", task_id)
            if snap["task"] and snap["task"]["status"] == "done":
                return snap
            return None

        return self._wait_until(
            done_snapshot,
            timeout=30,
            label=f"task {task_id} to reach done",
        )

    def _assert_native_handoff(self, snapshot: dict):
        self.assertEqual(snapshot["task"]["status"], "done")
        self.assertEqual(snapshot["task"]["assignee"], "reviewer")
        self.assertEqual([r["profile"] for r in snapshot["runs"]], ["developer", "reviewer"])
        self.assertEqual(
            [r["outcome"] for r in snapshot["runs"]],
            ["review_requested", "completed"],
        )
        self.assertTrue(all(r["ended_at"] is not None for r in snapshot["runs"]))
        claimed = [e for e in snapshot["events"] if e["kind"] == "claimed"]
        self.assertEqual(len(claimed), 2)
        # Hermes v0.23.6 omits source_status on the ordinary ready claim and
        # adds it only for the review-lane claim; absence therefore means ready.
        sources = [
            json.loads(e["payload"] or "{}").get("source_status", "ready")
            for e in claimed
        ]
        self.assertEqual(sources, ["ready", "review"])
        self.assertEqual(
            len([e for e in snapshot["events"] if e["kind"] == "review_requested"]),
            1,
        )
        self.assertEqual(
            len([e for e in snapshot["events"] if e["kind"] == "completed"]),
            1,
        )

    def test_original_shared_lock_topology_blocks_automatic_handoff(self):
        # Reconstruct the pre-fix worker mounts, preserving the real pinned
        # gateways, native DB, role routing and provider-free fixture.
        original = COMPOSE.read_text(encoding="utf-8")
        alias = "      - kanban:/kanban-shared:rw\n"
        # Scope the negative control to the original two gateways; the
        # optional Analyst is not part of this historical regression.
        start = original.index("\n  developer:\n")
        end = original.index("\n  analyst:\n", start)
        pair = original[start:end]
        self.assertEqual(pair.count(alias), 2)
        pair = pair.replace(alias, "")
        for role in ("developer", "reviewer"):
            mount = f"      - {role}-dispatcher-control:/kanban/kanban:rw\n"
            self.assertEqual(pair.count(mount), 1)
            pair = pair.replace(mount, "")
        original = original[:start] + pair + original[end:]
        self.compose_file = self.root / "original.compose.yml"
        self.compose_file.write_text(original, encoding="utf-8")
        task = self._create_task("original topology negative control")
        # Start Reviewer first to reproduce the observed live failure reliably.
        self._compose("up", "-d", "reviewer", timeout=600)
        self._wait_until(
            lambda: self._lock_state("reviewer") == "contended",
            timeout=20, label="reviewer to own the original shared lock",
        )
        self._compose("up", "-d", "developer", timeout=600)

        def developer_refused():
            message = "another gateway already holds the dispatcher lock"
            logs = self._compose("logs", "--no-color", "developer").stdout
            if message in logs:
                return True
            gateway_log = self._exec_python(
                "developer",
                "from pathlib import Path; p=Path('/opt/worker/logs/gateway.log'); "
                "print(p.read_text() if p.exists() else '')",
            )
            return message in gateway_log

        self._wait_until(
            developer_refused, timeout=30,
            label="developer native singleton lock refusal",
        )
        self.assertEqual(self._lock_inode("developer"), self._lock_inode("reviewer"))
        self.assertEqual(self._lock_state("developer"), "contended")
        time.sleep(2.2)
        for service in ("developer", "reviewer"):
            blocked = self._snapshot(service, task)
            self.assertEqual(blocked["task"]["status"], "ready")
            self.assertEqual(blocked["runs"], [])

    def test_two_real_gateways_dispatch_and_handoff_on_one_shared_board(self):
        # Reuse this existing Linux fixture for real Compose rendering only;
        # no third gateway or inference is necessary to verify the declaration.
        disabled = json.loads(self._compose("config", "--format", "json").stdout)
        self.assertNotIn("analyst", disabled["services"])
        previous_env = self.env.copy()
        try:
            root_config = self.root / "analyst-root.yaml"
            root_config.write_text("kanban:\n  dispatch_profiles: [analyst]\n", encoding="utf-8")
            analyst_env = self.root / "analyst.env"
            analyst_env.touch()
            self.env.update({
                "COMPOSE_PROFILES": "controller,analyst",
                "HERMES_ANALYST_ROOT_CONFIG": str(root_config),
                "HERMES_ANALYST_PROFILE_CONFIG": self.env["HERMES_REVIEWER_PROFILE_CONFIG"],
                "HERMES_ANALYST_ENV_FILE": str(analyst_env),
                "HERMES_ANALYST_WORKSPACE": self.env["HERMES_DEVELOPER_WORKSPACE"],
            })
            enabled = json.loads(self._compose("config", "--format", "json").stdout)
            self.assertEqual(set(enabled["services"]), set(disabled["services"]) | {"analyst"})
            analyst = enabled["services"]["analyst"]
            self.assertTrue(analyst["read_only"])
            self.assertIn("ALL", analyst["cap_drop"])
            self.assertIn("no-new-privileges:true", analyst["security_opt"])
            self.assertEqual(analyst["profiles"], ["analyst"])
            mounts = {v["target"]: v for v in analyst["volumes"]}
            self.assertEqual(mounts["/opt/worker"]["source"], "analyst-home")
            self.assertEqual(mounts["/kanban"]["source"], "kanban")
            self.assertEqual(mounts["/kanban/kanban"]["source"], "analyst-dispatcher-control")
            self.assertTrue(mounts["/workspace"]["read_only"])
            self.assertTrue(mounts["/opt/worker/profiles/analyst/.env"]["read_only"])
            self.assertEqual(mounts["/opt/worker/profiles/analyst/.env"]["source"], str(analyst_env))
            self.assertNotIn("/opt/coferlandia-toolchain", mounts)
            self.assertNotIn("/var/run/docker.sock", mounts)
        finally:
            self.env = previous_env

        first_task = self._create_task("dual-gateway automatic handoff")
        self._compose("up", "-d", "developer", timeout=600)

        def awaiting_review():
            snap = self._snapshot("developer", first_task)
            if snap["task"] and snap["task"]["status"] == "review":
                return snap
            return None

        self._wait_until(awaiting_review, timeout=30, label="developer native review request")
        # With Reviewer absent, Developer must not claim the review lane.
        time.sleep(2.2)
        waiting = self._snapshot("developer", first_task)
        self.assertEqual(waiting["task"]["status"], "review")
        self.assertEqual([r["profile"] for r in waiting["runs"]], ["developer"])
        self.assertEqual(waiting["runs"][0]["outcome"], "review_requested")
        self._compose("up", "-d", "reviewer", timeout=600)

        self._wait_until(
            lambda: self._lock_state("developer") == "contended"
            and self._lock_state("reviewer") == "contended",
            timeout=20,
            label="both real gateways to hold their dispatcher locks",
        )
        self.assertNotEqual(self._lock_inode("developer"), self._lock_inode("reviewer"))

        developer_facts = self._path_facts("developer")
        reviewer_facts = self._path_facts("reviewer")
        self.assertEqual(developer_facts["home"], "/kanban")
        self.assertEqual(reviewer_facts["home"], "/kanban")
        self.assertEqual(developer_facts["db"], "/kanban/kanban.db")
        self.assertEqual(reviewer_facts["db"], "/kanban/kanban.db")
        self.assertEqual(developer_facts["board"], "default")
        self.assertEqual(reviewer_facts["board"], "default")
        self.assertEqual(developer_facts["db_inode"], reviewer_facts["db_inode"])
        self.assertTrue(all(developer_facts["links"].values()))
        self.assertTrue(all(reviewer_facts["links"].values()))
        for key in ("attachments", "logs", "boards", "workspaces", "current"):
            expected = f"/kanban-shared/kanban/{key}"
            self.assertEqual(developer_facts["paths"][key], expected)
            self.assertEqual(reviewer_facts["paths"][key], expected)

        marker_code = (
            "from pathlib import Path\n"
            "p=Path(\"/kanban/kanban/attachments/shared-board-marker.txt\")\n"
            "p.write_text(\"shared\",encoding=\"utf-8\")\n"
            "print(p.read_text(encoding=\"utf-8\"))\n"
        )
        self.assertEqual(self._exec_python("developer", marker_code).splitlines()[-1], "shared")
        read_marker = (
            "from pathlib import Path\n"
            "print(Path(\"/kanban/kanban/attachments/shared-board-marker.txt\").read_text(encoding=\"utf-8\"))\n"
        )
        self.assertEqual(self._exec_python("reviewer", read_marker).splitlines()[-1], "shared")

        first = self._wait_task_done(first_task)
        self._assert_native_handoff(first)
        reviewer_view = self._snapshot("reviewer", first_task)
        self.assertEqual(reviewer_view["task"], first["task"])
        self.assertEqual(reviewer_view["runs"], first["runs"])

        # The production runner bootstraps before recreate. Re-run it against
        # the existing named volumes to prove dispatcher-control preparation is
        # idempotent, then recreate both gateways without replacing any volume.
        self._compose("--profile", "bootstrap", "run", "--rm", "bootstrap", timeout=600)
        self._compose("up", "-d", "--force-recreate", "developer", "reviewer", timeout=180)
        self._wait_until(
            lambda: self._lock_state("developer") == "contended"
            and self._lock_state("reviewer") == "contended",
            timeout=20,
            label="both recreated gateways to reacquire their dispatcher locks",
        )
        self.assertNotEqual(self._lock_inode("developer"), self._lock_inode("reviewer"))
        time.sleep(2.2)
        self._assert_native_handoff(self._snapshot("developer", first_task))

        # ESTOP is rooted in each isolated worker home. Engage it for both
        # dispatchers, prove a new ready card is untouched, then resume both.
        for service in ("developer", "reviewer"):
            self._compose(
                "exec", "-T", service, "/opt/hermes/.venv/bin/hermes",
                "pause", "--reason", "dual-gateway-regression",
                timeout=30,
            )
        second_task = self._create_task("estop then automatic handoff")
        time.sleep(2.2)
        paused = self._snapshot("developer", second_task)
        self.assertEqual(paused["task"]["status"], "ready")
        self.assertEqual(paused["runs"], [])

        self._compose("exec", "-T", "reviewer", "/opt/hermes/.venv/bin/hermes", "resume", timeout=30)
        # Reviewer is enabled while Developer remains paused: the ready lane
        # must remain untouched, even with an eligible Developer task present.
        time.sleep(2.2)
        reviewer_only = self._snapshot("reviewer", second_task)
        self.assertEqual(reviewer_only["task"]["status"], "ready")
        self.assertEqual(reviewer_only["runs"], [])
        self._compose("exec", "-T", "developer", "/opt/hermes/.venv/bin/hermes", "resume", timeout=30)
        second = self._wait_task_done(second_task)
        self._assert_native_handoff(second)

        # No operator dispatch command is used anywhere in this test. The only
        # task mutations after creation are performed by the stub worker after
        # native Hermes dispatch claims the corresponding run.
        # Lock ownership is proven above by a second real acquisition returning
        # contended in each scope. The conflict path itself is WARNING-level and
        # must never appear in either recreated gateway.
        logs = self._compose("logs", "--no-color", "developer", "reviewer").stdout
        self.assertNotIn("another gateway already holds the dispatcher lock", logs)


if __name__ == "__main__":
    unittest.main()
