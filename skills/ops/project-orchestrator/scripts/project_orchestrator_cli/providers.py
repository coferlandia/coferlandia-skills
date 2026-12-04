"""Provider adapters and safe non-interactive process execution."""
from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from .contracts import DependencyError, ValidationError


@dataclass
class ProviderHealth:
    name: str
    available: bool
    command: str
    detail: str
    authenticated: bool | None = None
    model: str | None = None
    version: str | None = None
    models: list[str] = field(default_factory=list)


@dataclass
class ProcessRequest:
    command: list[str]
    cwd: Path
    timeout: float
    stdin: str = ""
    env: dict[str, str] | None = None
    stdout_path: Path | None = None
    stderr_path: Path | None = None
    events_path: Path | None = None
    termination_grace: float = 30
    pid_path: Path | None = None


@dataclass
class ProcessResult:
    returncode: int
    stdout: str
    stderr: str
    events: list[dict[str, Any]] = field(default_factory=list)
    session_id: str | None = None
    timed_out: bool = False
    failure_class: str = "SUCCESS"


_CODEX_ARRAY_ITEM_SCHEMAS: dict[str, dict[str, Any]] = {
    "remaining_work": {"type": "string"},
    "changed_files": {"type": "string"},
    "documentation": {"type": "string"},
    "blockers": {"type": "string"},
    "requirement_completion": {
        "type": "object",
        "properties": {
            "criterion": {"type": "string"},
            "status": {"type": "string"},
            "evidence": {"type": "array", "items": {"type": "string"}},
            "reason": {"type": ["string", "null"]},
        },
        "required": ["criterion", "status", "evidence", "reason"],
        "additionalProperties": False,
    },
    "findings": {
        "type": "object",
        "properties": {
            "severity": {"type": ["string", "null"]},
            "reason": {"type": ["string", "null"]},
            "blocking": {"type": ["boolean", "null"]},
            "resolved": {"type": ["boolean", "null"]},
            "status": {"type": ["string", "null"]},
            "path": {"type": ["string", "null"]},
            "line": {"type": ["integer", "null"]},
        },
        "required": ["severity", "reason", "blocking", "resolved", "status", "path", "line"],
        "additionalProperties": False,
    },
    "scope_deviations": {
        "type": "object",
        "properties": {
            "description": {"type": ["string", "null"]},
            "material": {"type": ["boolean", "null"]},
            "status": {"type": ["string", "null"]},
            "resolved": {"type": ["boolean", "null"]},
            "reason": {"type": ["string", "null"]},
        },
        "required": ["description", "material", "status", "resolved", "reason"],
        "additionalProperties": False,
    },
    "tests": {
        "type": "object",
        "properties": {
            "command": {"type": ["string", "null"]},
            "status": {"type": ["string", "null"]},
            "conclusion": {"type": ["string", "null"]},
            "result": {"type": ["string", "null"]},
            "evidence": {"type": ["array", "null"], "items": {"type": "string"}},
            "reason": {"type": ["string", "null"]},
        },
        "required": ["command", "status", "conclusion", "result", "evidence", "reason"],
        "additionalProperties": False,
    },
}


def _json_schema_type(value: Any) -> str:
    if value is None:
        return "null"
    if isinstance(value, bool):
        return "boolean"
    if isinstance(value, int):
        return "integer"
    if isinstance(value, float):
        return "number"
    if isinstance(value, str):
        return "string"
    if isinstance(value, list):
        return "array"
    if isinstance(value, dict):
        return "object"
    raise ValidationError(f"unsupported JSON Schema literal type: {type(value).__name__}")


def _infer_literal_schema_type(schema: dict[str, Any]) -> str | list[str] | None:
    if "type" in schema:
        return schema["type"]
    if "const" in schema:
        return _json_schema_type(schema["const"])
    enum = schema.get("enum")
    if isinstance(enum, list) and enum:
        types: list[str] = []
        for item in enum:
            item_type = _json_schema_type(item)
            if item_type not in types:
                types.append(item_type)
        return types[0] if len(types) == 1 else types
    return None


def _nullable_schema(schema: dict[str, Any]) -> dict[str, Any]:
    result = json.loads(json.dumps(schema))
    value_type = result.get("type")
    if isinstance(value_type, str):
        if value_type != "null":
            result["type"] = [value_type, "null"]
        return result
    if isinstance(value_type, list):
        if "null" not in value_type:
            result["type"] = [*value_type, "null"]
        return result
    if isinstance(result.get("enum"), list):
        if None not in result["enum"]:
            result["enum"] = [*result["enum"], None]
        return result
    return {"anyOf": [result, {"type": "null"}]}


def build_codex_transport_schema(schema: dict[str, Any]) -> dict[str, Any]:
    """Derive a strict Structured Outputs schema without mutating the historical contract."""

    def visit(value: Any, field_name: str | None = None) -> Any:
        if isinstance(value, list):
            return [visit(item) for item in value]
        if not isinstance(value, dict):
            return value

        result = {
            key: visit(item)
            for key, item in value.items()
            if key != "properties"
        }

        value_type = _infer_literal_schema_type(value)
        if "type" not in result and value_type is not None:
            result["type"] = value_type
        types = [value_type] if isinstance(value_type, str) else (value_type or [])
        if "array" in types:
            if "items" in value:
                result["items"] = visit(value["items"])
            else:
                item_schema = _CODEX_ARRAY_ITEM_SCHEMAS.get(field_name or "")
                if item_schema is None:
                    raise ValidationError(
                        f"Codex transport schema requires an item contract for array property: {field_name or '<anonymous>'}"
                    )
                result["items"] = visit(item_schema)

        properties = value.get("properties")
        if isinstance(properties, dict):
            historical_required = set(value.get("required", []))
            strict_properties: dict[str, Any] = {}
            for name, property_schema in properties.items():
                transformed = visit(property_schema, name)
                if name not in historical_required:
                    transformed = _nullable_schema(transformed)
                strict_properties[name] = transformed
            result["properties"] = strict_properties
            result["required"] = list(properties)
            result["additionalProperties"] = False
        elif "object" in types:
            raise ValidationError(
                f"Codex transport schema requires explicit properties for object: {field_name or '<root>'}"
            )

        return result

    transport = visit(schema)
    if not isinstance(transport, dict) or transport.get("type") != "object":
        raise ValidationError("Codex transport schema root must be an object")
    return transport


def materialize_codex_transport_schema(output_schema: Path, prompt_file: Path) -> Path:
    historical = json.loads(output_schema.read_text(encoding="utf-8"))
    transport = build_codex_transport_schema(historical)
    target = prompt_file.with_suffix(".output-schema.json")
    target.write_text(json.dumps(transport, indent=2) + "\n", encoding="utf-8")
    return target


def normalize_codex_transport_result(value: dict[str, Any], historical_schema: Path) -> dict[str, Any]:
    """Remove transport-only nulls for historically optional properties before validation."""

    schema = json.loads(historical_schema.read_text(encoding="utf-8"))

    def visit(item: Any, item_schema: Any) -> Any:
        if isinstance(item, list):
            child_schema = item_schema.get("items", {}) if isinstance(item_schema, dict) else {}
            return [visit(child, child_schema) for child in item]
        if not isinstance(item, dict):
            return item

        properties = item_schema.get("properties", {}) if isinstance(item_schema, dict) else {}
        required = set(item_schema.get("required", [])) if isinstance(item_schema, dict) else set()
        normalized: dict[str, Any] = {}
        for key, child in item.items():
            child_schema = properties.get(key, {}) if isinstance(properties, dict) else {}
            if key in properties and key not in required and child is None:
                continue
            normalized[key] = visit(child, child_schema)
        return normalized

    normalized = visit(value, schema)
    return normalized if isinstance(normalized, dict) else value


def extract_provider_usage(events: list[dict[str, Any]]) -> dict[str, Any]:
    """Extract provider-native structured token counters without estimating cost."""

    aliases = {
        "input_tokens": "input_tokens",
        "inputtokens": "input_tokens",
        "output_tokens": "output_tokens",
        "outputtokens": "output_tokens",
        "cached_input_tokens": "cached_input_tokens",
        "cachedinputtokens": "cached_input_tokens",
        "cache_read_input_tokens": "cached_input_tokens",
        "cachereadinputtokens": "cached_input_tokens",
    }
    totals = {
        "input_tokens": 0,
        "output_tokens": 0,
        "cached_input_tokens": 0,
    }
    seen: set[str] = set()

    def walk(value: Any) -> None:
        if isinstance(value, dict):
            for key, item in value.items():
                normalized = aliases.get(str(key).lower())
                if normalized and isinstance(item, (int, float)) and not isinstance(item, bool):
                    totals[normalized] += int(item)
                    seen.add(normalized)
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    for event in events:
        walk(event)

    observed = bool(seen)
    return {
        "input_tokens": totals["input_tokens"] if "input_tokens" in seen else None,
        "output_tokens": totals["output_tokens"] if "output_tokens" in seen else None,
        "cached_input_tokens": totals["cached_input_tokens"] if "cached_input_tokens" in seen else None,
        "actual_cost_usd": None,
        "equivalent_api_cost_usd": None,
        "source": "provider_events" if observed else None,
        "unit": "tokens" if observed else None,
    }


def extract_agent_result(events: list[dict[str, Any]], last_message: str | None = None) -> dict[str, Any]:
    """Extract the controller contract from provider protocol events."""
    candidates: list[Any] = [last_message] if last_message else []

    def visit(value: Any) -> None:
        candidates.append(value)
        if isinstance(value, dict):
            for child in value.values():
                visit(child)
        elif isinstance(value, list):
            for child in value:
                visit(child)

    for event in reversed(events):
        visit(event)
    for candidate in candidates:
        if isinstance(candidate, dict) and (
            candidate.get("role") in {"coding-agent", "completion-verifier", "code-reviewer", "fix-agent"}
            or any(key in candidate for key in ("acceptance", "summary", "findings", "changed_files", "requirement_completion"))
        ):
            return candidate
        if isinstance(candidate, str):
            texts = [candidate.strip()]
            start, end = candidate.find("{"), candidate.rfind("}")
            if start >= 0 and end > start:
                texts.append(candidate[start : end + 1])
            for text in texts:
                try:
                    value = json.loads(text)
                except (TypeError, json.JSONDecodeError):
                    continue
                if isinstance(value, dict) and (
                    value.get("role") in {"coding-agent", "completion-verifier", "code-reviewer", "fix-agent"}
                    or any(key in value for key in ("acceptance", "summary", "findings", "changed_files", "requirement_completion"))
                ):
                    return value
    return {}


class ProcessRunner:
    def __init__(self, popen: Callable[..., subprocess.Popen[str]] | None = None):
        self.popen = popen or subprocess.Popen

    def execute(self, request: ProcessRequest) -> ProcessResult:
        try:
            process = self.popen(
                request.command,
                cwd=request.cwd,
                env=request.env,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                start_new_session=os.name != "nt",
            )
        except FileNotFoundError:
            return ProcessResult(127, "", "command not found", failure_class="COMMAND_NOT_FOUND")
        except OSError as exc:
            return ProcessResult(126, "", str(exc), failure_class="PROCESS_CRASH")
        if request.pid_path:
            request.pid_path.write_text(str(process.pid), encoding="utf-8")
        try:
            try:
                stdout, stderr = process.communicate(request.stdin, timeout=request.timeout)
                timed_out = False
            except subprocess.TimeoutExpired as exc:
                self._terminate(process, request.termination_grace)
                tail_out, tail_err = process.communicate()
                stdout = (exc.output or "") + (tail_out or "")
                stderr = (exc.stderr or "") + (tail_err or "")
                timed_out = True
            except BaseException:
                self._terminate(process, request.termination_grace)
                raise
        finally:
            if request.pid_path:
                try:
                    request.pid_path.unlink()
                except FileNotFoundError:
                    pass
        events, session = self.normalize_events(stdout)
        if request.stdout_path:
            request.stdout_path.write_text(stdout, encoding="utf-8")
        if request.stderr_path:
            request.stderr_path.write_text(stderr, encoding="utf-8")
        if request.events_path:
            request.events_path.write_text("".join(json.dumps(event) + "\n" for event in events), encoding="utf-8")
        code = process.returncode if process.returncode is not None else 1
        failure_class = "TIMEOUT" if timed_out else ("SUCCESS" if code == 0 else "PROCESS_CRASH")
        return ProcessResult(code, stdout, stderr, events, session, timed_out, failure_class)

    @staticmethod
    def normalize_events(output: str) -> tuple[list[dict[str, Any]], str | None]:
        events: list[dict[str, Any]] = []
        session = None
        for line in output.splitlines():
            try:
                event = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(event, dict):
                events.append(event)
                session = session or event.get("session_id") or event.get("sessionId")
        return events, session

    @staticmethod
    def _terminate(process: subprocess.Popen[str], grace: float) -> None:
        try:
            if os.name != "nt":
                os.killpg(process.pid, signal.SIGTERM)
            else:
                process.terminate()
            process.wait(timeout=grace)
        except (ProcessLookupError, subprocess.TimeoutExpired):
            try:
                if os.name != "nt":
                    os.killpg(process.pid, signal.SIGKILL)
                else:
                    process.kill()
            except ProcessLookupError:
                pass


class AgentProvider:
    name = "base"

    def __init__(self, command: str, runner: ProcessRunner | None = None):
        self.command = command
        self.runner = runner or ProcessRunner()

    def command_argv(self, *args: str) -> list[str]:
        if self.command.lower().endswith(".py"):
            return [sys.executable, self.command, *args]
        return [self.command, *args]

    def command_available(self) -> bool:
        path = Path(self.command).expanduser()
        return path.is_file() or shutil.which(self.command) is not None

    def probe(self) -> ProviderHealth:
        if not self.command_available():
            return ProviderHealth(self.name, False, self.command, "command not found")
        version = None
        try:
            result = subprocess.run(self.command_argv("--version"), text=True, capture_output=True, timeout=10, check=False)
            output = (result.stdout or result.stderr).strip()
            version = output.splitlines()[0] if output else None
        except (OSError, subprocess.TimeoutExpired):
            pass
        return ProviderHealth(self.name, True, self.command, "available", version=version)

    def resolve_model(self, requested: str | None) -> str:
        if not requested:
            raise ValidationError(f"{self.name} model is required")
        return requested

    def build_command(self, **kwargs: Any) -> list[str]:
        raise NotImplementedError

    def execute(self, request: ProcessRequest) -> ProcessResult:
        return self.runner.execute(request)

    def classify_failure(self, result: ProcessResult) -> str:
        if result.failure_class != "SUCCESS":
            return result.failure_class
        if result.returncode == 0 and result.events:
            return "SUCCESS"
        if result.returncode == 0:
            return "MISSING_OUTPUT"
        text = (result.stderr + result.stdout).lower()
        if "rate limit" in text or "quota" in text:
            return "RATE_LIMIT"
        if "auth" in text or "unauthorized" in text:
            return "AUTHENTICATION_FAILURE"
        if "model" in text and "not" in text:
            return "MODEL_NOT_FOUND"
        return "PROCESS_CRASH"


class CodexProvider(AgentProvider):
    name = "codex"

    def probe(self) -> ProviderHealth:
        health = super().probe()
        if health.available:
            try:
                result = subprocess.run(self.command_argv("login", "status"), text=True, capture_output=True, timeout=10, check=False)
                health.authenticated = result.returncode == 0 and "logged in" in (result.stdout + result.stderr).lower()
            except (OSError, subprocess.TimeoutExpired):
                pass
        return health

    def build_command(self, *, worktree: Path, model: str, prompt_file: Path, role: str, reasoning: str | None = None, session_id: str | None = None, output_schema: Path | None = None) -> list[str]:
        command = self.command_argv("exec") + (["resume", session_id] if session_id else []) + [
            "--cd", str(worktree), "--model", model, "--json", "--output-last-message", str(prompt_file.with_suffix(".last.md"))
        ]
        if output_schema:
            transport_schema = materialize_codex_transport_schema(output_schema, prompt_file)
            command += ["--output-schema", str(transport_schema)]
        if reasoning:
            command += ["-c", f"model_reasoning_effort={reasoning}"]
        return command + ["--sandbox", "workspace-write" if role in {"coding-agent", "fix-agent"} else "read-only", "-"]


class OpenCodeProvider(AgentProvider):
    name = "opencode"

    def probe(self) -> ProviderHealth:
        health = super().probe()
        if health.available:
            try:
                result = subprocess.run(self.command_argv("models"), text=True, capture_output=True, timeout=20, check=False)
                health.models = [line.strip() for line in result.stdout.splitlines() if "/" in line]
            except (OSError, subprocess.TimeoutExpired):
                pass
            try:
                result = subprocess.run(self.command_argv("providers", "list"), text=True, capture_output=True, timeout=20, check=False)
                text = (result.stdout + result.stderr).lower()
                health.authenticated = result.returncode == 0 and "credentials" in text
            except (OSError, subprocess.TimeoutExpired):
                pass
        return health

    def resolve_model(self, requested: str | None) -> str:
        if requested == "bigpickle":
            return "opencode/big-pickle"
        if requested and "/" not in requested:
            return f"opencode/{requested}"
        return super().resolve_model(requested)

    def build_command(self, *, worktree: Path, model: str, prompt_file: Path, role: str, reasoning: str | None = None, session_id: str | None = None, output_schema: Path | None = None) -> list[str]:
        command = self.command_argv("run", "--dir", str(worktree), "--model", model, "--agent", role, "--format", "json", "--auto", "--file", str(prompt_file))
        return command + (["--continue", session_id] if session_id else [])


def provider(name: str, config: dict[str, Any], runner: ProcessRunner | None = None) -> AgentProvider:
    entry = config.get("providers", {}).get(name)
    if not entry or not entry.get("enabled", True):
        raise DependencyError(f"provider is not enabled: {name}")
    if name == "codex":
        return CodexProvider(entry.get("command", "codex"), runner)
    if name == "opencode":
        return OpenCodeProvider(entry.get("command", "opencode"), runner)
    raise ValidationError(f"unknown provider: {name}")
