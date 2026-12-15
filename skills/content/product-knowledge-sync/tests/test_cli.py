"""Behavioral tests for product-knowledge-sync-cli.py."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[4]
CLI = ROOT / "skills/content/product-knowledge-sync/scripts/product-knowledge-sync-cli.py"
PROFILE_REL = Path(".coferlandia/product-knowledge/profile.json")


class ProductKnowledgeCliTests(unittest.TestCase):
    def run_cli(self, *args: str, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, str(CLI), *args],
            cwd=str(cwd or ROOT),
            text=True,
            capture_output=True,
            check=False,
        )

    def make_project(self, profile: dict | None = None) -> Path:
        self._temp = tempfile.TemporaryDirectory()
        root = Path(self._temp.name)
        (root / "docs/help").mkdir(parents=True)
        (root / "docs/help/index.md").write_text("# Help\n", encoding="utf-8")
        if profile is None:
            profile = {
                "schema_version": 1,
                "surfaces": [
                    {
                        "id": "end-user-help",
                        "kind": "repository",
                        "paths": ["docs/help/**"],
                        "release_policy": "required",
                    },
                    {"id": "commercial", "kind": "external", "release_policy": "review"},
                ],
                "evidence": {"github": "optional", "archivist": "auto"},
                "verification": {
                    "require_impact_for_user_facing_changes": True,
                    "block_on_required_surface": True,
                },
            }
        if profile is not False:
            profile_path = root / PROFILE_REL
            profile_path.parent.mkdir(parents=True, exist_ok=True)
            profile_path.write_text(json.dumps(profile), encoding="utf-8")
        return root

    def tearDown(self) -> None:
        temp = getattr(self, "_temp", None)
        if temp:
            temp.cleanup()

    def fingerprint(self, root: Path) -> str:
        result = self.run_cli("fingerprint", "--project-root", str(root), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)
        return json.loads(result.stdout)["profile_fingerprint"]

    def write_report(self, root: Path, payload: dict, name: str = "impact.json") -> Path:
        path = root / name
        path.write_text(json.dumps(payload), encoding="utf-8")
        return path

    def impact_report(self, root: Path, disposition: str = "updated", candidate: str = "sha-123") -> dict:
        return {
            "schema_version": 1,
            "mode": "impact",
            "subject": {"type": "issue", "reference": "#123"},
            "candidate": candidate,
            "profile_fingerprint": self.fingerprint(root),
            "user_facing": True,
            "rationale": "The visible workflow changed.",
            "behaviors": [
                {"id": "booking-change", "summary": "Visible booking behavior changed.", "evidence": ["#123"]}
            ],
            "surfaces": [
                {
                    "id": "end-user-help",
                    "disposition": disposition,
                    "references": ["docs/help/index.md"] if disposition == "updated" else [],
                    "reason": None if disposition == "updated" else "Owner review remains required.",
                },
                {
                    "id": "commercial",
                    "disposition": "manual-review-required",
                    "references": [],
                    "reason": "External owner must review claims.",
                },
            ],
            "handoffs": [],
        }

    def impact_v2(self, root: Path) -> dict:
        report = self.impact_report(root)
        report["schema_version"] = 2
        report["behaviors"][0].update(
            change_kind="changed", area="Scheduling", release_visibility="public",
            help_slugs=["schedule-overview", "change-appointment"],
        )
        return report

    def audit_report(self, root: Path, version: int = 2) -> dict:
        report = {
            "schema_version": version,
            "mode": "audit",
            "subject": {"type": "range", "reference": "v1..v2"},
            "candidate": "sha-123",
            "profile_fingerprint": self.fingerprint(root),
            "surfaces": [
                {"id": "end-user-help", "status": "covered", "references": ["docs/help/index.md"], "reason": "Current."},
                {"id": "commercial", "status": "covered", "references": [], "reason": "Reviewed."},
            ],
            "handoffs": [],
        }
        if version == 2:
            report["changes"] = [{
                "id": "schedule-change", "summary": "Schedule can be edited.", "evidence": ["#123"],
                "change_kind": "added", "area": "Scheduling", "release_visibility": "public",
                "help_slugs": ["schedule-overview", "change-appointment"],
                "source_prs": [12, 3], "source_issues": [123, 2],
            }]
        return report

    def validate_report(self, root: Path, report: dict) -> subprocess.CompletedProcess[str]:
        path = self.write_report(root, report)
        return self.run_cli(report["mode"], "validate", "--input", str(path), "--project-root", str(root), "--json")

    def verify_report(self, root: Path, report: dict, candidate: str = "sha-123") -> subprocess.CompletedProcess[str]:
        path = self.write_report(root, report)
        return self.run_cli("verify", "--project-root", str(root), "--candidate", candidate, "--input", str(path), "--json")

    def test_v2_impact_accepts_and_normalizes_metadata(self) -> None:
        root = self.make_project()
        report = self.impact_v2(root)
        first = self.validate_report(root, report)
        self.assertEqual(first.returncode, 0, first.stderr)
        report["behaviors"][0]["help_slugs"].reverse()
        second = self.validate_report(root, report)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertEqual(first.stdout, second.stdout)
        report["behaviors"][0]["release_visibility"] = "internal"
        changed = self.validate_report(root, report)
        self.assertEqual(changed.returncode, 0, changed.stderr)
        self.assertNotEqual(json.loads(first.stdout)["report_fingerprint"], json.loads(changed.stdout)["report_fingerprint"])

    def test_report_schema_version_malformed_value_is_invalid(self) -> None:
        root = self.make_project()
        for report in (self.impact_report(root), self.audit_report(root, 1)):
            with self.subTest(mode=report["mode"]):
                report["schema_version"] = []
                result = self.validate_report(root, report)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn("schema_version", result.stderr)

    def test_v2_non_user_facing_empty_impact_needs_no_audit(self) -> None:
        root = self.make_project()
        report = self.impact_v2(root)
        report.update(user_facing=False, behaviors=[], surfaces=[])
        result = self.verify_report(root, report)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout)["result"], "PASS")

    def test_v2_impact_rejects_invalid_behavior_metadata(self) -> None:
        root = self.make_project()
        report = self.impact_v2(root)
        original = report["behaviors"][0].copy()
        for field, value in (
            ("change_kind", "other"), ("change_kind", []), ("area", ""), ("area", "a" * 121),
            ("release_visibility", "other"), ("release_visibility", {}),
            ("help_slugs", "slug"), ("help_slugs", ["Bad_slug"]), ("help_slugs", ["same", "same"]),
            ("help_slugs", [123]), ("unexpected", True),
        ):
            with self.subTest(field=field, value=value):
                report["behaviors"][0] = {**original, field: value}
                result = self.validate_report(root, report)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(field, result.stderr)
        for field in ("change_kind", "area", "release_visibility", "help_slugs"):
            with self.subTest(missing=field):
                report["behaviors"][0] = {k: v for k, v in original.items() if k != field}
                result = self.validate_report(root, report)
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertIn(field, result.stderr)

    def test_v1_and_v2_audit_compatible_with_verify(self) -> None:
        root = self.make_project()
        for version in (1, 2):
            with self.subTest(version=version):
                report = self.audit_report(root, version)
                result = self.verify_report(root, report)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertEqual(json.loads(result.stdout)["result"], "PASS")

    def test_v2_audit_normalizes_source_ids_and_rejects_invalid_changes(self) -> None:
        root = self.make_project()
        report = self.audit_report(root)
        first = self.validate_report(root, report)
        self.assertEqual(first.returncode, 0, first.stderr)
        change = report["changes"][0]
        for field in ("source_prs", "source_issues"):
            change[field].reverse()
        self.assertEqual(first.stdout, self.validate_report(root, report).stdout)
        original = change.copy()
        for field in ("source_prs", "source_issues"):
            for value in ([1, 1], [0], [-1], [True], [1.5], ["1"], None):
                with self.subTest(field=field, value=value):
                    report["changes"] = [{**original, field: value}]
                    result = self.validate_report(root, report)
                    self.assertEqual(result.returncode, 2, result.stderr)
                    self.assertIn(field, result.stderr)
        report["changes"] = [original, original.copy()]
        duplicate = self.validate_report(root, report)
        self.assertEqual(duplicate.returncode, 2, duplicate.stderr)
        self.assertIn("duplicate audit change id", duplicate.stderr)
        del report["changes"]
        missing = self.validate_report(root, report)
        self.assertEqual(missing.returncode, 2, missing.stderr)
        self.assertIn("changes", missing.stderr)

    def test_v2_verification_retains_candidate_surface_and_handoff_gates(self) -> None:
        root = self.make_project()
        report = self.impact_v2(root)
        result = self.verify_report(root, report)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.verify_report(root, report, "other-sha").returncode, 4)
        report["profile_fingerprint"] = "0" * 64
        self.assertEqual(self.verify_report(root, report).returncode, 4)
        report["profile_fingerprint"] = self.fingerprint(root)
        required = report["surfaces"].pop(0)
        missing = self.verify_report(root, report)
        self.assertEqual(missing.returncode, 2, missing.stderr)
        self.assertIn("end-user-help", missing.stderr)
        required.update(disposition="blocked", reason="Missing documentation.")
        report["surfaces"].append(required)
        report["handoffs"] = [{"owner": "docs", "type": "update", "summary": "Review help.", "blocking": True}]
        blocked = self.verify_report(root, report)
        self.assertEqual(blocked.returncode, 3, blocked.stderr)
        payload = json.loads(blocked.stdout)
        self.assertEqual(payload["unresolved_required_surfaces"], 1)
        self.assertEqual(payload["blocking_handoffs"], 1)


    def test_help_is_available(self) -> None:
        result = self.run_cli("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("verify", result.stdout)
        for command in ("profile", "impact", "audit", "fingerprint"):
            self.assertIn(command, result.stdout)

    def test_valid_minimal_profile_and_deterministic_fingerprint(self) -> None:
        root = self.make_project()
        first = self.run_cli("profile", "validate", "--project-root", str(root), "--json")
        second = self.run_cli("profile", "validate", "--project-root", str(root), "--json")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)
        payload = json.loads(first.stdout)
        self.assertTrue(payload["valid"])
        self.assertEqual(len(payload["profile_fingerprint"]), 64)

    def test_duplicate_surface_id_is_invalid(self) -> None:
        root = self.make_project(
            {
                "schema_version": 1,
                "surfaces": [
                    {"id": "help", "kind": "external", "release_policy": "review"},
                    {"id": "help", "kind": "external", "release_policy": "optional"},
                ],
            }
        )
        result = self.run_cli("profile", "validate", "--project-root", str(root), "--json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("duplicate surface id", result.stderr)

    def test_invalid_schema_and_enum_are_invalid(self) -> None:
        root = self.make_project({"schema_version": 2, "surfaces": []})
        result = self.run_cli("profile", "validate", "--project-root", str(root), "--json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("schema_version", result.stderr)

        root_profile = root / PROFILE_REL
        root_profile.write_text(
            json.dumps(
                {
                    "schema_version": 1,
                    "surfaces": [{"id": "help", "kind": "external", "release_policy": "mandatory"}],
                }
            ),
            encoding="utf-8",
        )
        result = self.run_cli("profile", "validate", "--project-root", str(root), "--json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("release_policy", result.stderr)

    def test_required_repository_surface_missing_is_invalid(self) -> None:
        root = self.make_project(
            {
                "schema_version": 1,
                "surfaces": [
                    {
                        "id": "help",
                        "kind": "repository",
                        "paths": ["docs/does-not-exist/**"],
                        "release_policy": "required",
                    }
                ],
            }
        )
        result = self.run_cli("profile", "validate", "--project-root", str(root), "--json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("matches no paths", result.stderr)

    def test_external_surface_is_accepted(self) -> None:
        root = self.make_project(
            {
                "schema_version": 1,
                "surfaces": [{"id": "commercial", "kind": "external", "release_policy": "review"}],
            }
        )
        result = self.run_cli("profile", "validate", "--project-root", str(root), "--json")
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_impact_validation_accepts_resolved_and_unresolved_dispositions(self) -> None:
        root = self.make_project()
        for disposition in ("updated", "manual-review-required"):
            report = self.impact_report(root, disposition=disposition)
            path = self.write_report(root, report, f"impact-{disposition}.json")
            result = self.run_cli(
                "impact", "validate", "--input", str(path), "--project-root", str(root), "--json"
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(json.loads(result.stdout)["valid"])

    def test_audit_validation_requires_all_profile_surfaces(self) -> None:
        root = self.make_project()
        report = {
            "schema_version": 1,
            "mode": "audit",
            "subject": {"type": "range", "reference": "v1..v2"},
            "surfaces": [
                {"id": "end-user-help", "status": "covered", "references": ["docs/help/index.md"], "reason": "Current."}
            ],
            "handoffs": [],
        }
        path = self.write_report(root, report, "audit.json")
        result = self.run_cli("audit", "validate", "--input", str(path), "--project-root", str(root), "--json")
        self.assertEqual(result.returncode, 2)
        self.assertIn("commercial", result.stderr)

    def test_verify_pass_allows_nonblocking_external_manual_review(self) -> None:
        root = self.make_project()
        report = self.impact_report(root, disposition="updated")
        path = self.write_report(root, report)
        result = self.run_cli(
            "verify",
            "--project-root",
            str(root),
            "--candidate",
            "sha-123",
            "--input",
            str(path),
            "--json",
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["result"], "PASS")
        self.assertEqual(payload["manual_review_pending"], 1)
        self.assertEqual(payload["unresolved_required_surfaces"], 0)

    def test_verify_blocks_unresolved_required_surface(self) -> None:
        root = self.make_project()
        report = self.impact_report(root, disposition="manual-review-required")
        path = self.write_report(root, report)
        result = self.run_cli(
            "verify",
            "--project-root",
            str(root),
            "--candidate",
            "sha-123",
            "--input",
            str(path),
            "--json",
        )
        self.assertEqual(result.returncode, 3, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["result"], "BLOCKED")
        self.assertGreater(payload["unresolved_required_surfaces"], 0)

    def test_verify_rejects_candidate_mismatch_as_stale(self) -> None:
        root = self.make_project()
        report = self.impact_report(root, candidate="old-sha")
        path = self.write_report(root, report)
        result = self.run_cli(
            "verify", "--project-root", str(root), "--candidate", "new-sha", "--input", str(path), "--json"
        )
        self.assertEqual(result.returncode, 4)
        self.assertIn("candidate mismatch", result.stderr)

    def test_verify_rejects_profile_drift_as_stale(self) -> None:
        root = self.make_project()
        report = self.impact_report(root)
        path = self.write_report(root, report)
        profile_path = root / PROFILE_REL
        profile = json.loads(profile_path.read_text(encoding="utf-8"))
        profile["surfaces"].append({"id": "support", "kind": "external", "release_policy": "optional"})
        profile_path.write_text(json.dumps(profile), encoding="utf-8")
        result = self.run_cli(
            "verify", "--project-root", str(root), "--candidate", "sha-123", "--input", str(path), "--json"
        )
        self.assertEqual(result.returncode, 4)
        self.assertIn("profile fingerprint mismatch", result.stderr)

    def test_validation_is_idempotent_and_json_is_stable(self) -> None:
        root = self.make_project()
        report = self.impact_report(root)
        path = self.write_report(root, report)
        first = self.run_cli("impact", "validate", "--input", str(path), "--project-root", str(root), "--json")
        second = self.run_cli("impact", "validate", "--input", str(path), "--project-root", str(root), "--json")
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(first.stdout, second.stdout)


if __name__ == "__main__":
    unittest.main()
