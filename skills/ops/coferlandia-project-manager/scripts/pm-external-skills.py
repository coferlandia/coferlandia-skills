#!/usr/bin/env python3
"""Read-only external Agent Skill provider resolver for Coferlandia Project Manager."""

from __future__ import annotations

import argparse
import json
import os
import re
import shutil
from pathlib import Path
from typing import Any

SKILL_ROOT = Path(__file__).resolve().parents[1]
REGISTRY_PATH = SKILL_ROOT / "references" / "external-skill-providers.json"
CONFIG_TEMPLATE = SKILL_ROOT / "templates" / "config.template.json"


def load_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def split_override_roots(value: str | None) -> list[Path]:
    if not value:
        return []
    return [Path(item).expanduser() for item in value.split(os.pathsep) if item.strip()]


def _dedupe_paths(paths: list[Path]) -> list[Path]:
    seen: set[str] = set()
    result: list[Path] = []
    for path in paths:
        try:
            resolved = str(path.resolve())
        except OSError:
            resolved = str(path.absolute())
        if resolved in seen:
            continue
        seen.add(resolved)
        result.append(path)
    return result


def _runtime_config_root(runtime: str) -> Path:
    home = Path.home()
    env_names = {
        "codex": ("CODEX_HOME", home / ".codex"),
        "claude": ("CLAUDE_CONFIG_DIR", home / ".claude"),
        "gemini": ("GEMINI_CLI_HOME", home / ".gemini"),
    }
    env_name, fallback = env_names.get(runtime, ("", home / ".agents"))
    raw = os.environ.get(env_name) if env_name else None
    return Path(raw).expanduser() if raw else fallback


def default_skill_roots(runtime: str) -> list[Path]:
    """Return only roots owned by the selected runtime.

    Explicit --skill-root / COFERLANDIA_EXTERNAL_SKILL_ROOTS overrides remain authoritative.
    """
    cwd = Path.cwd()
    home = Path.home()
    runtime_root = _runtime_config_root(runtime)
    if runtime == "codex":
        candidates = [cwd / ".codex" / "skills", runtime_root / "skills"]
    elif runtime == "claude":
        candidates = [cwd / ".claude" / "skills", runtime_root / "skills"]
    elif runtime == "gemini":
        candidates = [cwd / ".gemini" / "skills", runtime_root / "skills"]
    else:
        candidates = [
            cwd / ".agents" / "skills",
            home / ".agents" / "skills",
            home / ".config" / "opencode" / "skills",
        ]
    return [path for path in _dedupe_paths(candidates) if path.is_dir()]


def default_provider_roots(runtime: str) -> list[Path]:
    """Return manifest roots for the selected runtime only."""
    cwd = Path.cwd()
    runtime_root = _runtime_config_root(runtime)
    if runtime == "codex":
        candidates = [cwd / ".codex" / "plugins", runtime_root / "plugins"]
    elif runtime == "claude":
        candidates = [cwd / ".claude" / "plugins", runtime_root / "plugins"]
    elif runtime == "gemini":
        candidates = [cwd / ".gemini" / "extensions", runtime_root / "extensions"]
    else:
        candidates = [cwd / "plugins"]
    return [path for path in _dedupe_paths(candidates) if path.is_dir()]


def resolve_roots(def resolve_roots(
    cli_roots: list[str] | None,
    env_name: str,
    defaults: list[Path],
) -> list[Path]:
    if cli_roots:
        candidates = [Path(item).expanduser() for item in cli_roots]
    else:
        env_roots = split_override_roots(os.environ.get(env_name))
        candidates = env_roots if env_roots else defaults
    return _dedupe_paths(candidates)


def discover_flat_skills(roots: list[Path]) -> dict[str, list[str]]:
    locations: dict[str, list[str]] = {}
    for root in roots:
        if not root.is_dir():
            continue
        for child in root.iterdir():
            if not child.is_dir() or not (child / "SKILL.md").is_file():
                continue
            locations.setdefault(child.name, []).append(str(child))
    return locations


def _manifest_plugin_root(manifest: Path) -> Path:
    if manifest.parent.name in {".codex-plugin", ".claude-plugin"}:
        return manifest.parent.parent
    return manifest.parent


def _manifest_repository(payload: dict[str, Any]) -> str | None:
    value = payload.get("repository")
    if isinstance(value, str):
        return value.rstrip("/")
    if isinstance(value, dict):
        url = value.get("url")
        return str(url).rstrip("/") if url else None
    homepage = payload.get("homepage")
    return str(homepage).rstrip("/") if homepage else None


def _normalize_repository(value: str | None) -> str | None:
    if not value:
        return None
    result = value.strip().rstrip("/")
    if result.endswith(".git"):
        result = result[:-4]
    return result.lower()


def _read_git_revision(plugin_root: Path) -> str | None:
    """Read a local Git HEAD without invoking Git or mutating the provider."""

    git = plugin_root / ".git"
    if git.is_file():
        try:
            text = git.read_text(encoding="utf-8").strip()
        except OSError:
            return None
        if text.startswith("gitdir:"):
            git = (plugin_root / text.split(":", 1)[1].strip()).resolve()
    head = git / "HEAD"
    if not head.is_file():
        return None
    try:
        value = head.read_text(encoding="utf-8").strip()
    except OSError:
        return None
    if not value.startswith("ref:"):
        return value or None
    ref = value.split(":", 1)[1].strip()
    ref_file = git / ref
    if ref_file.is_file():
        try:
            return ref_file.read_text(encoding="utf-8").strip() or None
        except OSError:
            return None
    packed = git / "packed-refs"
    if packed.is_file():
        try:
            for line in packed.read_text(encoding="utf-8").splitlines():
                if line.startswith("#") or line.startswith("^") or " " not in line:
                    continue
                revision, name = line.split(" ", 1)
                if name.strip() == ref:
                    return revision.strip()
        except OSError:
            pass
    return None


def _skill_root_from_manifest(plugin_root: Path, payload: dict[str, Any]) -> Path:
    raw = payload.get("skills", "./skills")
    if isinstance(raw, list):
        raw = raw[0] if raw else "./skills"
    if not isinstance(raw, str):
        raw = "./skills"
    return (plugin_root / raw).resolve()


def discover_provider_instances(provider_roots: list[Path]) -> list[dict[str, Any]]:
    """Discover plugin instances with provenance-preserving manifests."""

    manifests: list[Path] = []
    seen: set[str] = set()
    for root in provider_roots:
        if not root.is_dir():
            continue
        patterns = ("plugin.json", ".codex-plugin/plugin.json", ".claude-plugin/plugin.json")
        for pattern in patterns:
            for manifest in root.rglob(pattern):
                if not manifest.is_file():
                    continue
                key = str(manifest.resolve())
                if key in seen:
                    continue
                seen.add(key)
                manifests.append(manifest)

    instances: list[dict[str, Any]] = []
    for manifest in sorted(manifests):
        try:
            payload = load_json(manifest)
        except (OSError, json.JSONDecodeError):
            continue
        name = payload.get("name")
        if not isinstance(name, str) or not name.strip():
            continue
        plugin_root = _manifest_plugin_root(manifest)
        skill_root = _skill_root_from_manifest(plugin_root, payload)
        skill_names: list[str] = []
        if skill_root.is_dir():
            for child in skill_root.iterdir():
                if child.is_dir() and (child / "SKILL.md").is_file():
                    skill_names.append(child.name)
        instances.append(
            {
                "name": name.strip(),
                "repository": _manifest_repository(payload),
                "version": str(payload.get("version")) if payload.get("version") is not None else None,
                "revision": _read_git_revision(plugin_root),
                "manifest": str(manifest),
                "plugin_root": str(plugin_root),
                "skill_root": str(skill_root),
                "skills": sorted(skill_names),
            }
        )
    return instances


def provider_matches_instance(provider: dict[str, Any], instance: dict[str, Any]) -> bool:
    identity = provider.get("manifest_identity", {})
    names = {str(name).lower() for name in identity.get("names", [])}
    repositories = {
        normalized
        for value in identity.get("repositories", [])
        if (normalized := _normalize_repository(str(value)))
    }
    if names and str(instance.get("name", "")).lower() not in names:
        return False
    instance_repo = _normalize_repository(instance.get("repository"))
    if repositories:
        if instance_repo is None or instance_repo not in repositories:
            return False
    return bool(names or repositories)


def _version_parts(value: str | None) -> tuple[tuple[int, ...], str] | None:
    if not value:
        return None
    match = re.match(r"^v?(\d+(?:\.\d+)*)(.*)$", value.strip())
    if not match:
        return None
    numbers = tuple(int(part) for part in match.group(1).split("."))
    return numbers, match.group(2).strip()


def compatibility_relation(installed: str | None, tested: str | None) -> str:
    left = _version_parts(installed)
    right = _version_parts(tested)
    if left is None or right is None:
        return "unknown"
    left_numbers, left_suffix = left
    right_numbers, right_suffix = right
    width = max(len(left_numbers), len(right_numbers))
    left_numbers += (0,) * (width - len(left_numbers))
    right_numbers += (0,) * (width - len(right_numbers))
    if left_numbers != right_numbers:
        return "newer-than-tested" if left_numbers > right_numbers else "older-than-tested"
    if left_suffix == right_suffix:
        return "same-as-tested"
    if left_suffix and not right_suffix:
        return "prerelease-of-tested"
    return "different-from-tested"


def revision_relation(installed: str | None, tested: str | None) -> str:
    if not installed or not tested:
        return "unknown"
    return "same-as-tested" if installed == tested else "differs-from-tested"


def instance_compatibility(
    version: str | None,
    revision: str | None,
    tested: dict[str, Any],
) -> str:
    version_relation = compatibility_relation(version, tested.get("version"))
    if version_relation == "same-as-tested" and revision and tested.get("revision"):
        if revision != tested["revision"]:
            return "same-version-different-revision"
    return version_relation


def detect_runtime(def detect_runtime(config: dict[str, Any], explicit: str) -> str:
    if explicit != "auto":
        return explicit
    configured = (
        config.get("agent_runtime", {}).get("current_runtime", "auto")
        if isinstance(config.get("agent_runtime"), dict)
        else "auto"
    )
    if configured and configured != "auto":
        return str(configured).lower()
    env_runtime = os.environ.get("COFERLANDIA_AGENT_RUNTIME", "").strip().lower()
    if env_runtime:
        return env_runtime
    env_hints = [
        ("codex", bool(os.environ.get("CODEX_HOME"))),
        ("claude", bool(os.environ.get("CLAUDE_CONFIG_DIR") or os.environ.get("CLAUDECODE"))),
        ("gemini", bool(os.environ.get("GEMINI_CLI_HOME"))),
    ]
    hinted = [name for name, present in env_hints if present]
    if len(hinted) == 1:
        return hinted[0]
    binaries = [name for name in ("codex", "claude", "gemini") if shutil.which(name)]
    if len(binaries) == 1:
        return binaries[0]
    return "unknown"


def provider_policy(provider: dict[str, Any], config: dict[str, Any]) -> dict[str, list[str]]:
    policy = {
        key: list(provider.get("default_policy", {}).get(key, []))
        for key in ("required", "recommended", "optional", "never_request")
    }
    if provider["id"] == "superpowers":
        legacy = config.get("superpowers")
        if isinstance(legacy, dict):
            policy["required"] = list(legacy.get("required_skills", policy["required"]))
            policy["optional"] = list(legacy.get("optional_skills", policy["optional"]))
    return policy


def recipe_for(provider: dict[str, Any], runtime: str) -> dict[str, Any] | None:
    recipes = provider.get("install_recipes", {})
    return recipes.get(runtime) or recipes.get("generic")


def provider_claimed_names(
    provider: dict[str, Any],
    policy: dict[str, list[str]],
) -> set[str]:
    names = set(provider.get("sentinel_skills", []))
    for values in policy.values():
        names.update(values)
    return names


def build_provider_result(
    provider: dict[str, Any],
    policy: dict[str, list[str]],
    runtime: str,
    flat_locations: dict[str, list[str]],
    instances: list[dict[str, Any]],
    ambiguous_names: set[str],
) -> dict[str, Any]:
    tested = provider.get("tested", {})
    matching_instances = [
        dict(item) for item in instances if provider_matches_instance(provider, item)
    ]
    for item in matching_instances:
        item["compatibility"] = instance_compatibility(
            item.get("version"), item.get("revision"), tested
        )
        item["revision_compatibility"] = revision_relation(
            item.get("revision"), tested.get("revision")
        )

    instance_skill_sets = [set(item.get("skills", [])) for item in matching_instances]
    if len(instance_skill_sets) == 1:
        verified_skills = set(instance_skill_sets[0])
    elif instance_skill_sets:
        verified_skills = set.intersection(*instance_skill_sets)
    else:
        verified_skills = set()
    all_instance_skills = set().union(*instance_skill_sets) if instance_skill_sets else set()
    ambiguous_instance_skills = all_instance_skills - verified_skills

    verified_locations: dict[str, list[str]] = {}
    for instance in matching_instances:
        skill_root = Path(instance["skill_root"])
        for skill in verified_skills:
            location = skill_root / skill
            if location.is_dir():
                verified_locations.setdefault(skill, []).append(str(location))

    tracked = provider_claimed_names(provider, policy)
    presence = (
        "verified"
        if len(matching_instances) == 1
        else "ambiguous-multiple-instances"
        if matching_instances
        else "missing"
    )
    available_skills = set(verified_skills)

    legacy_available: set[str] = set()
    if not matching_instances and provider.get("allow_legacy_flat_detection"):
        legacy_names = (
            set(policy["required"])
            | set(policy["optional"])
            | set(provider.get("sentinel_skills", []))
        )
        safe_legacy_names = legacy_names - ambiguous_names
        legacy_available = safe_legacy_names & set(flat_locations)
        if legacy_available:
            presence = "legacy-flat-unverified"
            available_skills.update(legacy_available)

    discovery_roots = {
        str(Path(instance["skill_root"]))
        for instance in matching_instances
        if instance.get("skill_root")
    }
    locations = {
        name: sorted(set(values))
        for name, values in verified_locations.items()
        if name in available_skills
    }
    if presence == "legacy-flat-unverified":
        for name in legacy_available:
            locations[name] = sorted(set(flat_locations.get(name, [])))
            for location in locations[name]:
                discovery_roots.add(str(Path(location).parent))

    flat_tracked = tracked & set(flat_locations)
    unverified_matches = sorted(flat_tracked - legacy_available)
    ambiguous_flat = sorted((tracked & ambiguous_names) & set(flat_locations))
    required_missing = sorted(set(policy["required"]) - available_skills)
    recommended_missing = sorted(set(policy["recommended"]) - available_skills)
    optional_missing = sorted(set(policy["optional"]) - available_skills)

    provider_present = bool(matching_instances) or presence == "legacy-flat-unverified"
    if required_missing:
        status = "partial" if provider_present else "missing"
    elif policy["recommended"] and recommended_missing:
        status = "partial" if provider_present else "missing"
    else:
        status = "ok" if provider_present or not policy["required"] else "missing"

    selected_recipe = recipe_for(provider, runtime)
    installation_supported = bool(
        selected_recipe and selected_recipe.get("supported", True)
    )
    installation_reason = None
    if selected_recipe and not installation_supported:
        installation_reason = selected_recipe.get("reason") or "unsupported verification path"
    elif not selected_recipe:
        installation_reason = "no reviewed installation recipe for this runtime"

    install_action: dict[str, Any] | None = None
    if status != "ok" and selected_recipe and installation_supported:
        install_action = {
            "requires_user_approval": True,
            "scope": "provider",
            "execution": selected_recipe["execution"],
        }
        if policy["never_request"]:
            install_action["warnings"] = [
                "Provider installation also exposes lifecycle skills that Coferlandia "
                "will never auto-request: " + ", ".join(sorted(policy["never_request"]))
            ]
        if "commands" in selected_recipe:
            install_action["commands"] = selected_recipe["commands"]
        if "steps" in selected_recipe:
            install_action["steps"] = selected_recipe["steps"]

    primary = matching_instances[0] if len(matching_instances) == 1 else None
    installed_version = primary.get("version") if primary else None
    installed_revision = primary.get("revision") if primary else None
    installed_compatibility = (
        primary["compatibility"]
        if primary
        else "ambiguous-multiple-instances"
        if matching_instances
        else "unknown"
    )
    installed_revision_relation = (
        primary["revision_compatibility"]
        if primary
        else "ambiguous-multiple-instances"
        if matching_instances
        else "unknown"
    )

    return {
        "provider_id": provider["id"],
        "display_name": provider["display_name"],
        "status": status,
        "present": provider_present,
        "presence": presence,
        "repository_url": provider["repository_url"],
        "documentation_url": provider.get("documentation_url", provider["repository_url"]),
        "license": provider.get("license"),
        "tested": tested,
        "installed": {
            "version": installed_version,
            "revision": installed_revision,
            "compatibility": installed_compatibility,
            "revision_compatibility": installed_revision_relation,
        },
        "instances": matching_instances,
        "roots": sorted(discovery_roots),
        "runtime": runtime,
        "policy": policy,
        "skills": {
            "available": sorted(available_skills & tracked),
            "locations": {
                name: locations.get(name, [])
                for name in sorted(available_skills & tracked)
            },
            "required_available": sorted(set(policy["required"]) & available_skills),
            "required_missing": required_missing,
            "recommended_available": sorted(set(policy["recommended"]) & available_skills),
            "recommended_missing": recommended_missing,
            "optional_available": sorted(set(policy["optional"]) & available_skills),
            "optional_missing": optional_missing,
            "unverified_name_matches": unverified_matches,
            "ambiguous_conflicting_names_present": sorted(
                set(ambiguous_flat)
                | (set(policy["never_request"]) & set(flat_locations))
            ),
            "ambiguous_instance_skills": sorted(ambiguous_instance_skills & tracked),
        },
        "installation": {
            "supported": installation_supported,
            "reason": installation_reason,
        },
        "install_action": install_action,
        "verification": (
            selected_recipe.get("verification")
            if selected_recipe and installation_supported
            else None
        ),
        "verify_action": {
            "kind": "rerun-provider-resolution",
            "provider_id": provider["id"],
        },
    }


def aggregate_counts(def aggregate_counts(providers: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    summary: dict[str, dict[str, int]] = {}
    for level in ("required", "recommended", "optional"):
        total = 0
        available = 0
        for provider in providers:
            policy = provider["policy"][level]
            total += len(policy)
            available += len(provider["skills"][f"{level}_available"])
        summary[level] = {
            "available": available,
            "total": total,
            "missing": total - available,
        }
    return summary


def build_payload(
    config_path: Path,
    runtime_arg: str,
    skill_roots_arg: list[str] | None,
    provider_roots_arg: list[str] | None,
) -> dict[str, Any]:
    config = load_json(config_path)
    registry = load_json(REGISTRY_PATH)
    runtime = detect_runtime(config, runtime_arg)
    skill_roots = resolve_roots(
        skill_roots_arg,
        "COFERLANDIA_EXTERNAL_SKILL_ROOTS",
        default_skill_roots(runtime),
    )
    provider_roots = resolve_roots(
        provider_roots_arg,
        "COFERLANDIA_EXTERNAL_PROVIDER_ROOTS",
        default_provider_roots(runtime),
    )
    flat_locations = discover_flat_skills(skill_roots)
    instances = discover_provider_instances(provider_roots)
    policies = {
        provider["id"]: provider_policy(provider, config)
        for provider in registry["providers"]
    }
    claims: dict[str, int] = {}
    for provider in registry["providers"]:
        for name in provider_claimed_names(provider, policies[provider["id"]]):
            claims[name] = claims.get(name, 0) + 1
    ambiguous_names = {name for name, count in claims.items() if count > 1}
    providers = [
        build_provider_result(
            provider,
            policies[provider["id"]],
            runtime,
            flat_locations,
            instances,
            ambiguous_names,
        )
        for provider in registry["providers"]
    ]
    return {
        "schema_version": registry["schema_version"],
        "status": "ok" if all(not p["skills"]["required_missing"] for p in providers) else "partial",
        "runtime": runtime,
        "skill_roots": [str(path) for path in skill_roots if path.is_dir()],
        "provider_roots": [str(path) for path in provider_roots if path.is_dir()],
        "summary": aggregate_counts(providers),
        "providers": providers,
        "unowned_skill_names": sorted(flat_locations),
        "read_only": True,
    }


def select_provider(payload: dict[str, Any], provider_id: str) -> dict[str, Any]:
    for provider in payload["providers"]:
        if provider["provider_id"] == provider_id:
            return provider
    raise SystemExit(f"Unknown provider: {provider_id}")


def print_human(payload: dict[str, Any]) -> None:
    print("External skills:")
    print(f"- runtime: {payload['runtime']}")
    for provider in payload["providers"]:
        print(f"- {provider['display_name']}: {provider['status']} ({provider['presence']})")
        print(f"  repository: {provider['repository_url']}")
        if provider.get("license"):
            print(f"  license: {provider['license']}")
        installed = provider.get("installed", {})
        if installed.get("version"):
            print(
                "  installed: "
                f"{installed['version']} ({installed.get('compatibility', 'unknown')})"
            )
        if installed.get("revision"):
            print(
                "  revision: "
                f"{installed['revision']} ({installed.get('revision_compatibility', 'unknown')})"
            )
        if provider["tested"]:
            tested = provider["tested"]
            print(
                "  tested: "
                f"{tested.get('version', 'unknown')} "
                f"({tested.get('revision', 'unknown')})"
            )
        unverified = provider["skills"]["unverified_name_matches"]
        if unverified:
            print(f"  unverified name matches: {', '.join(unverified)}")
        required_missing = provider["skills"]["required_missing"]
        if required_missing:
            print(f"  required missing: {', '.join(required_missing)}")
        missing = provider["skills"]["recommended_missing"]
        if missing:
            print(f"  recommended missing: {', '.join(missing)}")
        if provider.get("verification"):
            print(f"  verification: {provider['verification']}")
        installation = provider.get("installation", {})
        if not installation.get("supported", True) and installation.get("reason"):
            print(f"  install unsupported: {installation['reason']}")
        action = provider.get("install_action")
        if action:
            print("  install: explicit user approval required")
            for command in action.get("commands", []):
                print(f"    {command}")
            for step in action.get("steps", []):
                print(f"    {step}")
            for warning in action.get("warnings", []):
                print(f"    warning: {warning}")


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default=str(CONFIG_TEMPLATE))
    parser.add_argument("--runtime", default="auto")
    parser.add_argument("--skill-root", action="append", dest="skill_roots")
    parser.add_argument("--provider-root", action="append", dest="provider_roots")
    parser.add_argument("--provider")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    payload = build_payload(
        Path(args.config),
        args.runtime.lower(),
        args.skill_roots,
        args.provider_roots,
    )
    result: dict[str, Any] = select_provider(payload, args.provider) if args.provider else payload
    if args.json:
        print(json.dumps(result, indent=2))
    elif args.provider:
        print(f"{result['display_name']}: {result['status']} ({result['presence']})")
        print(f"repository: {result['repository_url']}")
        print(f"runtime: {result['runtime']}")
    else:
        print_human(payload)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
