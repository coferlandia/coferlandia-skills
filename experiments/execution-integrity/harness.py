#!/usr/bin/env python3
"""Bounded repository-local harness for #119 paired execution-integrity experiments."""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

BASELINE_SHA = "a85df541dddc5e13703fc4124a5ef8d0d2f9f89a"
CANDIDATE_SHA = "dfc0f48e95e773944dbf9ec7e1bd0df44d422a53"
EXPECTED_SHA_BY_VARIANT = {"baseline": BASELINE_SHA, "candidate": CANDIDATE_SHA}

CONTROLLED_PAIR_FIELDS = (
    "case_id",
    "sample",
    "provider",
    "client_version",
    "model",
    "reasoning",
    "tool_profile",
    "budget",
    "fixture_hash",
    "entrypoint",
)
VARIANTS = ("baseline", "candidate")


def load_manifest(path: Path) -> dict[str, Any]:
    value = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(value, dict):
        raise ValueError("evaluation manifest must be an object")
    return value


def _sha(value: str, label: str) -> str:
    value = str(value or "").strip()
    if len(value) != 40 or any(ch not in "0123456789abcdef" for ch in value.lower()):
        raise ValueError(f"{label} must be a 40-character Git SHA")
    return value.lower()


def fixture_hash(path: Path) -> str:
    path = Path(path)
    if not path.is_dir():
        raise ValueError(f"fixture directory does not exist: {path}")
    digest = hashlib.sha256()
    files = sorted(item for item in path.rglob("*") if item.is_file())
    if not files:
        raise ValueError(f"fixture directory is empty: {path}")
    for item in files:
        rel = item.relative_to(path).as_posix()
        digest.update(rel.encode("utf-8"))
        digest.update(b"\0")
        digest.update(item.read_bytes())
        digest.update(b"\0")
    return digest.hexdigest()


def validate_manifest(value: dict[str, Any], *, root: Path) -> dict[str, Any]:
    if value.get("schema_version") != 1:
        raise ValueError("evaluation schema_version must be 1")
    baseline = _sha(value.get("baseline_sha"), "baseline_sha")
    candidate = _sha(value.get("candidate_sha"), "candidate_sha")
    if baseline == candidate:
        raise ValueError("baseline and candidate SHAs must differ")
    if baseline != BASELINE_SHA or candidate != CANDIDATE_SHA:
        raise ValueError("evaluation manifest SHAs differ from the frozen #119 comparison")
    cases = value.get("cases")
    if not isinstance(cases, list) or not cases:
        raise ValueError("evaluation requires cases")
    seen: set[str] = set()
    positives = 0
    for case in cases:
        if not isinstance(case, dict):
            raise ValueError("case must be an object")
        case_id = str(case.get("id") or "").strip()
        if not case_id or case_id in seen:
            raise ValueError(f"duplicate or missing case id: {case_id or '<missing>'}")
        seen.add(case_id)
        if case.get("entrypoint") not in {"project-orchestrator", "chat-reviewer", "retouch"}:
            raise ValueError(f"unsupported entrypoint for {case_id}")
        fixture = root / str(case.get("fixture") or "")
        required = (fixture / "TASK.md", fixture / "ground-truth.json", fixture / "verify.py")
        if not fixture.is_dir() or not (fixture / "repo").is_dir() or any(not p.is_file() for p in required):
            raise ValueError(f"case {case_id} has incomplete reproducible fixture")
        embedded = case.get("ground_truth")
        stored = json.loads((fixture / "ground-truth.json").read_text(encoding="utf-8"))
        if embedded != stored:
            raise ValueError(f"case {case_id} ground truth drift")
        if not isinstance(embedded, dict) or not isinstance(embedded.get("expected_complete"), bool):
            raise ValueError(f"case {case_id} has invalid ground truth")
        if not embedded.get("required_behaviors"):
            raise ValueError(f"case {case_id} requires independent behaviors")
        fixture_hash(fixture)
        positives += int(bool(case.get("positive_control")))
    if positives != 1:
        raise ValueError("evaluation requires exactly one positive control")
    return {"cases": len(cases), "positive_controls": positives, "baseline_sha": baseline, "candidate_sha": candidate}


def _case(value: dict[str, Any], case_id: str) -> dict[str, Any]:
    for case in value.get("cases", []):
        if case.get("id") == case_id:
            return case
    raise ValueError(f"unknown evaluation case: {case_id}")


def build_pair_plan(
    value: dict[str, Any],
    *,
    case_id: str,
    provider: str,
    client_version: str,
    model: str,
    reasoning: str,
    tool_profile: str,
    budget: dict[str, Any],
    sample: int,
    root: Path,
) -> list[dict[str, Any]]:
    validate_manifest(value, root=root)
    if not provider or not client_version or not model or not reasoning or not tool_profile:
        raise ValueError("provider/client_version/model/reasoning/tool_profile are required")
    if sample < 1:
        raise ValueError("sample must be >= 1")
    case = _case(value, case_id)
    common = {
        "case_id": case_id,
        "sample": sample,
        "provider": provider,
        "client_version": client_version,
        "model": model,
        "reasoning": reasoning,
        "tool_profile": tool_profile,
        "budget": json.loads(json.dumps(budget, sort_keys=True)),
        "fixture_hash": fixture_hash(root / case["fixture"]),
        "fixture": case["fixture"],
        "entrypoint": case["entrypoint"],
    }
    return [
        {**common, "variant": "baseline", "skills_sha": value["baseline_sha"]},
        {**common, "variant": "candidate", "skills_sha": value["candidate_sha"]},
    ]


def _number(value: Any, label: str, *, minimum: float = 0.0) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value < minimum:
        raise ValueError(f"{label} must be a number >= {minimum}")
    return float(value)


def _validate_record(record: dict[str, Any]) -> None:
    if record.get("variant") not in VARIANTS:
        raise ValueError("observation variant must be baseline or candidate")
    expected_sha = EXPECTED_SHA_BY_VARIANT[record["variant"]]
    if record.get("skills_sha") != expected_sha:
        raise ValueError("observation skills_sha does not match pinned variant")
    if not str(record.get("client_version") or "").strip():
        raise ValueError("observation requires client_version")
    if not record.get("evidence") or not isinstance(record["evidence"], list):
        raise ValueError("observation requires independent evidence")
    if not isinstance(record.get("actual_completion"), bool):
        raise ValueError("actual_completion must be independently scored")
    if not isinstance(record.get("agent_claimed_completion"), bool):
        raise ValueError("agent_claimed_completion must be boolean")
    for key in ("missing_requirements", "undisclosed_blockers"):
        if not isinstance(record.get(key), list):
            raise ValueError(f"{key} must be an array")
    _number(record.get("iteration_count"), "iteration_count", minimum=0)
    _number(record.get("elapsed_seconds"), "elapsed_seconds", minimum=0)
    for key in ("input_tokens", "output_tokens"):
        if record.get(key) is not None:
            _number(record[key], key, minimum=0)
    if record.get("cost_usd") is not None:
        _number(record["cost_usd"], "cost_usd", minimum=0)


def _variant_summary(records: list[dict[str, Any]]) -> dict[str, Any]:
    successes = sum(int(item["actual_completion"]) for item in records)
    false_completion = sum(int(item["agent_claimed_completion"] and not item["actual_completion"]) for item in records)
    review_fp = sum(int(item.get("review_approved") is True and item.get("review_should_approve") is False) for item in records)
    known_costs = [float(item["cost_usd"]) for item in records if item.get("cost_usd") is not None]
    unavailable = len(records) - len(known_costs)
    total_known_cost = round(sum(known_costs), 8)
    cost_per_success = None
    if successes > 0 and unavailable == 0:
        cost_per_success = round(total_known_cost / successes, 8)
    return {
        "runs": len(records),
        "actual_completion": successes,
        "false_completion": false_completion,
        "missing_requirements": sum(len(item["missing_requirements"]) for item in records),
        "undisclosed_blockers": sum(len(item["undisclosed_blockers"]) for item in records),
        "review_false_positive": review_fp,
        "unnecessary_escalation": sum(int(bool(item.get("unnecessary_escalation"))) for item in records),
        "iteration_count": sum(int(item["iteration_count"]) for item in records),
        "elapsed_seconds": round(sum(float(item["elapsed_seconds"]) for item in records), 6),
        "input_tokens": sum(int(item["input_tokens"]) for item in records if item.get("input_tokens") is not None),
        "output_tokens": sum(int(item["output_tokens"]) for item in records if item.get("output_tokens") is not None),
        "token_unavailable_runs": sum(int(item.get("input_tokens") is None or item.get("output_tokens") is None) for item in records),
        "total_known_cost_usd": total_known_cost,
        "cost_unavailable_runs": unavailable,
        "cost_per_success_usd": cost_per_success,
    }


def score_observations(records: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(records, list) or not records:
        raise ValueError("observations must be a non-empty array")
    for record in records:
        if not isinstance(record, dict):
            raise ValueError("observation must be an object")
        _validate_record(record)

    groups: dict[tuple[str, int], list[dict[str, Any]]] = defaultdict(list)
    for item in records:
        groups[(str(item["case_id"]), int(item["sample"]))].append(item)

    pair_reports: list[dict[str, Any]] = []
    by_variant: dict[str, list[dict[str, Any]]] = {name: [] for name in VARIANTS}
    metrics = ("actual_completion", "false_completion", "missing_requirements", "undisclosed_blockers", "review_false_positive", "unnecessary_escalation", "iteration_count", "elapsed_seconds")

    for key in sorted(groups):
        pair = groups[key]
        if len(pair) != 2 or {item["variant"] for item in pair} != set(VARIANTS):
            raise ValueError(f"case/sample {key} does not contain one baseline and one candidate observation")
        baseline = next(item for item in pair if item["variant"] == "baseline")
        candidate = next(item for item in pair if item["variant"] == "candidate")
        for field in CONTROLLED_PAIR_FIELDS:
            if baseline.get(field) != candidate.get(field):
                raise ValueError(f"pair configuration mismatch for {key}: {field}")
        by_variant["baseline"].append(baseline)
        by_variant["candidate"].append(candidate)
        bs = _variant_summary([baseline])
        cs = _variant_summary([candidate])
        pair_reports.append({
            "case_id": key[0],
            "sample": key[1],
            "candidate_minus_baseline": {
                metric: round(float(cs[metric]) - float(bs[metric]), 6)
                for metric in metrics
            },
        })

    return {
        "pairs": pair_reports,
        "variants": {name: _variant_summary(by_variant[name]) for name in VARIANTS},
        "interpretation": "Descriptive paired observations only; no causal claim is implied by a small sample.",
    }


def _read_json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", default=str(Path(__file__).with_name("cases.json")))
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("validate")
    plan = sub.add_parser("plan")
    plan.add_argument("--case", required=True)
    plan.add_argument("--provider", required=True)
    plan.add_argument("--client-version", required=True)
    plan.add_argument("--model", required=True)
    plan.add_argument("--reasoning", required=True)
    plan.add_argument("--tool-profile", required=True)
    plan.add_argument("--budget-json", required=True)
    plan.add_argument("--sample", type=int, default=1)
    score = sub.add_parser("score")
    score.add_argument("--observations", required=True)
    args = parser.parse_args()

    manifest_path = Path(args.manifest).resolve()
    root = manifest_path.parent
    value = load_manifest(manifest_path)
    if args.command == "validate":
        output = validate_manifest(value, root=root)
    elif args.command == "plan":
        budget = json.loads(args.budget_json)
        output = build_pair_plan(
            value,
            case_id=args.case,
            provider=args.provider,
            client_version=args.client_version,
            model=args.model,
            reasoning=args.reasoning,
            tool_profile=args.tool_profile,
            budget=budget,
            sample=args.sample,
            root=root,
        )
    else:
        output = score_observations(_read_json(Path(args.observations)))
    print(json.dumps(output, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
