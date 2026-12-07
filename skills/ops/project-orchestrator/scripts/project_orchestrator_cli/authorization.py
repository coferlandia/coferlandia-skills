"""Deterministic write-authorization contracts for Project Orchestrator."""
from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path
from typing import Any

from .contracts import ValidationError
from .git_service import GitService

WRITE_AUTHORIZATION_MARKER = "<!-- coferlandia-write-authorization:v1 -->"


def _normalize_path(raw: Any) -> str:
    if not isinstance(raw, str):
        raise ValidationError("write authorization paths must be strings")
    value = raw.strip().replace("\\", "/")
    while value.startswith("./"):
        value = value[2:]
    if not value or value.startswith("/") or "\x00" in value:
        raise ValidationError(f"unsafe write authorization path: {raw!r}")
    parts = value.rstrip("/").split("/")
    if any(part in {"", ".", ".."} for part in parts):
        raise ValidationError(f"unsafe write authorization path: {raw!r}")
    if ":" in parts[0]:
        raise ValidationError(f"unsafe write authorization path: {raw!r}")
    suffix = "/" if value.endswith("/") else ""
    return "/".join(parts) + suffix


def _normalize_paths(raw: Any, *, field: str) -> list[str]:
    if not isinstance(raw, list):
        raise ValidationError(f"write authorization {field} must be an array")
    normalized: list[str] = []
    for item in raw:
        path = _normalize_path(item)
        if path not in normalized:
            normalized.append(path)
    return normalized


def normalize_write_authorization(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict) or value.get("version") != 1:
        raise ValidationError("write authorization requires version 1")
    allowed = _normalize_paths(value.get("allowed_paths"), field="allowed_paths")
    protected = _normalize_paths(
        value.get("protected_validation_paths", []),
        field="protected_validation_paths",
    )
    return {
        "version": 1,
        "allowed_paths": allowed,
        "protected_validation_paths": protected,
    }


def parse_write_authorization_block(text: str) -> dict[str, Any] | None:
    marker_count = text.count(WRITE_AUTHORIZATION_MARKER)
    if marker_count == 0:
        return None
    if marker_count != 1:
        raise ValidationError("task contract must contain at most one write authorization block")
    tail = text.split(WRITE_AUTHORIZATION_MARKER, 1)[1].lstrip()
    fence = "```"
    if not tail.startswith(fence + "json"):
        raise ValidationError("write authorization marker must be followed by one JSON object")
    body = tail[len(fence + "json"):].lstrip("\r\n")
    end = body.find(fence)
    if end < 0:
        raise ValidationError("write authorization JSON fence is not closed")
    payload = body[:end].strip()
    try:
        value = json.loads(payload)
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid write authorization JSON: {exc}") from exc
    return normalize_write_authorization(value)


def _authorization_hash(value: dict[str, Any]) -> str:
    payload = json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)
    return "sha256:" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def bind_write_authorization(task: dict[str, Any], baseline_commit: str) -> dict[str, Any]:
    task_id = str(task.get("id") or "").strip()
    if not task_id:
        raise ValidationError("write authorization binding requires task identity")
    baseline = str(baseline_commit or "").strip()
    if not re.fullmatch(r"[0-9a-fA-F]{40}", baseline):
        raise ValidationError("write authorization binding requires an exact baseline commit")
    raw = task.get("write_authorization")
    if raw is None:
        return {
            "version": 1,
            "mode": "legacy-unbounded",
            "task_id": task_id,
            "baseline_commit": baseline.lower(),
            "authorization_hash": None,
            "authorization": None,
        }
    authorization = normalize_write_authorization(raw)
    return {
        "version": 1,
        "mode": "bounded",
        "task_id": task_id,
        "baseline_commit": baseline.lower(),
        "authorization_hash": _authorization_hash(authorization),
        "authorization": authorization,
    }


def authorization_identity(binding: dict[str, Any]) -> dict[str, Any]:
    return {
        "version": binding.get("version"),
        "mode": binding.get("mode"),
        "task_id": binding.get("task_id"),
        "baseline_commit": binding.get("baseline_commit"),
        "authorization_hash": binding.get("authorization_hash"),
    }


def _matches_scope(path: str, scope: str) -> bool:
    if scope.endswith("/"):
        return path.startswith(scope)
    return path == scope


def evaluate_write_authorization(binding: dict[str, Any], worktree: Path) -> dict[str, Any]:
    mode = binding.get("mode")
    if mode == "legacy-unbounded":
        return {
            "passed": True,
            "status": "LEGACY_UNBOUNDED",
            "violations": [],
            "changed_paths": [],
            "identity": authorization_identity(binding),
        }
    if mode != "bounded":
        raise ValidationError(f"unsupported write authorization binding mode: {mode}")

    baseline = str(binding.get("baseline_commit") or "")
    authorization = binding.get("authorization")
    if not isinstance(authorization, dict):
        raise ValidationError("bounded write authorization binding is missing authorization")
    authorization = normalize_write_authorization(authorization)
    if binding.get("authorization_hash") != _authorization_hash(authorization):
        raise ValidationError("write authorization binding hash mismatch")
    changed = GitService(worktree).product_change_paths_from(baseline, worktree)
    allowed = authorization["allowed_paths"]
    protected = authorization["protected_validation_paths"]

    violations: list[dict[str, str]] = []
    for path in changed:
        if any(_matches_scope(path, scope) for scope in protected):
            violations.append({"path": path, "reason": "PROTECTED_VALIDATION_ARTIFACT"})
        elif not any(_matches_scope(path, scope) for scope in allowed):
            violations.append({"path": path, "reason": "OUT_OF_SCOPE"})

    return {
        "passed": not violations,
        "status": "AUTHORIZED" if not violations else "BLOCKED",
        "violations": violations,
        "changed_paths": changed,
        "identity": authorization_identity(binding),
    }
