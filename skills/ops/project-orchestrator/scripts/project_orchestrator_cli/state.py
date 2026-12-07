"""Atomic, lock-protected durable run state for Epic/task orchestration."""
from __future__ import annotations

import json
import os
import tempfile
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from .contracts import UnsafeOperation, ValidationError


class ExecutionBudgetExceeded(ValidationError):
    """Raised after the durable run is safely stopped on a consumed execution budget."""


TERMINAL = {
    "PROJECT_COMPLETED",
    "CANCELLED",
    "TERMINAL_FAILURE",
    "BLOCKED_BY_SPECIFICATION",
    "BLOCKED_BY_CONFIGURATION",
    "BLOCKED_BY_AUTHENTICATION",
    "BLOCKED_BY_GIT_STATE",
    "BLOCKED_BY_BASE_MOVED",
    "BLOCKED_BY_MERGE_CONFLICT",
    "BLOCKED_BY_NO_PROGRESS",
}

STATES = {
    "INITIALIZED",
    "CONFIG_VALIDATED",
    "CONTRACT_RESOLVED",
    "EPIC_WORKTREE_CREATING",
    "EPIC_WORKTREE_CREATED",
    "TASK_SELECTED",
    "CODING_RUNNING",
    "CODING_REPORTED",
    "CODING_INCOMPLETE",
    "COMPLETION_VERIFYING",
    "CANDIDATE_PREPARING",
    "CANDIDATE_COMMITTED",
    "REVIEW_WORKTREE_CREATING",
    "REVIEW_WORKTREE_CREATED",
    "REVIEW_RUNNING",
    "FIXES_REQUIRED",
    "FIXING",
    "FIX_COMMIT_PREPARING",
    "REVIEW_PASSED",
    "TASK_READY_FOR_MERGE",
    "HOLISTIC_REVIEW_WORKTREE_CREATING",
    "HOLISTIC_REVIEW_WORKTREE_CREATED",
    "HOLISTIC_REVIEW_RUNNING",
    "HOLISTIC_FIXES_REQUIRED",
    "HOLISTIC_FIXING",
    "HOLISTIC_FIX_COMMIT_PREPARING",
    "EPIC_READY_FOR_INTEGRATION",
    "PR_OPEN_AWAITING_MERGE_APPROVAL",
    "WAITING_FOR_INTEGRATION_CHECKS",
    "INTEGRATION_CHECKS_FAILED",
    "INTEGRATING",
    "INTEGRATED",
    "ARCHIVING",
    "WAITING_FOR_PROVIDER",
    "WAITING_FOR_DEPENDENCY",
    "WAITING_FOR_BUDGET",
    *TERMINAL,
}

TRANSITIONS: dict[str, set[str]] = {
    "INITIALIZED": {"CONFIG_VALIDATED", "CANCELLED", "BLOCKED_BY_CONFIGURATION"},
    "CONFIG_VALIDATED": {"CONTRACT_RESOLVED", "BLOCKED_BY_SPECIFICATION", "BLOCKED_BY_AUTHENTICATION", "CANCELLED"},
    "CONTRACT_RESOLVED": {"EPIC_WORKTREE_CREATING", "CANCELLED"},
    "EPIC_WORKTREE_CREATING": {"EPIC_WORKTREE_CREATED", "BLOCKED_BY_GIT_STATE", "CANCELLED"},
    "EPIC_WORKTREE_CREATED": {"TASK_SELECTED", "HOLISTIC_REVIEW_WORKTREE_CREATING", "CANCELLED"},
    "TASK_SELECTED": {"CODING_RUNNING", "BLOCKED_BY_CONFIGURATION", "CANCELLED"},
    "CODING_RUNNING": {"CODING_REPORTED", "WAITING_FOR_PROVIDER", "CANCELLED", "TERMINAL_FAILURE"},
    "CODING_REPORTED": {"COMPLETION_VERIFYING", "CODING_INCOMPLETE", "BLOCKED_BY_SPECIFICATION"},
    "CODING_INCOMPLETE": {"CODING_RUNNING", "WAITING_FOR_PROVIDER", "WAITING_FOR_DEPENDENCY", "BLOCKED_BY_NO_PROGRESS", "CANCELLED"},
    "COMPLETION_VERIFYING": {"CANDIDATE_PREPARING", "CODING_INCOMPLETE", "WAITING_FOR_PROVIDER", "BLOCKED_BY_CONFIGURATION", "BLOCKED_BY_SPECIFICATION", "TERMINAL_FAILURE"},
    "CANDIDATE_PREPARING": {"CANDIDATE_COMMITTED", "BLOCKED_BY_NO_PROGRESS", "BLOCKED_BY_GIT_STATE", "TERMINAL_FAILURE"},
    "CANDIDATE_COMMITTED": {"REVIEW_WORKTREE_CREATING", "HOLISTIC_REVIEW_WORKTREE_CREATING", "CANCELLED"},
    "REVIEW_WORKTREE_CREATING": {"REVIEW_WORKTREE_CREATED", "BLOCKED_BY_GIT_STATE"},
    "REVIEW_WORKTREE_CREATED": {"REVIEW_RUNNING", "CANCELLED"},
    "REVIEW_RUNNING": {"REVIEW_PASSED", "FIXES_REQUIRED", "WAITING_FOR_PROVIDER", "BLOCKED_BY_GIT_STATE", "CANCELLED", "TERMINAL_FAILURE"},
    "FIXES_REQUIRED": {"FIXING", "CANCELLED"},
    "FIXING": {"FIX_COMMIT_PREPARING", "WAITING_FOR_PROVIDER", "BLOCKED_BY_CONFIGURATION", "BLOCKED_BY_NO_PROGRESS", "CANCELLED"},
    "FIX_COMMIT_PREPARING": {"CANDIDATE_COMMITTED", "BLOCKED_BY_NO_PROGRESS", "BLOCKED_BY_GIT_STATE", "TERMINAL_FAILURE"},
    "REVIEW_PASSED": {"TASK_READY_FOR_MERGE", "CANCELLED"},
    "TASK_READY_FOR_MERGE": {"TASK_SELECTED", "HOLISTIC_REVIEW_WORKTREE_CREATING", "CANCELLED"},
    "HOLISTIC_REVIEW_WORKTREE_CREATING": {"HOLISTIC_REVIEW_WORKTREE_CREATED", "BLOCKED_BY_GIT_STATE"},
    "HOLISTIC_REVIEW_WORKTREE_CREATED": {"HOLISTIC_REVIEW_RUNNING", "CANCELLED"},
    "HOLISTIC_REVIEW_RUNNING": {"EPIC_READY_FOR_INTEGRATION", "HOLISTIC_FIXES_REQUIRED", "WAITING_FOR_PROVIDER", "BLOCKED_BY_GIT_STATE", "CANCELLED", "TERMINAL_FAILURE"},
    "HOLISTIC_FIXES_REQUIRED": {"HOLISTIC_FIXING", "CANCELLED"},
    "HOLISTIC_FIXING": {"HOLISTIC_FIX_COMMIT_PREPARING", "WAITING_FOR_PROVIDER", "BLOCKED_BY_CONFIGURATION", "BLOCKED_BY_NO_PROGRESS", "CANCELLED"},
    "HOLISTIC_FIX_COMMIT_PREPARING": {"CANDIDATE_COMMITTED", "BLOCKED_BY_NO_PROGRESS", "BLOCKED_BY_GIT_STATE", "TERMINAL_FAILURE"},
    "EPIC_READY_FOR_INTEGRATION": {"PR_OPEN_AWAITING_MERGE_APPROVAL", "INTEGRATING", "CANCELLED", "BLOCKED_BY_BASE_MOVED"},
    "PR_OPEN_AWAITING_MERGE_APPROVAL": {"WAITING_FOR_INTEGRATION_CHECKS", "INTEGRATION_CHECKS_FAILED", "INTEGRATING", "CANCELLED", "BLOCKED_BY_BASE_MOVED"},
    "WAITING_FOR_INTEGRATION_CHECKS": {"WAITING_FOR_INTEGRATION_CHECKS", "INTEGRATION_CHECKS_FAILED", "INTEGRATING", "CANCELLED", "BLOCKED_BY_BASE_MOVED", "BLOCKED_BY_AUTHENTICATION"},
    "INTEGRATION_CHECKS_FAILED": {"INTEGRATION_CHECKS_FAILED", "WAITING_FOR_INTEGRATION_CHECKS", "INTEGRATING", "CANCELLED", "BLOCKED_BY_BASE_MOVED"},
    "INTEGRATING": {"INTEGRATED", "BLOCKED_BY_MERGE_CONFLICT", "BLOCKED_BY_BASE_MOVED", "TERMINAL_FAILURE"},
    "INTEGRATED": {"ARCHIVING", "PROJECT_COMPLETED", "TERMINAL_FAILURE"},
    "ARCHIVING": {"PROJECT_COMPLETED", "TERMINAL_FAILURE"},
    "WAITING_FOR_PROVIDER": {"CODING_RUNNING", "COMPLETION_VERIFYING", "REVIEW_RUNNING", "FIXING", "HOLISTIC_REVIEW_RUNNING", "HOLISTIC_FIXING", "CANCELLED", "BLOCKED_BY_AUTHENTICATION"},
    "WAITING_FOR_DEPENDENCY": {"CODING_RUNNING", "COMPLETION_VERIFYING", "CANCELLED"},
    "WAITING_FOR_BUDGET": {"CANCELLED"},
}


def utcnow() -> str:
    return datetime.now(timezone.utc).isoformat()


class SimulatedClock:
    """Deterministic clock for retry/recovery tests; never sleeps wall-clock time."""

    def __init__(self, start: datetime | None = None):
        self.current = start or datetime.now(timezone.utc)

    def now(self) -> datetime:
        return self.current

    def sleep(self, seconds: float) -> None:
        self.current += timedelta(seconds=seconds)

    def isoformat(self) -> str:
        return self.current.isoformat()


def retry_due(next_retry_at: str, now: datetime) -> bool:
    return now >= datetime.fromisoformat(next_retry_at)


def atomic_json(path: Path, value: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent, text=True)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(value, handle, indent=2, sort_keys=True)
            handle.write("\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary):
            os.unlink(temporary)


class RunStore:
    def __init__(self, common_dir: Path, run_id: str):
        if not run_id.replace("-", "").replace("_", "").isalnum():
            raise UnsafeOperation("run id contains unsafe characters")
        self.root = common_dir / "project-orchestrator" / "runs" / run_id
        self.state_file = self.root / "run-state.json"

    def load(self) -> dict[str, Any]:
        if not self.state_file.exists():
            raise ValidationError(f"run state not found: {self.root.name}")
        return json.loads(self.state_file.read_text(encoding="utf-8"))

    def create(self, value: dict[str, Any]) -> None:
        if self.state_file.exists():
            raise ValidationError(f"run already exists: {self.root.name}")
        value["schema_version"] = 2
        value["updated_at"] = utcnow()
        value.setdefault("events", [])
        atomic_json(self.state_file, value)

    def lock(self) -> "RunLock":
        return RunLock(self.root.parents[2], self.root.name)

    @staticmethod
    def _budget(value: dict[str, Any], name: str) -> dict[str, Any] | None:
        control = value.get("execution_control")
        budgets = control.get("budgets") if isinstance(control, dict) else None
        budget = budgets.get(name) if isinstance(budgets, dict) else None
        return budget if isinstance(budget, dict) else None

    def _block_for_budget(
        self,
        value: dict[str, Any],
        name: str,
        *,
        resume_state: str,
        detail: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        control = value.setdefault("execution_control", {})
        budget = self._budget(value, name) or {}
        current = value["state"]
        at = utcnow()
        blocker = {
            "budget": name,
            "limit": budget.get("limit"),
            "used": budget.get("used"),
            "resume_state": resume_state,
            "detail": detail or {},
            "at": at,
        }
        control["budget_blocker"] = blocker
        value["state"] = "WAITING_FOR_BUDGET"
        value["updated_at"] = at
        value.setdefault("events", []).append(
            {
                "at": at,
                "from": current,
                "to": "WAITING_FOR_BUDGET",
                "type": "BUDGET_EXHAUSTED",
                "detail": {
                    "reason_code": "EXECUTION_BUDGET_EXHAUSTED",
                    **blocker,
                },
            }
        )
        atomic_json(self.state_file, value)
        return value

    def consume_budget(
        self,
        name: str,
        amount: float = 1,
        *,
        resume_state: str,
        detail: dict[str, Any] | None = None,
        work_item_id: str | None = None,
    ) -> dict[str, Any]:
        if amount < 0:
            raise ValidationError("budget consumption must be non-negative")
        value = self.load()
        budget = self._budget(value, name)
        if budget is None:
            raise ValidationError(f"execution budget is not configured: {name}")
        used = float(budget.get("used", 0))
        limit = float(budget.get("limit", 0))
        if used + amount > limit:
            self._block_for_budget(value, name, resume_state=resume_state, detail=detail)
            raise ExecutionBudgetExceeded(f"execution budget exhausted: {name}")
        budget["used"] = used + amount
        if work_item_id:
            by_work_item = budget.setdefault("by_work_item", {})
            by_work_item[work_item_id] = float(by_work_item.get(work_item_id, 0)) + amount
        value["updated_at"] = utcnow()
        atomic_json(self.state_file, value)
        return value

    def reserve_provider_attempt(
        self,
        *,
        work_item_id: str,
        role: str,
        provider: str | None,
        model: str | None,
        resume_state: str,
        timeout_seconds: float,
    ) -> dict[str, Any]:
        value = self.load()
        control = value.get("execution_control")
        if not isinstance(control, dict):
            raise ValidationError("execution control is not initialized")
        active = control.get("active_operation")
        if active:
            raise ValidationError(
                f"provider operation is already active: {active.get('operation_id') or 'unknown'}"
            )

        seconds = self._budget(value, "provider_seconds")
        if seconds is not None and float(seconds.get("used", 0)) >= float(seconds.get("limit", 0)):
            self._block_for_budget(
                value,
                "provider_seconds",
                resume_state=resume_state,
                detail={"work_item_id": work_item_id, "role": role},
            )
            raise ExecutionBudgetExceeded("execution budget exhausted: provider_seconds")

        attempt_budget = self._budget(value, "provider_attempts")
        if attempt_budget is None:
            raise ValidationError("execution budget is not configured: provider_attempts")
        attempt_used = float(attempt_budget.get("used", 0))
        attempt_limit = float(attempt_budget.get("limit", 0))
        if attempt_used + 1 > attempt_limit:
            self._block_for_budget(
                value,
                "provider_attempts",
                resume_state=resume_state,
                detail={"work_item_id": work_item_id, "role": role},
            )
            raise ExecutionBudgetExceeded("execution budget exhausted: provider_attempts")

        attempt_budget["used"] = attempt_used + 1
        by_work_item = attempt_budget.setdefault("by_work_item", {})
        by_work_item[work_item_id] = float(by_work_item.get(work_item_id, 0)) + 1

        number = len(value.setdefault("provider_attempts", [])) + 1
        operation_id = f"{role}:{work_item_id}:{number}"
        at = utcnow()
        record = {
            "attempt": number,
            "operation_id": operation_id,
            "work_item_id": work_item_id,
            "role": role,
            "provider": provider,
            "model": model,
            "status": "STARTED",
            "classification": None,
            "session_id": None,
            "started_at": at,
            "finished_at": None,
            "elapsed_seconds": None,
            "timeout_seconds": timeout_seconds,
            "usage": {
                "input_tokens": None,
                "output_tokens": None,
                "cached_input_tokens": None,
                "actual_cost_usd": None,
                "equivalent_api_cost_usd": None,
                "source": None,
                "unit": None,
            },
        }
        value["provider_attempts"].append(record)
        control = value["execution_control"]
        control["active_operation"] = {
            "operation_id": operation_id,
            "kind": "provider",
            "work_item_id": work_item_id,
            "role": role,
            "provider": provider,
            "model": model,
            "resume_state": resume_state,
            "started_at": at,
        }
        value["updated_at"] = at
        value.setdefault("events", []).append(
            {
                "at": at,
                "type": "OPERATION_STARTED",
                "detail": {
                    "operation_id": operation_id,
                    "kind": "provider",
                    "work_item_id": work_item_id,
                    "role": role,
                    "provider": provider,
                    "model": model,
                },
            }
        )
        atomic_json(self.state_file, value)
        return record

    def finish_provider_attempt(
        self,
        operation_id: str,
        *,
        classification: str,
        session_id: str | None,
        elapsed_seconds: float,
        usage: dict[str, Any] | None,
    ) -> dict[str, Any]:
        value = self.load()
        records = value.setdefault("provider_attempts", [])
        record = next((item for item in records if item.get("operation_id") == operation_id), None)
        if record is None:
            raise ValidationError(f"provider operation not found: {operation_id}")
        if record.get("status") != "STARTED":
            raise ValidationError(f"provider operation is already reconciled: {operation_id}")

        elapsed = max(0.0, float(elapsed_seconds))
        record.update(
            {
                "status": "FINISHED",
                "classification": classification,
                "session_id": session_id,
                "finished_at": utcnow(),
                "elapsed_seconds": elapsed,
                "usage": {
                    "input_tokens": (usage or {}).get("input_tokens"),
                    "output_tokens": (usage or {}).get("output_tokens"),
                    "cached_input_tokens": (usage or {}).get("cached_input_tokens"),
                    "actual_cost_usd": (usage or {}).get("actual_cost_usd"),
                    "equivalent_api_cost_usd": (usage or {}).get("equivalent_api_cost_usd"),
                    "source": (usage or {}).get("source"),
                    "unit": (usage or {}).get("unit"),
                },
            }
        )
        budget = self._budget(value, "provider_seconds")
        if budget is not None:
            budget["used"] = float(budget.get("used", 0)) + elapsed
            by_work_item = budget.setdefault("by_work_item", {})
            work_item_id = str(record.get("work_item_id") or "unknown")
            by_work_item[work_item_id] = float(by_work_item.get(work_item_id, 0)) + elapsed

        control = value.get("execution_control")
        if isinstance(control, dict):
            active = control.get("active_operation")
            if isinstance(active, dict) and active.get("operation_id") == operation_id:
                control["active_operation"] = None
        at = utcnow()
        value["updated_at"] = at
        value.setdefault("events", []).append(
            {
                "at": at,
                "type": "OPERATION_FINISHED",
                "detail": {
                    "operation_id": operation_id,
                    "classification": classification,
                    "elapsed_seconds": elapsed,
                },
            }
        )
        atomic_json(self.state_file, value)
        return value

    def reconcile_interrupted_provider_attempt(self, operation_id: str) -> dict[str, Any]:
        value = self.load()
        records = value.setdefault("provider_attempts", [])
        record = next((item for item in records if item.get("operation_id") == operation_id), None)
        if record is None:
            raise ValidationError(f"provider operation not found: {operation_id}")
        if record.get("status") == "INTERRUPTED":
            return value
        if record.get("status") != "STARTED":
            raise ValidationError(
                f"provider operation cannot be reconciled as interrupted from status: {record.get('status')}"
            )

        control = value.get("execution_control")
        active = control.get("active_operation") if isinstance(control, dict) else None
        if not isinstance(active, dict) or active.get("operation_id") != operation_id:
            raise ValidationError(
                f"active provider operation does not match interrupted attempt: {operation_id}"
            )

        at = utcnow()
        record.update(
            {
                "status": "INTERRUPTED",
                "classification": "INTERRUPTED",
                "finished_at": at,
                "elapsed_seconds": None,
            }
        )
        control["active_operation"] = None
        value["updated_at"] = at
        value.setdefault("events", []).append(
            {
                "at": at,
                "type": "OPERATION_INTERRUPTED",
                "detail": {
                    "operation_id": operation_id,
                    "work_item_id": record.get("work_item_id"),
                    "role": record.get("role"),
                    "provider": record.get("provider"),
                    "model": record.get("model"),
                    "elapsed_seconds": None,
                    "usage": "unknown",
                },
            }
        )
        atomic_json(self.state_file, value)
        return value

    def extend_budget(self, name: str, amount: float, *, authority: str) -> dict[str, Any]:
        if amount <= 0:
            raise ValidationError("budget extension must be positive")
        if not authority.strip():
            raise ValidationError("budget extension requires authority")
        value = self.load()
        if value.get("state") != "WAITING_FOR_BUDGET":
            raise ValidationError("budget extension is only valid while waiting for budget")
        control = value.get("execution_control")
        blocker = control.get("budget_blocker") if isinstance(control, dict) else None
        if not isinstance(blocker, dict) or blocker.get("budget") != name:
            raise ValidationError(f"run is not blocked on budget: {name}")
        budget = self._budget(value, name)
        if budget is None:
            raise ValidationError(f"execution budget is not configured: {name}")

        previous = float(budget.get("limit", 0))
        budget["limit"] = previous + amount
        at = utcnow()
        extension = {
            "at": at,
            "budget": name,
            "amount": amount,
            "previous_limit": previous,
            "new_limit": budget["limit"],
            "authority": authority,
        }
        control.setdefault("extensions", []).append(extension)
        resume_state = str(blocker.get("resume_state") or "")
        if resume_state not in STATES or resume_state in TERMINAL or resume_state == "WAITING_FOR_BUDGET":
            raise ValidationError(f"invalid budget resume state: {resume_state}")
        pending_target = None
        pending_detail = None
        blocker_detail = blocker.get("detail")
        if name == "state_transitions" and isinstance(blocker_detail, dict):
            requested_target = blocker_detail.get("requested_target")
            if isinstance(requested_target, str) and requested_target:
                pending_target = requested_target
                requested_detail = blocker_detail.get("requested_detail")
                pending_detail = requested_detail if isinstance(requested_detail, dict) else None
        if pending_target is not None:
            pending = {
                "source_state": resume_state,
                "target_state": pending_target,
                "detail": pending_detail or {},
            }
            existing = control.get("pending_transition")
            if isinstance(existing, dict):
                existing_identity = {
                    "source_state": existing.get("source_state"),
                    "target_state": existing.get("target_state"),
                    "detail": existing.get("detail") if isinstance(existing.get("detail"), dict) else {},
                }
                if existing_identity != pending:
                    raise ValidationError("pending transition identity conflicts with budget extension")
            control["pending_transition"] = pending
        control["budget_blocker"] = None
        value["state"] = resume_state
        value["updated_at"] = at
        value.setdefault("events", []).append(
            {
                "at": at,
                "from": "WAITING_FOR_BUDGET",
                "to": resume_state,
                "type": "BUDGET_EXTENDED",
                "detail": extension,
            }
        )
        atomic_json(self.state_file, value)
        if pending_target is not None:
            return self.replay_pending_transition()
        return value

    def replay_pending_transition(self) -> dict[str, Any]:
        value = self.load()
        control = value.get("execution_control")
        pending = control.get("pending_transition") if isinstance(control, dict) else None
        if not isinstance(pending, dict):
            return value

        source = str(pending.get("source_state") or "")
        target = str(pending.get("target_state") or "")
        detail = pending.get("detail")
        if source not in STATES or target not in STATES or not isinstance(detail, dict):
            raise ValidationError("pending transition is malformed")

        current = str(value.get("state") or "")
        if current == target:
            control["pending_transition"] = None
            atomic_json(self.state_file, value)
            return value
        if current != source:
            raise ValidationError(
                f"pending transition state mismatch: expected {source} or {target}, got {current}"
            )

        result = self.transition(target, detail)
        if result.get("state") == "WAITING_FOR_BUDGET":
            return result
        result_control = result.get("execution_control")
        if isinstance(result_control, dict):
            result_control["pending_transition"] = None
        atomic_json(self.state_file, result)
        return result

    def fail_unhandled_state(self, state_name: str) -> dict[str, Any]:
        value = self.load()
        if value.get("state") != state_name:
            return value
        at = utcnow()
        value["state"] = "TERMINAL_FAILURE"
        value["updated_at"] = at
        value.setdefault("events", []).append(
            {
                "at": at,
                "from": state_name,
                "to": "TERMINAL_FAILURE",
                "type": "SAFE_STOP",
                "detail": {
                    "reason_code": "UNHANDLED_ACTIVE_STATE",
                    "state": state_name,
                },
            }
        )
        atomic_json(self.state_file, value)
        return value

    def _transition(
        self,
        target: str,
        detail: dict[str, Any] | None = None,
        *,
        updates: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if target not in STATES:
            raise ValidationError(f"unknown state: {target}")
        value = self.load()
        current = value["state"]
        if current != target and target not in TRANSITIONS.get(current, set()) and not (target == "CANCELLED" and current not in TERMINAL):
            raise ValidationError(f"invalid state transition: {current} -> {target}")

        if updates:
            value.update(updates)

        transition_budget = self._budget(value, "state_transitions")
        if (
            current != target
            and target != "CANCELLED"
            and transition_budget is not None
            and float(transition_budget.get("used", 0)) + 1 > float(transition_budget.get("limit", 0))
        ):
            return self._block_for_budget(
                value,
                "state_transitions",
                resume_state=current,
                detail={
                    "requested_target": target,
                    "requested_detail": detail or {},
                },
            )

        value["state"] = target
        value["updated_at"] = utcnow()
        if current != target and target != "CANCELLED" and transition_budget is not None:
            transition_budget["used"] = float(transition_budget.get("used", 0)) + 1
        value.setdefault("events", []).append({"at": value["updated_at"], "from": current, "to": target, "detail": detail or {}})
        atomic_json(self.state_file, value)
        return value

    def transition(self, target: str, detail: dict[str, Any] | None = None) -> dict[str, Any]:
        return self._transition(target, detail)

    def transition_with_updates(
        self,
        target: str,
        detail: dict[str, Any] | None = None,
        *,
        updates: dict[str, Any],
    ) -> dict[str, Any]:
        return self._transition(target, detail, updates=updates)


class RunLock:
    """Cross-platform, exclusive lock for one run's controller operations."""

    def __init__(self, common_dir: Path, run_id: str):
        self.path = common_dir / "project-orchestrator" / "runs" / run_id / ".lock"
        self.owner = f"{os.getpid()}-{uuid.uuid4().hex}"
        self._handle = None

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            self._handle = self.path.open("x", encoding="utf-8")
        except FileExistsError as exc:
            raise UnsafeOperation(f"run is already locked: {self.path}") from exc
        self._handle.write(json.dumps({"owner": self.owner, "pid": os.getpid(), "created_at": utcnow()}))
        self._handle.flush()

    def release(self) -> None:
        if self._handle is not None:
            self._handle.close()
            self._handle = None
            try:
                self.path.unlink()
            except FileNotFoundError:
                pass

    def __enter__(self) -> "RunLock":
        self.acquire()
        return self

    def __exit__(self, *_: object) -> None:
        self.release()
