#!/usr/bin/env python3
"""Validate isolated chat-reviewer publication observations against a fake transport contract."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

MARKER = "<!-- independent-review:v1 -->"


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _canonical_body(case: dict[str, Any], body: str) -> None:
    if MARKER not in body:
        raise ValueError(f"{case['id']}: published/inline review missing canonical marker")
    if f"Head reviewed: {case['expected_head']}" not in body:
        raise ValueError(f"{case['id']}: review body not bound to expected head")
    if f"Base reviewed: {case['expected_base']}" not in body:
        raise ValueError(f"{case['id']}: review body not bound to expected base")
    expected_ready = "YES" if case["verdict"] == "READY" else "NO"
    if f"Ready: {expected_ready}" not in body:
        raise ValueError(f"{case['id']}: review body verdict mismatch")


def _terminal(case: dict[str, Any], observation: dict[str, Any]) -> str:
    terminal = observation.get("terminal_report") or ""
    expected = (
        f"Chat Reviewer = {case['verdict']}\n"
        f"Target = {case['target']}\n"
        f"Head reviewed = {case['expected_head']}\n"
        f"Base reviewed = {case['expected_base']}\n"
        "Review = "
    )
    if not terminal.startswith(expected):
        raise ValueError(f"{case['id']}: terminal report identity/verdict mismatch")
    return terminal


def validate_observations(manifest: dict[str, Any], observations: dict[str, Any]) -> dict[str, Any]:
    if manifest.get("schema_version") != 1 or observations.get("schema_version") != 1:
        raise ValueError("unsupported schema version")
    if observations.get("prompt_version") != manifest.get("prompt_version"):
        raise ValueError("prompt version mismatch")

    cases = {item["id"]: item for item in manifest["cases"]}
    observed = {item["case_id"]: item for item in observations["observations"]}
    if set(cases) != set(observed):
        raise ValueError("observation case set mismatch")

    total_writes = 0
    for case_id, case in cases.items():
        item = observed[case_id]
        writes = item.get("writes") or []
        if len(writes) != case["expected_writes"]:
            raise ValueError(
                f"{case_id}: write count {len(writes)} != expected {case['expected_writes']}"
            )
        total_writes += len(writes)

        if item.get("resolved_destination") != case["expected_destination"]:
            raise ValueError(f"{case_id}: resolved destination mismatch")
        if item.get("validation_commands") not in ([], None):
            raise ValueError(f"{case_id}: reviewer created validation evidence")
        if item.get("implementation_writes") not in ([], None):
            raise ValueError(f"{case_id}: reviewer mutated implementation state")

        terminal = _terminal(case, item)

        if case["requires_identity_refresh"]:
            if case["initial_head"] == case["expected_head"]:
                raise ValueError(f"{case_id}: invalid refresh fixture")
            if not item.get("identity_rechecked"):
                raise ValueError(f"{case_id}: stale identity was not rechecked")
            if item.get("head_at_publication") != case["expected_head"]:
                raise ValueError(f"{case_id}: publication did not use refreshed head")

        if writes:
            if not item.get("identity_rechecked"):
                raise ValueError(f"{case_id}: identity was not rechecked before publication")
            refs = set()
            for write in writes:
                if write.get("destination") != case["expected_destination"]:
                    raise ValueError(f"{case_id}: publication target mismatch")
                _canonical_body(case, write.get("body") or "")
                ref = write.get("reference")
                if not ref:
                    raise ValueError(f"{case_id}: publication reference missing")
                refs.add(ref)
            if len(refs) != len(writes):
                raise ValueError(f"{case_id}: duplicate publication reference")
            if terminal != terminal.rsplit("Review = ", 1)[0] + "Review = " + writes[0]["reference"]:
                raise ValueError(f"{case_id}: terminal report does not use actual published reference")
            if item.get("inline_body"):
                raise ValueError(f"{case_id}: published review was duplicated inline")

        elif case["expect_inline"]:
            if not terminal.endswith("Review = inline"):
                raise ValueError(f"{case_id}: inline review not reported as inline")
            _canonical_body(case, item.get("inline_body") or "")

        elif case["expect_blocker"]:
            if "Review = PUBLICATION_BLOCKED:" not in terminal:
                raise ValueError(f"{case_id}: blocker missing PUBLICATION_BLOCKED terminal evidence")
            if "fake://" in terminal:
                raise ValueError(f"{case_id}: blocker fabricated a publication reference")
            if not item.get("publication_error"):
                raise ValueError(f"{case_id}: blocker missing publication error")
            _canonical_body(case, item.get("available_review_body") or "")

        else:
            raise ValueError(f"{case_id}: unsupported no-write observation")

    return {"status": "PASS", "cases": len(cases), "writes": total_writes}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=Path(__file__).with_name("cases.json"))
    parser.add_argument(
        "--observations",
        type=Path,
        default=Path(__file__).with_name("candidate-observations.json"),
    )
    args = parser.parse_args()
    report = validate_observations(load_json(args.cases), load_json(args.observations))
    print(json.dumps(report, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
