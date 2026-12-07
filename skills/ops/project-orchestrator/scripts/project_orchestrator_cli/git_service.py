"""All orchestrator-owned git actions use argument arrays through this service."""
from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

from .contracts import DependencyError, OrchestratorError, UnsafeOperation, ValidationError


class GitService:
    def __init__(self, repo: Path):
        self.repo = repo.resolve()

    def run(self, *args: str, cwd: Path | None = None) -> str:
        try:
            env = {
                **os.environ,
                "GIT_EDITOR": "true",
                "GIT_SEQUENCE_EDITOR": "true",
                "GIT_TERMINAL_PROMPT": "0",
                "GIT_CONFIG_NOSYSTEM": "1",
                "GIT_CONFIG_GLOBAL": "/dev/null",
                "GIT_OPTIONAL_LOCKS": "0",
            }
            result = subprocess.run(
                ["git", "-c", "maintenance.auto=false", *args],
                cwd=cwd or self.repo,
                env=env,
                text=True,
                capture_output=True,
                check=False,
            )
        except FileNotFoundError as exc:
            raise DependencyError("git is required but was not found on PATH") from exc
        if result.returncode:
            raise OrchestratorError((result.stderr or result.stdout).strip() or f"git {' '.join(args)} failed")
        return result.stdout.strip()

    def common_dir(self) -> Path:
        value = Path(self.run("rev-parse", "--git-common-dir"))
        return (self.repo / value).resolve() if not value.is_absolute() else value.resolve()

    def head(self, ref: str = "HEAD", cwd: Path | None = None) -> str:
        return self.run("rev-parse", ref, cwd=cwd)

    def current_branch(self, cwd: Path | None = None) -> str:
        return self.run("branch", "--show-current", cwd=cwd)

    def branch_exists(self, branch: str) -> bool:
        return subprocess.run(["git", "show-ref", "--verify", "--quiet", f"refs/heads/{branch}"], cwd=self.repo).returncode == 0

    def clean(self, cwd: Path | None = None, *, ignore_untracked: bool = False) -> bool:
        args = ["status", "--porcelain"]
        if ignore_untracked:
            args.append("--untracked-files=no")
        return not self.run(*args, cwd=cwd)

    def ensure_repo(self) -> None:
        if self.run("rev-parse", "--is-inside-work-tree") != "true":
            raise ValidationError("current directory is not a Git worktree")

    def ensure_branch(self, branch: str, base: str) -> None:
        if not branch.startswith("orchestrator/") or ".." in branch:
            raise UnsafeOperation("unsafe orchestrator branch")
        if not self.branch_exists(branch):
            self.run("branch", branch, base)

    def add_worktree(self, path: Path, branch: str) -> None:
        if path.exists():
            raise UnsafeOperation(f"managed worktree path already exists: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.run("worktree", "add", str(path), branch)

    def add_review_worktree(self, path: Path, commit: str) -> None:
        if path.exists():
            raise UnsafeOperation(f"review worktree path already exists: {path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        self.run("worktree", "add", "--detach", str(path), commit)

    def remove_worktree(self, path: Path) -> None:
        self.run("worktree", "remove", str(path))

    def status(self, cwd: Path | None = None) -> str:
        return self.run("status", "--porcelain", cwd=cwd)

    def diff_hash(self, base: str, cwd: Path | None = None) -> str:
        root = (cwd or self.repo).resolve()
        tracked = self.run("diff", "--name-only", "--no-renames", base, cwd=root).splitlines()
        untracked = self.run("ls-files", "--others", "--exclude-standard", cwd=root).splitlines()
        digest = hashlib.sha256()
        for relative in sorted({*tracked, *untracked}):
            path = root / relative
            digest.update(relative.encode())
            digest.update(b"\0")
            if path.is_symlink():
                digest.update(b"SYMLINK\0")
                digest.update(os.readlink(path).encode())
            elif path.exists():
                executable = bool(path.stat().st_mode & 0o111)
                digest.update(b"FILE-X\0" if executable else b"FILE\0")
                digest.update(path.read_bytes())
            else:
                digest.update(b"DELETED\0")
            digest.update(b"\0")
        return digest.hexdigest()

    def changed_paths(self, cwd: Path) -> list[str]:
        """Return changed file paths without parsing whitespace-sensitive porcelain columns."""
        tracked = self.run("diff", "--name-only", "HEAD", cwd=cwd).splitlines()
        untracked = self.run("ls-files", "--others", "--exclude-standard", cwd=cwd).splitlines()
        return sorted({path for path in [*tracked, *untracked] if path})

    def changed_paths_from(self, base: str, cwd: Path) -> list[str]:
        """Return tracked and untracked paths changed from an exact baseline commit."""
        tracked = self.run("diff", "--name-only", "--no-renames", base, cwd=cwd).splitlines()
        untracked = self.run("ls-files", "--others", "--exclude-standard", cwd=cwd).splitlines()
        return sorted({path for path in [*tracked, *untracked] if path})

    @staticmethod
    def _operational_projection(path: str) -> bool:
        normalized = path.replace("\\", "/")
        while normalized.startswith("./"):
            normalized = normalized[2:]
        return normalized.startswith(".agent/work-items/")

    def product_change_paths(self, cwd: Path, *, include_work_items: bool = False) -> list[str]:
        paths = self.changed_paths(cwd)
        return [path for path in paths if include_work_items or not self._operational_projection(path)]

    def product_change_paths_from(
        self,
        base: str,
        cwd: Path,
        *,
        include_work_items: bool = False,
    ) -> list[str]:
        paths = self.changed_paths_from(base, cwd)
        return [path for path in paths if include_work_items or not self._operational_projection(path)]

    def stage_paths(self, cwd: Path, paths: list[str]) -> None:
        if paths:
            self.run("add", "--", *paths, cwd=cwd)

    def staged_paths(self, cwd: Path) -> list[str]:
        return sorted(
            path
            for path in self.run("diff", "--cached", "--name-only", "--no-renames", "HEAD", cwd=cwd).splitlines()
            if path
        )

    def index_tree(self, cwd: Path) -> str:
        return self.run("write-tree", cwd=cwd)

    def commit_tree(self, commit: str, cwd: Path) -> str:
        return self.run("show", "-s", "--format=%T", commit, cwd=cwd)

    def stage_product_changes(self, cwd: Path, *, include_work_items: bool = False) -> list[str]:
        selected = self.product_change_paths(cwd, include_work_items=include_work_items)
        self.stage_paths(cwd, selected)
        return selected

    def commit(self, message: str, cwd: Path) -> str:
        self.run("commit", "-m", message, cwd=cwd)
        return self.head("HEAD", cwd=cwd)

    def push_branch(self, branch: str, *, remote: str = "origin") -> None:
        self.run("push", "-u", remote, branch)

    def merge_ff_only(self, commit: str) -> str:
        return self.run("merge", "--ff-only", commit)

    def merge_squash(self, branch: str, cwd: Path | None = None) -> None:
        self.run("merge", "--squash", branch, cwd=cwd)

    def rebase(self, base: str, cwd: Path) -> None:
        self.run("rebase", base, cwd=cwd)

    def remove_branch(self, branch: str) -> None:
        if self.branch_exists(branch):
            self.run("branch", "-D", branch)
