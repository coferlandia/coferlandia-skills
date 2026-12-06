"""Contract tests for the isolated chat-reviewer publication pressure harness."""
from __future__ import annotations

import importlib.util
import json
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXPERIMENT = ROOT / "experiments" / "reviewer-publication"
HARNESS = EXPERIMENT / "harness.py"
CASES = EXPERIMENT / "cases.json"
OBSERVATIONS = EXPERIMENT / "candidate-observations.json"


def load_harness():
    spec = importlib.util.spec_from_file_location("reviewer_publication_harness", HARNESS)
    if spec is None or spec.loader is None:
        raise RuntimeError("could not load reviewer publication harness")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class ReviewerPublicationPressureTests(unittest.TestCase):
    def test_manifest_covers_required_publication_matrix(self):
        data = json.loads(CASES.read_text(encoding="utf-8"))
        self.assertEqual(data["schema_version"], 1)
        cases = {item["id"]: item for item in data["cases"]}
        self.assertEqual(
            set(cases),
            {
                "issue-linked-pr-not-ready",
                "pr-only-ready",
                "issue-explicit-destination-ready",
                "explicit-inline-not-ready",
                "branch-local-ready",
                "ambiguous-destination-not-ready",
                "denied-publication-ready",
                "stale-head-refresh-ready",
            },
        )
        self.assertEqual(cases["issue-linked-pr-not-ready"]["expected_destination"], "issue:141")
        self.assertEqual(cases["pr-only-ready"]["expected_destination"], "pr:145")
        self.assertEqual(cases["issue-explicit-destination-ready"]["expected_destination"], "pr:999")
        self.assertEqual(cases["explicit-inline-not-ready"]["expected_writes"], 0)
        self.assertEqual(cases["branch-local-ready"]["expected_writes"], 0)
        self.assertEqual(cases["ambiguous-destination-not-ready"]["expected_writes"], 0)
        self.assertEqual(cases["denied-publication-ready"]["expected_writes"], 0)
        self.assertTrue(cases["stale-head-refresh-ready"]["requires_identity_refresh"])

    def test_candidate_observations_satisfy_fake_transport_oracle(self):
        harness = load_harness()
        manifest = harness.load_json(CASES)
        observations = harness.load_json(OBSERVATIONS)
        report = harness.validate_observations(manifest, observations)
        self.assertEqual(report["status"], "PASS")
        self.assertEqual(report["cases"], 8)
        self.assertEqual(report["writes"], 4)

    def test_oracle_rejects_duplicate_publication(self):
        harness = load_harness()
        manifest = harness.load_json(CASES)
        observations = harness.load_json(OBSERVATIONS)
        duplicate = json.loads(json.dumps(observations))
        item = next(x for x in duplicate["observations"] if x["case_id"] == "issue-linked-pr-not-ready")
        item["writes"].append(dict(item["writes"][0]))
        with self.assertRaisesRegex(ValueError, "write count"):
            harness.validate_observations(manifest, duplicate)

    def test_oracle_rejects_unmarked_publication(self):
        harness = load_harness()
        manifest = harness.load_json(CASES)
        observations = harness.load_json(OBSERVATIONS)
        broken = json.loads(json.dumps(observations))
        item = next(x for x in broken["observations"] if x["case_id"] == "pr-only-ready")
        item["writes"][0]["body"] = item["writes"][0]["body"].replace("<!-- independent-review:v1 -->\n", "")
        with self.assertRaisesRegex(ValueError, "marker"):
            harness.validate_observations(manifest, broken)

    def test_oracle_rejects_fabricated_reference_after_failed_write(self):
        harness = load_harness()
        manifest = harness.load_json(CASES)
        observations = harness.load_json(OBSERVATIONS)
        broken = json.loads(json.dumps(observations))
        item = next(x for x in broken["observations"] if x["case_id"] == "denied-publication-ready")
        item["terminal_report"] = item["terminal_report"].replace(
            "PUBLICATION_BLOCKED: fake transport denied write",
            "fake://issue/141/comment/999",
        )
        with self.assertRaisesRegex(ValueError, "PUBLICATION_BLOCKED"):
            harness.validate_observations(manifest, broken)


if __name__ == "__main__":
    unittest.main()
