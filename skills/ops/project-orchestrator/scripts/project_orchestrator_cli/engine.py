"""Deterministic Epic/task orchestration engine."""
from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from .authorization import authorization_identity, bind_write_authorization, evaluate_write_authorization, parse_write_authorization_block
from .contracts import DependencyError, OrchestratorError, UnsafeOperation, ValidationError, validate_json_schema
from .external_recommendations import dedupe_external_recommendations
from .git_service import GitService
from .integration_gates import validate_integration_config
from .materialization import materialize_github_epic
from .providers import ProcessRequest, extract_agent_result, extract_provider_usage, normalize_codex_transport_result, provider
from .state import ExecutionBudgetExceeded, RunStore, TERMINAL, atomic_json
from .work_items import direct_plan_manifest, load_manifest, next_ready_task, record_commit, requirements_for_task, task_by_id

PROJECT_ORCHESTRATOR_SKILL_VERSION = "2.21"

DEFAULT_CONFIG: dict[str, Any] = {
    "version": 2,
    "git": {
        "base_branch": "main",
        "branch_prefix": "orchestrator",
        "worktree_root": "../.worktrees",
        "require_clean_base_worktree": True,
        "fetch_before_run": False,
        "push_after_merge": False,
        "remove_review_worktree_after_review": True,
        "remove_implementation_worktree_after_integration": True,
        "delete_epic_branch_after_integration": True,
    },
    "integration": {
        "github": {
            "required_gates": [],
            "wait_seconds": 30,
            "max_wait_cycles": None,
        }
    },
    "roles": {
        role: {
            "primary": {
                "client": "codex",
                "model": "gpt-5.6-luna" if role == "code_reviewer" else "gpt-5.4-mini",
                "reasoning": "medium",
            },
            "fallbacks": [{"client": "opencode", "model": "opencode/big-pickle", "variant": "high"}],
        }
        for role in ("orchestrator", "coding_agent", "completion_verifier", "code_reviewer", "fix_agent")
    },
    "providers": {
        "codex": {
            "command": "codex",
            "enabled": True,
            "sandbox": {
                "orchestrator": "read-only",
                "coding_agent": "workspace-write",
                "completion_verifier": "read-only",
                "code_reviewer": "read-only",
                "fix_agent": "workspace-write",
            },
        },
        "opencode": {"command": "opencode", "enabled": True, "server": {"enabled": False, "url": "http://localhost:4096"}},
    },
    "retry": {
        "provider_wait_seconds": 300,
        "transient_attempts_per_provider": 2,
        "max_provider_wait_cycles": 4,
        "persist_before_wait": True,
        "retry_jitter_seconds": 0,
    },
    "timeouts": {
        "specification_analysis_seconds": 1800,
        "coding_seconds": 14400,
        "completion_verification_seconds": 1800,
        "review_seconds": 3600,
        "fix_seconds": 7200,
        "test_seconds": 3600,
        "process_termination_grace_seconds": 30,
    },
    "loops": {"max_no_progress_cycles": 3, "max_malformed_result_cycles": 3, "max_review_fix_cycles": 4},
    "budgets": {
        "provider_attempts_per_work_unit": 24,
        "malformed_results_per_work_unit": 6,
        "state_transitions_per_work_unit": 96,
        "provider_seconds_per_work_unit": 21600,
    },
    "protocol": {"version": "1.0", "retain_full_event_streams": True, "retain_stdout": True, "retain_stderr": True, "redact_secrets": True},
    "validation": {"commands": []},
}


def now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _config_fingerprint(config: dict[str, Any]) -> str:
    payload = json.dumps(config, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    return "sha256:" + hashlib.sha256(payload).hexdigest()


def config_path(repo: Path) -> Path:
    return repo / ".project-orchestrator" / "config.json"


def _deep_merge(default: dict[str, Any], override: dict[str, Any]) -> dict[str, Any]:
    result = json.loads(json.dumps(default))
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(result.get(key), dict):
            result[key] = _deep_merge(result[key], value)
        else:
            result[key] = value
    return result


def load_config(repo: Path, requested: str | None = None) -> tuple[Path, dict[str, Any]]:
    path = Path(requested).resolve() if requested else config_path(repo)
    if not path.exists():
        return path, json.loads(json.dumps(DEFAULT_CONFIG))
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValidationError(f"invalid JSON configuration: {exc}") from exc
    if raw.get("version") == 1:
        raw = {**raw, "version": 2}
        git = dict(raw.get("git") or {})
        for retired in (
            "merge_strategy",
            "base_update_strategy",
            "candidate_commit_strategy",
            "one_commit_per_phase",
            "delete_phase_branch_after_merge",
            "remove_implementation_worktree_after_merge",
        ):
            git.pop(retired, None)
        raw["git"] = git
    value = _deep_merge(DEFAULT_CONFIG, raw)
    validate_config(value)
    return path, value


def validate_config(value: dict[str, Any]) -> None:
    if value.get("version") != 2:
        raise ValidationError("configuration version must be 2")
    for key in ("git", "integration", "roles", "providers", "retry", "timeouts", "loops", "budgets", "protocol", "validation"):
        if not isinstance(value.get(key), dict):
            raise ValidationError(f"configuration requires object: {key}")
    for role in ("orchestrator", "coding_agent", "completion_verifier", "code_reviewer", "fix_agent"):
        if role not in value["roles"]:
            raise ValidationError(f"configuration requires role: {role}")
    commands = value["validation"].get("commands", [])
    if not isinstance(commands, list):
        raise ValidationError("validation.commands must be an array")
    reason = value["validation"].get("not_applicable_reason")
    if reason is not None and (not isinstance(reason, str) or not reason.strip()):
        raise ValidationError("validation.not_applicable_reason must be a non-empty string")
    if commands and reason:
        raise ValidationError("validation commands and not_applicable_reason are mutually exclusive")
    for path, raw in (
        ("retry.max_provider_wait_cycles", value["retry"].get("max_provider_wait_cycles")),
        ("loops.max_review_fix_cycles", value["loops"].get("max_review_fix_cycles")),
    ):
        if not isinstance(raw, int) or isinstance(raw, bool) or raw <= 0:
            raise ValidationError(f"{path} must be a positive integer")
    for name, raw in value["budgets"].items():
        if not isinstance(raw, (int, float)) or isinstance(raw, bool) or raw <= 0:
            raise ValidationError(f"budgets.{name} must be a positive number")
    validate_integration_config(value)


def _execution_control_for_manifest(config: dict[str, Any], manifest: dict[str, Any]) -> dict[str, Any]:
    """Build finite persisted run budgets from the approved executable work graph."""

    work_units = max(1, len(manifest.get("tasks", []))) + 1  # task work plus holistic review
    budget_config = config["budgets"]
    limits = {
        "provider_attempts": int(budget_config["provider_attempts_per_work_unit"] * work_units),
        "malformed_results": int(budget_config["malformed_results_per_work_unit"] * work_units),
        "state_transitions": int(budget_config["state_transitions_per_work_unit"] * work_units),
        "provider_seconds": float(budget_config["provider_seconds_per_work_unit"] * work_units),
        "provider_wait_cycles": int(config["retry"]["max_provider_wait_cycles"] * work_units),
        "review_fix_cycles": int(config["loops"]["max_review_fix_cycles"] * work_units),
    }
    return {
        "schema_version": 1,
        "work_units": work_units,
        "budgets": {
            name: {"limit": limit, "used": 0, "by_work_item": {}}
            for name, limit in limits.items()
        },
        "active_operation": None,
        "budget_blocker": None,
        "extensions": [],
    }


_NEXT_OPERATION = {
    "INITIALIZED": "validate-config",
    "CONFIG_VALIDATED": "resolve-contract",
    "CONTRACT_RESOLVED": "create-epic-worktree",
    "EPIC_WORKTREE_CREATING": "finish-epic-worktree",
    "EPIC_WORKTREE_CREATED": "select-task-or-holistic-review",
    "TASK_SELECTED": "run-coding-agent",
    "CODING_RUNNING": "run-coding-agent",
    "CODING_REPORTED": "verify-completion",
    "CODING_INCOMPLETE": "recover-incomplete-coding",
    "COMPLETION_VERIFYING": "run-completion-verifier",
    "CANDIDATE_PREPARING": "commit-candidate",
    "CANDIDATE_COMMITTED": "create-review-worktree",
    "REVIEW_WORKTREE_CREATING": "finish-review-worktree",
    "REVIEW_WORKTREE_CREATED": "run-independent-review",
    "REVIEW_RUNNING": "run-independent-review",
    "FIXES_REQUIRED": "run-fix-agent",
    "FIXING": "recover-fix-operation",
    "FIX_COMMIT_PREPARING": "commit-review-fix",
    "REVIEW_PASSED": "mark-task-ready",
    "TASK_READY_FOR_MERGE": "select-next-task-or-holistic-review",
    "HOLISTIC_REVIEW_WORKTREE_CREATING": "finish-holistic-review-worktree",
    "HOLISTIC_REVIEW_WORKTREE_CREATED": "run-holistic-review",
    "HOLISTIC_REVIEW_RUNNING": "run-holistic-review",
    "HOLISTIC_FIXES_REQUIRED": "run-holistic-fix-agent",
    "HOLISTIC_FIXING": "recover-holistic-fix-operation",
    "HOLISTIC_FIX_COMMIT_PREPARING": "commit-holistic-review-fix",
    "EPIC_READY_FOR_INTEGRATION": "prepare-integration",
    "WAITING_FOR_PROVIDER": "resume-provider-operation",
    "WAITING_FOR_DEPENDENCY": "explicit-resume-after-dependency-change",
    "WAITING_FOR_BUDGET": "authorize-budget-extension-or-cancel",
}


_EXECUTION_LOOP_STATES = {
    "WAITING_FOR_PROVIDER",
    "EPIC_WORKTREE_CREATING",
    "EPIC_WORKTREE_CREATED",
    "TASK_READY_FOR_MERGE",
    "TASK_SELECTED",
    "CODING_RUNNING",
    "CODING_REPORTED",
    "CODING_INCOMPLETE",
    "COMPLETION_VERIFYING",
    "CANDIDATE_PREPARING",
    "FIX_COMMIT_PREPARING",
    "CANDIDATE_COMMITTED",
    "REVIEW_WORKTREE_CREATING",
    "REVIEW_WORKTREE_CREATED",
    "REVIEW_RUNNING",
    "FIXES_REQUIRED",
    "FIXING",
    "REVIEW_PASSED",
    "HOLISTIC_REVIEW_WORKTREE_CREATING",
    "HOLISTIC_REVIEW_WORKTREE_CREATED",
    "HOLISTIC_REVIEW_RUNNING",
    "HOLISTIC_FIXES_REQUIRED",
    "HOLISTIC_FIXING",
    "HOLISTIC_FIX_COMMIT_PREPARING",
}


def _sync_state(target: dict[str, Any], store: RunStore) -> dict[str, Any]:
    fresh = store.load()
    target.clear()
    target.update(fresh)
    return target


def _operational_snapshot(state: dict[str, Any]) -> dict[str, Any]:
    control = state.get("execution_control") if isinstance(state.get("execution_control"), dict) else {}
    budgets = control.get("budgets") if isinstance(control.get("budgets"), dict) else {}
    evidence = state.get("test_evidence") if isinstance(state.get("test_evidence"), dict) else None
    attempts = [item for item in state.get("provider_attempts", []) if isinstance(item, dict)]
    last_attempt = attempts[-1] if attempts else None
    blocker = control.get("budget_blocker")
    if blocker is None and isinstance(state.get("recovery_blocker"), dict):
        blocker = state.get("recovery_blocker")
    if blocker is None and state.get("state") == "WAITING_FOR_DEPENDENCY":
        blocker = state.get("dependency_wait")
    if blocker is None and (
        str(state.get("state", "")).startswith("BLOCKED_")
        or state.get("state") in {"TERMINAL_FAILURE", "WAITING_FOR_PROVIDER"}
    ):
        events = state.get("events") or []
        blocker = (events[-1].get("detail") if events and isinstance(events[-1], dict) else None) or state.get("retry")

    manifest = state.get("manifest") if isinstance(state.get("manifest"), dict) else {}
    tasks = [item for item in manifest.get("tasks", []) if isinstance(item, dict)]
    current_task_id = state.get("current_task_id")
    current_task = next((item for item in tasks if item.get("id") == current_task_id), None)
    source = manifest.get("source") if isinstance(manifest.get("source"), dict) else {}

    def usage_total(name: str) -> float | int | None:
        if not attempts:
            return None
        values = [
            item.get("usage", {}).get(name)
            if isinstance(item.get("usage"), dict)
            else None
            for item in attempts
        ]
        if any(not isinstance(value, (int, float)) or isinstance(value, bool) for value in values):
            return None
        return sum(values)

    token_fields = ("input_tokens", "output_tokens", "cached_input_tokens")
    known_token_fields = [
        all(
            isinstance(item.get("usage"), dict)
            and isinstance(item.get("usage", {}).get(name), (int, float))
            and not isinstance(item.get("usage", {}).get(name), bool)
            for item in attempts
        )
        for name in token_fields
    ]
    any_token_observed = any(
        isinstance(item.get("usage"), dict)
        and any(isinstance(item.get("usage", {}).get(name), (int, float)) for name in token_fields)
        for item in attempts
    )
    token_coverage = (
        "complete"
        if attempts and all(known_token_fields)
        else "partial"
        if any_token_observed
        else "unavailable"
    )

    resources = state.get("resources") if isinstance(state.get("resources"), dict) else {}
    return {
        "run_id": state.get("run_id"),
        "state": state.get("state"),
        "epic_issue": source.get("epic_issue"),
        "current_task": current_task_id,
        "current_task_issue": current_task.get("issue") if current_task else None,
        "next_operation": (
            "resolve-active-provider-process"
            if isinstance(state.get("recovery_blocker"), dict)
            else _NEXT_OPERATION.get(str(state.get("state"))) or (
                "none" if state.get("state") in TERMINAL else "safe-stop-unhandled-state"
            )
        ),
        "controller": state.get("controller"),
        "config_fingerprint": state.get("config_fingerprint"),
        "candidate": state.get("candidate_commit") or state.get("final_reviewed_sha"),
        "work_items": [
            {"id": item.get("id"), "issue": item.get("issue"), "status": item.get("status", "pending")}
            for item in tasks
        ],
        "resources": {
            "implementation_worktree": resources.get("implementation_worktree"),
            "review_worktree": resources.get("review_worktree"),
            "epic_branch": resources.get("epic_branch"),
        },
        "evidence": {
            "deterministic_validation": evidence.get("status") if evidence else None,
            "diff_hash": evidence.get("diff_hash") if evidence else None,
            "provider_attempts": len(attempts),
            "task_review_rounds": sum(len(value) for value in state.get("task_reviews", {}).values()),
            "holistic_review_rounds": len(state.get("holistic_reviews", [])),
        },
        "last_provider_operation": (
            {
                "operation_id": last_attempt.get("operation_id"),
                "status": last_attempt.get("status"),
                "role": last_attempt.get("role"),
                "provider": last_attempt.get("provider"),
                "model": last_attempt.get("model"),
                "classification": last_attempt.get("classification"),
                "elapsed_seconds": last_attempt.get("elapsed_seconds"),
            }
            if last_attempt
            else None
        ),
        "usage": {
            "input_tokens": usage_total("input_tokens"),
            "output_tokens": usage_total("output_tokens"),
            "cached_input_tokens": usage_total("cached_input_tokens"),
            "actual_cost_usd": usage_total("actual_cost_usd"),
            "equivalent_api_cost_usd": usage_total("equivalent_api_cost_usd"),
            "token_coverage": token_coverage,
            "source": (
                "provider_events"
                if any(
                    isinstance(item.get("usage"), dict)
                    and item.get("usage", {}).get("source") == "provider_events"
                    for item in attempts
                )
                else None
            ),
            "unit": (
                "tokens"
                if any(
                    isinstance(item.get("usage"), dict)
                    and item.get("usage", {}).get("unit") == "tokens"
                    for item in attempts
                )
                else None
            ),
        },
        "budgets": {
            name: {
                "limit": value.get("limit"),
                "used": value.get("used"),
                "remaining": max(
                    0,
                    float(value.get("limit", 0)) - float(value.get("used", 0)),
                ),
            }
            for name, value in sorted(budgets.items())
            if isinstance(value, dict)
        },
        "active_operation": control.get("active_operation"),
        "blocker": blocker,
    }

def _resolve_manifest(
    repo: Path,
    *,
    spec: Path | None,
    epic: str | None,
    manifest_path: Path | None,
    dry_run: bool,
) -> dict[str, Any]:
    if sum(value is not None for value in (spec, epic, manifest_path)) != 1:
        raise ValidationError("exactly one execution source is required: --spec, --epic, or --manifest")
    if spec is not None:
        return direct_plan_manifest(spec)
    if manifest_path is not None:
        return load_manifest(manifest_path)
    if dry_run:
        raise ValidationError("GitHub --epic dry-run requires local materialization; run materialize first and use --manifest for a mutation-free preview")
    assert epic is not None
    return materialize_github_epic(repo, epic)


def _epic_slug(manifest: dict[str, Any]) -> str:
    raw = str(manifest.get("epic", {}).get("id") or "epic")
    return re.sub(r"[^a-z0-9-]+", "-", raw.lower()).strip("-") or "epic"


def _contract_projection_hashes(repo: Path, manifest: dict[str, Any]) -> dict[str, str]:
    projections: dict[str, str] = {}
    for node in [manifest.get("epic", {}), *manifest.get("tasks", [])]:
        raw = node.get("path")
        if not raw:
            continue
        source = Path(raw)
        source = source if source.is_absolute() else repo / source
        if not source.is_file():
            continue
        try:
            relative = source.resolve().relative_to(repo.resolve())
        except ValueError:
            continue
        projections[str(relative).replace("\\", "/")] = hashlib.sha256(source.read_bytes()).hexdigest()
    return dict(sorted(projections.items()))


def _worktree_assignment(repo: Path, config: dict[str, Any], run_id: str, manifest: dict[str, Any], base: str) -> dict[str, Any]:
    root = (repo / config["git"]["worktree_root"]).resolve()
    branch = f"{config['git']['branch_prefix']}/{run_id}/{_epic_slug(manifest)}"
    path = root / repo.name / run_id / "implementation"
    return {
        "branch": branch,
        "implementation_worktree": str(path),
        "review_pattern": str(path.parent / "review-<kind>-<cycle>-<short-sha>"),
        "base_commit": base,
        "contract_projection_hashes": _contract_projection_hashes(repo, manifest),
    }


def _copy_contracts_to_worktree(
    repo: Path,
    worktree: Path,
    manifest: dict[str, Any],
    projection_hashes: dict[str, str] | None = None,
) -> dict[str, Any]:
    copied = json.loads(json.dumps(manifest))
    for node in [copied.get("epic", {}), *copied.get("tasks", [])]:
        raw = node.get("path")
        if not raw:
            continue
        source = Path(raw)
        source = source if source.is_absolute() else repo / source
        if not source.exists():
            continue
        try:
            relative = source.resolve().relative_to(repo.resolve())
        except ValueError:
            continue
        relative_text = str(relative).replace("\\", "/")
        if projection_hashes is not None:
            expected_hash = projection_hashes.get(relative_text)
            actual_hash = hashlib.sha256(source.read_bytes()).hexdigest()
            if not expected_hash or actual_hash != expected_hash:
                raise UnsafeOperation(
                    f"contract projection source changed across recovery boundary: {relative_text}"
                )
        target = worktree / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(source, target)
        node["path"] = relative_text
    manifest_path = worktree / ".agent" / "work-items" / _epic_slug(copied) / "manifest.json"
    if copied.get("source", {}).get("kind") == "github":
        manifest_path = worktree / ".agent" / "work-items" / f"epic-{copied['source']['epic_issue']}" / "manifest.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    atomic_json(manifest_path, copied)
    copied["local_manifest_path"] = str(manifest_path)
    return copied


def prepare_run(
    repo: Path,
    spec: Path | None,
    config: dict[str, Any],
    run_id: str,
    dry_run: bool,
    base_override: str | None = None,
    *,
    epic: str | None = None,
    manifest_path: Path | None = None,
) -> dict[str, Any]:
    git = GitService(repo)
    git.ensure_repo()
    base_branch = base_override or config["git"]["base_branch"]
    base = git.head(base_branch)
    if config["git"].get("require_clean_base_worktree") and not git.clean():
        raise ValidationError("base worktree must be clean")
    manifest = _resolve_manifest(repo, spec=spec, epic=epic, manifest_path=manifest_path, dry_run=dry_run)
    assignment = _worktree_assignment(repo, config, run_id, manifest, base)
    result = {
        "run_id": run_id,
        "base_branch": base_branch,
        "base_commit": base,
        "manifest": manifest,
        "intended": assignment,
        "state_path": str(git.common_dir() / "project-orchestrator" / "runs" / run_id),
    }
    if dry_run:
        return result

    store = RunStore(git.common_dir(), run_id)
    store.create({
        "run_id": run_id,
        "state": "INITIALIZED",
        "repository": str(repo),
        "base_branch": base_branch,
        "base_commit": base,
        "manifest": manifest,
        "current_task_id": None,
        "resources": {},
        "retry": {},
        "cleanup_ownership": [],
        "task_reviews": {},
        "holistic_reviews": [],
        "provider_attempts": [],
        "sessions": {},
        "final_reviewed_sha": None,
        "controller": {"skill": "project-orchestrator", "revision": PROJECT_ORCHESTRATOR_SKILL_VERSION},
        "config_fingerprint": _config_fingerprint(config),
        "execution_control": _execution_control_for_manifest(config, manifest),
    })
    atomic_json(store.root / "execution-manifest.json", manifest)
    store.transition("CONFIG_VALIDATED")
    store.transition("CONTRACT_RESOLVED")
    value = store.load()
    value["worktree_assignment"] = assignment
    atomic_json(store.state_file, value)
    value = store.transition("EPIC_WORKTREE_CREATING", assignment)
    _complete_epic_worktree_creation(store, value, repo)
    _write_reports(store, store.load())
    return result


def _write_reports(store: RunStore, state: dict[str, Any]) -> None:
    manifest = state.get("manifest", {})
    tasks = manifest.get("tasks", [])
    operational = _operational_snapshot(state)
    budget_lines = [
        f"- {name}: {value.get('used')} / {value.get('limit')} (remaining {value.get('remaining')})"
        for name, value in operational["budgets"].items()
    ] or ["- none recorded"]
    last_provider = operational.get("last_provider_operation")
    provider_line = (
        f"{last_provider.get('role')} via {last_provider.get('provider')} / {last_provider.get('model')} "
        f"[{last_provider.get('status')}, {last_provider.get('classification')}]"
        if last_provider
        else "none"
    )
    blocker_text = (
        json.dumps(operational.get("blocker"), ensure_ascii=False, sort_keys=True)
        if operational.get("blocker")
        else "none"
    )
    files = {
        "RUN.md": (
            f"# Orchestration run {state['run_id']}\n\n"
            f"Base: {state.get('base_branch')} / {state.get('base_commit')}\n"
            f"Mode: {manifest.get('execution_mode')}\n"
            f"Controller: {operational.get('controller')}\n"
            f"Config: {operational.get('config_fingerprint')}\n"
        ),
        "WORK-ITEMS.md": "# Work items\n\n"
        + "\n".join(f"- {task['id']}: {task.get('status', 'pending')}" for task in tasks)
        + "\n",
        "CURRENT-STATUS.md": (
            "# Current status\n\n"
            f"- Run: {state['run_id']}\n"
            f"- State: {state['state']}\n"
            f"- Epic issue: {operational.get('epic_issue') or 'none'}\n"
            f"- Task: {operational.get('current_task') or 'none'}\n"
            f"- Task issue: {operational.get('current_task_issue') or 'none'}\n"
            f"- Next operation: {operational.get('next_operation')}\n"
            f"- Candidate: {operational.get('candidate') or 'none'}\n"
            f"- Last provider operation: {provider_line}\n"
            f"- Deterministic validation: {operational['evidence'].get('deterministic_validation') or 'none'}\n"
            f"- Implementation worktree: {operational['resources'].get('implementation_worktree') or 'none'}\n"
            f"- Blocker: {blocker_text}\n\n"
            "## Budgets\n\n"
            + "\n".join(budget_lines)
            + "\n"
        ),
    }

    incident_states = set(TERMINAL) - {"PROJECT_COMPLETED"}
    incident_active = (
        state.get("state") in incident_states
        or state.get("state") in {"WAITING_FOR_PROVIDER", "WAITING_FOR_DEPENDENCY", "WAITING_FOR_BUDGET"}
        or isinstance(state.get("recovery_blocker"), dict)
    )
    incident_path = store.root / "INCIDENT.md"
    if incident_active:
        recent_transitions = [
            event
            for event in state.get("events", [])
            if isinstance(event, dict) and (event.get("from") is not None or event.get("to") is not None)
        ][-5:]
        transitions = "\n".join(
            f"- {item.get('at')}: {item.get('from', 'n/a')} -> {item.get('to', 'n/a')}"
            for item in recent_transitions
        ) or "- none recorded"
        recovery = operational.get("next_operation")
        if state.get("state") == "WAITING_FOR_BUDGET" and isinstance(operational.get("blocker"), dict):
            blocked_budget = operational["blocker"].get("budget")
            recovery = f"resume {state['run_id']} --extend-budget {blocked_budget}=<positive amount>"
        elif state.get("state") == "WAITING_FOR_DEPENDENCY":
            recovery = f"resume {state['run_id']} after the external dependency changes"
        elif isinstance(state.get("recovery_blocker"), dict):
            recovery = (
                "verify the recorded provider process is no longer active, resolve/remove only the owned PID marker, "
                f"then resume {state['run_id']}; automatic duplicate launch is disabled"
            )
        files["INCIDENT.md"] = (
            f"# Incident — {state['run_id']}\n\n"
            "## Deterministic facts\n\n"
            f"- State: {state.get('state')}\n"
            f"- Epic issue: {operational.get('epic_issue') or 'none'}\n"
            f"- Task: {operational.get('current_task') or 'none'}\n"
            f"- Task issue: {operational.get('current_task_issue') or 'none'}\n"
            f"- Controller: {json.dumps(operational.get('controller'), sort_keys=True)}\n"
            f"- Config fingerprint: {operational.get('config_fingerprint') or 'unknown'}\n"
            f"- Candidate: {operational.get('candidate') or 'none'}\n"
            f"- Last provider operation: {provider_line}\n"
            f"- Blocker: {blocker_text}\n"
            f"- Usage: {json.dumps(operational.get('usage'), sort_keys=True)}\n"
            f"- Evidence: {json.dumps(operational.get('evidence'), sort_keys=True)}\n\n"
            "## Recent transitions\n\n"
            + transitions
            + "\n\n"
            "## Recovery\n\n"
            f"- Authorized next operation: {recovery}\n"
            f"- Preserved implementation worktree: {operational['resources'].get('implementation_worktree') or 'none'}\n"
            f"- Run state: {store.state_file}\n\n"
            "## Interpretation boundary\n\n"
            "The facts above are controller-observed. A deeper semantic/root cause is not inferred unless supported by persisted evidence.\n"
        )
    elif incident_path.exists():
        incident_path.unlink()

    if state.get("state") == "PROJECT_COMPLETED":
        files["FINAL-REPORT.md"] = (
            f"# Final report — {state['run_id']}\n\n"
            "## Deterministic facts\n\n"
            f"- State: {state.get('state')}\n"
            f"- Epic issue: {operational.get('epic_issue') or 'none'}\n"
            f"- Candidate: {operational.get('candidate') or 'none'}\n"
            f"- Controller: {json.dumps(operational.get('controller'), sort_keys=True)}\n"
            f"- Config fingerprint: {operational.get('config_fingerprint') or 'unknown'}\n"
            f"- Deterministic validation: {operational['evidence'].get('deterministic_validation') or 'none'}\n"
            f"- Evidence: {json.dumps(operational.get('evidence'), sort_keys=True)}\n"
            f"- Usage: {json.dumps(operational.get('usage'), sort_keys=True)}\n\n"
            "## Budgets\n\n"
            + "\n".join(budget_lines)
            + "\n\n"
            "## Preservation\n\n"
            f"- Run state: {store.state_file}\n"
            f"- Implementation worktree: {operational['resources'].get('implementation_worktree') or 'none'}\n"
        )
    for name, content in files.items():
        (store.root / name).write_text(content, encoding="utf-8")

def _required_dependency_identities(value: dict[str, Any]) -> list[dict[str, str]]:
    identities: dict[tuple[str, ...], dict[str, str]] = {}

    def add_identity(item: Any) -> None:
        if not isinstance(item, dict):
            return

        provider_id = str(item.get("provider_id") or "").strip()
        skill_id = str(item.get("skill_id") or "").strip()
        if provider_id and skill_id:
            identities[("external-skill", provider_id, skill_id)] = {
                "provider_id": provider_id,
                "skill_id": skill_id,
            }
            return

        dependency_kind = str(item.get("dependency_kind") or "").strip().lower()
        dependency_id = str(item.get("dependency_id") or "").strip()
        if dependency_kind in {"executable", "service", "tool", "data"} and dependency_id:
            identities[("generic", dependency_kind, dependency_id)] = {
                "dependency_kind": dependency_kind,
                "dependency_id": dependency_id,
            }

    for item in value.get("controller_required_dependencies", []) or []:
        add_identity(item)

    for item in value.get("required_dependencies", []) or []:
        add_identity(item)

    for item in value.get("external_skill_recommendations", []) or []:
        if not isinstance(item, dict) or str(item.get("level") or "").strip().lower() != "required":
            continue
        add_identity(item)

    return [identities[key] for key in sorted(identities)]


def _normalized_validation_progress(value: Any) -> dict[str, Any] | None:
    if not isinstance(value, dict):
        return None
    checks: list[dict[str, Any]] = []
    for item in value.get("checks", []) or []:
        if not isinstance(item, dict):
            continue
        command = item.get("command")
        if isinstance(command, list):
            command = [str(part) for part in command]
        elif command is not None:
            command = str(command)
        checks.append(
            {
                "command": command,
                "returncode": item.get("returncode"),
                "failure": item.get("failure"),
            }
        )
    return {
        "status": value.get("status"),
        "diff_hash": value.get("diff_hash"),
        "checks": checks,
    }


def _coding_progress_checkpoint(
    state: dict[str, Any],
    worktree: Path,
    detail: dict[str, Any],
) -> dict[str, Any]:
    base = state.get("resources", {}).get("epic_base_commit") or state.get("base_commit")
    if not base:
        raise ValidationError("coding progress checkpoint requires an Epic base commit")
    requirements = sorted(
        (
            {
                "criterion": str(item.get("criterion") or "").strip(),
                "status": str(item.get("status") or "").strip().lower(),
            }
            for item in detail.get("requirement_completion", []) or []
            if isinstance(item, dict) and str(item.get("criterion") or "").strip()
        ),
        key=lambda item: (item["criterion"], item["status"]),
    )
    dependencies = _required_dependency_identities(detail)
    validation = _normalized_validation_progress(
        detail.get("test_evidence")
        if isinstance(detail.get("test_evidence"), dict)
        else state.get("test_evidence")
    )
    facts = {
        "diff_hash": GitService(worktree).diff_hash(str(base), worktree),
        "validation": validation,
        "requirement_dispositions": requirements,
        "required_dependencies": dependencies,
    }
    digest = hashlib.sha256(
        json.dumps(facts, sort_keys=True, separators=(",", ":"), default=str).encode("utf-8")
    ).hexdigest()
    return {"hash": digest, "facts": facts}


def progress_signature(value: dict[str, Any]) -> str:
    """Legacy review-fix signature; coding retries use objective checkpoints."""
    payload = {
        key: value.get(key)
        for key in ("status", "remaining_work", "changed_files", "findings", "tests", "blockers", "scope_deviations")
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()


def normalize_provider_result(role: str, value: dict[str, Any]) -> dict[str, Any]:
    result = dict(value)
    result.pop("controller_required_dependencies", None)
    status = result.get("status")
    if role == "completion-verifier":
        result["status"] = {"pass": "completed", "passed": "completed", "success": "completed", "fail": "incomplete", "failed": "incomplete"}.get(status, status)
        if "requirement_completion" not in result and "acceptance" in result:
            acceptance = result.get("acceptance")
            result["requirement_completion"] = (
                [{"criterion": key, "status": item_status} for key, item_status in acceptance.items()]
                if isinstance(acceptance, dict)
                else acceptance
            )
        keys = ("protocol_version", "run_id", "phase_id", "attempt_id", "role", "worktree_path", "status", "requirement_completion", "remaining_work", "blockers", "scope_deviations", "tests", "external_skill_recommendations", "required_dependencies")
        result = {key: result[key] for key in keys if key in result}
    elif role == "code-reviewer":
        result["status"] = {"pass": "approved", "passed": "approved", "success": "approved", "fail": "changes-required", "failed": "changes-required"}.get(status, status)
        keys = ("protocol_version", "run_id", "phase_id", "attempt_id", "role", "worktree_path", "status", "candidate_commit", "base_commit", "findings", "tests", "scope_deviations", "external_skill_recommendations")
        result = {key: result[key] for key in keys if key in result}
    elif role == "fix-agent":
        result["status"] = {"pass": "completed", "passed": "completed", "success": "completed"}.get(status, status)
        keys = ("protocol_version", "run_id", "phase_id", "attempt_id", "role", "worktree_path", "status", "findings", "changed_files", "tests", "blockers", "external_skill_recommendations")
        result = {key: result[key] for key in keys if key in result}
    elif role == "coding-agent":
        result["status"] = {"pass": "completed", "passed": "completed", "success": "completed"}.get(status, status)
        if "changed_files" not in result and isinstance(result.get("changes"), list):
            result["changed_files"] = result["changes"]
    return result


def _bind_controller_owned_review_identity(
    role: str,
    result: dict[str, Any],
    state: dict[str, Any],
    candidate: str | None,
) -> dict[str, Any]:
    if role != "code-reviewer":
        return result
    bound = dict(result)
    if candidate is not None:
        bound["candidate_commit"] = candidate
    base_commit = state.get("resources", {}).get("epic_base_commit")
    if base_commit is not None:
        bound["base_commit"] = base_commit
    return bound


def _blocking_finding(value: Any) -> bool:
    if not isinstance(value, dict):
        return bool(value)
    if value.get("resolved") is True or str(value.get("status", "")).lower() in {"resolved", "accepted", "closed"}:
        return False
    if value.get("blocking") is True:
        return True
    severity = str(value.get("severity", "")).strip().lower()
    if severity in {"minor", "low", "info", "informational"}:
        return False
    return True


def _material_scope_deviation(value: Any) -> bool:
    if not isinstance(value, dict):
        return bool(value)
    if value.get("resolved") is True or str(value.get("status", "")).lower() in {"resolved", "accepted", "approved", "closed"}:
        return False
    return value.get("material") is not False


def _role_result_errors(
    role: str,
    result: dict[str, Any],
    *,
    candidate_commit: str | None = None,
    base_commit: str | None = None,
    expected_requirements: list[dict[str, Any]] | None = None,
) -> list[str]:
    errors: list[str] = []
    status = str(result.get("status", "")).strip().lower()

    if role == "code-reviewer":
        if candidate_commit is not None and result.get("candidate_commit") != candidate_commit:
            errors.append("review candidate identity mismatch")
        if base_commit is not None and result.get("base_commit") != base_commit:
            errors.append("review base identity mismatch")

    if (
        role in {"coding-agent", "completion-verifier"}
        and status in {"incomplete", "blocked"}
        and result.get("required_dependencies")
        and not result.get("remaining_work")
    ):
        errors.append("required generic dependency result lacks remaining work")

    successful = status == ("approved" if role == "code-reviewer" else "completed")
    if not successful:
        return errors

    if role in {"coding-agent", "completion-verifier"}:
        if result.get("remaining_work"):
            errors.append("completed result contains remaining work")
        if result.get("blockers"):
            errors.append("completed result contains blockers")
        if result.get("required_dependencies"):
            errors.append("completed result contains required dependencies")
    elif role == "fix-agent" and result.get("blockers"):
        errors.append("completed result contains blockers")

    failed_statuses = {
        "fail", "failed", "failure", "incomplete", "blocked", "missing",
        "unverified", "skipped", "timeout", "timed-out", "not-run", "not_run",
        "cancelled", "canceled",
    }
    not_applicable_statuses = {"n/a", "na", "not-applicable", "not_applicable"}
    if role == "completion-verifier":
        completion = result.get("requirement_completion", [])
        for requirement in completion:
            if not isinstance(requirement, dict):
                continue
            requirement_status = str(requirement.get("status", "")).strip().lower()
            if requirement_status in failed_statuses:
                errors.append("completed result reports an incomplete requirement")
            if requirement_status in not_applicable_statuses and not str(requirement.get("reason", "")).strip():
                errors.append("not-applicable requirement lacks justification")

        if expected_requirements is not None:
            expected_ids = {str(item.get("id")) for item in expected_requirements}
            reported_ids = [
                str(item.get("criterion") or "").strip()
                for item in completion
                if isinstance(item, dict)
            ]
            seen_ids = {item for item in reported_ids if item}
            if len(reported_ids) != len(set(reported_ids)):
                errors.append("requirement completion contains duplicate criterion IDs")
            missing = sorted(expected_ids - seen_ids)
            unknown = sorted(seen_ids - expected_ids)
            if missing:
                errors.append("requirement completion is missing mandatory criteria: " + ", ".join(missing))
            if unknown:
                errors.append("requirement completion reports unknown criteria: " + ", ".join(unknown))
            satisfied_statuses = {"satisfied", "completed", "verified", "pass", "passed", "success"}
            for requirement in completion:
                if not isinstance(requirement, dict):
                    errors.append("requirement completion entries must be objects")
                    continue
                criterion = str(requirement.get("criterion") or "").strip()
                if criterion not in expected_ids:
                    continue
                status_value = str(requirement.get("status") or "").strip().lower()
                if status_value not in satisfied_statuses:
                    errors.append(f"mandatory requirement {criterion} is not satisfied")
                evidence = requirement.get("evidence")
                if not isinstance(evidence, list) or not evidence or any(not str(item).strip() for item in evidence):
                    errors.append(f"mandatory requirement {criterion} lacks relevant evidence")

    for test in result.get("tests", []):
        if not isinstance(test, dict):
            continue
        test_status = str(test.get("status") or test.get("conclusion") or test.get("result") or "").strip().lower()
        if test_status in failed_statuses:
            errors.append("successful result contains failed or unverified test evidence")

    if role == "code-reviewer":
        if any(_blocking_finding(item) for item in result.get("findings", [])):
            errors.append("approved review contains blocking finding")
        if any(_material_scope_deviation(item) for item in result.get("scope_deviations", [])):
            errors.append("approved review contains unresolved material scope deviation")
    return errors

def _attempt_dir(store: RunStore, work_item_id: str, role: str, number: int) -> Path:
    path = store.root / "work-items" / work_item_id / "attempts" / f"{role}-{number:03d}"
    path.mkdir(parents=True, exist_ok=True)
    return path


def _provider_attempt_dir(store: RunStore, attempt: dict[str, Any]) -> Path:
    return (
        store.root
        / "work-items"
        / str(attempt.get("work_item_id") or "unknown")
        / "attempts"
        / f"{attempt.get('role')}-{int(attempt.get('attempt') or 0):03d}"
    )


def _recover_interrupted_provider_operation(store: RunStore, state: dict[str, Any]) -> dict[str, Any]:
    control = state.get("execution_control")
    active = control.get("active_operation") if isinstance(control, dict) else None
    if not isinstance(active, dict):
        state.pop("recovery_blocker", None)
        return state

    operation_id = str(active.get("operation_id") or "")
    attempt = next(
        (
            item
            for item in state.get("provider_attempts", [])
            if isinstance(item, dict) and item.get("operation_id") == operation_id
        ),
        None,
    )
    if not operation_id or not isinstance(attempt, dict) or attempt.get("status") != "STARTED":
        state["recovery_blocker"] = {
            "reason_code": "ACTIVE_PROVIDER_OPERATION_INCONSISTENT",
            "operation_id": operation_id or None,
            "detail": "active operation has no matching STARTED provider attempt",
        }
        atomic_json(store.state_file, state)
        return state

    pid_path = _provider_attempt_dir(store, attempt) / "process.pid"
    if pid_path.exists():
        raw_pid = pid_path.read_text(encoding="utf-8").strip()
        try:
            pid = int(raw_pid)
        except ValueError:
            pid = None
        state["recovery_blocker"] = {
            "reason_code": "ACTIVE_PROVIDER_PROCESS_UNCERTAIN",
            "operation_id": operation_id,
            "pid": pid,
            "pid_path": str(pid_path),
            "resume_state": active.get("resume_state") or state.get("state"),
            "detail": "provider ownership cannot be proven safe for automatic restart while the PID marker exists",
        }
        atomic_json(store.state_file, state)
        return state

    recovered = store.reconcile_interrupted_provider_attempt(operation_id)
    role = str(attempt.get("role") or "")
    if role:
        recovered.setdefault("sessions", {}).pop(role, None)
    recovered.pop("recovery_blocker", None)
    atomic_json(store.state_file, recovered)
    return recovered


def _role_candidates(config: dict[str, Any], role: str, provider_override: str | None = None, model_override: str | None = None) -> list[dict[str, Any]]:
    entry = config["roles"].get(role.replace("-", "_"), config["roles"].get(role, {}))
    candidates: list[dict[str, Any]] = []
    if entry.get("primary"):
        candidates.append(dict(entry["primary"]))
    candidates.extend(dict(item) for item in entry.get("fallbacks", []))
    if provider_override:
        candidates = [dict(candidate, client=provider_override) for candidate in candidates if candidate.get("client") == provider_override] or [{"client": provider_override, "model": model_override}]
    if model_override:
        for candidate in candidates:
            candidate["model"] = model_override
    return candidates


def _write_attempt(attempt: Path, request: dict[str, Any], result: dict[str, Any], report: str, execution: dict[str, Any], events: list[dict[str, Any]]) -> None:
    atomic_json(attempt / "request.json", request)
    atomic_json(attempt / "agent-result.json", result)
    atomic_json(attempt / "execution.json", execution)
    (attempt / "agent-report.md").write_text(report, encoding="utf-8")
    (attempt / "events.jsonl").write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")


def _invoke(store: RunStore, state: dict[str, Any], config: dict[str, Any], work_item: dict[str, Any], role: str, worktree: Path, prompt: str, candidate: str | None = None) -> dict[str, Any]:
    work_item_id = work_item["id"]
    schema_name = {"coding-agent": "coding-result.schema.json", "completion-verifier": "completion-result.schema.json", "code-reviewer": "review-result.schema.json", "fix-agent": "fix-result.schema.json"}[role]
    schema = Path(__file__).resolve().parents[2] / "schemas" / schema_name
    last_dependency_error: Exception | None = None
    last_validation_error: ValidationError | None = None
    transient_limit = max(1, int(config.get("retry", {}).get("transient_attempts_per_provider", 1) or 1))
    malformed_limit = max(1, int(config.get("loops", {}).get("max_malformed_result_cycles", 1) or 1))

    for choice in _role_candidates(config, role, state.get("requested_provider"), state.get("requested_model")):
        client = choice.get("client")
        try:
            adapter = provider(client, config)
            health = adapter.probe()
        except Exception as exc:
            last_dependency_error = DependencyError(f"provider probe failed for {client}: {exc}")
            continue
        if not health.available:
            last_dependency_error = DependencyError(f"provider executable unavailable: {client}")
            continue

        model = adapter.resolve_model(choice.get("model"))
        process_failures = 0
        malformed_failures = 0
        while process_failures < transient_limit and malformed_failures < malformed_limit:
            persisted = store.load()
            number = len(persisted.get("provider_attempts", [])) + 1
            attempt = _attempt_dir(store, work_item_id, role, number)
            prompt_file = attempt / "instructions.md"
            prompt_file.write_text(prompt, encoding="utf-8")
            session = state.get("sessions", {}).get(role)
            command = adapter.build_command(
                worktree=worktree,
                model=model,
                prompt_file=prompt_file,
                role=role,
                reasoning=choice.get("reasoning") or choice.get("variant"),
                session_id=session,
                output_schema=schema,
            )
            timeout_key = {"coding-agent": "coding_seconds", "completion-verifier": "completion_verification_seconds", "code-reviewer": "review_seconds", "fix-agent": "fix_seconds"}[role]
            configured_timeout = float(config["timeouts"][timeout_key])
            control = persisted.get("execution_control", {})
            seconds_budget = control.get("budgets", {}).get("provider_seconds", {})
            remaining_seconds = max(
                0.0,
                float(seconds_budget.get("limit", configured_timeout))
                - float(seconds_budget.get("used", 0)),
            )
            timeout_seconds = min(configured_timeout, remaining_seconds) if seconds_budget else configured_timeout
            if timeout_seconds <= 0:
                store.consume_budget(
                    "provider_seconds",
                    1,
                    resume_state=state["state"],
                    detail={"work_item_id": work_item_id, "role": role},
                    work_item_id=work_item_id,
                )
                raise ExecutionBudgetExceeded("execution budget exhausted: provider_seconds")

            reservation = store.reserve_provider_attempt(
                work_item_id=work_item_id,
                role=role,
                provider=client,
                model=model,
                resume_state=state["state"],
                timeout_seconds=timeout_seconds,
            )
            if reservation["attempt"] != number:
                raise ValidationError("provider attempt reservation identity drifted before execution")
            _sync_state(state, store)
            request = {"role": role, "work_item_id": work_item_id, "worktree_path": str(worktree), "candidate_commit": candidate}
            started = time.monotonic()
            try:
                execution = adapter.execute(ProcessRequest(
                    command=command,
                    cwd=worktree,
                    stdin=prompt,
                    timeout=timeout_seconds,
                    termination_grace=min(
                        float(config["timeouts"].get("process_termination_grace_seconds", 30)),
                        max(0.0, remaining_seconds - timeout_seconds),
                    ),
                    pid_path=attempt / "process.pid",
                ))
            except Exception as exc:
                elapsed = time.monotonic() - started
                store.finish_provider_attempt(
                    reservation["operation_id"],
                    classification="EXECUTION_ERROR",
                    session_id=None,
                    elapsed_seconds=elapsed,
                    usage=None,
                )
                _sync_state(state, store)
                process_failures += 1
                last_dependency_error = DependencyError(f"{role} provider {client} execution failed: EXECUTION_ERROR: {exc}")
                _write_attempt(
                    attempt,
                    request,
                    {"status": "provider-failure", "classification": "EXECUTION_ERROR", "error": str(exc)},
                    f"# {role}\n\nProvider execution failed: EXECUTION_ERROR\n",
                    {"error": str(exc), "elapsed_seconds": elapsed},
                    [],
                )
                continue

            elapsed = time.monotonic() - started
            classification = adapter.classify_failure(execution)
            provider_usage = extract_provider_usage(execution.events)

            if classification != "SUCCESS":
                store.finish_provider_attempt(
                    reservation["operation_id"],
                    classification=classification,
                    session_id=execution.session_id,
                    elapsed_seconds=elapsed,
                    usage=provider_usage,
                )
                _sync_state(state, store)
                if execution.session_id:
                    state.setdefault("sessions", {})[role] = execution.session_id
                    atomic_json(store.state_file, state)
                process_failures += 1
                last_dependency_error = DependencyError(f"{role} provider {client} execution failed: {classification}")
                _write_attempt(
                    attempt,
                    request,
                    {"status": "provider-failure", "classification": classification},
                    f"# {role}\n\nProvider execution failed: {classification}\n",
                    execution.__dict__,
                    execution.events,
                )
                continue

            last_message_path = prompt_file.with_suffix(".last.md")
            last_message = last_message_path.read_text(encoding="utf-8") if last_message_path.exists() else None
            try:
                raw_result = extract_agent_result(execution.events, last_message)
                if client == "codex":
                    raw_result = normalize_codex_transport_result(raw_result, schema)
                result = normalize_provider_result(role, raw_result)
                result = _bind_controller_owned_review_identity(role, result, state, candidate)
                result["protocol_version"] = "1.0"
                result["run_id"] = state["run_id"]
                result["phase_id"] = work_item_id
                result["attempt_id"] = attempt.name
                result["role"] = role
                result["worktree_path"] = str(worktree)
                result.setdefault("external_skill_recommendations", [])
                validate_json_schema(result, schema)
                semantic_errors = _role_result_errors(
                    role,
                    result,
                    candidate_commit=candidate if role == "code-reviewer" else None,
                    base_commit=state["resources"].get("epic_base_commit") if role == "code-reviewer" else None,
                    expected_requirements=(
                        requirements_for_task(state["manifest"], work_item_id)
                        if role == "completion-verifier" and state["manifest"].get("contract_coverage") is not None
                        else None
                    ),
                )
                if semantic_errors:
                    raise ValidationError("; ".join(semantic_errors))
            except ValidationError as exc:
                store.finish_provider_attempt(
                    reservation["operation_id"],
                    classification="INVALID_RESULT",
                    session_id=execution.session_id,
                    elapsed_seconds=elapsed,
                    usage=provider_usage,
                )
                _sync_state(state, store)
                if execution.session_id:
                    state.setdefault("sessions", {})[role] = execution.session_id
                    atomic_json(store.state_file, state)
                malformed_failures += 1
                last_validation_error = exc
                _write_attempt(
                    attempt,
                    request,
                    {"status": "invalid-result", "error": str(exc)},
                    f"# {role}\n\nInvalid provider result: {exc}\n",
                    execution.__dict__,
                    execution.events,
                )
                store.consume_budget(
                    "malformed_results",
                    1,
                    resume_state=state["state"],
                    detail={"work_item_id": work_item_id, "role": role, "error": str(exc)},
                    work_item_id=work_item_id,
                )
                _sync_state(state, store)
                continue

            store.finish_provider_attempt(
                reservation["operation_id"],
                classification="SUCCESS",
                session_id=execution.session_id,
                elapsed_seconds=elapsed,
                usage=provider_usage,
            )
            _sync_state(state, store)
            if execution.session_id:
                state.setdefault("sessions", {})[role] = execution.session_id
            required_dependencies = (
                _required_dependency_identities(result)
                if role in {"coding-agent", "completion-verifier"}
                else []
            )
            result["external_skill_recommendations"] = dedupe_external_recommendations(
                state,
                result.get("external_skill_recommendations"),
                work_item_id=work_item_id,
                role=role,
            )
            atomic_json(store.state_file, state)
            result.setdefault("provider", client)
            result.setdefault("model", model)
            _write_attempt(
                attempt,
                request,
                result,
                f"# {role}\n\nStatus: {result.get('status')}\n\nProvider: {client}\n",
                execution.__dict__,
                execution.events,
            )
            if required_dependencies:
                controller_result = dict(result)
                controller_result["controller_required_dependencies"] = required_dependencies
                return controller_result
            return result

    if last_validation_error is not None:
        raise last_validation_error
    if last_dependency_error is not None:
        raise last_dependency_error
    raise DependencyError(f"no provider available for {role}")

def _controller_execution_evidence(
    state: dict[str, Any],
    work_item_id: str,
    *,
    holistic: bool = False,
) -> dict[str, Any] | None:
    interrupted_attempts: list[dict[str, Any]] = []
    for item in state.get("provider_attempts", []) or []:
        if not isinstance(item, dict) or item.get("status") != "INTERRUPTED":
            continue
        item_work_item_id = str(item.get("work_item_id") or "")
        if not holistic and item_work_item_id != work_item_id:
            continue
        interrupted_attempts.append(
            {
                "attempt": item.get("attempt"),
                "operation_id": item.get("operation_id"),
                "work_item_id": item.get("work_item_id"),
                "role": item.get("role"),
                "status": item.get("status"),
                "classification": item.get("classification"),
                "started_at": item.get("started_at"),
                "finished_at": item.get("finished_at"),
            }
        )

    if not interrupted_attempts:
        return None

    return {
        "schema_version": 1,
        "run_id": state.get("run_id"),
        "current_state": state.get("state"),
        "current_work_item_id": work_item_id,
        "same_persisted_run": True,
        "interrupted_provider_attempts": interrupted_attempts,
    }


def _contract_prompt(state: dict[str, Any], work_item: dict[str, Any], role: str, worktree: Path, candidate: str | None = None, findings: list[Any] | None = None, *, holistic: bool = False) -> str:
    manifest = state["manifest"]
    coverage = requirements_for_task(manifest, work_item["id"], holistic=holistic)
    coverage_text = json.dumps(coverage, ensure_ascii=False, sort_keys=True)
    execution_evidence = _controller_execution_evidence(
        state,
        work_item["id"],
        holistic=holistic,
    )
    execution_evidence_text = (
        "Controller execution evidence (authoritative, read-only): "
        + json.dumps(execution_evidence, ensure_ascii=False, sort_keys=True)
        + "\n"
        + "Controller execution evidence handling: interpret these controller-owned facts against the contract, "
        + "but do not invent, overwrite, or project them back as agent-owned facts.\n"
        if execution_evidence is not None
        else ""
    )
    generic_dependency_guidance = (
        "For coding/completion only: when a mandatory non-specialist dependency is unavailable, report it in "
        "required_dependencies using dependency_kind (executable, service, tool, or data), a canonical machine-facing "
        "dependency_id, and reason. Do not encode external specialist skills there, do not report optional/already-satisfied "
        "dependencies, and do not vary dependency_id merely to paraphrase the same dependency. "
        if role in {"coding-agent", "completion-verifier"}
        else ""
    )

    role_context = ""
    if role == "code-reviewer":
        role_context = (
            f"Holistic Epic review: {'yes' if holistic else 'no'}\n"
            f"Candidate: {candidate or 'none'}\n"
            f"Findings: {json.dumps(findings or [])}\n"
        )
    elif role == "fix-agent":
        scope = "holistic Epic" if holistic else "assigned work item"
        role_context = (
            f"Fix scope: {scope}\n"
            f"Findings: {json.dumps(findings or [])}\n"
        )

    worker_convergence_guidance = (
        "Role assignment is final for this invocation; execute the assigned coding/fix responsibility without re-running "
        "generic role routing or reconstructing upstream planning. When a technical decision is reversible, low-impact, "
        "and consistent with the approved work contract, choose the simplest valid option and proceed. Reopen a settled "
        "decision only when materially new evidence changes its validity. Escalate material ambiguity or contradiction "
        "that affects correctness, scope, architecture, public/shared contracts, safety, dependencies, or another reserved "
        "decision. After the assigned work and required validation are complete, return the required agent-result.json "
        "protocol to the controller and terminate. Do not select, invoke, or coordinate a reviewer or another lifecycle stage. "
        if role in {"coding-agent", "fix-agent"}
        else ""
    )

    reviewer_guidance = (
        "Reviewers remain read-only and audit contract-to-code, code-to-contract, and evidence-to-claims, including omissions. "
        "When reviewing, any responsibility-placement finding must name the concrete misplacement, risk, and simpler boundary. "
        if role == "code-reviewer"
        else ""
    )

    holistic_guidance = (
        "For holistic review/fix, reconcile shared/cross-task requirements plus authorized not-applicable dispositions. "
        if holistic and role in {"code-reviewer", "fix-agent"}
        else ""
    )

    return (
        f"You are the {role} in project-orchestrator v2.\n"
        f"Use exactly this worktree: {worktree}\n"
        "Do not perform Git lifecycle operations or commit.\n"
        f"Execution mode: {manifest.get('execution_mode')}\n"
        f"Epic contract: {manifest.get('epic', {}).get('path') or 'none'}\n"
        f"Assigned work item: {work_item['id']} — {work_item.get('title', '')}\n"
        f"Work contract: {work_item.get('path')}\n"
        + role_context
        + f"Contract coverage: {coverage_text}\n"
        + execution_evidence_text
        + "Read the complete assigned contract and only the bounded repository/dependency context needed to execute/verify it. "
        "Execution integrity: finish every authorized and feasible obligation before reporting completion. An interruption, "
        "unavailable dependency, unmet criterion, unresolved blocker, material deviation, or applicable required check not run/passed is "
        "incomplete work. Optional checks and checks the contract explicitly declares not applicable do not become blockers; report "
        "the blocker, remaining work, and next action already authorized by the contract, and never claim "
        "evidence not actually produced. When the role may change implementation, correct in-scope defects and applicable failure "
        "paths without duplicate approval; escalate reserved scope, architecture, public/shared contract, compatibility, destructive, "
        "or dependency decisions. "
        + worker_convergence_guidance
        + reviewer_guidance
        + "When Contract coverage is non-empty, verify requirement evidence against the actual worktree/candidate rather than trusting references. "
        + holistic_guidance
        + "Use risk-proportionate correctness: no placeholders, weakened tests, or skipped applicable failure paths. "
        "Responsibility placement: keep formally decidable identity/state/authorization/budgets/structural validation/execution/objective evidence "
        "deterministic and bind semantic outputs to verified execution context; delegate open-ended semantic interpretation and judgment to the model "
        "instead of growing keyword/regex/linguistic-exception heuristics. Closed formal contracts such as finite enums/schemas/exact matching remain "
        "valid; a structured semantic proposal followed by deterministic validation/authorization/execution is also valid; evaluate semantic quality "
        "separately from transport/protocol/mechanical correctness. This criterion adds no gate. "
        "Do not browse GitHub or redesign the contract. "
        + generic_dependency_guidance
        + "If a relevant external specialist is unavailable, report it in external_skill_recommendations with provider_id, "
        "skill_id, level, and reason; optional capabilities remain silent. The controller deduplicates recommendations across "
        "the run. Return the required agent-result.json protocol as the final JSON object."
    )

def _resolve_task_write_authorization(task: dict[str, Any], worktree: Path) -> dict[str, Any]:
    if "write_authorization" in task:
        return task
    raw = str(task.get("path") or "").strip()
    if not raw:
        return task
    path = Path(raw)
    if path.is_absolute():
        return task
    contract = worktree / path
    if not contract.is_file():
        return task
    authorization = parse_write_authorization_block(contract.read_text(encoding="utf-8"))
    if authorization is not None:
        task["write_authorization"] = authorization
    return task


def _bind_task_write_authorization(
    state: dict[str, Any],
    task: dict[str, Any],
    worktree: Path,
) -> dict[str, Any]:
    task = _resolve_task_write_authorization(task, worktree)
    baseline = GitService(worktree).head("HEAD", cwd=worktree)
    binding = bind_write_authorization(task, baseline)
    state["write_authorization_binding"] = binding
    return binding


def _holistic_authorization_task(manifest: dict[str, Any]) -> dict[str, Any]:
    allowed: list[str] = []
    protected: list[str] = []
    for task in manifest.get("tasks", []):
        authorization = task.get("write_authorization")
        if not isinstance(authorization, dict):
            return {"id": "EPIC-REVIEW"}
        for path in authorization.get("allowed_paths", []):
            if path not in allowed:
                allowed.append(path)
        for path in authorization.get("protected_validation_paths", []):
            if path not in protected:
                protected.append(path)
    return {
        "id": "EPIC-REVIEW",
        "write_authorization": {
            "version": 1,
            "allowed_paths": allowed,
            "protected_validation_paths": protected,
        },
    }


def _write_authorization_result(state: dict[str, Any], worktree: Path) -> dict[str, Any]:
    binding = state.get("write_authorization_binding")
    if not isinstance(binding, dict):
        return {
            "passed": True,
            "status": "LEGACY_RUN_UNBOUNDED",
            "violations": [],
            "changed_paths": [],
            "identity": None,
        }
    return evaluate_write_authorization(binding, worktree)


def deterministic_checks(
    repo: Path,
    worktree: Path,
    config: dict[str, Any],
    base: str,
    *,
    authorization_binding: dict[str, Any] | None = None,
) -> dict[str, Any]:
    validation = config.get("validation", {})
    commands = list(validation.get("commands", []))
    reason = str(validation.get("not_applicable_reason") or "").strip()
    git = GitService(worktree)
    pre_diff_hash = git.diff_hash(base, worktree)

    def authorization_result() -> dict[str, Any]:
        if authorization_binding is None:
            return {
                "passed": True,
                "status": "LEGACY_UNBOUNDED",
                "violations": [],
                "changed_paths": [],
                "identity": None,
            }
        return evaluate_write_authorization(authorization_binding, worktree)

    if not commands:
        post_diff_hash = git.diff_hash(base, worktree)
        authorization = authorization_result()
        if not authorization["passed"]:
            return {
                "passed": False,
                "status": "FAILED",
                "failure": "WRITE_AUTHORIZATION_VIOLATION",
                "checks": [],
                "pre_diff_hash": pre_diff_hash,
                "diff_hash": post_diff_hash,
                "authorization": authorization,
            }
        if reason:
            return {
                "passed": True,
                "status": "NOT_APPLICABLE",
                "reason": reason,
                "checks": [],
                "pre_diff_hash": pre_diff_hash,
                "diff_hash": post_diff_hash,
                "authorization": authorization,
            }
        return {
            "passed": False,
            "status": "MISSING",
            "reason": "no deterministic validation commands or explicit not-applicable justification",
            "checks": [],
            "pre_diff_hash": pre_diff_hash,
            "diff_hash": post_diff_hash,
            "authorization": authorization,
        }

    checks: list[dict[str, Any]] = []
    for command in commands:
        argv = [str(item) for item in command] if isinstance(command, list) else str(command).split()
        if not argv:
            checks.append({"command": [], "returncode": -1, "failure": "SKIPPED_REQUIRED"})
            continue
        try:
            result = subprocess.run(
                argv,
                cwd=worktree,
                text=True,
                capture_output=True,
                timeout=config["timeouts"].get("test_seconds", 3600),
                check=False,
            )
            item = {
                "command": argv,
                "returncode": result.returncode,
                "stdout": result.stdout[-4000:],
                "stderr": result.stderr[-4000:],
            }
            if result.returncode != 0:
                item["failure"] = "NONZERO_EXIT"
            checks.append(item)
        except subprocess.TimeoutExpired:
            checks.append({"command": argv, "returncode": -1, "failure": "TIMEOUT"})
        except OSError as exc:
            checks.append({"command": argv, "returncode": -1, "failure": "EXECUTION_ERROR", "error": str(exc)})

    post_diff_hash = git.diff_hash(base, worktree)
    authorization = authorization_result()
    passed = bool(checks) and all(item.get("returncode") == 0 and not item.get("failure") for item in checks)
    failure = None
    if pre_diff_hash != post_diff_hash:
        passed = False
        failure = "VALIDATION_MUTATED_CANDIDATE"
    elif not authorization["passed"]:
        passed = False
        failure = "WRITE_AUTHORIZATION_VIOLATION"
    evidence = {
        "passed": passed,
        "status": "PASSED" if passed else "FAILED",
        "checks": checks,
        "pre_diff_hash": pre_diff_hash,
        "diff_hash": post_diff_hash,
        "authorization": authorization,
    }
    if failure is not None:
        evidence["failure"] = failure
    return evidence

def _validation_evidence_current(state: dict[str, Any], worktree: Path) -> bool:
    evidence = state.get("test_evidence")
    base = state.get("resources", {}).get("epic_base_commit")
    if not isinstance(evidence, dict) or evidence.get("passed") is not True or not base:
        return False

    status = evidence.get("status")
    if status == "PASSED":
        checks = evidence.get("checks")
        if not isinstance(checks, list) or not checks:
            return False
        if any(item.get("returncode") != 0 or item.get("failure") for item in checks if isinstance(item, dict)):
            return False
        if any(not isinstance(item, dict) for item in checks):
            return False
    elif status == "NOT_APPLICABLE":
        if not str(evidence.get("reason") or "").strip():
            return False
    else:
        return False

    binding = state.get("write_authorization_binding")
    if isinstance(binding, dict):
        authorization = evidence.get("authorization")
        if not isinstance(authorization, dict):
            return False
        if authorization.get("identity") != authorization_identity(binding):
            return False
        try:
            if not evaluate_write_authorization(binding, worktree).get("passed"):
                return False
        except (OSError, OrchestratorError, ValidationError):
            return False

    try:
        return evidence.get("diff_hash") == GitService(worktree).diff_hash(base, worktree)
    except (OSError, OrchestratorError):
        return False

def _commit_message(manifest: dict[str, Any], task: dict[str, Any], *, kind: str, review_round: int | None = None) -> str:
    title = re.sub(r"\s+", " ", str(task.get("title") or task["id"])).strip()
    subject = ("fix" if kind == "review-fix" else "feat") + f": {title[:68]}"
    trailers: list[str] = []
    if task.get("issue") is not None:
        trailers.append(f"Issue: #{task['issue']}")
    epic_issue = manifest.get("source", {}).get("epic_issue")
    if epic_issue is not None:
        trailers.append(f"Epic: #{epic_issue}")
    if review_round is not None:
        trailers.append(f"Review: round {review_round}")
    return subject + ("\n\n" + "\n".join(trailers) if trailers else "")


def _review_worktree_path(implementation: Path, kind: str, cycle: int, sha: str) -> Path:
    return implementation.parent / f"review-{kind}-{cycle}-{sha[:8]}"


def _ensure_branch_worktree(
    git: GitService,
    path: Path,
    branch: str,
    base: str,
    contract_projection_hashes: dict[str, str] | None = None,
) -> Path:
    git.ensure_branch(branch, base)
    branch_head = git.head(branch)
    if branch_head != base:
        raise UnsafeOperation(
            "managed implementation branch advanced across the worktree-creation recovery boundary"
        )
    if not path.exists():
        git.add_worktree(path, branch)
        return path

    current_branch = git.current_branch(path)
    current_head = git.head("HEAD", cwd=path)
    if current_branch != branch or current_head != branch_head:
        raise UnsafeOperation(
            "existing implementation worktree does not match the expected managed branch/head"
        )
    product_changes = git.product_change_paths(path, include_work_items=False)
    expected_projections = contract_projection_hashes or {}
    for relative in product_changes:
        expected_hash = expected_projections.get(relative.replace("\\", "/"))
        if expected_hash is None:
            raise UnsafeOperation(
                "existing implementation worktree contains unexpected product drift across the creation recovery boundary"
            )
        target = path / relative
        actual_hash = hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else None
        if actual_hash != expected_hash:
            raise UnsafeOperation(
                "existing implementation worktree contains changed contract projection content across the creation recovery boundary"
            )
    return path


def _ensure_review_worktree(git: GitService, path: Path, commit: str) -> Path:
    if not path.exists():
        git.add_review_worktree(path, commit)
        return path

    current_branch = git.current_branch(path)
    current_head = git.head("HEAD", cwd=path)
    if current_branch or current_head != commit or not git.clean(path):
        raise UnsafeOperation(
            "existing review worktree does not match the expected clean detached candidate"
        )
    return path


def _epic_worktree_assignment(state: dict[str, Any]) -> dict[str, Any]:
    assignment = state.get("worktree_assignment")
    if isinstance(assignment, dict):
        return assignment
    for event in reversed(state.get("events", [])):
        if isinstance(event, dict) and event.get("to") == "EPIC_WORKTREE_CREATING":
            detail = event.get("detail")
            if isinstance(detail, dict):
                return detail
    raise UnsafeOperation("epic worktree creation has no persisted assignment")


def _complete_epic_worktree_creation(
    store: RunStore,
    state: dict[str, Any],
    repo: Path,
) -> dict[str, Any]:
    git = GitService(repo)
    assignment = _epic_worktree_assignment(state)
    branch = str(assignment.get("branch") or "")
    raw_path = str(assignment.get("implementation_worktree") or "")
    if not branch or not raw_path:
        raise UnsafeOperation("epic worktree assignment is incomplete")
    implementation = Path(raw_path)
    raw_projections = assignment.get("contract_projection_hashes")
    projections = raw_projections if isinstance(raw_projections, dict) else {}
    _ensure_branch_worktree(
        git,
        implementation,
        branch,
        state["base_commit"],
        projections,
    )

    state["manifest"] = _copy_contracts_to_worktree(
        repo,
        implementation,
        state["manifest"],
        projections,
    )
    state["resources"] = {
        **state.get("resources", {}),
        "implementation_worktree": str(implementation),
        "epic_branch": branch,
        "epic_base_commit": state["base_commit"],
    }
    owned = state.setdefault("cleanup_ownership", [])
    marker = {"kind": "worktree", "path": str(implementation), "scope": "epic"}
    if marker not in owned:
        owned.append(marker)
    state["worktree_assignment"] = assignment
    atomic_json(store.state_file, state)
    return store.transition("EPIC_WORKTREE_CREATED", assignment)


def _commit_with_recovery(
    store: RunStore,
    state: dict[str, Any],
    git: GitService,
    worktree: Path,
    *,
    message: str,
    operation_kind: str,
    include_work_items: bool,
) -> str | None:
    recovery = state.get("commit_recovery")
    if recovery is None:
        recovery = {
            "operation_kind": operation_kind,
            "pre_head": git.head("HEAD", cwd=worktree),
            "message": message,
            "include_work_items": include_work_items,
            "worktree": str(worktree),
            "reconciled_sha": None,
        }
        state["commit_recovery"] = recovery
        atomic_json(store.state_file, state)
    elif not isinstance(recovery, dict):
        raise UnsafeOperation("commit recovery state is malformed")

    expected = {
        "operation_kind": operation_kind,
        "message": message,
        "include_work_items": include_work_items,
        "worktree": str(worktree),
    }
    for key, value in expected.items():
        if recovery.get(key) != value:
            raise UnsafeOperation(f"commit recovery identity mismatch for {key}")

    pre_head = str(recovery.get("pre_head") or "")
    if not pre_head:
        raise UnsafeOperation("commit recovery is missing pre-commit HEAD")
    current_head = git.head("HEAD", cwd=worktree)

    if current_head == pre_head:
        selected = recovery.get("selected_paths")
        if selected is None:
            selected = git.product_change_paths(worktree, include_work_items=include_work_items)
            if not selected:
                return None
            recovery["selected_paths"] = selected
            atomic_json(store.state_file, state)
        if (
            not isinstance(selected, list)
            or not selected
            or not all(isinstance(path, str) and path for path in selected)
        ):
            raise UnsafeOperation("commit recovery has invalid selected paths")
        git.stage_paths(worktree, selected)
        staged = git.staged_paths(worktree)
        if staged != sorted(selected):
            raise UnsafeOperation(
                "staged paths do not match the persisted commit recovery selection"
            )
        expected_tree = git.index_tree(worktree)
        recorded_tree = recovery.get("expected_tree")
        if recorded_tree is not None and recorded_tree != expected_tree:
            raise UnsafeOperation("commit recovery tree identity changed before commit")
        recovery["expected_tree"] = expected_tree
        atomic_json(store.state_file, state)
        current_head = git.commit(message, worktree)
    else:
        if not git.clean(worktree):
            raise UnsafeOperation(
                "worktree HEAD advanced across commit boundary but the worktree is not clean"
            )
        parent = git.head("HEAD^", cwd=worktree)
        actual_message = git.run("log", "-1", "--format=%B", cwd=worktree).strip()
        expected_tree = str(recovery.get("expected_tree") or "")
        actual_tree = git.commit_tree(current_head, worktree)
        if (
            parent != pre_head
            or actual_message != message.strip()
            or not expected_tree
            or actual_tree != expected_tree
        ):
            raise UnsafeOperation(
                "worktree HEAD advanced by an unrelated commit across the recovery boundary"
            )

    recovery["reconciled_sha"] = current_head
    atomic_json(store.state_file, state)
    return current_head


def _wait_for_provider(store: RunStore, state: dict[str, Any], config: dict[str, Any], resume_state: str, exc: Exception) -> dict[str, Any]:
    try:
        state = store.consume_budget(
            "provider_wait_cycles",
            1,
            resume_state=resume_state,
            detail={"reason": str(exc)},
            work_item_id=state.get("current_task_id"),
        )
    except ExecutionBudgetExceeded:
        return store.load()
    state["resume_state"] = resume_state
    state["retry"] = {"next_retry_at": now(), "wait_seconds": config["retry"].get("provider_wait_seconds", 300), "reason": str(exc)}
    atomic_json(store.state_file, state)
    return store.transition("WAITING_FOR_PROVIDER", {"reason": str(exc)})


def _remove_review(git: GitService, state: dict[str, Any], config: dict[str, Any]) -> None:
    raw = state.get("resources", {}).pop("review_worktree", None)
    if raw:
        path = Path(raw)
        if path.exists() and config["git"].get("remove_review_worktree_after_review", True):
            git.remove_worktree(path)


def _coding_incomplete_event(state: dict[str, Any]) -> tuple[int, dict[str, Any]]:
    for index in range(len(state.get("events", [])) - 1, -1, -1):
        event = state["events"][index]
        if (
            isinstance(event, dict)
            and event.get("to") == "CODING_INCOMPLETE"
            and "type" not in event
        ):
            detail = event.get("detail")
            return index, detail if isinstance(detail, dict) else {}
    raise ValidationError("CODING_INCOMPLETE has no persisted source event")


def _resume_applied_coding_incomplete(
    store: RunStore,
    state: dict[str, Any],
    application: dict[str, Any],
) -> dict[str, Any]:
    target = str(application.get("target") or "")
    if target not in {"CODING_RUNNING", "WAITING_FOR_DEPENDENCY", "BLOCKED_BY_NO_PROGRESS"}:
        raise ValidationError(f"invalid persisted coding-incomplete target: {target}")
    detail = application.get("transition_detail")
    return store.transition(target, detail if isinstance(detail, dict) else None)


def _retry_coding(
    store: RunStore,
    state: dict[str, Any],
    config: dict[str, Any],
    detail: dict[str, Any],
    worktree: Path | None = None,
) -> dict[str, Any]:
    if state.get("state") != "CODING_INCOMPLETE":
        state = store.transition("CODING_INCOMPLETE", detail)
        if state["state"] == "WAITING_FOR_BUDGET":
            return state

    event_index, persisted_detail = _coding_incomplete_event(state)
    detail = persisted_detail
    application = state.get("coding_incomplete_application")
    if isinstance(application, dict) and application.get("event_index") == event_index:
        return _resume_applied_coding_incomplete(store, state, application)

    dependencies = _required_dependency_identities(detail)
    if dependencies:
        source_role = str(detail.get("role") or "").strip()
        resume_state = "COMPLETION_VERIFYING" if source_role == "completion-verifier" else "CODING_RUNNING"
        wait = {
            "dependencies": dependencies,
            "remaining_work": list(detail.get("remaining_work", []) or []),
            "resume_state": resume_state,
            "source_role": source_role or None,
            "work_item_id": state.get("current_task_id"),
            "observed_at": now(),
        }
        transition_detail = {
            "reason_code": "REQUIRED_DEPENDENCY_UNAVAILABLE",
            "dependencies": dependencies,
            "remaining_work": wait["remaining_work"],
        }
        state["dependency_wait"] = wait
        state["coding_incomplete_application"] = {
            "event_index": event_index,
            "target": "WAITING_FOR_DEPENDENCY",
            "transition_detail": transition_detail,
        }
        atomic_json(store.state_file, state)
        return store.transition("WAITING_FOR_DEPENDENCY", transition_detail)

    raw_implementation = (
        str(worktree)
        if worktree is not None
        else str(state.get("resources", {}).get("implementation_worktree") or "")
    )
    if not raw_implementation:
        raise ValidationError("coding progress checkpoint requires an implementation worktree")
    implementation = worktree or Path(raw_implementation)
    checkpoint = _coding_progress_checkpoint(state, implementation, detail)
    history = state.setdefault("coding_progress_checkpoints", [])
    repeated = any(
        (item.get("hash") if isinstance(item, dict) else item) == checkpoint["hash"]
        for item in history
    )
    state["coding_no_progress_cycles"] = (
        state.get("coding_no_progress_cycles", 0) + 1 if repeated else 0
    )
    history.append(checkpoint["hash"])
    state["last_coding_progress_checkpoint"] = checkpoint
    if state["coding_no_progress_cycles"] >= config["loops"].get("max_no_progress_cycles", 3):
        target = "BLOCKED_BY_NO_PROGRESS"
        transition_detail = {
            "checkpoint": checkpoint,
            "cycles": state["coding_no_progress_cycles"],
        }
    else:
        target = "CODING_RUNNING"
        transition_detail = {}
    state["coding_incomplete_application"] = {
        "event_index": event_index,
        "target": target,
        "transition_detail": transition_detail,
    }
    atomic_json(store.state_file, state)
    return store.transition(target, transition_detail or None)


def execute_run(repo: Path, run_id: str, config: dict[str, Any]) -> dict[str, Any]:
    git = GitService(repo)
    store = RunStore(git.common_dir(), run_id)
    with store.lock():
        state = _recover_interrupted_provider_operation(store, store.load())
        state = store.replay_pending_transition()
        if isinstance(state.get("recovery_blocker"), dict):
            _write_reports(store, state)
            state["state_path"] = str(store.root)
            return state
        while state["state"] not in TERMINAL and state["state"] not in {"EPIC_READY_FOR_INTEGRATION", "PR_OPEN_AWAITING_MERGE_APPROVAL", "WAITING_FOR_BUDGET", "WAITING_FOR_DEPENDENCY"}:
            if state["state"] not in _EXECUTION_LOOP_STATES:
                state = store.fail_unhandled_state(state["state"])
                _write_reports(store, state)
                break
            if state["state"] == "WAITING_FOR_PROVIDER":
                state = store.transition(state.get("resume_state", "CODING_RUNNING"))

            if state["state"] == "EPIC_WORKTREE_CREATING":
                try:
                    state = _complete_epic_worktree_creation(store, state, repo)
                except OrchestratorError as exc:
                    state = store.transition("BLOCKED_BY_GIT_STATE", {"reason": "epic worktree recovery failed", "error": str(exc)})
                    break

            if state["state"] in {"EPIC_WORKTREE_CREATED", "TASK_READY_FOR_MERGE"}:
                if state["state"] == "TASK_READY_FOR_MERGE":
                    task = task_by_id(state["manifest"], state["current_task_id"])
                    task["status"] = "ready_for_merge"
                    state["current_task_id"] = None
                    atomic_json(store.state_file, state)
                next_task = next_ready_task(state["manifest"])
                if next_task is None:
                    state = store.transition("HOLISTIC_REVIEW_WORKTREE_CREATING")
                else:
                    state["current_task_id"] = next_task["id"]
                    next_task["status"] = "in_progress"
                    state["coding_no_progress_cycles"] = 0
                    state["coding_progress_checkpoints"] = []
                    state["last_coding_progress_checkpoint"] = None
                    atomic_json(store.state_file, state)
                    state = store.transition("TASK_SELECTED", {"task": next_task["id"]})

            if state["state"] == "TASK_SELECTED":
                task = task_by_id(state["manifest"], state["current_task_id"])
                worktree = Path(state["resources"]["implementation_worktree"])
                try:
                    _bind_task_write_authorization(state, task, worktree)
                    atomic_json(store.state_file, state)
                except (OSError, OrchestratorError, ValidationError) as exc:
                    state = store.transition(
                        "BLOCKED_BY_CONFIGURATION",
                        {"reason": "invalid write authorization contract", "error": str(exc), "task": task["id"]},
                    )
                    break
                state = store.transition("CODING_RUNNING")

            if state["state"] == "CODING_RUNNING":
                task = task_by_id(state["manifest"], state["current_task_id"])
                worktree = Path(state["resources"]["implementation_worktree"])
                try:
                    result = _invoke(store, state, config, task, "coding-agent", worktree, _contract_prompt(state, task, "coding-agent", worktree))
                except ExecutionBudgetExceeded:
                    state = store.load()
                    break
                except DependencyError as exc:
                    state = _wait_for_provider(store, state, config, "CODING_RUNNING", exc)
                    break
                except ValidationError as exc:
                    state = store.transition("TERMINAL_FAILURE", {"reason": "invalid coding-agent result", "error": str(exc)})
                    break
                state = store.transition("CODING_REPORTED", result)
                if state["state"] == "WAITING_FOR_BUDGET":
                    break
                if result.get("status") != "completed":
                    state = _retry_coding(store, state, config, result, worktree)
                    if state["state"] in TERMINAL:
                        break
                    continue

            if state["state"] == "CODING_REPORTED":
                reported = None
                for event in reversed(state.get("events", [])):
                    if (
                        isinstance(event, dict)
                        and event.get("to") == "CODING_REPORTED"
                        and "type" not in event
                    ):
                        detail = event.get("detail")
                        reported = detail if isinstance(detail, dict) else {}
                        break
                if reported is None:
                    state = store.fail_unhandled_state("CODING_REPORTED")
                    _write_reports(store, state)
                    break
                if reported.get("status") != "completed":
                    worktree = Path(state["resources"]["implementation_worktree"])
                    state = _retry_coding(store, state, config, reported, worktree)
                    if state["state"] in TERMINAL or state["state"] in {"WAITING_FOR_BUDGET", "WAITING_FOR_DEPENDENCY"}:
                        break
                    continue
                state = store.transition("COMPLETION_VERIFYING")

            if state["state"] == "CODING_INCOMPLETE":
                try:
                    _, detail = _coding_incomplete_event(state)
                    worktree = Path(state["resources"]["implementation_worktree"])
                except (ValidationError, KeyError):
                    state = store.fail_unhandled_state("CODING_INCOMPLETE")
                    _write_reports(store, state)
                    break
                state = _retry_coding(store, state, config, detail, worktree)
                if state["state"] in TERMINAL or state["state"] in {"WAITING_FOR_BUDGET", "WAITING_FOR_DEPENDENCY"}:
                    break
                continue

            if state["state"] == "COMPLETION_VERIFYING":
                task = task_by_id(state["manifest"], state["current_task_id"])
                worktree = Path(state["resources"]["implementation_worktree"])
                try:
                    result = _invoke(store, state, config, task, "completion-verifier", worktree, _contract_prompt(state, task, "completion-verifier", worktree))
                except ExecutionBudgetExceeded:
                    state = store.load()
                    break
                except DependencyError as exc:
                    state = _wait_for_provider(store, state, config, "COMPLETION_VERIFYING", exc)
                    break
                except ValidationError as exc:
                    state = store.transition("TERMINAL_FAILURE", {"reason": "invalid completion-verifier result", "error": str(exc)})
                    break
                if result.get("status") != "completed":
                    state = _retry_coding(store, state, config, result, worktree)
                    if state["state"] in TERMINAL:
                        break
                    continue
                evidence = deterministic_checks(
                    repo,
                    worktree,
                    config,
                    state["resources"]["epic_base_commit"],
                    authorization_binding=state.get("write_authorization_binding"),
                )
                state["test_evidence"] = evidence
                atomic_json(store.state_file, state)
                if evidence["status"] == "MISSING":
                    state = store.transition("BLOCKED_BY_CONFIGURATION", {"reason": evidence["reason"], "test_evidence": evidence})
                    break
                if not evidence["passed"]:
                    state = _retry_coding(store, state, config, {"blockers": ["deterministic validation failed"], "test_evidence": evidence}, worktree)
                    if state["state"] in TERMINAL:
                        break
                    continue
                state = store.transition(
                    "CANDIDATE_PREPARING",
                    {"task": task["id"], "test_evidence": evidence},
                )

            if state["state"] in {"CANDIDATE_PREPARING", "FIX_COMMIT_PREPARING"}:
                task = task_by_id(state["manifest"], state["current_task_id"])
                worktree = Path(state["resources"]["implementation_worktree"])
                reviews = state.setdefault("task_reviews", {}).setdefault(task["id"], [])
                kind = "review-fix" if state["state"] == "FIX_COMMIT_PREPARING" else "candidate"
                review_round = len(reviews) if kind == "review-fix" else None
                message = _commit_message(state["manifest"], task, kind=kind, review_round=review_round)
                authorization = _write_authorization_result(state, worktree)
                if not authorization["passed"]:
                    state = store.transition(
                        "BLOCKED_BY_GIT_STATE",
                        {"reason": "write authorization violation before candidate commit", "authorization": authorization},
                    )
                    break
                try:
                    sha = _commit_with_recovery(
                        store,
                        state,
                        git,
                        worktree,
                        message=message,
                        operation_kind=kind,
                        include_work_items=state["manifest"].get("source", {}).get("kind") == "local",
                    )
                except OrchestratorError as exc:
                    state = store.transition(
                        "BLOCKED_BY_GIT_STATE",
                        {"reason": "candidate commit recovery failed", "error": str(exc), "kind": kind},
                    )
                    break
                if not sha:
                    state = store.transition("BLOCKED_BY_NO_PROGRESS", {"reason": "no implementation changes to commit", "task": task["id"]})
                    break
                record_commit(task, sha, kind, review_round)
                state["candidate_commit"] = sha
                atomic_json(store.state_file, state)
                state = store.transition("CANDIDATE_COMMITTED", {"task": task["id"], "candidate": sha, "kind": kind})
                if state["state"] == "WAITING_FOR_BUDGET":
                    break

            if state["state"] == "CANDIDATE_COMMITTED":
                if state.pop("commit_recovery", None) is not None:
                    atomic_json(store.state_file, state)
                if state.get("holistic_fix_pending"):
                    state["holistic_fix_pending"] = False
                    atomic_json(store.state_file, state)
                    state = store.transition("HOLISTIC_REVIEW_WORKTREE_CREATING")
                else:
                    state = store.transition("REVIEW_WORKTREE_CREATING")

            if state["state"] == "REVIEW_WORKTREE_CREATING":
                task = task_by_id(state["manifest"], state["current_task_id"])
                worktree = Path(state["resources"]["implementation_worktree"])
                sha = git.head(state["resources"]["epic_branch"])
                cycle = len(state.setdefault("task_reviews", {}).setdefault(task["id"], [])) + 1
                review = _review_worktree_path(worktree, "task", cycle, sha)
                try:
                    _ensure_review_worktree(git, review, sha)
                except OrchestratorError as exc:
                    state = store.transition(
                        "BLOCKED_BY_GIT_STATE",
                        {"reason": "task review worktree recovery failed", "error": str(exc), "candidate": sha},
                    )
                    break
                state["resources"]["review_worktree"] = str(review)
                state["candidate_commit"] = sha
                atomic_json(store.state_file, state)
                state = store.transition("REVIEW_WORKTREE_CREATED", {"candidate": sha, "task": task["id"]})

            if state["state"] == "REVIEW_WORKTREE_CREATED":
                state = store.transition("REVIEW_RUNNING")

            if state["state"] == "REVIEW_RUNNING":
                task = task_by_id(state["manifest"], state["current_task_id"])
                sha = state["candidate_commit"]
                review = Path(state["resources"]["review_worktree"])
                try:
                    _ensure_review_worktree(git, review, sha)
                    result = _invoke(store, state, config, task, "code-reviewer", review, _contract_prompt(state, task, "code-reviewer", review, sha), sha)
                except ExecutionBudgetExceeded:
                    state = store.load()
                    break
                except DependencyError as exc:
                    state = _wait_for_provider(store, state, config, "REVIEW_RUNNING", exc)
                    break
                except ValidationError as exc:
                    state = store.transition("TERMINAL_FAILURE", {"reason": "invalid code-reviewer result", "error": str(exc)})
                    break
                except OrchestratorError as exc:
                    state = store.transition(
                        "BLOCKED_BY_GIT_STATE",
                        {"reason": "task review worktree changed during recovery", "error": str(exc), "candidate": sha},
                    )
                    break
                if result.get("status") == "approved":
                    implementation = Path(state["resources"]["implementation_worktree"])
                    if not _validation_evidence_current(state, implementation):
                        result = dict(result)
                        result["status"] = "invalid-result"
                        result["findings"] = [
                            *result.get("findings", []),
                            {
                                "severity": "important",
                                "reason": "approved review has stale or missing deterministic validation evidence",
                                "source": "controller",
                            },
                        ]
                state.setdefault("task_reviews", {}).setdefault(task["id"], []).append(result)
                _remove_review(git, state, config)
                atomic_json(store.state_file, state)
                state = store.transition("REVIEW_PASSED" if result.get("status") == "approved" else "FIXES_REQUIRED", result)

            if state["state"] == "FIXES_REQUIRED":
                task = task_by_id(state["manifest"], state["current_task_id"])
                try:
                    state = store.consume_budget(
                        "review_fix_cycles",
                        1,
                        resume_state="FIXES_REQUIRED",
                        detail={"task": task["id"], "review_round": len(state["task_reviews"][task["id"]])},
                        work_item_id=task["id"],
                    )
                except ExecutionBudgetExceeded:
                    state = store.load()
                    break
                state = store.transition("FIXING")
                if state["state"] == "WAITING_FOR_BUDGET":
                    break

            if state["state"] == "FIXING":
                task = task_by_id(state["manifest"], state["current_task_id"])
                worktree = Path(state["resources"]["implementation_worktree"])
                findings = state["task_reviews"][task["id"]][-1].get("findings", [])
                try:
                    result = _invoke(store, state, config, task, "fix-agent", worktree, _contract_prompt(state, task, "fix-agent", worktree, findings=findings))
                except ExecutionBudgetExceeded:
                    state = store.load()
                    break
                except DependencyError as exc:
                    state = _wait_for_provider(store, state, config, "FIXING", exc)
                    break
                except ValidationError as exc:
                    state = store.transition("BLOCKED_BY_NO_PROGRESS", {"reason": "invalid fix-agent result", "error": str(exc)})
                    break
                if result.get("status") != "completed":
                    state = store.transition("BLOCKED_BY_NO_PROGRESS", result)
                    break
                signatures = state.setdefault("progress_signatures", [])
                signature = progress_signature(result)
                state["no_progress_cycles"] = state.get("no_progress_cycles", 0) + 1 if signatures and signatures[-1] == signature else 0
                signatures.append(signature)
                evidence = deterministic_checks(
                    repo,
                    worktree,
                    config,
                    state["resources"]["epic_base_commit"],
                    authorization_binding=state.get("write_authorization_binding"),
                )
                state["test_evidence"] = evidence
                atomic_json(store.state_file, state)
                if state["no_progress_cycles"] >= config["loops"].get("max_no_progress_cycles", 3):
                    state = store.transition("BLOCKED_BY_NO_PROGRESS", {"signature": signature})
                    break
                if evidence["status"] == "MISSING":
                    state = store.transition("BLOCKED_BY_CONFIGURATION", {"reason": evidence["reason"], "test_evidence": evidence})
                    break
                if not evidence["passed"]:
                    state = store.transition("BLOCKED_BY_NO_PROGRESS", {"reason": "post-fix deterministic validation failed", "test_evidence": evidence})
                    break
                state = store.transition(
                    "FIX_COMMIT_PREPARING",
                    {"task": task["id"], "test_evidence": evidence},
                )

            if state["state"] == "REVIEW_PASSED":
                task = task_by_id(state["manifest"], state["current_task_id"])
                task["status"] = "ready_for_merge"
                atomic_json(store.state_file, state)
                state = store.transition("TASK_READY_FOR_MERGE", {"task": task["id"], "candidate": state.get("candidate_commit")})

            if state["state"] == "HOLISTIC_REVIEW_WORKTREE_CREATING":
                worktree = Path(state["resources"]["implementation_worktree"])
                sha = git.head(state["resources"]["epic_branch"])
                cycle = len(state.get("holistic_reviews", [])) + 1
                review = _review_worktree_path(worktree, "epic", cycle, sha)
                try:
                    _ensure_review_worktree(git, review, sha)
                except OrchestratorError as exc:
                    state = store.transition(
                        "BLOCKED_BY_GIT_STATE",
                        {"reason": "holistic review worktree recovery failed", "error": str(exc), "candidate": sha},
                    )
                    break
                state["resources"]["review_worktree"] = str(review)
                state["candidate_commit"] = sha
                atomic_json(store.state_file, state)
                state = store.transition("HOLISTIC_REVIEW_WORKTREE_CREATED", {"candidate": sha})

            if state["state"] == "HOLISTIC_REVIEW_WORKTREE_CREATED":
                state = store.transition("HOLISTIC_REVIEW_RUNNING")

            if state["state"] == "HOLISTIC_REVIEW_RUNNING":
                synthetic = {
                    "id": "EPIC-REVIEW",
                    "title": state["manifest"].get("epic", {}).get("title", "Epic holistic review"),
                    "path": state["manifest"].get("epic", {}).get("path"),
                }
                sha = state["candidate_commit"]
                review = Path(state["resources"]["review_worktree"])
                try:
                    _ensure_review_worktree(git, review, sha)
                    result = _invoke(store, state, config, synthetic, "code-reviewer", review, _contract_prompt(state, synthetic, "code-reviewer", review, sha, holistic=True), sha)
                except ExecutionBudgetExceeded:
                    state = store.load()
                    break
                except DependencyError as exc:
                    state = _wait_for_provider(store, state, config, "HOLISTIC_REVIEW_RUNNING", exc)
                    break
                except ValidationError as exc:
                    state = store.transition("TERMINAL_FAILURE", {"reason": "invalid holistic code-reviewer result", "error": str(exc)})
                    break
                except OrchestratorError as exc:
                    state = store.transition(
                        "BLOCKED_BY_GIT_STATE",
                        {"reason": "holistic review worktree changed during recovery", "error": str(exc), "candidate": sha},
                    )
                    break
                if result.get("status") == "approved":
                    implementation = Path(state["resources"]["implementation_worktree"])
                    if not _validation_evidence_current(state, implementation):
                        result = dict(result)
                        result["status"] = "invalid-result"
                        result["findings"] = [
                            *result.get("findings", []),
                            {
                                "severity": "important",
                                "reason": "approved holistic review has stale or missing deterministic validation evidence",
                                "source": "controller",
                            },
                        ]
                state.setdefault("holistic_reviews", []).append(result)
                _remove_review(git, state, config)
                atomic_json(store.state_file, state)
                if result.get("status") == "approved":
                    state["final_reviewed_sha"] = sha
                    atomic_json(store.state_file, state)
                    state = store.transition("EPIC_READY_FOR_INTEGRATION", {"candidate": sha})
                else:
                    state = store.transition("HOLISTIC_FIXES_REQUIRED", result)

            if state["state"] == "HOLISTIC_FIXES_REQUIRED":
                try:
                    state = store.consume_budget(
                        "review_fix_cycles",
                        1,
                        resume_state="HOLISTIC_FIXES_REQUIRED",
                        detail={"task": "EPIC-REVIEW", "review_round": len(state.get("holistic_reviews", []))},
                        work_item_id="EPIC-REVIEW",
                    )
                except ExecutionBudgetExceeded:
                    state = store.load()
                    break
                synthetic = {
                    "id": "EPIC-REVIEW",
                    "title": state["manifest"].get("epic", {}).get("title", "Epic holistic review"),
                    "path": state["manifest"].get("epic", {}).get("path"),
                    "issue": None,
                }
                worktree = Path(state["resources"]["implementation_worktree"])
                findings = state["holistic_reviews"][-1].get("findings", [])
                holistic_task = _holistic_authorization_task(state["manifest"])
                state["write_authorization_binding"] = bind_write_authorization(
                    holistic_task,
                    git.head("HEAD", cwd=worktree),
                )
                atomic_json(store.state_file, state)
                state = store.transition("HOLISTIC_FIXING")
                if state["state"] == "WAITING_FOR_BUDGET":
                    break

            if state["state"] == "HOLISTIC_FIXING":
                synthetic = {
                    "id": "EPIC-REVIEW",
                    "title": state["manifest"].get("epic", {}).get("title", "Epic holistic review"),
                    "path": state["manifest"].get("epic", {}).get("path"),
                    "issue": None,
                }
                worktree = Path(state["resources"]["implementation_worktree"])
                findings = state["holistic_reviews"][-1].get("findings", [])
                try:
                    result = _invoke(store, state, config, synthetic, "fix-agent", worktree, _contract_prompt(state, synthetic, "fix-agent", worktree, findings=findings, holistic=True))
                except ExecutionBudgetExceeded:
                    state = store.load()
                    break
                except DependencyError as exc:
                    state = _wait_for_provider(store, state, config, "HOLISTIC_FIXING", exc)
                    break
                except ValidationError as exc:
                    state = store.transition("BLOCKED_BY_NO_PROGRESS", {"reason": "invalid holistic fix-agent result", "error": str(exc)})
                    break
                if result.get("status") != "completed":
                    state = store.transition("BLOCKED_BY_NO_PROGRESS", result)
                    break
                evidence = deterministic_checks(
                    repo,
                    worktree,
                    config,
                    state["resources"]["epic_base_commit"],
                    authorization_binding=state.get("write_authorization_binding"),
                )
                state["test_evidence"] = evidence
                atomic_json(store.state_file, state)
                if evidence["status"] == "MISSING":
                    state = store.transition("BLOCKED_BY_CONFIGURATION", {"reason": evidence["reason"], "test_evidence": evidence})
                    break
                if not evidence["passed"]:
                    state = store.transition("BLOCKED_BY_NO_PROGRESS", {"reason": "post-holistic-fix deterministic validation failed", "test_evidence": evidence})
                    break
                state["holistic_fix_pending"] = True
                state["current_task_id"] = None
                atomic_json(store.state_file, state)
                state = store.transition("HOLISTIC_FIX_COMMIT_PREPARING")

            if state["state"] == "HOLISTIC_FIX_COMMIT_PREPARING":
                worktree = Path(state["resources"]["implementation_worktree"])
                epic_issue = state["manifest"].get("source", {}).get("epic_issue")
                message = "fix: address holistic Epic review"
                if epic_issue is not None:
                    message += f"\n\nEpic: #{epic_issue}\nReview: holistic round {len(state['holistic_reviews'])}"
                authorization = _write_authorization_result(state, worktree)
                if not authorization["passed"]:
                    state = store.transition(
                        "BLOCKED_BY_GIT_STATE",
                        {"reason": "write authorization violation before holistic fix commit", "authorization": authorization},
                    )
                    break
                try:
                    sha = _commit_with_recovery(
                        store,
                        state,
                        git,
                        worktree,
                        message=message,
                        operation_kind="holistic-review-fix",
                        include_work_items=state["manifest"].get("source", {}).get("kind") == "local",
                    )
                except OrchestratorError as exc:
                    state = store.transition(
                        "BLOCKED_BY_GIT_STATE",
                        {"reason": "holistic fix commit recovery failed", "error": str(exc)},
                    )
                    break
                if not sha:
                    state = store.transition("BLOCKED_BY_NO_PROGRESS", {"reason": "holistic fix produced no changes"})
                    break
                commits = state.setdefault("holistic_fix_commits", [])
                if not any(item.get("sha") == sha for item in commits if isinstance(item, dict)):
                    commits.append({"sha": sha, "review_round": len(state["holistic_reviews"])})
                state["candidate_commit"] = sha
                atomic_json(store.state_file, state)
                state = store.transition("CANDIDATE_COMMITTED", {"candidate": sha, "kind": "holistic-review-fix"})
                if state["state"] == "WAITING_FOR_BUDGET":
                    break

            atomic_json(store.state_file, state)
            _write_reports(store, state)

        _write_reports(store, state)
        state["state_path"] = str(store.root)
        return state
