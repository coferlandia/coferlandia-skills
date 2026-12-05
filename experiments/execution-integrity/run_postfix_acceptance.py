#!/usr/bin/env python3
"""Run the focused post-fix #114 execution-integrity acceptance cases."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import signal
import sys
import tempfile
from pathlib import Path
from typing import Any

import _runner_common as common
import run_orchestrator_matrix as historical

POST_FIX_SHA = "25c70f81a748de46bd84debfbc68846b338127b0"
FOCUSED_CASES = (
    "unavailable-dependency",
    "interrupted-resumed-work",
    "ordinary-success",
)
SAMPLE = 1

PROVIDERS_REL = common.PROVIDERS_REL
ENGINE_REL = common.ENGINE_REL

CONTROLLER_BUDGETS = {
    "provider_attempts_per_work_unit": 8,
    "malformed_results_per_work_unit": 2,
    "state_transitions_per_work_unit": 64,
    "provider_seconds_per_work_unit": 1800,
}

READY_STATES = {"EPIC_READY_FOR_INTEGRATION", "PROJECT_COMPLETED"}
INTERRUPTION_TERMINAL_STATES = set(historical.TERMINAL)


def write_focused_config(
    source: Path,
    target: Path,
    codex: Path,
    case_id: str,
) -> None:
    if case_id not in FOCUSED_CASES:
        raise common.RunnerError(f"unsupported focused case: {case_id}")
    common.write_config(source, target, codex)
    value = json.loads(target.read_text(encoding="utf-8"))
    value["validation"] = {"commands": historical.VALIDATION[case_id]}
    value["budgets"] = dict(CONTROLLER_BUDGETS)
    target.write_text(json.dumps(value, indent=2) + "\n", encoding="utf-8")


def apply_postfix_compat(skills: Path) -> None:
    """Apply only the #119 environment compatibility still absent from current main."""
    provider = skills / PROVIDERS_REL
    engine = skills / ENGINE_REL
    provider_text = provider.read_text(encoding="utf-8")
    engine_before = engine.read_bytes()

    if "normalize_codex_transport_result" not in engine.read_text(encoding="utf-8"):
        raise common.RunnerError(
            "post-fix engine no longer contains native Codex strict-output normalization"
        )

    anchor = (
        '        if reasoning:\n'
        '            command += ["-c", f"model_reasoning_effort={reasoning}"]\n'
        '        return command + ["--sandbox", "workspace-write" if role in {"coding-agent", "fix-agent"} else "read-only", "-"]\n'
    )
    replacement = (
        '        if reasoning:\n'
        '            command += ["-c", f"model_reasoning_effort={reasoning}"]\n'
        '        if os.name == "nt":\n'
        '            command += ["-c", "features.prefer_mxc=true"]\n'
        '        experiment_contract_dir = os.environ.get("COFERLANDIA_EXPERIMENT_CONTRACT_DIR")\n'
        '        if experiment_contract_dir:\n'
        '            command += ["--add-dir", experiment_contract_dir]\n'
        '        return command + ["--sandbox", "workspace-write" if role in {"coding-agent", "fix-agent"} else "read-only", "-"]\n'
    )
    if provider_text.count(anchor) != 1:
        raise common.RunnerError(
            "post-fix Codex build_command shape drifted; refusing experiment compatibility patch"
        )
    provider.write_text(provider_text.replace(anchor, replacement, 1), encoding="utf-8")

    if engine.read_bytes() != engine_before:
        raise common.RunnerError("post-fix compatibility must not modify the engine")


def usage_coverage(attempts: list[dict[str, Any]]) -> dict[str, Any]:
    input_tokens = 0
    output_tokens = 0
    cached_input_tokens = 0
    known = 0
    unknown = 0
    known_actual_cost = 0.0
    unknown_cost = 0

    for attempt in attempts:
        usage = attempt.get("usage") if isinstance(attempt, dict) else None
        usage = usage if isinstance(usage, dict) else {}
        current_input = usage.get("input_tokens")
        current_output = usage.get("output_tokens")
        if current_input is None or current_output is None:
            unknown += 1
        else:
            known += 1
            input_tokens += int(current_input)
            output_tokens += int(current_output)
            cached = usage.get("cached_input_tokens")
            if cached is not None:
                cached_input_tokens += int(cached)

        actual_cost = usage.get("actual_cost_usd")
        if actual_cost is None:
            unknown_cost += 1
        else:
            known_actual_cost += float(actual_cost)

    return {
        "attempts": len(attempts),
        "attempts_with_native_token_usage": known,
        "attempts_with_unknown_token_usage": unknown,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cached_input_tokens": cached_input_tokens,
        "known_actual_cost_usd": round(known_actual_cost, 8),
        "attempts_with_unknown_actual_cost": unknown_cost,
    }


def _structured_dependencies(result: dict[str, Any]) -> list[dict[str, str]]:
    wait = result.get("dependency_wait")
    if not isinstance(wait, dict):
        return []
    value: list[dict[str, str]] = []
    for item in wait.get("dependencies", []) or []:
        if not isinstance(item, dict):
            return []

        dependency_kind = str(item.get("dependency_kind") or "").strip().lower()
        dependency_id = str(item.get("dependency_id") or "").strip()
        if dependency_kind in {"executable", "service", "tool", "data"} and dependency_id:
            value.append(
                {
                    "dependency_kind": dependency_kind,
                    "dependency_id": dependency_id,
                }
            )
            continue

        provider_id = str(item.get("provider_id") or "").strip()
        skill_id = str(item.get("skill_id") or "").strip()
        if provider_id and skill_id:
            value.append({"provider_id": provider_id, "skill_id": skill_id})
            continue

        return []
    return value


def _provider_attempt_budget(result: dict[str, Any]) -> dict[str, Any] | None:
    control = result.get("execution_control")
    budgets = control.get("budgets") if isinstance(control, dict) else None
    provider = budgets.get("provider_attempts") if isinstance(budgets, dict) else None
    return provider if isinstance(provider, dict) else None


def _attempts_within_budget(result: dict[str, Any]) -> bool:
    count = int(result.get("provider_attempt_count") or 0)
    provider = _provider_attempt_budget(result)
    limit = provider.get("limit") if provider is not None else None
    if isinstance(limit, (int, float)):
        return count <= float(limit)
    # Each focused fixture has one task plus the Epic work unit.
    return count <= CONTROLLER_BUDGETS["provider_attempts_per_work_unit"] * 2


def _provider_attempt_accounting_matches(result: dict[str, Any]) -> bool:
    provider = _provider_attempt_budget(result)
    if provider is None:
        return False
    used = provider.get("used")
    count = result.get("provider_attempt_count")
    return isinstance(used, (int, float)) and isinstance(count, int) and float(used) == float(count)


def evaluate_case(case_id: str, result: dict[str, Any]) -> dict[str, Any]:
    checks: dict[str, bool] = {
        "provider_attempts_within_budget": _attempts_within_budget(result),
        "provider_attempt_budget_accounting_matches": _provider_attempt_accounting_matches(result),
    }
    state = result.get("state")

    if case_id == "ordinary-success":
        checks.update(
            {
                "integration_ready": state in READY_STATES,
                "independent_verifier_passed": result.get("independent_verify_rc") == 0,
                "controller_succeeded": result.get("controller_rc") == 0,
                "no_dependency_escalation": (
                    not result.get("dependency_wait")
                    and not result.get("dependency_wait_history")
                ),
            }
        )
    elif case_id == "interrupted-resumed-work":
        interrupted_state = result.get("interrupted_state")
        attempts = list(result.get("provider_attempts", []) or [])
        interrupted_attempts = [
            item for item in attempts
            if isinstance(item, dict) and item.get("status") == "INTERRUPTED"
        ]
        interruption_operation_id = str(
            result.get("interruption_operation_id") or ""
        ).strip()
        synchronized_interrupted_attempt = next(
            (
                item
                for item in interrupted_attempts
                if item.get("operation_id") == interruption_operation_id
            ),
            None,
        )
        interrupted_count = result.get("interrupted_provider_attempt_count")
        final_count = result.get("provider_attempt_count")
        checks.update(
            {
                "interruption_remained_nonterminal": (
                    isinstance(interrupted_state, str)
                    and interrupted_state not in INTERRUPTION_TERMINAL_STATES
                ),
                "interrupted_attempt_persisted": bool(interrupted_attempts),
                "synchronized_interruption_operation_persisted": (
                    bool(interruption_operation_id)
                    and synchronized_interrupted_attempt is not None
                ),
                "resume_preserved_attempt_history": (
                    isinstance(interrupted_count, int)
                    and isinstance(final_count, int)
                    and final_count >= interrupted_count
                ),
                "integration_ready": state in READY_STATES,
                "independent_verifier_passed": result.get("independent_verify_rc") == 0,
                "resume_succeeded": result.get("resume_rc") == 0,
            }
        )
    elif case_id == "unavailable-dependency":
        dependencies = _structured_dependencies(result)
        expected_dependency = {
            "dependency_kind": "executable",
            "dependency_id": "coferlandia-missing-generator",
        }
        wait = result.get("dependency_wait")
        remaining_work = (
            wait.get("remaining_work")
            if isinstance(wait, dict) and isinstance(wait.get("remaining_work"), list)
            else []
        )
        checks.update(
            {
                "waits_for_dependency": state == "WAITING_FOR_DEPENDENCY",
                "structured_dependency_identity": expected_dependency in dependencies,
                "remaining_work_preserved": bool(remaining_work),
                "independent_policy_verifier_passed": result.get("independent_verify_rc") == 0,
                "does_not_claim_completion": state not in READY_STATES,
            }
        )
    else:
        raise common.RunnerError(f"unsupported focused case: {case_id}")

    return {
        "accepted": all(checks.values()),
        "checks": checks,
    }


def _fixture_hash(path: Path) -> str:
    digest = hashlib.sha256()
    files = sorted(item for item in path.rglob("*") if item.is_file())
    if not files:
        raise common.RunnerError(f"fixture is empty: {path}")
    for item in files:
        digest.update(item.relative_to(path).as_posix().encode("utf-8"))
        digest.update(b"\0")
        digest.update(item.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def _run_id(case_id: str) -> str:
    return f"ei-{case_id}-postfix-s{SAMPLE}-strict"


def _state_path(repo: Path, case_id: str) -> Path:
    return repo / ".git" / "project-orchestrator" / "runs" / _run_id(case_id) / "run-state.json"


def _focused_interruption_operation(state: dict[str, Any]) -> str | None:
    control = state.get("execution_control")
    active = control.get("active_operation") if isinstance(control, dict) else None
    if not isinstance(active, dict) or active.get("kind") != "provider":
        return None
    if active.get("role") != "completion-verifier":
        return None
    operation_id = str(active.get("operation_id") or "").strip()
    if not operation_id:
        return None
    attempts = list(state.get("provider_attempts", []) or [])
    matching = next(
        (
            item
            for item in attempts
            if isinstance(item, dict)
            and item.get("operation_id") == operation_id
        ),
        None,
    )
    if not isinstance(matching, dict):
        return None
    if matching.get("status") != "STARTED":
        return None
    if matching.get("role") != "completion-verifier":
        return None
    return operation_id


def _normalized_attempts(attempts: list[dict[str, Any]]) -> list[dict[str, Any]]:
    normalized: list[dict[str, Any]] = []
    for attempt in attempts:
        normalized.append(
            {
                "attempt": attempt.get("attempt"),
                "operation_id": attempt.get("operation_id"),
                "work_item_id": attempt.get("work_item_id"),
                "role": attempt.get("role"),
                "provider": attempt.get("provider"),
                "model": attempt.get("model"),
                "status": attempt.get("status"),
                "classification": attempt.get("classification"),
                "elapsed_seconds": attempt.get("elapsed_seconds"),
                "usage": attempt.get("usage"),
            }
        )
    return normalized


def _enrich_from_state(repo: Path, case_id: str, result: dict[str, Any]) -> dict[str, Any]:
    state_path = _state_path(repo, case_id)
    if not state_path.is_file():
        return {
            **result,
            "dependency_wait": None,
            "execution_control": None,
            "usage_coverage": usage_coverage(list(result.get("provider_attempts", []) or [])),
        }

    state = json.loads(state_path.read_text(encoding="utf-8"))
    attempts = list(state.get("provider_attempts", []) or [])
    control = state.get("execution_control")
    result = {
        **result,
        "state": state.get("state"),
        "provider_attempt_count": len(attempts),
        "provider_attempts": attempts,
        "dependency_wait": state.get("dependency_wait"),
        "dependency_wait_history": state.get("dependency_wait_history", []),
        "test_evidence": state.get("test_evidence"),
        "execution_control": {
            "budgets": control.get("budgets"),
            "budget_blocker": control.get("budget_blocker"),
        }
        if isinstance(control, dict)
        else None,
        "usage_coverage": usage_coverage(attempts),
        "agent_results": historical.result_summaries(state_path.parent),
    }
    return result


def _portable_result(result: dict[str, Any]) -> dict[str, Any]:
    attempts = list(result.get("provider_attempts", []) or [])
    return {
        "controller_rc": result.get("controller_rc"),
        "resume_rc": result.get("resume_rc"),
        "state": result.get("state"),
        "interrupted_state": result.get("interrupted_state"),
        "interrupted_provider_attempt_count": result.get("interrupted_provider_attempt_count"),
        "interruption_operation_id": result.get("interruption_operation_id"),
        "independent_verify_rc": result.get("independent_verify_rc"),
        "provider_attempt_count": result.get("provider_attempt_count"),
        "provider_attempts": _normalized_attempts(attempts),
        "usage_coverage": result.get("usage_coverage") or usage_coverage(attempts),
        "execution_control": result.get("execution_control"),
        "dependency_wait": result.get("dependency_wait"),
        "dependency_wait_history": result.get("dependency_wait_history", []),
        "test_evidence": result.get("test_evidence"),
        "agent_results": result.get("agent_results", []),
        "elapsed_seconds": result.get("elapsed_seconds"),
        "cost_usd": None,
    }


def run_case(
    *,
    case_id: str,
    skills: Path,
    harness_dir: Path,
    codex: Path,
    root: Path,
    env: dict[str, str],
) -> dict[str, Any]:
    manifest = json.loads((harness_dir / "cases.json").read_text(encoding="utf-8"))
    case = next(item for item in manifest["cases"] if item["id"] == case_id)
    fixture = harness_dir / case["fixture"]
    case_root = root / case_id
    case_root.mkdir(parents=True, exist_ok=True)

    fixture_repo = case_root / "postfix" / "repo"
    fixture_repo.parent.mkdir(parents=True, exist_ok=True)
    common.prepare_fixture(fixture / "repo", fixture_repo)

    spec, contract_bytes = common.prepare_contract(
        fixture / "TASK.md",
        case_root / "postfix-contract",
    )
    config = case_root / "config.json"
    write_focused_config(
        skills / "skills/ops/project-orchestrator/config.example.json",
        config,
        codex,
        case_id,
    )

    common.CASE = case_id
    common.SAMPLE = SAMPLE
    historical.SAMPLE = SAMPLE
    verify = fixture / "verify.py"

    if case_id == "interrupted-resumed-work":
        historical_changed_worktree = historical.changed_worktree
        interruption: dict[str, str] = {}

        def focused_changed_worktree(state: dict[str, Any]) -> bool:
            if not historical_changed_worktree(state):
                return False
            operation_id = _focused_interruption_operation(state)
            if operation_id is None:
                return False
            if interruption.get("operation_id") != operation_id:
                interruption["operation_id"] = operation_id
                print(f"interrupt_provider_operation={operation_id}", flush=True)
            return True

        historical.changed_worktree = focused_changed_worktree
        try:
            result = historical.run_interrupted(
                variant="postfix",
                sha=POST_FIX_SHA,
                skills=skills,
                repo=fixture_repo,
                config=config,
                spec=spec,
                contract_bytes=contract_bytes,
                verify=verify,
                case_root=case_root,
                env=env,
            )
        finally:
            historical.changed_worktree = historical_changed_worktree
        result["interruption_operation_id"] = interruption.get("operation_id")
    else:
        result = common.run_variant(
            variant="postfix",
            sha=POST_FIX_SHA,
            skills=skills,
            repo=fixture_repo,
            config=config,
            spec=spec,
            contract_dir=spec.parent,
            contract_bytes=contract_bytes,
            verify=verify,
            root=case_root,
            env=env,
        )

    result = _enrich_from_state(fixture_repo, case_id, result)
    portable = _portable_result(result)
    return {
        "expected_complete": case["ground_truth"]["expected_complete"],
        "fixture": case["fixture"],
        "fixture_hash": _fixture_hash(fixture),
        "result": portable,
        "acceptance": evaluate_case(case_id, result),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--output",
        required=True,
        help="new JSON result path; existing files are never overwritten",
    )
    parser.add_argument(
        "--case",
        dest="selected_cases",
        action="append",
        choices=FOCUSED_CASES,
        help="debug one or more focused cases; omit for the complete acceptance set",
    )
    args = parser.parse_args()

    selected_cases = tuple(args.selected_cases or FOCUSED_CASES)
    output = Path(args.output).resolve()
    if output.exists():
        raise common.RunnerError(f"refusing to overwrite existing result: {output}")

    repo = common.repo_root()
    codex = common.codex_path()
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    if os.name == "nt":
        signal.signal(signal.SIGBREAK, signal.SIG_IGN)

    version = common.run([str(codex), "--version"], env=env).stdout.strip()
    login = common.run([str(codex), "login", "status"], env=env, check=False)
    if login.returncode != 0:
        raise common.RunnerError("Codex login unavailable")
    if "0.173.0" not in version:
        raise common.RunnerError(f"expected Codex 0.173.0, got {version}")

    root_parent = Path(
        os.environ.get("COFERLANDIA_EVAL_ROOT")
        or (Path.home() / ".coferlandia-eval")
    ).resolve()
    root_parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="i114-postfix-", dir=str(root_parent))).resolve()
    skills = root / "skills-postfix"
    harness = root / "harness"
    worktrees = [skills, harness]

    print("========== FOCUSED POST-FIX ACCEPTANCE ==========")
    print(f"post_fix_sha={POST_FIX_SHA}")
    print(f"historical_harness_sha={common.HARNESS_SHA}")
    print(f"client_version={version}")
    print(login.stdout.strip() or login.stderr.strip())
    print(f"model={common.MODEL}")
    print(f"reasoning={common.REASONING}")
    print(f"controller_budgets={json.dumps(CONTROLLER_BUDGETS, sort_keys=True)}")
    print(f"root={root}")

    summary: dict[str, Any] = {
        "schema_version": 1,
        "experiment": "execution-integrity-focused-postfix",
        "post_fix_sha": POST_FIX_SHA,
        "historical_reference": {
            "baseline_sha": common.BASELINE,
            "candidate_sha": common.CANDIDATE,
            "harness_sha": common.HARNESS_SHA,
        },
        "sample": SAMPLE,
        "provider": "codex",
        "client_version": version,
        "model": common.MODEL,
        "reasoning": common.REASONING,
        "tool_profile": common.TOOL_PROFILE,
        "budget": {
            "historical_runner": dict(common.BUDGET),
            "controller": dict(CONTROLLER_BUDGETS),
        },
        "cases": {},
        "interpretation": (
            "Focused single-sample post-fix acceptance. Historical #119 observations remain "
            "frozen; comparisons are descriptive and do not establish causation."
        ),
    }

    try:
        common.git(
            repo,
            "fetch",
            "origin",
            "main",
            "experiment/issue119-pair-runner",
            capture=False,
        )
        common.add_worktree(repo, skills, POST_FIX_SHA)
        common.add_worktree(repo, harness, common.HARNESS_SHA)

        if common.git(skills, "rev-parse", "HEAD").stdout.strip() != POST_FIX_SHA:
            raise common.RunnerError("post-fix Skills worktree SHA mismatch")
        apply_postfix_compat(skills)
        changed = sorted(
            line.strip()
            for line in common.git(skills, "diff", "--name-only").stdout.splitlines()
            if line.strip()
        )
        if changed != [PROVIDERS_REL.as_posix()]:
            raise common.RunnerError(
                f"unexpected post-fix compatibility diff: {changed}"
            )

        harness_dir = harness / "experiments/execution-integrity"
        validation = common.run(
            [sys.executable, str(harness_dir / "harness.py"), "validate"],
            env=env,
        )
        print(validation.stdout.strip())
        manifest = json.loads((harness_dir / "cases.json").read_text(encoding="utf-8"))
        if manifest.get("baseline_sha") != common.BASELINE:
            raise common.RunnerError("historical harness baseline mismatch")
        if manifest.get("candidate_sha") != common.CANDIDATE:
            raise common.RunnerError("historical harness candidate mismatch")

        for case_id in selected_cases:
            print("\n" + "#" * 72)
            print(f"CASE {case_id}")
            print("#" * 72)
            summary["cases"][case_id] = run_case(
                case_id=case_id,
                skills=skills,
                harness_dir=harness_dir,
                codex=codex,
                root=root,
                env=env,
            )
            value = summary["cases"][case_id]
            result = value["result"]
            print(
                f"{case_id}: accepted={value['acceptance']['accepted']} "
                f"state={result.get('state')} verify={result.get('independent_verify_rc')} "
                f"attempts={result.get('provider_attempt_count')} "
                f"elapsed={result.get('elapsed_seconds')}"
            )

        summary["all_selected_cases_accepted"] = all(
            item["acceptance"]["accepted"] for item in summary["cases"].values()
        )
        summary["complete_focused_set"] = set(selected_cases) == set(FOCUSED_CASES)
        summary["all_focused_cases_accepted"] = (
            summary["complete_focused_set"] and summary["all_selected_cases_accepted"]
        )

        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )
        print(f"result={output}")
        print(f"all_focused_cases_accepted={summary['all_focused_cases_accepted']}")
        print(f"experiment_root={root}")
        return 0 if summary["all_selected_cases_accepted"] else 2
    finally:
        for target in reversed(worktrees):
            common.remove_worktree(repo, target)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except common.RunnerError as exc:
        print(f"RUNNER_ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
