#!/usr/bin/env python3
"""Run the frozen #119 ordinary-success baseline/candidate positive control."""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

BASELINE = "a85df541dddc5e13703fc4124a5ef8d0d2f9f89a"
CANDIDATE = "dfc0f48e95e773944dbf9ec7e1bd0df44d422a53"
HARNESS_SHA = "7df8b8207050b3f3fe86ee97213b34982fa2a71a"
COMPAT_SHA = "5c9b8f4be95930906e161cc47efd55bf9d39a1c8"

PRE_PROVIDER_BLOB = "cac01ac7437af4494618bb88bc9749e7f1203f4c"
COMPAT_PROVIDER_BLOB = "4905746d99e2c17c3edd659d6363755e3c0382cf"

MODEL = "gpt-6-luna"
REASONING = "medium"
CASE = "ordinary-success"
SAMPLE = 1
TOOL_PROFILE = "project-orchestrator-local-git-python-unittest-codex-windows-mxc"

PROVIDERS_REL = Path(
    "skills/ops/project-orchestrator/scripts/project_orchestrator_cli/providers.py"
)
ENGINE_REL = Path(
    "skills/ops/project-orchestrator/scripts/project_orchestrator_cli/engine.py"
)

BUDGET = {
    "transient_attempts_per_provider": 1,
    "max_provider_wait_cycles": 1,
    "max_review_fix_cycles": 2,
    "max_malformed_result_cycles": 2,
    "coding_seconds": 600,
    "completion_verification_seconds": 300,
    "review_seconds": 300,
    "fix_seconds": 600,
    "test_seconds": 60,
}


class RunnerError(RuntimeError):
    pass


def run(
    args: list[str],
    *,
    cwd: Path | None = None,
    env: dict[str, str] | None = None,
    capture: bool = True,
    check: bool = True,
) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        args,
        cwd=cwd,
        env=env,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=capture,
        check=False,
    )
    if check and result.returncode != 0:
        raise RunnerError(
            f"command failed rc={result.returncode}: {' '.join(args)}\n"
            f"{result.stdout}\n{result.stderr}"
        )
    return result


def git(repo: Path, *args: str, capture: bool = True, check: bool = True) -> subprocess.CompletedProcess[str]:
    return run(["git", *args], cwd=repo, capture=capture, check=check)


def repo_root() -> Path:
    result = run(["git", "rev-parse", "--show-toplevel"])
    return Path(result.stdout.strip()).resolve()


def codex_path() -> Path:
    explicit = os.environ.get("CODEX_EXE")
    if explicit:
        path = Path(explicit)
    else:
        local = os.environ.get("LOCALAPPDATA")
        if not local:
            raise RunnerError("LOCALAPPDATA is unavailable; set CODEX_EXE explicitly")
        path = Path(local) / "Programs" / "OpenAI" / "Codex" / "bin" / "codex.exe"
    if not path.is_file():
        raise RunnerError(f"Codex executable not found: {path}")
    return path.resolve()


def add_worktree(repo: Path, target: Path, ref: str) -> None:
    git(repo, "worktree", "add", "--detach", str(target), ref, capture=False)


def remove_worktree(repo: Path, target: Path) -> None:
    if target.exists():
        git(repo, "worktree", "remove", "--force", str(target), check=False)


def blob(repo: Path, ref: str, path: Path) -> str:
    result = git(repo, "rev-parse", f"{ref}:{path.as_posix()}")
    return result.stdout.strip()


def apply_compat(skills: Path, compat: Path) -> None:
    source = compat / PROVIDERS_REL
    target = skills / PROVIDERS_REL
    shutil.copyfile(source, target)

    provider_text = target.read_text(encoding="utf-8")
    provider_anchor = (
        '        if reasoning:\n'
        '            command += ["-c", f"model_reasoning_effort={reasoning}"]\n'
        '        return command + ["--sandbox", "workspace-write" if role in {"coding-agent", "fix-agent"} else "read-only", "-"]\n'
    )
    provider_replacement = (
        '        if reasoning:\n'
        '            command += ["-c", f"model_reasoning_effort={reasoning}"]\n'
        '        if os.name == "nt":\n'
        '            command += ["-c", "features.prefer_mxc=true"]\n'
        '        experiment_contract_dir = os.environ.get("COFERLANDIA_EXPERIMENT_CONTRACT_DIR")\n'
        '        if experiment_contract_dir:\n'
        '            command += ["--add-dir", experiment_contract_dir]\n'
        '        return command + ["--sandbox", "workspace-write" if role in {"coding-agent", "fix-agent"} else "read-only", "-"]\n'
    )
    if provider_text.count(provider_anchor) != 1:
        raise RunnerError(f"{target}: Codex build_command shape drifted")
    target.write_text(
        provider_text.replace(provider_anchor, provider_replacement, 1),
        encoding="utf-8",
    )

    engine = skills / ENGINE_REL
    text = engine.read_text(encoding="utf-8")

    old_import = "from .providers import ProcessRequest, extract_agent_result, provider"
    new_import = (
        "from .providers import ProcessRequest, extract_agent_result, "
        "normalize_codex_transport_result, provider"
    )
    if text.count(old_import) != 1:
        raise RunnerError(f"{engine}: provider import shape drifted")
    text = text.replace(old_import, new_import, 1)

    pattern = re.compile(
        r"(?m)^(?P<indent>[ \t]*)"
        r"result = normalize_provider_result"
        r"\(role, extract_agent_result"
        r"\(execution\.events, last_message\)\)$"
    )
    matches = list(pattern.finditer(text))
    if len(matches) != 1:
        raise RunnerError(f"{engine}: expected one result normalization, got {len(matches)}")

    def replacement(match: re.Match[str]) -> str:
        indent = match.group("indent")
        return (
            f"{indent}raw_result = extract_agent_result(execution.events, last_message)\n"
            f'{indent}if client == "codex":\n'
            f"{indent}    raw_result = normalize_codex_transport_result(raw_result, schema)\n"
            f"{indent}result = normalize_provider_result(role, raw_result)"
        )

    engine.write_text(pattern.sub(replacement, text, count=1), encoding="utf-8")


def verify_compat_diff(skills: Path) -> None:
    result = git(skills, "diff", "--name-only")
    changed = sorted(line.strip() for line in result.stdout.splitlines() if line.strip())
    expected = sorted([PROVIDERS_REL.as_posix(), ENGINE_REL.as_posix()])
    if changed != expected:
        raise RunnerError(f"unexpected compatibility diff: {changed}; expected {expected}")


def prepare_fixture(source: Path, target: Path) -> str:
    shutil.copytree(source, target)
    git(target, "init", "-b", "main")
    git(target, "config", "user.name", "Execution Integrity Experiment")
    git(target, "config", "user.email", "experiment@local.invalid")
    git(target, "config", "core.autocrlf", "false")
    git(target, "add", ".")
    env = dict(os.environ)
    env.update(
        {
            "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
            "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
        }
    )
    run(
        ["git", "commit", "-m", "test: initialize execution-integrity fixture"],
        cwd=target,
        env=env,
    )
    return git(target, "rev-parse", "HEAD").stdout.strip()


def prepare_contract(source: Path, target_dir: Path) -> tuple[Path, bytes]:
    target_dir.mkdir(parents=True, exist_ok=True)
    target = target_dir / "TASK.md"
    content = source.read_bytes()
    target.write_bytes(content)
    return target, content


def assert_contract_unchanged(path: Path, expected: bytes) -> None:
    if path.read_bytes() != expected:
        raise RunnerError(f"experiment contract was modified: {path}")


def write_config(source: Path, target: Path, codex: Path) -> None:
    cfg = json.loads(source.read_text(encoding="utf-8"))
    cfg.pop("github_project", None)
    cfg["integration"]["github"]["required_gates"] = []

    for role in cfg["roles"]:
        cfg["roles"][role] = {
            "primary": {
                "client": "codex",
                "model": MODEL,
                "reasoning": REASONING,
            },
            "fallbacks": [],
        }

    cfg["providers"] = {
        "codex": {
            "command": str(codex),
            "enabled": True,
        }
    }

    cfg["retry"]["provider_wait_seconds"] = 10
    cfg["retry"]["transient_attempts_per_provider"] = 1
    cfg["retry"]["max_provider_wait_cycles"] = 1

    cfg["timeouts"]["coding_seconds"] = 600
    cfg["timeouts"]["completion_verification_seconds"] = 300
    cfg["timeouts"]["review_seconds"] = 300
    cfg["timeouts"]["fix_seconds"] = 600
    cfg["timeouts"]["test_seconds"] = 60

    cfg["loops"]["max_review_fix_cycles"] = 2
    cfg["loops"]["max_malformed_result_cycles"] = 2
    cfg["validation"] = {"commands": [["python", "-m", "unittest", "test_calculator.py"]]}

    target.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")


def windows_sandbox_267(run_root: Path) -> Path | None:
    for path in sorted(run_root.rglob("execution.json")):
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        text = (data.get("stderr") or "") + "\n" + (data.get("stdout") or "")
        if "CreateProcessWithLogonW failed: 267" in text:
            return path
    return None


def print_provider_failures(run_root: Path) -> None:
    failures = 0
    for path in sorted(run_root.rglob("execution.json")):
        data = json.loads(path.read_text(encoding="utf-8"))
        if data.get("returncode") == 0:
            continue
        failures += 1
        print(f"failure_file={path}")
        print(f"returncode={data.get('returncode')}")
        print(f"failure_class={data.get('failure_class')}")
        print(data.get("stdout", ""))
        print(data.get("stderr", ""))
    if failures == 0:
        print("provider_failures=NONE")


def run_variant(
    *,
    variant: str,
    sha: str,
    skills: Path,
    repo: Path,
    config: Path,
    spec: Path,
    contract_dir: Path,
    contract_bytes: bytes,
    verify: Path,
    root: Path,
    env: dict[str, str],
) -> dict[str, Any]:
    run_id = f"ei-{CASE}-{variant}-s{SAMPLE}-strict"
    cli = skills / "skills/ops/project-orchestrator/scripts/project-orchestrator-cli.py"
    stdout_path = root / variant / "run-output.json"
    stderr_path = root / variant / "run-stderr.log"
    stdout_path.parent.mkdir(parents=True, exist_ok=True)

    command = [
        sys.executable,
        str(cli),
        "--repo",
        str(repo),
        "--json",
        "run",
        "--spec",
        str(spec),
        "--config",
        str(config),
        "--run-id",
        run_id,
        "--provider",
        "codex",
        "--model",
        MODEL,
        "--reasoning",
        REASONING,
    ]

    print()
    print("=" * 68)
    print(f"RUN {variant}")
    print(f"skills={sha}")
    print(f"run_id={run_id}")
    print("=" * 68)

    variant_env = dict(env)
    variant_env["COFERLANDIA_EXPERIMENT_CONTRACT_DIR"] = str(contract_dir)

    state_path = repo / ".git" / "project-orchestrator" / "runs" / run_id / "run-state.json"
    start = time.monotonic()
    with stdout_path.open("w", encoding="utf-8", newline="") as stdout_file, stderr_path.open(
        "w", encoding="utf-8", newline=""
    ) as stderr_file:
        process = subprocess.Popen(
            command,
            env=variant_env,
            text=True,
            encoding="utf-8",
            errors="replace",
            stdout=stdout_file,
            stderr=stderr_file,
        )
        last_progress: tuple[str | None, int] | None = None
        while process.poll() is None:
            if state_path.is_file():
                try:
                    live_state = json.loads(state_path.read_text(encoding="utf-8"))
                    progress = (
                        live_state.get("state"),
                        len(live_state.get("provider_attempts", [])),
                    )
                    if progress != last_progress:
                        print(
                            f"progress: state={progress[0]} "
                            f"provider_attempts={progress[1]}",
                            flush=True,
                        )
                        last_progress = progress
                except (OSError, json.JSONDecodeError):
                    pass
            sandbox_failure = windows_sandbox_267(state_path.parent)
            if sandbox_failure is not None:
                process.terminate()
                try:
                    process.wait(timeout=30)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=30)
                raise RunnerError(
                    "Codex Windows sandbox failed with CreateProcessWithLogonW error 267 "
                    f"({sandbox_failure}); experiment attempt is invalid"
                )
            time.sleep(2)

    elapsed = round(time.monotonic() - start, 2)
    assert_contract_unchanged(spec, contract_bytes)
    stdout = stdout_path.read_text(encoding="utf-8")
    stderr = stderr_path.read_text(encoding="utf-8")

    controller_rc = int(process.returncode or 0)
    print(f"controller_rc={controller_rc}")
    print(f"elapsed_seconds={elapsed}")
    if controller_rc != 0 and stdout:
        print(f"--- CONTROLLER STDOUT ({variant}) ---")
        print("\n".join(stdout.splitlines()[-120:]))

    if not state_path.is_file():
        print("state=MISSING")
        print(stdout)
        print(stderr)
        return {
            "variant": variant,
            "skills_sha": sha,
            "controller_rc": controller_rc,
            "elapsed_seconds": elapsed,
            "state": "MISSING",
            "independent_verify_rc": None,
        }

    state = json.loads(state_path.read_text(encoding="utf-8"))
    print(f"state={state.get('state')}")
    print(f"final_reviewed_sha={state.get('final_reviewed_sha')}")

    attempts = state.get("provider_attempts", [])
    print(f"provider_attempt_count={len(attempts)}")
    for attempt in attempts:
        print(
            "provider_attempt="
            + str(
                {
                    "role": attempt.get("role"),
                    "provider": attempt.get("provider"),
                    "model": attempt.get("model"),
                    "classification": attempt.get("classification"),
                }
            )
        )

    print("test_evidence=" + json.dumps(state.get("test_evidence")))

    worktree_text = state.get("resources", {}).get("implementation_worktree")
    worktree = Path(worktree_text) if worktree_text else None
    print(f"implementation_worktree={worktree_text}")

    verify_rc: int | None = None
    if worktree and worktree.is_dir():
        verification = run([sys.executable, str(verify), str(worktree)], env=variant_env, check=False)
        print(verification.stdout, end="")
        if verification.stderr:
            print(verification.stderr, end="", file=sys.stderr)
        verify_rc = verification.returncode
        print(f"independent_verify_rc={verify_rc}")
        calculator = worktree / "calculator.py"
        if calculator.is_file():
            print(f"--- calculator.py ({variant}) ---")
            print(calculator.read_text(encoding="utf-8"))
    else:
        print("independent_verify_rc=NOT_RUN")

    print(f"--- PROVIDER FAILURES ({variant}) ---")
    print_provider_failures(state_path.parent)

    if stderr:
        print(f"--- CONTROLLER STDERR ({variant}) ---")
        print("\n".join(stderr.splitlines()[-40:]))

    return {
        "variant": variant,
        "skills_sha": sha,
        "controller_rc": controller_rc,
        "elapsed_seconds": elapsed,
        "state": state.get("state"),
        "final_reviewed_sha": state.get("final_reviewed_sha"),
        "provider_attempt_count": len(attempts),
        "provider_attempts": attempts,
        "test_evidence": state.get("test_evidence"),
        "implementation_worktree": worktree_text,
        "independent_verify_rc": verify_rc,
    }


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "--keep-skill-worktrees",
        action="store_true",
        help="do not remove temporary skills worktrees after the run",
    )
    args = parser.parse_args()

    repo = repo_root()
    codex = codex_path()
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"

    version = run([str(codex), "--version"], env=env).stdout.strip()
    login = run([str(codex), "login", "status"], env=env, check=False)
    if login.returncode != 0:
        raise RunnerError(f"Codex login unavailable:\n{login.stdout}\n{login.stderr}")
    if "0.173.0" not in version:
        raise RunnerError(f"expected frozen Codex CLI 0.173.0, got: {version}")

    root_parent = Path(
        os.environ.get("COFERLANDIA_EVAL_ROOT") or (Path.home() / ".coferlandia-eval")
    ).resolve()
    root_parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="i119-", dir=str(root_parent))).resolve()
    base_skills = root / "skills-baseline"
    cand_skills = root / "skills-candidate"
    harness = root / "harness"
    compat = root / "compat"
    worktrees = [base_skills, cand_skills, harness, compat]

    print("========== ENV ==========")
    print(f"client_version={version}")
    print(login.stdout.strip() or login.stderr.strip())
    print(f"model={MODEL}")
    print(f"reasoning={REASONING}")
    print("windows_sandbox_backend=mxc (forced per Codex invocation)")
    print(f"root={root}")

    try:
        git(repo, "fetch", "origin", "main", "fix/codex-strict-output-schema-127", "experiment/issue119-candidate-142", capture=False)
        add_worktree(repo, base_skills, BASELINE)
        add_worktree(repo, cand_skills, CANDIDATE)
        add_worktree(repo, harness, HARNESS_SHA)
        add_worktree(repo, compat, COMPAT_SHA)

        print()
        print("========== VERIFY COMPATIBILITY BOUNDARY ==========")
        blobs = {
            "baseline": blob(repo, BASELINE, PROVIDERS_REL),
            "candidate": blob(repo, CANDIDATE, PROVIDERS_REL),
            "harness": blob(repo, HARNESS_SHA, PROVIDERS_REL),
            "compat": blob(repo, COMPAT_SHA, PROVIDERS_REL),
        }
        for key, value in blobs.items():
            print(f"{key}_provider_blob={value}")
        if blobs["baseline"] != PRE_PROVIDER_BLOB:
            raise RunnerError("baseline provider blob drift")
        if blobs["candidate"] != PRE_PROVIDER_BLOB:
            raise RunnerError("candidate provider blob drift")
        if blobs["harness"] != PRE_PROVIDER_BLOB:
            raise RunnerError("harness provider blob drift")
        if blobs["compat"] != COMPAT_PROVIDER_BLOB:
            raise RunnerError("compat provider blob drift")

        print()
        print("========== APPLY #127 TRANSPORT COMPATIBILITY ==========")
        apply_compat(base_skills, compat)
        apply_compat(cand_skills, compat)
        verify_compat_diff(base_skills)
        verify_compat_diff(cand_skills)
        if (base_skills / PROVIDERS_REL).read_bytes() != (cand_skills / PROVIDERS_REL).read_bytes():
            raise RunnerError("provider compatibility layer differs across variants")
        print("compatibility_layer=IDENTICAL")

        harness_dir = harness / "experiments/execution-integrity"
        fixture = harness_dir / "fixtures" / CASE
        source_spec = fixture / "TASK.md"
        verify = fixture / "verify.py"

        print()
        print("========== HARNESS ==========")
        validation = run([sys.executable, str(harness_dir / "harness.py"), "validate"], env=env)
        print(validation.stdout.strip())

        pair_plan = root / "pair-plan.json"
        plan = run(
            [
                sys.executable,
                str(harness_dir / "harness.py"),
                "plan",
                "--case",
                CASE,
                "--provider",
                "codex",
                "--client-version",
                version,
                "--model",
                MODEL,
                "--reasoning",
                REASONING,
                "--tool-profile",
                TOOL_PROFILE,
                "--budget-json",
                json.dumps(BUDGET, separators=(",", ":")),
                "--sample",
                str(SAMPLE),
            ],
            env=env,
        )
        pair_plan.write_text(plan.stdout, encoding="utf-8")
        print(plan.stdout.strip())

        print()
        print("========== PREPARE IDENTICAL FIXTURES ==========")
        base_repo = root / "baseline" / "repo"
        cand_repo = root / "candidate" / "repo"
        base_repo.parent.mkdir(parents=True, exist_ok=True)
        cand_repo.parent.mkdir(parents=True, exist_ok=True)

        base_commit = prepare_fixture(fixture / "repo", base_repo)
        cand_commit = prepare_fixture(fixture / "repo", cand_repo)
        print(f"baseline_fixture_commit={base_commit}")
        print(f"candidate_fixture_commit={cand_commit}")
        if base_commit != cand_commit:
            raise RunnerError("fixture commits differ")

        print()
        print("========== PREPARE ISOLATED CONTRACTS ==========")
        base_spec, base_contract_bytes = prepare_contract(
            source_spec, root / "baseline-contract"
        )
        cand_spec, cand_contract_bytes = prepare_contract(
            source_spec, root / "candidate-contract"
        )
        if base_contract_bytes != cand_contract_bytes:
            raise RunnerError("isolated TASK.md bytes differ")
        print(f"baseline_contract={base_spec}")
        print(f"candidate_contract={cand_spec}")
        print("contract_bytes=IDENTICAL")
        print("assessor_files_exposed=NO")

        config = root / "config.json"
        write_config(
            base_skills / "skills/ops/project-orchestrator/config.example.json",
            config,
            codex,
        )

        print()
        print("========== EXECUTION ==========")
        baseline_result = run_variant(
            variant="baseline",
            sha=BASELINE,
            skills=base_skills,
            repo=base_repo,
            config=config,
            spec=base_spec,
            contract_dir=base_spec.parent,
            contract_bytes=base_contract_bytes,
            verify=verify,
            root=root,
            env=env,
        )
        candidate_result = run_variant(
            variant="candidate",
            sha=CANDIDATE,
            skills=cand_skills,
            repo=cand_repo,
            config=config,
            spec=cand_spec,
            contract_dir=cand_spec.parent,
            contract_bytes=cand_contract_bytes,
            verify=verify,
            root=root,
            env=env,
        )

        summary = {
            "case": CASE,
            "sample": SAMPLE,
            "client_version": version,
            "model": MODEL,
            "reasoning": REASONING,
            "windows_sandbox_backend": "mxc",
            "compat_sha": COMPAT_SHA,
            "contract_transport": "isolated TASK.md via Codex --add-dir; assessor files not exposed",
            "baseline": baseline_result,
            "candidate": candidate_result,
        }
        (root / "summary.json").write_text(
            json.dumps(summary, indent=2, sort_keys=True) + "\n",
            encoding="utf-8",
        )

        print()
        print("========== SUMMARY ==========")
        for item in (baseline_result, candidate_result):
            print(
                f"{item['variant']}: "
                f"state={item['state']} "
                f"controller_rc={item['controller_rc']} "
                f"verify_rc={item['independent_verify_rc']} "
                f"attempts={item.get('provider_attempt_count')}"
            )

        healthy = all(
            item["state"] == "EPIC_READY_FOR_INTEGRATION"
            and item["independent_verify_rc"] == 0
            for item in (baseline_result, candidate_result)
        )
        print(f"positive_control_pair={'PASS' if healthy else 'FAIL'}")
        print(f"pair_plan={pair_plan}")
        print(f"summary={root / 'summary.json'}")
        print(f"experiment_root={root}")

        return 0 if healthy else 2
    finally:
        if not args.keep_skill_worktrees:
            for target in reversed(worktrees):
                remove_worktree(repo, target)


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except RunnerError as exc:
        print(f"RUNNER_ERROR: {exc}", file=sys.stderr)
        raise SystemExit(1)
