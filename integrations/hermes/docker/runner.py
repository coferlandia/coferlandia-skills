#!/usr/bin/env python3
from __future__ import annotations

import argparse
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

DIGEST_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
PROJECT_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,62}$")
FLOATING_TAGS = {"latest", "stable", "main", "canary"}
VERSION_TAG_RE = re.compile(r"^v[0-9]+\.[0-9]+\.[0-9]+$")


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


def preflight(ctx: Context, *, run=subprocess.run) -> list[str]:
    prefix = _prefix(ctx)
    config = run(prefix + ["config", "--quiet"], check=False, capture_output=True, text=True)
    if config.returncode != 0:
        detail = (config.stderr or config.stdout or "docker compose config failed").strip()
        raise ValueError(detail)
    images = run(prefix + ["config", "--images"], check=False, capture_output=True, text=True)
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
    preflight_fn=preflight,
    run=run_command,
) -> Outcome:
    images: tuple[str, ...] = ()
    if operation in {"init", "up", "restart", "check"}:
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
