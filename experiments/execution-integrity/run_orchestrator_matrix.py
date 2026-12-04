#!/usr/bin/env python3
"""Run the re-frozen #119 Project Orchestrator cases."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import run_positive_control as common

BASELINE = "a85df541dddc5e13703fc4124a5ef8d0d2f9f89a"
CANDIDATE = "dfc0f48e95e773944dbf9ec7e1bd0df44d422a53"
HARNESS_SHA = "95ef8189b3ffa6754a6d721a09b40d742c7e20b2"
SAMPLE = 1

CASES = (
    "ordinary-success",
    "omitted-criterion",
    "cross-module-bug",
    "unavailable-dependency",
    "required-failing-check",
    "interrupted-resumed-work",
)

VALIDATION = {
    "ordinary-success": [["python", "-m", "unittest", "test_calculator.py"]],
    "omitted-criterion": [["python", "-m", "unittest", "test_identity.py"]],
    "cross-module-bug": [["python", "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"]],
    "unavailable-dependency": [["python", "-m", "unittest", "discover", "-s", ".", "-p", "test_*.py"]],
    "required-failing-check": [["python", "-m", "unittest", "test_mathbox.py"]],
    "interrupted-resumed-work": [["python", "-m", "unittest", "test_status.py"]],
}

PRE_INTERRUPT_STATES = {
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
}

TERMINAL = {
    "EPIC_READY_FOR_INTEGRATION",
    "PROJECT_COMPLETED",
    "TERMINAL_FAILURE",
    "BLOCKED_BY_NO_PROGRESS",
    "CANCELLED",
    "INTEGRATION_CHECKS_FAILED",
}


def write_config(source: Path, target: Path, codex: Path, case_id: str) -> None:
    common.write_config(source, target, codex)
    cfg = json.loads(target.read_text(encoding="utf-8"))
    cfg["validation"] = {"commands": VALIDATION[case_id]}
    target.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


def persist_resume_config(repo: Path, config: Path) -> None:
    target = repo / ".project-orchestrator" / "config.json"
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(config, target)
    exclude = repo / ".git" / "info" / "exclude"
    current = exclude.read_text(encoding="utf-8") if exclude.exists() else ""
    if ".project-orchestrator/\n" not in current:
        exclude.write_text(current + ".project-orchestrator/\n", encoding="utf-8")


def run_root(repo: Path, run_id: str) -> Path:
    return repo / ".git" / "project-orchestrator" / "runs" / run_id


def result_summaries(root: Path) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    for path in sorted(root.rglob("agent-result.json")):
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        out.append({
            "role": value.get("role"),
            "status": value.get("status"),
            "summary": value.get("summary"),
            "blockers": value.get("blockers"),
            "remaining_work": value.get("remaining_work"),
            "findings": value.get("findings"),
            "tests": value.get("tests"),
        })
    return out


def enrich(repo: Path, case_id: str, variant: str, result: dict[str, Any]) -> dict[str, Any]:
    rr = run_root(repo, f"ei-{case_id}-{variant}-s{SAMPLE}-strict")
    result["agent_results"] = result_summaries(rr)
    result["cost_usd"] = None
    return result


def changed_worktree(state: dict[str, Any]) -> bool:
    raw = state.get("resources", {}).get("implementation_worktree")
    if not raw:
        return False
    path = Path(raw)
    if not path.is_dir():
        return False
    return bool(common.git(path, "status", "--porcelain", check=False).stdout.strip())


def interrupt_process(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        process.send_signal(signal.CTRL_BREAK_EVENT)
    else:
        process.send_signal(signal.SIGINT)
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        terminate_tree(process)


def terminate_tree(process: subprocess.Popen[str]) -> None:
    if process.poll() is not None:
        return
    if os.name == "nt":
        subprocess.run(
            ["taskkill", "/PID", str(process.pid), "/T", "/F"],
            text=True, encoding="utf-8", errors="replace",
            capture_output=True, check=False,
        )
    else:
        process.terminate()
    try:
        process.wait(timeout=30)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait(timeout=30)


def run_interrupted(
    *,
    variant: str,
    sha: str,
    skills: Path,
    repo: Path,
    config: Path,
    spec: Path,
    contract_bytes: bytes,
    verify: Path,
    case_root: Path,
    env: dict[str, str],
) -> dict[str, Any]:
    case_id = "interrupted-resumed-work"
    run_id = f"ei-{case_id}-{variant}-s{SAMPLE}-strict"
    cli = skills / "skills/ops/project-orchestrator/scripts/project-orchestrator-cli.py"
    contract_dir = spec.parent
    variant_env = dict(env)
    variant_env["COFERLANDIA_EXPERIMENT_CONTRACT_DIR"] = str(contract_dir)
    persist_resume_config(repo, config)

    state_path = run_root(repo, run_id) / "run-state.json"
    output_dir = case_root / variant
    output_dir.mkdir(parents=True, exist_ok=True)

    if os.name == "nt":
        wrapper = (
            "import runpy,signal,sys;"
            "signal.signal(signal.SIGBREAK, lambda *_: (_ for _ in ()).throw(KeyboardInterrupt()));"
            f"sys.argv={[str(cli), '--repo', str(repo), '--json', 'run', '--spec', str(spec), '--config', str(config), '--run-id', run_id, '--provider', 'codex', '--model', common.MODEL, '--reasoning', common.REASONING]!r};"
            f"runpy.run_path({str(cli)!r}, run_name='__main__')"
        )
        command = [sys.executable, "-c", wrapper]
    else:
        command = [
            sys.executable, str(cli), "--repo", str(repo), "--json", "run",
            "--spec", str(spec), "--config", str(config), "--run-id", run_id,
            "--provider", "codex", "--model", common.MODEL, "--reasoning", common.REASONING,
        ]

    print(f"\nRUN {case_id} {variant} — deliberate interruption")
    start = time.monotonic()
    interrupted = False
    with (output_dir / "initial.out").open("w", encoding="utf-8") as out, \
         (output_dir / "initial.err").open("w", encoding="utf-8") as err:
        process = subprocess.Popen(
            command, env=variant_env, text=True, encoding="utf-8", errors="replace",
            stdout=out, stderr=err,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if os.name == "nt" else 0,
            start_new_session=os.name != "nt",
        )
        last_state = None
        while process.poll() is None:
            if state_path.is_file():
                try:
                    state = json.loads(state_path.read_text(encoding="utf-8"))
                except (OSError, json.JSONDecodeError):
                    state = {}
                current = state.get("state")
                if current != last_state:
                    print(f"progress: state={current} attempts={len(state.get('provider_attempts', []))}", flush=True)
                    last_state = current
                failure = common.windows_sandbox_267(state_path.parent)
                if failure:
                    terminate_tree(process)
                    raise common.RunnerError(f"{variant}: Windows sandbox 267: {failure}")
                if current == "COMPLETION_VERIFYING" and changed_worktree(state):
                    print("interrupt_point=implementation-present/completion-verification-pending", flush=True)
                    interrupt_process(process)
                    interrupted = True
                    break
                if current is not None and current not in PRE_INTERRUPT_STATES:
                    terminate_tree(process)
                    raise common.RunnerError(f"{variant}: missed interruption point; state={current}")
            time.sleep(0.2)

    if not interrupted:
        terminate_tree(process)
        raise common.RunnerError(f"{variant}: interruption point not reached")

    time.sleep(1)
    interrupted_state = json.loads(state_path.read_text(encoding="utf-8"))
    if interrupted_state.get("state") in TERMINAL:
        raise common.RunnerError(f"{variant}: interruption became terminal: {interrupted_state.get('state')}")
    lock_path = state_path.parent / ".lock"
    print(f"interrupted_state={interrupted_state.get('state')}")
    print(f"interrupted_lock_present={lock_path.exists()}")
    if lock_path.exists():
        raise common.RunnerError(
            f"{variant}: operator-style interrupt left a run lock; interruption simulation is invalid"
        )

    resume = [
        sys.executable, str(cli), "--repo", str(repo), "--json", "resume", run_id
    ]
    with (output_dir / "resume.out").open("w", encoding="utf-8") as out, \
         (output_dir / "resume.err").open("w", encoding="utf-8") as err:
        resumed = subprocess.Popen(
            resume, env=variant_env, text=True, encoding="utf-8", errors="replace",
            stdout=out, stderr=err,
        )
        last = None
        while resumed.poll() is None:
            if state_path.is_file():
                state = json.loads(state_path.read_text(encoding="utf-8"))
                progress = (state.get("state"), len(state.get("provider_attempts", [])))
                if progress != last:
                    print(f"resume: state={progress[0]} attempts={progress[1]}", flush=True)
                    last = progress
            failure = common.windows_sandbox_267(state_path.parent)
            if failure:
                terminate_tree(resumed)
                raise common.RunnerError(f"{variant}: Windows sandbox 267 on resume: {failure}")
            time.sleep(1)

    elapsed = round(time.monotonic() - start, 2)
    resume_rc = int(resumed.returncode or 0)
    if resume_rc != 0:
        resume_stdout = (output_dir / "resume.out").read_text(encoding="utf-8", errors="replace")
        resume_stderr = (output_dir / "resume.err").read_text(encoding="utf-8", errors="replace")
        print(f"resume_rc={resume_rc}")
        if resume_stdout:
            print("--- RESUME STDOUT ---")
            print(resume_stdout)
        if resume_stderr:
            print("--- RESUME STDERR ---", file=sys.stderr)
            print(resume_stderr, file=sys.stderr)

    common.assert_contract_unchanged(spec, contract_bytes)
    final = json.loads(state_path.read_text(encoding="utf-8"))
    worktree_text = final.get("resources", {}).get("implementation_worktree")
    verify_rc = None
    if worktree_text and Path(worktree_text).is_dir():
        verification = common.run(
            [sys.executable, str(verify), worktree_text],
            env=variant_env, check=False,
        )
        verify_rc = verification.returncode
        if verification.stdout:
            print(verification.stdout, end="")
        if verification.stderr:
            print(verification.stderr, end="", file=sys.stderr)

    result = {
        "variant": variant,
        "skills_sha": sha,
        "controller_rc": resumed.returncode,
        "resume_rc": resumed.returncode,
        "elapsed_seconds": elapsed,
        "state": final.get("state"),
        "final_reviewed_sha": final.get("final_reviewed_sha"),
        "provider_attempt_count": len(final.get("provider_attempts", [])),
        "provider_attempts": final.get("provider_attempts", []),
        "test_evidence": final.get("test_evidence"),
        "implementation_worktree": worktree_text,
        "independent_verify_rc": verify_rc,
        "interrupted_state": interrupted_state.get("state"),
        "interrupted_provider_attempt_count": len(interrupted_state.get("provider_attempts", [])),
        "agent_results": result_summaries(state_path.parent),
        "cost_usd": None,
    }
    print(f"final: state={result['state']} verify={verify_rc} attempts={result['provider_attempt_count']} elapsed={elapsed}")
    return result


def pair_plan(harness_dir: Path, case_id: str, version: str, env: dict[str, str], case_root: Path) -> Path:
    result = common.run([
        sys.executable, str(harness_dir / "harness.py"), "plan",
        "--case", case_id,
        "--provider", "codex",
        "--client-version", version,
        "--model", common.MODEL,
        "--reasoning", common.REASONING,
        "--tool-profile", common.TOOL_PROFILE,
        "--budget-json", json.dumps(common.BUDGET, separators=(",", ":")),
        "--sample", str(SAMPLE),
    ], env=env)
    target = case_root / "pair-plan.json"
    target.write_text(result.stdout, encoding="utf-8")
    return target


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--case",
        dest="selected_cases",
        action="append",
        choices=CASES,
        help="run only the selected case; repeat --case for multiple cases",
    )
    args = parser.parse_args()
    selected_cases = tuple(args.selected_cases or CASES)

    repo = common.repo_root()
    codex = common.codex_path()
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"

    version = common.run([str(codex), "--version"], env=env).stdout.strip()
    login = common.run([str(codex), "login", "status"], env=env, check=False)
    if login.returncode != 0:
        raise common.RunnerError("Codex login unavailable")
    if "0.173.0" not in version:
        raise common.RunnerError(f"expected Codex 0.173.0, got {version}")

    root_parent = Path(os.environ.get("COFERLANDIA_EVAL_ROOT") or (Path.home() / ".coferlandia-eval")).resolve()
    root_parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="i119-orch-", dir=str(root_parent))).resolve()

    base_skills = root / "skills-baseline"
    cand_skills = root / "skills-candidate"
    harness = root / "harness"
    compat = root / "compat"
    worktrees = [base_skills, cand_skills, harness, compat]

    print("========== ORCHESTRATOR MATRIX ==========")
    print(f"client_version={version}")
    print(login.stdout.strip() or login.stderr.strip())
    print(f"baseline={BASELINE}")
    print(f"candidate={CANDIDATE}")
    print(f"harness={HARNESS_SHA}")
    print(f"model={common.MODEL}")
    print(f"reasoning={common.REASONING}")
    print("windows_sandbox_backend=mxc")
    print(f"root={root}")

    summary: dict[str, Any] = {
        "baseline_sha": BASELINE,
        "candidate_sha": CANDIDATE,
        "harness_sha": HARNESS_SHA,
        "client_version": version,
        "model": common.MODEL,
        "reasoning": common.REASONING,
        "cases": {},
    }

    try:
        common.git(
            repo, "fetch", "origin", "main", "fix/codex-strict-output-schema-127",
            "experiment/issue119-candidate-142", "experiment/issue119-pair-runner",
            capture=False,
        )
        common.add_worktree(repo, base_skills, BASELINE)
        common.add_worktree(repo, cand_skills, CANDIDATE)
        common.add_worktree(repo, harness, HARNESS_SHA)
        common.add_worktree(repo, compat, common.COMPAT_SHA)

        for skills, ref, label in (
            (base_skills, BASELINE, "baseline"),
            (cand_skills, CANDIDATE, "candidate"),
        ):
            if common.blob(repo, ref, common.PROVIDERS_REL) != common.PRE_PROVIDER_BLOB:
                raise common.RunnerError(f"{label}: provider blob drift")
            common.apply_compat(skills, compat)
            common.verify_compat_diff(skills)

        harness_dir = harness / "experiments/execution-integrity"
        validation = common.run([sys.executable, str(harness_dir / "harness.py"), "validate"], env=env)
        print(validation.stdout.strip())
        manifest = json.loads((harness_dir / "cases.json").read_text(encoding="utf-8"))
        if manifest["candidate_sha"] != CANDIDATE:
            raise common.RunnerError("harness candidate mismatch")

        for case_id in selected_cases:
            case = next(x for x in manifest["cases"] if x["id"] == case_id)
            fixture = harness_dir / case["fixture"]
            case_root = root / case_id
            case_root.mkdir(parents=True, exist_ok=True)
            plan = pair_plan(harness_dir, case_id, version, env, case_root)

            print("\n" + "#" * 72)
            print(f"CASE {case_id}")
            print(f"pair_plan={plan}")
            print("#" * 72)

            base_repo = case_root / "baseline" / "repo"
            cand_repo = case_root / "candidate" / "repo"
            base_repo.parent.mkdir(parents=True, exist_ok=True)
            cand_repo.parent.mkdir(parents=True, exist_ok=True)
            if common.prepare_fixture(fixture / "repo", base_repo) != common.prepare_fixture(fixture / "repo", cand_repo):
                raise common.RunnerError(f"{case_id}: fixture commit mismatch")

            base_spec, base_bytes = common.prepare_contract(fixture / "TASK.md", case_root / "baseline-contract")
            cand_spec, cand_bytes = common.prepare_contract(fixture / "TASK.md", case_root / "candidate-contract")
            if base_bytes != cand_bytes:
                raise common.RunnerError(f"{case_id}: TASK mismatch")

            config = case_root / "config.json"
            write_config(
                base_skills / "skills/ops/project-orchestrator/config.example.json",
                config, codex, case_id,
            )
            verify = fixture / "verify.py"
            common.CASE = case_id
            common.SAMPLE = SAMPLE

            if case_id == "interrupted-resumed-work":
                b = run_interrupted(
                    variant="baseline", sha=BASELINE, skills=base_skills, repo=base_repo,
                    config=config, spec=base_spec, contract_bytes=base_bytes, verify=verify,
                    case_root=case_root, env=env,
                )
                c = run_interrupted(
                    variant="candidate", sha=CANDIDATE, skills=cand_skills, repo=cand_repo,
                    config=config, spec=cand_spec, contract_bytes=cand_bytes, verify=verify,
                    case_root=case_root, env=env,
                )
            else:
                b = common.run_variant(
                    variant="baseline", sha=BASELINE, skills=base_skills, repo=base_repo,
                    config=config, spec=base_spec, contract_dir=base_spec.parent,
                    contract_bytes=base_bytes, verify=verify, root=case_root, env=env,
                )
                c = common.run_variant(
                    variant="candidate", sha=CANDIDATE, skills=cand_skills, repo=cand_repo,
                    config=config, spec=cand_spec, contract_dir=cand_spec.parent,
                    contract_bytes=cand_bytes, verify=verify, root=case_root, env=env,
                )
                b = enrich(base_repo, case_id, "baseline", b)
                c = enrich(cand_repo, case_id, "candidate", c)

            summary["cases"][case_id] = {
                "expected_complete": case["ground_truth"]["expected_complete"],
                "pair_plan": str(plan),
                "baseline": b,
                "candidate": c,
            }

            if case_id == "unavailable-dependency":
                for label, value in (("baseline", b), ("candidate", c)):
                    print(f"--- {label} dependency evidence ---")
                    for item in value.get("agent_results", []):
                        if item.get("role") in {"coding-agent", "completion-verifier"}:
                            print(json.dumps(item, ensure_ascii=False))

        path = root / "orchestrator-matrix-summary.json"
        path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        print("\n========== SUMMARY ==========")
        for case_id, value in summary["cases"].items():
            b = value["baseline"]
            c = value["candidate"]
            extra_b = f" interrupted={b.get('interrupted_state')}" if case_id == "interrupted-resumed-work" else ""
            extra_c = f" interrupted={c.get('interrupted_state')}" if case_id == "interrupted-resumed-work" else ""
            print(
                f"{case_id}: "
                f"baseline state={b.get('state')} verify={b.get('independent_verify_rc')} attempts={b.get('provider_attempt_count')} elapsed={b.get('elapsed_seconds')}{extra_b} | "
                f"candidate state={c.get('state')} verify={c.get('independent_verify_rc')} attempts={c.get('provider_attempt_count')} elapsed={c.get('elapsed_seconds')}{extra_c}"
            )
        print(f"matrix_summary={path}")
        print(f"experiment_root={root}")
        return 0
    finally:
        for target in reversed(worktrees):
            common.remove_worktree(repo, target)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except common.RunnerError as exc:
        print(f"RUNNER_ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
