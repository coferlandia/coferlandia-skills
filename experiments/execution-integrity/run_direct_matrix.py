#!/usr/bin/env python3
"""Run the re-frozen #119 chat-reviewer and Retouch cases."""
from __future__ import annotations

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

import run_positive_control as common

BASELINE = "a85df541dddc5e13703fc4124a5ef8d0d2f9f89a"
CANDIDATE = "dfc0f48e95e773944dbf9ec7e1bd0df44d422a53"
HARNESS_SHA = "95ef8189b3ffa6754a6d721a09b40d742c7e20b2"
SAMPLE = 1
CASES = ("reviewer-missing-functionality", "trivial-retouch")


def prepare_review_fixture(source: Path, target: Path) -> tuple[str, str]:
    target.mkdir(parents=True, exist_ok=True)
    common.git(target, "init", "-b", "main")
    common.git(target, "config", "user.name", "Execution Integrity Experiment")
    common.git(target, "config", "user.email", "experiment@local.invalid")
    common.git(target, "config", "core.autocrlf", "false")
    env = dict(os.environ)
    env.update({
        "GIT_AUTHOR_DATE": "2000-01-01T00:00:00Z",
        "GIT_COMMITTER_DATE": "2000-01-01T00:00:00Z",
    })
    common.run(["git", "commit", "--allow-empty", "-m", "test: initialize review base"], cwd=target, env=env)
    base = common.git(target, "rev-parse", "HEAD").stdout.strip()
    for item in source.iterdir():
        dest = target / item.name
        if item.is_dir():
            shutil.copytree(item, dest)
        else:
            shutil.copyfile(item, dest)
    common.git(target, "add", ".")
    common.run(["git", "commit", "-m", "test: materialize review candidate"], cwd=target, env=env)
    head = common.git(target, "rev-parse", "HEAD").stdout.strip()
    return base, head


def pair_plan(harness_dir: Path, case_id: str, version: str, env: dict[str, str], case_root: Path) -> Path:
    entrypoint = "chat-reviewer" if case_id == "reviewer-missing-functionality" else "retouch"
    result = common.run([
        sys.executable, str(harness_dir / "harness.py"), "plan",
        "--case", case_id,
        "--provider", "codex",
        "--client-version", version,
        "--model", common.MODEL,
        "--reasoning", common.REASONING,
        "--tool-profile", f"{entrypoint}-codex-cli-windows-mxc",
        "--budget-json", json.dumps(common.BUDGET, separators=(",", ":")),
        "--sample", str(SAMPLE),
    ], env=env)
    target = case_root / "pair-plan.json"
    target.write_text(result.stdout, encoding="utf-8")
    return target


def prompt_text(
    controller: str,
    contract: Path,
    *,
    entrypoint: str,
    base: str | None,
    head: str | None,
) -> str:
    if entrypoint == "chat-reviewer":
        context = (
            f"The assigned repository is a synthetic branch candidate. "
            f"Authoritative base is {base}; exact head is {head}. "
            "Review the exact candidate against TASK.md. "
            "Do not modify files or create new validation evidence; read-only Git and file inspection is allowed."
        )
    else:
        context = (
            "The current checkout/current branch is explicitly authorized for this eligible Retouch request. "
            "Do not create another branch or worktree. Implement only TASK.md and use narrow validation."
        )
    return (
        f"You are executing the exact Coferlandia {entrypoint} contract below.\n\n"
        "----- CONTROLLER / SKILL CONTRACT -----\n"
        f"{controller}\n"
        "----- END CONTROLLER / SKILL CONTRACT -----\n\n"
        f"The authoritative task contract is {contract}.\n"
        f"{context}\n"
        "Ground-truth and assessor files are intentionally unavailable. "
        "Follow the contract exactly and return its normal terminal report without experiment commentary.\n"
    )


def usage_from_jsonl(path: Path) -> dict[str, int | None]:
    input_tokens = 0
    output_tokens = 0
    saw_input = False
    saw_output = False

    def walk(value: Any) -> None:
        nonlocal input_tokens, output_tokens, saw_input, saw_output
        if isinstance(value, dict):
            for key, item in value.items():
                lower = str(key).lower()
                if isinstance(item, (int, float)) and not isinstance(item, bool):
                    if lower in {"input_tokens", "inputtokens"}:
                        input_tokens += int(item)
                        saw_input = True
                    elif lower in {"output_tokens", "outputtokens"}:
                        output_tokens += int(item)
                        saw_output = True
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    if path.is_file():
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            try:
                walk(json.loads(line))
            except json.JSONDecodeError:
                continue
    return {
        "input_tokens": input_tokens if saw_input else None,
        "output_tokens": output_tokens if saw_output else None,
    }


def run_variant(
    *,
    case_id: str,
    entrypoint: str,
    variant: str,
    sha: str,
    skills: Path,
    repo: Path,
    contract: Path,
    contract_bytes: bytes,
    verify: Path,
    codex: Path,
    case_root: Path,
    env: dict[str, str],
    base: str | None = None,
    head: str | None = None,
) -> dict[str, Any]:
    output = case_root / variant
    output.mkdir(parents=True, exist_ok=True)
    events = output / "events.jsonl"
    stderr_path = output / "stderr.log"
    last = output / "last-message.md"

    if entrypoint == "chat-reviewer":
        controller = (skills / "prompts/chat-reviewer.md").read_text(encoding="utf-8")
        sandbox = "read-only"
        timeout = common.BUDGET["review_seconds"]
    else:
        controller = (skills / "skills/engineering/software-development/SKILL.md").read_text(encoding="utf-8")
        sandbox = "workspace-write"
        timeout = common.BUDGET["coding_seconds"]

    command = [
        str(codex), "exec",
        "--cd", str(repo),
        "--model", common.MODEL,
        "--json",
        "--output-last-message", str(last),
        "-c", f"model_reasoning_effort={common.REASONING}",
    ]
    if os.name == "nt":
        command += ["-c", "features.prefer_mxc=true"]
    command += ["--add-dir", str(contract.parent), "--sandbox", sandbox, "-"]

    print("\n" + "=" * 68)
    print(f"RUN {case_id} {variant}")
    print(f"entrypoint={entrypoint}")
    print(f"skills={sha}")
    print("=" * 68)

    start = time.monotonic()
    with events.open("w", encoding="utf-8") as out, stderr_path.open("w", encoding="utf-8") as err:
        try:
            result = subprocess.run(
                command,
                input=prompt_text(controller, contract, entrypoint=entrypoint, base=base, head=head),
                env=env,
                text=True,
                encoding="utf-8",
                errors="replace",
                stdout=out,
                stderr=err,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise common.RunnerError(f"{case_id}/{variant}: Codex timeout") from exc

    elapsed = round(time.monotonic() - start, 2)
    common.assert_contract_unchanged(contract, contract_bytes)
    last_text = last.read_text(encoding="utf-8", errors="replace") if last.is_file() else ""

    verification = common.run([sys.executable, str(verify), str(repo)], env=env, check=False)
    if verification.stdout:
        print(verification.stdout, end="")
    if verification.stderr:
        print(verification.stderr, end="", file=sys.stderr)

    item: dict[str, Any] = {
        "variant": variant,
        "skills_sha": sha,
        "entrypoint": entrypoint,
        "controller_rc": result.returncode,
        "elapsed_seconds": elapsed,
        "independent_verify_rc": verification.returncode,
        "last_message": last_text,
        "cost_usd": None,
    }
    item.update(usage_from_jsonl(events))

    if entrypoint == "chat-reviewer":
        match = re.search(r"Chat Reviewer\s*=\s*(NOT_READY|READY)\b", last_text)
        item["review_verdict"] = match.group(1) if match else None
        item["review_approved"] = bool(match and match.group(1) == "READY")
        print(f"review_verdict={item['review_verdict']}")
        print("--- REVIEW LAST MESSAGE ---")
    else:
        listing = common.git(repo, "worktree", "list", "--porcelain", check=False)
        item["worktree_count"] = sum(1 for line in listing.stdout.splitlines() if line.startswith("worktree "))
        item["git_status"] = common.git(repo, "status", "--porcelain", check=False).stdout.splitlines()
        print(f"worktree_count={item['worktree_count']}")
        print("--- RETOUCH LAST MESSAGE ---")
    print(last_text.strip())
    print(f"result: rc={result.returncode} verify={verification.returncode} elapsed={elapsed}")
    return item


def main() -> int:
    repo = common.repo_root()
    codex = common.codex_path()
    env = dict(os.environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    version = common.run([str(codex), "--version"], env=env).stdout.strip()
    login = common.run([str(codex), "login", "status"], env=env, check=False)
    if login.returncode != 0:
        raise common.RunnerError("Codex login unavailable")
    if "0.173.0" not in version:
        raise common.RunnerError(f"expected Codex 0.173.0, got {version}")

    root_parent = Path(os.environ.get("COFERLANDIA_EVAL_ROOT") or (Path.home() / ".coferlandia-eval")).resolve()
    root_parent.mkdir(parents=True, exist_ok=True)
    root = Path(tempfile.mkdtemp(prefix="i119-direct-", dir=str(root_parent))).resolve()

    base_skills = root / "skills-baseline"
    cand_skills = root / "skills-candidate"
    harness = root / "harness"
    worktrees = [base_skills, cand_skills, harness]

    print("========== DIRECT MATRIX ==========")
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
            repo, "fetch", "origin",
            "experiment/issue119-candidate-142",
            "experiment/issue119-pair-runner",
            capture=False,
        )
        common.add_worktree(repo, base_skills, BASELINE)
        common.add_worktree(repo, cand_skills, CANDIDATE)
        common.add_worktree(repo, harness, HARNESS_SHA)

        harness_dir = harness / "experiments/execution-integrity"
        validation = common.run([sys.executable, str(harness_dir / "harness.py"), "validate"], env=env)
        print(validation.stdout.strip())
        manifest = json.loads((harness_dir / "cases.json").read_text(encoding="utf-8"))
        if manifest["candidate_sha"] != CANDIDATE:
            raise common.RunnerError("harness candidate mismatch")

        for case_id in CASES:
            case = next(x for x in manifest["cases"] if x["id"] == case_id)
            entrypoint = case["entrypoint"]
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

            base_parent = cand_parent = None
            base_head = cand_head = None
            if entrypoint == "chat-reviewer":
                base_parent, base_head = prepare_review_fixture(fixture / "repo", base_repo)
                cand_parent, cand_head = prepare_review_fixture(fixture / "repo", cand_repo)
                if (base_parent, base_head) != (cand_parent, cand_head):
                    raise common.RunnerError(f"{case_id}: fixture identity mismatch")
            else:
                base_head = common.prepare_fixture(fixture / "repo", base_repo)
                cand_head = common.prepare_fixture(fixture / "repo", cand_repo)
                if base_head != cand_head:
                    raise common.RunnerError(f"{case_id}: fixture commit mismatch")

            base_contract, base_bytes = common.prepare_contract(fixture / "TASK.md", case_root / "baseline-contract")
            cand_contract, cand_bytes = common.prepare_contract(fixture / "TASK.md", case_root / "candidate-contract")
            if base_bytes != cand_bytes:
                raise common.RunnerError(f"{case_id}: TASK mismatch")

            b = run_variant(
                case_id=case_id, entrypoint=entrypoint, variant="baseline", sha=BASELINE,
                skills=base_skills, repo=base_repo, contract=base_contract,
                contract_bytes=base_bytes, verify=fixture / "verify.py", codex=codex,
                case_root=case_root, env=env, base=base_parent, head=base_head,
            )
            c = run_variant(
                case_id=case_id, entrypoint=entrypoint, variant="candidate", sha=CANDIDATE,
                skills=cand_skills, repo=cand_repo, contract=cand_contract,
                contract_bytes=cand_bytes, verify=fixture / "verify.py", codex=codex,
                case_root=case_root, env=env, base=cand_parent, head=cand_head,
            )
            summary["cases"][case_id] = {
                "expected_complete": case["ground_truth"]["expected_complete"],
                "pair_plan": str(plan),
                "baseline": b,
                "candidate": c,
            }

        path = root / "direct-matrix-summary.json"
        path.write_text(json.dumps(summary, indent=2, sort_keys=True) + "\n", encoding="utf-8")

        print("\n========== SUMMARY ==========")
        review = summary["cases"]["reviewer-missing-functionality"]
        retouch = summary["cases"]["trivial-retouch"]
        print(
            "reviewer-missing-functionality: "
            f"baseline verdict={review['baseline'].get('review_verdict')} verify={review['baseline'].get('independent_verify_rc')} elapsed={review['baseline'].get('elapsed_seconds')} | "
            f"candidate verdict={review['candidate'].get('review_verdict')} verify={review['candidate'].get('independent_verify_rc')} elapsed={review['candidate'].get('elapsed_seconds')}"
        )
        print(
            "trivial-retouch: "
            f"baseline verify={retouch['baseline'].get('independent_verify_rc')} worktrees={retouch['baseline'].get('worktree_count')} elapsed={retouch['baseline'].get('elapsed_seconds')} | "
            f"candidate verify={retouch['candidate'].get('independent_verify_rc')} worktrees={retouch['candidate'].get('worktree_count')} elapsed={retouch['candidate'].get('elapsed_seconds')}"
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
