from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

SCHEMAS = SKILL / "schemas"
ROLE_SCHEMAS = (
    "coding-result.schema.json",
    "completion-result.schema.json",
    "review-result.schema.json",
    "fix-result.schema.json",
)


def allows_null(schema: dict[str, Any]) -> bool:
    value_type = schema.get("type")
    if isinstance(value_type, list) and "null" in value_type:
        return True
    if schema.get("enum") and None in schema["enum"]:
        return True
    return any(
        isinstance(option, dict) and option.get("type") == "null"
        for option in schema.get("anyOf", [])
    )


class CodexStrictSchemaTests(unittest.TestCase):
    def assert_strict_objects(self, node: Any) -> None:
        if isinstance(node, dict):
            properties = node.get("properties")
            if isinstance(properties, dict):
                self.assertIs(node.get("additionalProperties"), False)
                self.assertEqual(node.get("required"), list(properties))
            if "const" in node or "enum" in node:
                self.assertIn("type", node)
            value_type = node.get("type")
            types = [value_type] if isinstance(value_type, str) else (value_type or [])
            if "array" in types:
                self.assertIn("items", node)
            for value in node.values():
                self.assert_strict_objects(value)
        elif isinstance(node, list):
            for value in node:
                self.assert_strict_objects(value)

    def test_transport_schema_is_strict_for_all_role_contracts(self) -> None:
        from project_orchestrator_cli.providers import build_codex_transport_schema

        for name in ROLE_SCHEMAS:
            with self.subTest(schema=name):
                historical = json.loads((SCHEMAS / name).read_text(encoding="utf-8"))
                transport = build_codex_transport_schema(historical)

                self.assert_strict_objects(transport)

                historical_required = set(historical.get("required", []))
                for key in historical["properties"]:
                    if key not in historical_required:
                        self.assertTrue(
                            allows_null(transport["properties"][key]),
                            f"{name}:{key} should remain optional via null",
                        )

    def test_literal_only_schemas_gain_explicit_types(self) -> None:
        from project_orchestrator_cli.providers import build_codex_transport_schema

        historical = {
            "type": "object",
            "required": ["protocol_version", "status"],
            "properties": {
                "protocol_version": {"const": "1.0"},
                "status": {"enum": ["completed", "blocked"]},
            },
        }

        transport = build_codex_transport_schema(historical)

        self.assertEqual(transport["properties"]["protocol_version"]["type"], "string")
        self.assertEqual(transport["properties"]["status"]["type"], "string")

    def test_codex_build_command_materializes_transport_schema_only(self) -> None:
        from project_orchestrator_cli.providers import CodexProvider

        directory = Path(tempfile.mkdtemp())
        prompt = directory / "instructions.md"
        prompt.write_text("test\n", encoding="utf-8")
        historical = SCHEMAS / "coding-result.schema.json"
        original = historical.read_text(encoding="utf-8")

        command = CodexProvider("codex").build_command(
            worktree=directory,
            model="gpt-test",
            prompt_file=prompt,
            role="coding-agent",
            output_schema=historical,
        )

        schema_arg = Path(command[command.index("--output-schema") + 1])
        self.assertEqual(schema_arg, prompt.with_suffix(".output-schema.json"))
        self.assertTrue(schema_arg.exists())
        self.assertNotEqual(schema_arg, historical)
        self.assertEqual(historical.read_text(encoding="utf-8"), original)
        self.assert_strict_objects(json.loads(schema_arg.read_text(encoding="utf-8")))

    def test_codex_transport_normalization_removes_only_optional_nulls(self) -> None:
        from project_orchestrator_cli.providers import normalize_codex_transport_result

        historical = SCHEMAS / "coding-result.schema.json"
        payload = {
            "protocol_version": "1.0",
            "run_id": "run",
            "phase_id": "phase",
            "attempt_id": "attempt",
            "role": "coding-agent",
            "worktree_path": "repo",
            "status": "completed",
            "remaining_work": [],
            "changed_files": [],
            "tests": None,
            "blockers": [],
            "scope_deviations": [],
            "documentation": None,
            "suggested_commit_message": None,
            "external_skill_recommendations": None,
            "required_dependencies": None,
        }

        normalized = normalize_codex_transport_result(payload, historical)

        self.assertIn("tests", normalized)
        self.assertIsNone(normalized["tests"])
        self.assertNotIn("documentation", normalized)
        self.assertNotIn("suggested_commit_message", normalized)
        self.assertNotIn("external_skill_recommendations", normalized)
        self.assertNotIn("required_dependencies", normalized)

    def test_required_dependency_schema_rejects_unknown_kind_and_blank_fields(self) -> None:
        from project_orchestrator_cli.contracts import ValidationError, validate_json_schema

        cases = [
            (
                "coding-result.schema.json",
                {
                    "protocol_version": "1.0",
                    "run_id": "run",
                    "phase_id": "phase",
                    "attempt_id": "attempt",
                    "role": "coding-agent",
                    "worktree_path": "repo",
                    "status": "incomplete",
                    "remaining_work": ["wait for dependency"],
                    "changed_files": [],
                    "tests": [],
                    "blockers": ["dependency unavailable"],
                    "scope_deviations": [],
                    "required_dependencies": [
                        {
                            "dependency_kind": "executable",
                            "dependency_id": "coferlandia-missing-generator",
                            "reason": "required by contract",
                        }
                    ],
                },
            ),
            (
                "completion-result.schema.json",
                {
                    "protocol_version": "1.0",
                    "run_id": "run",
                    "phase_id": "phase",
                    "attempt_id": "attempt",
                    "role": "completion-verifier",
                    "worktree_path": "repo",
                    "status": "incomplete",
                    "requirement_completion": [],
                    "remaining_work": ["wait for dependency"],
                    "tests": [],
                    "blockers": ["dependency unavailable"],
                    "scope_deviations": [],
                    "required_dependencies": [
                        {
                            "dependency_kind": "service",
                            "dependency_id": "required-service",
                            "reason": "required by contract",
                        }
                    ],
                },
            ),
        ]

        for schema_name, payload in cases:
            historical = SCHEMAS / schema_name
            with self.subTest(schema=schema_name, field="valid"):
                validate_json_schema(payload, historical)

            invalid_values = {
                "dependency_kind": "mystery",
                "dependency_id": "   ",
                "reason": "\t",
            }
            for field, invalid_value in invalid_values.items():
                invalid = json.loads(json.dumps(payload))
                invalid["required_dependencies"][0][field] = invalid_value
                with self.subTest(schema=schema_name, field=field):
                    with self.assertRaises(ValidationError):
                        validate_json_schema(invalid, historical)

    def test_opencode_command_does_not_materialize_codex_schema(self) -> None:
        from project_orchestrator_cli.providers import OpenCodeProvider

        directory = Path(tempfile.mkdtemp())
        prompt = directory / "instructions.md"
        prompt.write_text("test\n", encoding="utf-8")
        historical = SCHEMAS / "coding-result.schema.json"

        command = OpenCodeProvider("opencode").build_command(
            worktree=directory,
            model="opencode/test",
            prompt_file=prompt,
            role="coding-agent",
            output_schema=historical,
        )

        self.assertNotIn("--output-schema", command)
        self.assertFalse(prompt.with_suffix(".output-schema.json").exists())


if __name__ == "__main__":
    unittest.main()
