#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import re
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
HEX40_RE = re.compile(r"^[0-9a-f]{40}$")
PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
FLOATING_TAGS = {"latest", "stable", "main", "canary"}
VERSION_TAG_RE = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+$")
SOURCE_REPOSITORY = "https://github.com/coferlandia/coferlandia-skills.git"


@dataclass(frozen=True)
class Context:
    project_name: str
    compose_file: Path
    env_file: Path


@dataclass(frozen=True)
class Outcome:
    operation: str
    project_name: str
    status: str
    returncode: int
    images: tuple[str, ...] = ()


@dataclass(frozen=True)
class SourceSettings:
    revision: str
    source_dir: Path
    skills_dir: Path


def validate_image(value: str) -> str:
    if "@" not in value:
        raise ValueError("Hermes image must be pinned by sha256 digest")
    image, digest = value.rsplit("@", 1)
    if not DIGEST_RE.fullmatch(digest):
        raise ValueError("Hermes image digest must be sha256:<64 lowercase hex>")
    slash = image.rfind("/")
    colon = image.rfind(":")
    if colon <= slash:
        raise ValueError("Hermes image must use an explicit version tag")
    tag = image[colon + 1 :]
    if not tag or tag in FLOATING_TAGS or not VERSION_TAG_RE.fullmatch(tag):
        raise ValueError("Hermes image tag must be an exact vMAJOR.MINOR.PATCH release")
    return value


def validate_resolved_images(images: Sequence[str]) -> list[str]:
    unique = sorted(set(image.strip() for image in images if image.strip()))
    if not unique:
        raise ValueError("Docker Compose resolved no Hermes images")
    for image in unique:
        validate_image(image)
    return unique


def validate_context(ctx: Context) -> Context:
    if not PROJECT_RE.fullmatch(ctx.project_name):
        raise ValueError("project_name must match [a-z0-9][a-z0-9_-]{0,62}")
    if not ctx.compose_file.is_file():
        raise ValueError(f"compose file not found: {ctx.compose_file}")
    if not ctx.env_file.is_file():
        raise ValueError(f"env file not found: {ctx.env_file}")
    return ctx


def _prefix(ctx: Context) -> list[str]:
    validate_context(ctx)
    return [
        "docker",
        "compose",
        "--project-name",
        ctx.project_name,
        "--env-file",
        str(ctx.env_file),
        "-f",
        str(ctx.compose_file),
    ]


def compose_command(ctx: Context, operation: str, extra: Sequence[str] | None = None) -> list[str]:
    prefix = _prefix(ctx)
    extra = list(extra or [])
    if operation == "init":
        return prefix + ["run", "--rm", "bootstrap"]
    if operation == "up":
        return prefix + ["up", "-d", "--remove-orphans"]
    if operation == "down":
        return prefix + ["down"]
    if operation == "restart":
        return prefix + ["restart"]
    if operation == "status":
        return prefix + ["ps"]
    if operation == "logs":
        return prefix + ["logs", "--tail", "200"] + extra
    if operation == "check":
        return prefix + ["config", "--quiet"]
    if operation == "cli":
        if not extra:
            raise ValueError("cli requires Hermes arguments")
        return prefix + ["exec", "supervisor", "hermes"] + extra
    raise ValueError(f"unsupported operation: {operation}")


def operation_commands(ctx: Context, operation: str, extra: Sequence[str] | None = None) -> list[list[str]]:
    if operation == "up":
        return [compose_command(ctx, "init"), compose_command(ctx, "up")]
    if operation == "restart":
        prefix = _prefix(ctx)
        return [
            compose_command(ctx, "init"),
            prefix + ["up", "-d", "--force-recreate", "--remove-orphans"],
        ]
    return [compose_command(ctx, operation, extra)]


def _completed(run, command: Sequence[str]):
    return run(list(command), check=False, capture_output=True, text=True)


def compose_environment(ctx: Context, *, run=subprocess.run) -> dict[str, str]:
    result = _completed(run, _prefix(ctx) + ["config", "--environment"])
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "docker compose config --environment failed").strip()
        raise ValueError(detail)
    values: dict[str, str] = {}
    for raw in result.stdout.splitlines():
        if not raw or "=" not in raw:
            continue
        key, value = raw.split("=", 1)
        values[key] = value
    return values


def source_settings(ctx: Context, *, run=subprocess.run) -> SourceSettings:
    values = compose_environment(ctx, run=run)
    revision = values.get("COFERLANDIA_SOURCE_REVISION", "").strip()
    source_dir = values.get("HERMES_SOURCE_DIR", "").strip()
    skills_dir = values.get("HERMES_SKILLS_DIR", "").strip()
    if not HEX40_RE.fullmatch(revision):
        raise ValueError("COFERLANDIA_SOURCE_REVISION must be an exact 40-character Git SHA")
    if not source_dir:
        raise ValueError("HERMES_SOURCE_DIR is required")
    if not skills_dir:
        raise ValueError("HERMES_SKILLS_DIR is required")
    return SourceSettings(revision, Path(source_dir).resolve(), Path(skills_dir).resolve())


def _run_checked(run, command: Sequence[str], label: str) -> None:
    result = _completed(run, command)
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or label).strip()
        raise ValueError(detail)


def _canonical_origin(value: str) -> bool:
    normalized = value.strip().rstrip("/")
    return normalized in {
        SOURCE_REPOSITORY.rstrip("/"),
        SOURCE_REPOSITORY.removesuffix(".git").rstrip("/"),
    }


def _git_output(settings: SourceSettings, run, *args: str, allow_failure: bool = False) -> str | None:
    result = _completed(run, ["git", "-C", str(settings.source_dir), *args])
    if result.returncode != 0:
        if allow_failure:
            return None
        detail = (result.stderr or result.stdout or f"git {' '.join(args)} failed").strip()
        raise ValueError(detail)
    return result.stdout.strip()


def _tree_snapshot(root: Path) -> dict[str, str]:
    if not root.is_dir():
        raise ValueError(f"skill directory not found: {root}")
    result: dict[str, str] = {}
    for path in sorted(
        p
        for p in root.rglob("*")
        if p.is_file()
        and "__pycache__" not in p.parts
        and p.suffix not in {".pyc", ".pyo"}
    ):
        rel = path.relative_to(root).as_posix()
        result[rel] = hashlib.sha256(path.read_bytes()).hexdigest()
    return result


def _canonical_skills(settings: SourceSettings) -> list[Path]:
    root = settings.source_dir / "skills"
    if not root.is_dir():
        raise ValueError(f"canonical Coferlandia skills directory not found: {root}")
    skills = sorted(
        skill
        for category in root.iterdir()
        if category.is_dir()
        for skill in category.iterdir()
        if skill.is_dir() and (skill / "SKILL.md").is_file()
    )
    if not skills:
        raise ValueError("canonical Coferlandia source contains no Agent Skills")
    return skills


def verify_runtime_skills(settings: SourceSettings) -> None:
    if not settings.skills_dir.is_dir():
        raise ValueError(f"flattened runtime skills not found: {settings.skills_dir}")
    for skill in _canonical_skills(settings):
        target = settings.skills_dir / skill.name
        if not target.is_dir():
            raise ValueError(f"flattened runtime skill missing: {skill.name}")
        if _tree_snapshot(skill) != _tree_snapshot(target):
            raise ValueError(f"flattened runtime skill drift: {skill.name}")


def _verify_checkout(settings: SourceSettings, *, run=subprocess.run) -> None:
    if not settings.source_dir.is_dir() or not (settings.source_dir / ".git").exists():
        raise ValueError(f"Coferlandia source checkout not found: {settings.source_dir}")
    origin = _git_output(settings, run, "remote", "get-url", "origin")
    if origin is None or not _canonical_origin(origin):
        raise ValueError("Coferlandia source checkout origin is not the canonical public repository")
    head = _git_output(settings, run, "rev-parse", "--verify", "HEAD")
    if head != settings.revision:
        raise ValueError("Coferlandia source checkout is not at the declared exact revision")
    dirty = _git_output(settings, run, "status", "--porcelain")
    if dirty:
        raise ValueError("Coferlandia source checkout must be clean and immutable")
    installer = settings.source_dir / "_protocol" / "scripts" / "install_global_skills.py"
    if not installer.is_file():
        raise ValueError(f"Coferlandia skill installer not found: {installer}")


def verify_source(settings: SourceSettings, *, run=subprocess.run) -> None:
    _verify_checkout(settings, run=run)
    verify_runtime_skills(settings)


def provision_source(settings: SourceSettings, *, run=subprocess.run) -> None:
    if settings.source_dir.exists() and not settings.source_dir.is_dir():
        raise ValueError(f"Coferlandia source path is not a directory: {settings.source_dir}")
    if not settings.source_dir.exists():
        settings.source_dir.mkdir(parents=True)

    git_marker = settings.source_dir / ".git"
    if not git_marker.exists():
        if any(settings.source_dir.iterdir()):
            raise ValueError("Coferlandia source directory is non-empty but is not a Git checkout")
        _run_checked(run, ["git", "-C", str(settings.source_dir), "init"], "git init failed")
        _run_checked(
            run,
            ["git", "-C", str(settings.source_dir), "remote", "add", "origin", SOURCE_REPOSITORY],
            "git remote add failed",
        )

    origin = _git_output(settings, run, "remote", "get-url", "origin")
    if origin is None or not _canonical_origin(origin):
        raise ValueError("Coferlandia source checkout origin is not the canonical public repository")

    head = _git_output(settings, run, "rev-parse", "--verify", "HEAD", allow_failure=True)
    if head is not None and head != settings.revision:
        raise ValueError("Coferlandia source checkout is already pinned to a different revision")

    dirty = _git_output(settings, run, "status", "--porcelain")
    if dirty:
        raise ValueError("Coferlandia source checkout must be clean before provisioning")

    if head is None:
        _run_checked(
            run,
            ["git", "-C", str(settings.source_dir), "fetch", "--depth", "1", "origin", settings.revision],
            "git fetch exact Coferlandia revision failed",
        )
        _run_checked(
            run,
            ["git", "-C", str(settings.source_dir), "checkout", "--detach", "FETCH_HEAD"],
            "git checkout exact Coferlandia revision failed",
        )

    resolved_head = _git_output(settings, run, "rev-parse", "--verify", "HEAD")
    if resolved_head != settings.revision:
        raise ValueError("Coferlandia source checkout did not resolve to the declared exact revision")

    installer = settings.source_dir / "_protocol" / "scripts" / "install_global_skills.py"
    if not installer.is_file():
        raise ValueError(f"Coferlandia skill installer not found: {installer}")
    settings.skills_dir.mkdir(parents=True, exist_ok=True)
    _run_checked(
        run,
        [sys.executable, str(installer), "--destination", str(settings.skills_dir)],
        "Coferlandia runtime skill installation failed",
    )
    verify_runtime_skills(settings)


def preflight(ctx: Context, *, run=subprocess.run) -> list[str]:
    prefix = _prefix(ctx)
    config = _completed(run, prefix + ["config", "--quiet"])
    if config.returncode != 0:
        detail = (config.stderr or config.stdout or "docker compose config failed").strip()
        raise ValueError(detail)
    images = _completed(run, prefix + ["config", "--images"])
    if images.returncode != 0:
        detail = (images.stderr or images.stdout or "docker compose config --images failed").strip()
        raise ValueError(detail)
    return validate_resolved_images(images.stdout.splitlines())


def run_command(command: Sequence[str]) -> int:
    return subprocess.run(list(command), check=False).returncode


def execute(
    ctx: Context,
    operation: str,
    extra: Sequence[str] | None = None,
    *,
    source_settings_fn=source_settings,
    provision_source_fn=provision_source,
    verify_source_fn=verify_source,
    preflight_fn=preflight,
    run=run_command,
) -> Outcome:
    images: tuple[str, ...] = ()
    if operation in {"init", "up", "restart", "check"}:
        source = source_settings_fn(ctx)
        if operation == "check":
            verify_source_fn(source)
        else:
            provision_source_fn(source)
        images = tuple(preflight_fn(ctx))
        if operation == "check":
            return Outcome(operation, ctx.project_name, "ok", 0, images)
    for command in operation_commands(ctx, operation, extra):
        returncode = run(command)
        if returncode != 0:
            return Outcome(operation, ctx.project_name, "failed", returncode, images)
    return Outcome(operation, ctx.project_name, "ok", 0, images)


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Thin Docker Compose lifecycle runner for Coferlandia Hermes instances.")
    parser.add_argument("--project-name", required=True)
    parser.add_argument("--compose-file", type=Path, default=Path(__file__).with_name("compose.yml"))
    parser.add_argument("--env-file", type=Path, required=True)
    parser.add_argument("operation", choices=["init", "up", "down", "restart", "status", "logs", "check", "cli"])
    parser.add_argument("args", nargs=argparse.REMAINDER)
    return parser.parse_args()


def main() -> int:
    args = _parse_args()
    ctx = Context(args.project_name, args.compose_file.resolve(), args.env_file.resolve())
    try:
        return execute(ctx, args.operation, args.args).returncode
    except (ValueError, OSError) as exc:
        print(f"ERROR: {exc}")
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
