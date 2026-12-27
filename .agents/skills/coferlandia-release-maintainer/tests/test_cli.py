from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import unittest
import zipfile
from types import SimpleNamespace
from pathlib import Path
from unittest.mock import patch

SCRIPT = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "coferlandia-release-maintainer-cli.py"
)

sys.path.insert(0, str(SCRIPT.parent))
from release_maintainer import operations  # noqa: E402


def run_cli(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, str(SCRIPT), "--repo", str(repo), *args],
        text=True,
        capture_output=True,
        check=False,
        timeout=20,
    )


def run_git_fixture(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    env = os.environ.copy()
    for key in ("GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR",
                "GIT_OBJECT_DIRECTORY", "GIT_ALTERNATE_OBJECT_DIRECTORIES"):
        env.pop(key, None)
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True,
        capture_output=True, text=True, env=env,
    )


class ReleaseMaintainerCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temp = tempfile.TemporaryDirectory()
        self.repo = Path(self.temp.name)
        (self.repo / ".claude-plugin").mkdir()
        (self.repo / "skills/meta/sample-skill").mkdir(parents=True)
        (self.repo / "_protocol/scripts").mkdir(parents=True)
        (self.repo / ".agents/skills/private").mkdir(parents=True)
        (self.repo / ".claude-plugin/plugin.json").write_text(
            json.dumps({"name": "demo", "version": "1.2.0"}) + "\n",
            encoding="utf-8",
        )
        (self.repo / "skills/INDEX.md").write_text(
            "# Index\n\n| [sample-skill](./meta/sample-skill/) | Sample | active |\n",
            encoding="utf-8",
        )
        (self.repo / "skills/meta/sample-skill/SKILL.md").write_text(
            "---\nname: sample-skill\ndescription: sample\nmetadata:\n"
            "  version: \"1.1.0\"\n  category: meta\n  status: active\n---\n\n# Sample\n",
            encoding="utf-8",
        )
        (self.repo / "skills/meta/sample-skill/CHANGELOG.md").write_text(
            "# Changelog — sample-skill\n\n## 1.1.0 — 2026-08-01\n\n"
            "### Changed\n\n- Improved behavior.\n",
            encoding="utf-8",
        )
        (self.repo / "RELEASE-NOTES.md").write_text(
            "# Releases\n\n## Unreleased\n\n## v1.2.0 (2026-08-01)\n\n"
            "### Skills\n\n| Skill | Previous | Current | Summary |\n"
            "|---|---:|---:|---|\n"
            "| sample-skill | 1.0.0 | 1.1.0 | Improved behavior. |\n",
            encoding="utf-8",
        )
        (self.repo / "README.md").write_text(
            "# Demo\n\n## Releases\n\nOld text.\n", encoding="utf-8"
        )
        for name in ("AGENTS.md", "SKILLS-GUIDE.md", "LICENSE"):
            (self.repo / name).write_text(name + "\n", encoding="utf-8")
        for script in ("validate_skill.py", "bump_version.py"):
            (self.repo / "_protocol/scripts" / script).write_text(
                "raise SystemExit(0)\n", encoding="utf-8"
            )
        (self.repo / ".agents/skills/private/secret.txt").write_text(
            "private\n", encoding="utf-8"
        )

    def tearDown(self) -> None:
        self.temp.cleanup()

    def test_render_readme_preserves_human_content(self) -> None:
        result = run_cli(self.repo, "render-readme", "--write")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)
        text = (self.repo / "README.md").read_text(encoding="utf-8")
        self.assertIn("# Demo", text)
        self.assertIn("<!-- coferlandia-latest-release:start -->", text)
        self.assertIn("| sample-skill | 1.1.0 | Improved behavior. |", text)
        self.assertIn("Old text.", text)
        check = run_cli(self.repo, "render-readme", "--check")
        self.assertEqual(check.returncode, 0, check.stdout)

    def test_check_rejects_changelog_version_drift(self) -> None:
        run_cli(self.repo, "render-readme", "--write")
        path = self.repo / "skills/meta/sample-skill/CHANGELOG.md"
        path.write_text(
            path.read_text(encoding="utf-8").replace("1.1.0", "1.0.0", 1),
            encoding="utf-8",
        )
        result = run_cli(self.repo, "check", "--release-ready")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertTrue(
            any("does not match metadata.version" in error for error in payload["errors"])
        )

    def test_release_ready_rejects_nonempty_unreleased(self) -> None:
        run_cli(self.repo, "render-readme", "--write")
        notes = self.repo / "RELEASE-NOTES.md"
        notes.write_text(
            notes.read_text(encoding="utf-8").replace(
                "## Unreleased\n\n", "## Unreleased\n\n- pending\n\n"
            ),
            encoding="utf-8",
        )
        result = run_cli(self.repo, "check", "--release-ready")
        self.assertEqual(result.returncode, 1)
        self.assertIn("non-empty Unreleased", result.stdout)

    def test_release_ready_fails_when_comparison_base_cannot_be_resolved(self) -> None:
        result = run_cli(self.repo, "check", "--base", "missing-base", "--release-ready")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertTrue(any("cannot resolve comparison base" in error for error in payload["errors"]))

    def test_release_ready_resolves_origin_base_in_a_detached_checkout(self) -> None:
        def git(*args: str) -> subprocess.CompletedProcess[str]:
            return run_git_fixture(self.repo, *args)

        git("init", "-b", "candidate")
        git("config", "user.name", "Test")
        git("config", "user.email", "test@example.com")
        git("add", ".")
        git("commit", "-m", "baseline")
        remote_base = git("rev-parse", "HEAD").stdout.strip()
        git("update-ref", "refs/remotes/origin/main", remote_base)
        git("commit", "--allow-empty", "-m", "candidate change")
        git("checkout", "--detach", "HEAD")
        git("branch", "-D", "candidate")
        (self.repo / "README.md").write_text(
            (self.repo / "README.md").read_text(encoding="utf-8") + "\nCurrent change.\n",
            encoding="utf-8",
        )
        run_cli(self.repo, "render-readme", "--write")
        result = run_cli(self.repo, "check", "--base", "main", "--release-ready")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_version_comparison_reads_merge_base_when_target_advanced_independently(self) -> None:
        run_git_fixture(self.repo, "init", "-b", "candidate")
        run_git_fixture(self.repo, "config", "user.name", "Test")
        run_git_fixture(self.repo, "config", "user.email", "test@example.com")
        run_git_fixture(self.repo, "add", ".")
        run_git_fixture(self.repo, "commit", "-m", "baseline")
        baseline = run_git_fixture(self.repo, "rev-parse", "HEAD").stdout.strip()
        run_git_fixture(self.repo, "branch", "main", baseline)
        (self.repo / "README.md").write_text("candidate change\n", encoding="utf-8")
        run_git_fixture(self.repo, "add", "README.md")
        run_git_fixture(self.repo, "commit", "-m", "candidate")
        run_git_fixture(self.repo, "checkout", "main")
        plugin = self.repo / ".claude-plugin/plugin.json"
        plugin.write_text(json.dumps({"name": "demo", "version": "1.3.0"}) + "\n", encoding="utf-8")
        run_git_fixture(self.repo, "add", str(plugin))
        run_git_fixture(self.repo, "commit", "-m", "target version bump")
        run_git_fixture(self.repo, "checkout", "candidate")

        previous = operations.base_file(self.repo, "main", ".claude-plugin/plugin.json")
        self.assertIn('"version": "1.2.0"', previous)

    def test_diff_files_includes_staged_unstaged_and_untracked_working_tree(self) -> None:
        run_git_fixture(self.repo, "init", "-b", "main")
        run_git_fixture(self.repo, "config", "user.name", "Test")
        run_git_fixture(self.repo, "config", "user.email", "test@example.com")
        tracked = self.repo / "tracked.txt"
        tracked.write_text("base\n", encoding="utf-8")
        hidden_staged = self.repo / "hidden-staged.txt"
        hidden_staged.write_text("base state\n", encoding="utf-8")
        run_git_fixture(self.repo, "add", ".")
        run_git_fixture(self.repo, "commit", "-m", "baseline")
        tracked.write_text("staged\n", encoding="utf-8")
        run_git_fixture(self.repo, "add", "tracked.txt")
        tracked.write_text("unstaged\n", encoding="utf-8")
        hidden_staged.write_text("candidate staged\n", encoding="utf-8")
        run_git_fixture(self.repo, "add", "hidden-staged.txt")
        hidden_staged.write_text("base state\n", encoding="utf-8")
        (self.repo / "new.txt").write_text("untracked\n", encoding="utf-8")

        changed = set(operations.diff_files(self.repo, "main"))
        self.assertEqual(changed, {"tracked.txt", "hidden-staged.txt", "new.txt"})

    def test_package_contains_release_notes_and_excludes_local_skill(self) -> None:
        executable = self.repo / "skills/meta/sample-skill/scripts/pm-doctor.sh"
        executable.parent.mkdir(parents=True)
        executable.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
        run_git_fixture(self.repo, "init", "-b", "main")
        run_git_fixture(self.repo, "config", "user.name", "Test")
        run_git_fixture(self.repo, "config", "user.email", "test@example.com")
        run_git_fixture(self.repo, "add", ".")
        run_git_fixture(self.repo, "update-index", "--chmod=+x", "skills/meta/sample-skill/scripts/pm-doctor.sh")
        run_git_fixture(self.repo, "commit", "-m", "fixture")
        output = self.repo / "dist/demo.plugin"
        result = run_cli(
            self.repo, "package", "--output", str(output), "--verify"
        )
        self.assertEqual(result.returncode, 0, result.stdout)
        with zipfile.ZipFile(output) as archive:
            names = archive.namelist()
            self.assertTrue(all(item.create_system == 3 for item in archive.infolist()))
            modes = {item.filename: item.external_attr >> 16 for item in archive.infolist()}
            self.assertEqual(modes["skills/meta/sample-skill/scripts/pm-doctor.sh"], 0o100755)
            self.assertTrue(all(mode in {0o100644, 0o100755} for mode in modes.values()))
        self.assertIn("RELEASE-NOTES.md", names)
        self.assertIn("SKILLS-GUIDE.md", names)
        self.assertIn("skills/meta/sample-skill/SKILL.md", names)
        self.assertFalse(any(name.startswith(".agents/") for name in names))

    def test_package_excludes_ignored_files_inside_public_directories(self) -> None:
        ignored = self.repo / "skills/meta/sample-skill/.env"
        ignored.parent.mkdir(parents=True, exist_ok=True)
        ignored.write_text("SECRET=fixture\n", encoding="utf-8")
        (self.repo / ".gitignore").write_text("skills/meta/sample-skill/.env\n", encoding="utf-8")
        self.init_git_fixture()
        output = self.repo / "dist/filtered.plugin"

        result = run_cli(self.repo, "package", "--output", str(output), "--verify")

        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with zipfile.ZipFile(output) as archive:
            self.assertNotIn("skills/meta/sample-skill/.env", archive.namelist())

    def test_package_rejects_tracked_file_under_symlinked_parent(self) -> None:
        self.init_git_fixture()
        outside = self.repo / "private-target"
        outside.mkdir()
        (outside / "leak.md").write_text("restricted", encoding="utf-8")
        tracked = self.repo / "skills/meta/sample-skill/nested/leak.md"
        tracked.parent.mkdir(parents=True)
        tracked.write_text("inside", encoding="utf-8")
        run_git_fixture(self.repo, "add", "skills/meta/sample-skill/nested/leak.md")
        run_git_fixture(self.repo, "commit", "-m", "nested source")
        tracked.unlink()
        tracked.parent.rmdir()
        if sys.platform == "win32":
            junction = subprocess.run(["cmd", "/c", "mklink", "/J", str(tracked.parent), str(outside)],
                                      capture_output=True, text=True)
            if junction.returncode:
                self.skipTest(f"directory junction unavailable: {junction.stderr or junction.stdout}")
        else:
            try:
                tracked.parent.symlink_to(outside, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"directory symlinks unavailable: {error}")
        try:
            result = run_cli(self.repo, "package", "--output", str(self.repo / "dist/leak.plugin"))
            self.assertNotEqual(result.returncode, 0)
            self.assertTrue("symlink" in (result.stdout + result.stderr).lower()
                            or "outside repository root" in (result.stdout + result.stderr).lower(),
                            result.stdout + result.stderr)
        finally:
            if sys.platform == "win32":
                os.rmdir(tracked.parent)
            else:
                tracked.parent.unlink()
            import shutil
            shutil.rmtree(outside)

    def test_package_skips_excluded_plugin_artifact_under_symlinked_parent(self) -> None:
        self.init_git_fixture()
        target = self.repo / "private-target"
        target.mkdir()
        (target / "latest.plugin").write_bytes(b"excluded")
        artifact = self.repo / "skills/meta/sample-skill/nested/latest.plugin"
        artifact.parent.mkdir(parents=True)
        artifact.write_bytes(b"local placeholder")
        run_git_fixture(self.repo, "add", "skills/meta/sample-skill/nested/latest.plugin")
        run_git_fixture(self.repo, "commit", "-m", "plugin placeholder")
        artifact.unlink()
        artifact.parent.rmdir()
        if sys.platform == "win32":
            junction = subprocess.run(["cmd", "/c", "mklink", "/J", str(artifact.parent), str(target)],
                                      capture_output=True, text=True)
            if junction.returncode:
                self.skipTest(f"directory junction unavailable: {junction.stderr or junction.stdout}")
        else:
            try:
                artifact.parent.symlink_to(target, target_is_directory=True)
            except OSError as error:
                self.skipTest(f"directory symlinks unavailable: {error}")
        try:
            tracked_artifact = "skills/meta/sample-skill/nested/latest.plugin"
            listing = subprocess.CompletedProcess(
                ["git", "ls-files"], 0, tracked_artifact + "\0", "")
            with patch.object(operations, "run_git", return_value=listing):
                files = list(operations.iter_package_files(self.repo))
            self.assertNotIn(self.repo / tracked_artifact, files)
        finally:
            if sys.platform == "win32":
                os.rmdir(artifact.parent)
            else:
                artifact.parent.unlink()
            import shutil
            shutil.rmtree(target)


    def test_package_bytes_are_stable_when_source_timestamps_change(self) -> None:
        self.init_git_fixture()
        output = self.repo / "dist/demo.plugin"
        first = run_cli(self.repo, "package", "--output", str(output), "--verify")
        self.assertEqual(first.returncode, 0, first.stdout + first.stderr)
        first_bytes = output.read_bytes()
        source = self.repo / "README.md"
        os.utime(source, (source.stat().st_atime + 10, source.stat().st_mtime + 10))
        os.chmod(source, 0o600)
        second = run_cli(self.repo, "package", "--output", str(output), "--verify")
        self.assertEqual(second.returncode, 0, second.stdout + second.stderr)
        self.assertEqual(output.read_bytes(), first_bytes)

    def test_package_entry_order_uses_posix_relative_paths(self) -> None:
        prompts = self.repo / "prompts"
        prompts.mkdir()
        for name in ("ci.md", "INDEX.md", "chat-coder.md"):
            (prompts / name).write_text(name + "\n", encoding="utf-8")
        self.init_git_fixture()
        output = self.repo / "dist/ordered.plugin"
        result = run_cli(self.repo, "package", "--output", str(output), "--verify")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        with zipfile.ZipFile(output) as archive:
            names = [name for name in archive.namelist() if name.startswith("prompts/")]
        self.assertEqual(names, sorted(names))

    def init_git_fixture(self) -> None:
        run_git_fixture(self.repo, "init", "-b", "main")
        run_git_fixture(self.repo, "config", "user.name", "Test")
        run_git_fixture(self.repo, "config", "user.email", "test@example.com")
        run_git_fixture(self.repo, "add", ".")
        run_git_fixture(self.repo, "commit", "-m", "package fixture")

    def test_package_modes_use_one_index_read(self) -> None:
        listing = b"100755 abcdef 0\tskills/tool.sh\0" \
            b"100644 123456 0\tREADME.md\0"
        with patch.object(operations.subprocess, "run", return_value=SimpleNamespace(stdout=listing)) as run_git:
            modes = operations.package_file_modes(self.repo)
        self.assertEqual(run_git.call_args.args[0][-3:], ["ls-files", "--stage", "-z"])
        self.assertEqual(modes, {"skills/tool.sh": 0o100755, "README.md": 0o100644})

    def test_package_modes_preserve_utf8_git_paths(self) -> None:
        listing = "100644 123456 0\tskills/ni\u00f1o.md\0".encode("utf-8")
        with patch.object(operations.subprocess, "run", return_value=SimpleNamespace(stdout=listing)):
            modes = operations.package_file_modes(self.repo)
        self.assertEqual(modes, {"skills/ni\u00f1o.md": 0o100644})

    def test_prepare_is_idempotent(self) -> None:
        plan = self.repo / "plan.json"
        plan.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "release_version": "1.3.0",
                    "release_date": "2026-08-02",
                    "impact": "minor",
                    "skills": [
                        {
                            "name": "sample-skill",
                            "previous_version": "1.1.0",
                            "new_version": "1.2.0",
                            "impact": "minor",
                            "summary": "Adds a deterministic release gate.",
                        }
                    ],
                    "repository_changes": ["Adds release protocol."],
                    "plugin_changes": ["Adds verified packaging."],
                    "migration_notes": [],
                }
            ),
            encoding="utf-8",
        )
        for _ in range(2):
            result = run_cli(self.repo, "prepare", "--input", str(plan))
            self.assertEqual(result.returncode, 0, result.stdout)
        manifest = json.loads(
            (self.repo / ".claude-plugin/plugin.json").read_text(encoding="utf-8")
        )
        self.assertEqual(manifest["version"], "1.3.0")
        skill_text = (self.repo / "skills/meta/sample-skill/SKILL.md").read_text(
            encoding="utf-8"
        )
        self.assertIn('version: "1.2.0"', skill_text)
        changelog = (
            self.repo / "skills/meta/sample-skill/CHANGELOG.md"
        ).read_text(encoding="utf-8")
        notes = (self.repo / "RELEASE-NOTES.md").read_text(encoding="utf-8")
        self.assertEqual(changelog.count("## 1.2.0 — 2026-08-02"), 1)
        self.assertEqual(notes.count("## v1.3.0 (2026-08-02)"), 1)
        self.assertIn(
            "**v1.3.0 — 2026-08-02**",
            (self.repo / "README.md").read_text(encoding="utf-8"),
        )

    def test_check_rejects_index_inventory_drift(self) -> None:
        run_cli(self.repo, "render-readme", "--write")
        (self.repo / "skills/INDEX.md").write_text("# Index\n", encoding="utf-8")
        result = run_cli(self.repo, "check", "--release-ready")
        self.assertEqual(result.returncode, 1)
        self.assertIn("INDEX.md is missing public skill sample-skill", result.stdout)

    def test_large_skill_body_is_checked_without_backtracking(self) -> None:
        run_cli(self.repo, "render-readme", "--write")
        skill = self.repo / "skills/meta/sample-skill/SKILL.md"
        skill.write_text(
            skill.read_text(encoding="utf-8")
            + "\n".join(f"Instruction line {index}" for index in range(20_000)),
            encoding="utf-8",
        )
        result = run_cli(self.repo, "check", "--release-ready")
        self.assertEqual(result.returncode, 0, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
