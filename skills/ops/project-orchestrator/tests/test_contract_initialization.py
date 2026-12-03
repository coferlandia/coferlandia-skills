"""Contract-store initialization tests for project-orchestrator v2."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

from project_orchestrator_cli.contract_initialization import initialize_local_manifest, initialize_local_spec
from project_orchestrator_cli.contracts import DependencyError, OrchestratorError, ValidationError
from project_orchestrator_cli.github_service import GitHubService, IssueRef
from project_orchestrator_cli.materialization import ANALYSIS_MARKER, materialize_github_epic

GITHUB_STRATEGY = """## Execution Strategy

Tracking: GitHub
Decomposition: Analyst
Execution: Project Orchestrator
Worker profile: Basic coding agents
Review: Per-task + final Epic review
Integration: Single PR / squash merge
"""

LOCAL_STRATEGY = GITHUB_STRATEGY.replace("Tracking: GitHub", "Tracking: local fallback")
DIRECT_GITHUB_STRATEGY = GITHUB_STRATEGY.replace("Decomposition: Analyst", "Decomposition: none").replace(
    "Worker profile: Basic coding agents", "Worker profile: capable coding agent"
)


def read_materialization_source() -> str:
    return (SKILL / "scripts/project_orchestrator_cli/materialization.py").read_text(encoding="utf-8")


class FakeGitHub:
    def __init__(self) -> None:
        self.issues: list[dict] = []
        self.comments_by_issue: dict[int, list[dict]] = {}
        self.next_number = 40
        self.native_links: list[tuple] = []
        self.project_items: list[int] = []
        self.labels_by_issue: dict[int, list[str]] = {}
        self.native_types_by_issue: dict[int, str] = {}
        self.available_native_types: set[str] | None = {"Epic", "Task", "Bug"}
        self.sub_issue_supported = True
        self.issue_calls = 0
        self.repository_calls = 0

    def repository_name(self) -> str:
        self.repository_calls += 1
        return "acme/repo"

    def resolve_issue_ref(self, raw: str) -> IssueRef:
        return IssueRef("acme/repo", 1)

    def issue(self, ref: IssueRef) -> dict:
        self.issue_calls += 1
        if ref.number == 1 and not self.issues:
            return {"number": 1, "title": "Epic", "body": GITHUB_STRATEGY, "state": "OPEN", "updatedAt": "t1"}
        for item in self.issues:
            if item["number"] == ref.number:
                return item
        raise AssertionError(ref)

    def comments(self, ref: IssueRef) -> list[dict]:
        return self.comments_by_issue.get(ref.number, [])

    def child_issues(self, ref: IssueRef) -> list[dict]:
        if ref.number == 1 and not self.issues:
            return [{"number": 2, "title": "Task", "body": "## Dependencies\nNone.\n", "state": "OPEN", "updatedAt": "t1"}]
        return [item for item in self.issues if f"Parent Epic: #{ref.number}" in str(item.get("body") or "")]

    def list_issues(self, repository: str) -> list[dict]:
        return self.issues

    def create_issue(self, repository: str, *, title: str, body: str, labels=None) -> dict:
        item = {
            "id": 1000 + self.next_number,
            "number": self.next_number,
            "title": title,
            "body": body,
            "state": "OPEN",
            "url": f"https://github.test/{self.next_number}",
            "parent": None,
        }
        self.next_number += 1
        if labels:
            self.labels_by_issue[item["number"]] = list(labels)
        return item

    def try_add_issue_label(self, ref: IssueRef, label: str) -> bool:
        labels = self.labels_by_issue.setdefault(ref.number, [])
        if label not in labels:
            labels.append(label)
        for item in self.issues:
            if item["number"] == ref.number:
                issue_labels = item.setdefault("labels", [])
                if not any(existing.get("name") == label for existing in issue_labels):
                    issue_labels.append({"name": label})
                break
        return True

    def ensure_issue_label(self, ref: IssueRef, label: str) -> None:
        self.try_add_issue_label(ref, label)

    def try_set_issue_type(self, ref: IssueRef, work_item_type: str) -> bool:
        native = {"epic": "Epic", "task": "Task", "bug": "Bug"}[work_item_type]
        if self.available_native_types is None or native not in self.available_native_types:
            return False
        self.native_types_by_issue[ref.number] = native
        return True

    def try_add_sub_issue(self, repository: str, epic_number: int, task_number: int) -> bool:
        if not self.sub_issue_supported:
            return False
        self.native_links.append((repository, epic_number, task_number))
        return True

    def existing_comment_with_marker(self, ref: IssueRef, marker: str) -> dict | None:
        return next((comment for comment in self.comments(ref) if marker in str(comment.get("body") or "")), None)

    def ensure_issue_comment(self, ref: IssueRef, marker: str, body: str) -> dict:
        existing = self.existing_comment_with_marker(ref, marker)
        if existing:
            return existing
        value = {"id": len(self.comments(ref)) + 1, "body": f"{marker}\n\n{body}"}
        self.comments_by_issue.setdefault(ref.number, []).append(value)
        return value

    def ensure_project_item(self, owner: str, number: int, url: str, issue_number: int) -> dict:
        self.project_items.append(issue_number)
        return {}


def write_local(root: Path, *, strategy: str = GITHUB_STRATEGY, task_count: int = 1) -> Path:
    work = root / ".agent" / "work-items" / "demo"
    (work / "tasks").mkdir(parents=True)
    (work / "EPIC.md").write_text(f"# Demo Epic\n\n{strategy}", encoding="utf-8")
    (work / "ANALYSIS.md").write_text("# Analysis\n\nUse existing boundaries.\n", encoding="utf-8")
    tasks = []
    for index in range(1, task_count + 1):
        task_id = f"TASK-{index:03d}"
        task_path = work / "tasks" / f"{task_id}.md"
        task_path.write_text(f"# Implement thing {index}\n\n## Dependencies\nNone.\n", encoding="utf-8")
        tasks.append({"id": task_id, "title": f"Implement thing {index}", "path": str(task_path.relative_to(root)), "depends_on": []})
    tracking = "GitHub" if "Tracking: GitHub" in strategy else "local fallback"
    decomposition = "none" if "Decomposition: none" in strategy else "Analyst"
    mode = "direct-plan" if decomposition == "none" else "task-execution"
    if mode == "direct-plan":
        tasks = [{"id": "DIRECT-PLAN", "title": "Demo Epic", "path": str((work / "EPIC.md").relative_to(root)), "depends_on": []}]
    manifest = {
        "schema_version": 2,
        "execution_mode": mode,
        "execution_strategy": {
            "tracking": tracking,
            "decomposition": decomposition,
            "execution": "Project Orchestrator",
            "worker_profile": "capable coding agent" if decomposition == "none" else "Basic coding agents",
            "review": "Per-task + final Epic review",
            "integration": "Single PR / squash merge",
        },
        "source": {"kind": "local"},
        "epic": {"id": "EPIC-demo", "title": "Demo Epic", "path": str((work / "EPIC.md").relative_to(root))},
        "tasks": tasks,
    }
    path = work / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


class ContractInitializationTests(unittest.TestCase):
    def test_github_to_local_includes_canonical_analysis_and_freezes_snapshot(self) -> None:
        repo = Path(tempfile.mkdtemp())
        service = FakeGitHub()
        coverage = {
            "version": 1,
            "requirements": [
                {
                    "id": "REQ-001",
                    "source": "Implement the task contract.",
                    "disposition": "assigned",
                    "tasks": ["TASK-2"],
                }
            ],
        }
        service.comments_by_issue[1] = [{
            "id": 9,
            "body": (
                f"{ANALYSIS_MARKER}\n\n# Findings\n\n"
                "<!-- coferlandia-contract-coverage:v1 -->\n"
                + ("`" * 3) + "json\n"
                + json.dumps(coverage)
                + "\n" + ("`" * 3)
            ),
        }]
        manifest = materialize_github_epic(repo, "#1", service)
        self.assertTrue((repo / ".agent/work-items/epic-1/ANALYSIS.md").is_file())
        self.assertEqual(manifest["source"]["origin"], "github")
        self.assertTrue(manifest["source"]["initial_materialization_complete"])
        self.assertEqual(service.issue_calls, 1)
        self.assertNotIn("verify_github_freshness", read_materialization_source())

    def test_local_to_github_creates_marked_contracts_and_analysis(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        service = FakeGitHub()
        result = initialize_local_manifest(repo, path, service=service)
        value = json.loads(path.read_text(encoding="utf-8"))
        self.assertEqual(value["source"]["kind"], "github")
        self.assertEqual(value["source"]["origin"], "local")
        self.assertEqual(len(service.issues), 2)
        self.assertIn("coferlandia-contract-id: epic:EPIC-demo", service.issues[0]["body"])
        self.assertIn("Parent Epic: #40", service.issues[1]["body"])
        self.assertIsNotNone(service.existing_comment_with_marker(IssueRef("acme/repo", 40), ANALYSIS_MARKER))
        self.assertTrue(result["performed"])
        self.assertTrue(result["created_analysis"])

    def test_local_to_github_classifies_epic_and_default_task(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        service = FakeGitHub()

        initialize_local_manifest(repo, path, service=service)

        self.assertEqual(service.labels_by_issue[40], ["type:epic"])
        self.assertEqual(service.labels_by_issue[41], ["type:task"])
        self.assertEqual(service.native_types_by_issue, {40: "Epic", 41: "Task"})

    def test_explicit_child_bug_classification_is_not_inferred_from_title(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["tasks"][0]["title"] = "Ordinary maintenance"
        manifest["tasks"][0]["work_item_type"] = "bug"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        service = FakeGitHub()

        initialize_local_manifest(repo, path, service=service)

        self.assertEqual(service.labels_by_issue[41], ["type:bug"])
        self.assertEqual(service.native_types_by_issue[41], "Bug")

    def test_native_issue_type_unavailable_preserves_label_fallback(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        service = FakeGitHub()
        service.available_native_types = None

        initialize_local_manifest(repo, path, service=service)

        self.assertEqual(service.labels_by_issue[40], ["type:epic"])
        self.assertEqual(service.labels_by_issue[41], ["type:task"])
        self.assertEqual(service.native_types_by_issue, {})

    def test_recovery_applies_new_native_capability_without_duplicate_issues(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        service = FakeGitHub()
        service.available_native_types = None
        initialize_local_manifest(repo, path, service=service)
        issue_numbers = [item["number"] for item in service.issues]

        service.available_native_types = {"Epic", "Task", "Bug"}
        result = initialize_local_manifest(repo, path, service=service)

        self.assertFalse(result["performed"])
        self.assertEqual([item["number"] for item in service.issues], issue_numbers)
        self.assertEqual(service.native_types_by_issue, {40: "Epic", 41: "Task"})

    def test_native_sub_issue_unavailable_keeps_textual_parent_link(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        service = FakeGitHub()
        service.sub_issue_supported = False

        initialize_local_manifest(repo, path, service=service)

        task = next(item for item in service.issues if item["number"] == 41)
        self.assertIn("Parent Epic: #40", task["body"])
        self.assertEqual(service.native_links, [])

    def test_invalid_child_work_item_type_fails_before_github_mutation(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["tasks"][0]["work_item_type"] = "epic"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        service = FakeGitHub()

        with self.assertRaisesRegex(ValidationError, "work_item_type"):
            initialize_local_manifest(repo, path, service=service)

        self.assertEqual(service.issues, [])

    def test_local_contract_coverage_projects_into_canonical_analysis_comment(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["source"]["contract_revision"] = 2
        manifest["contract_coverage"] = {
            "version": 1,
            "requirements": [
                {
                    "id": "REQ-001",
                    "source": "Preserve the bounded compatibility contract.",
                    "disposition": "assigned",
                    "tasks": ["TASK-001"],
                }
            ],
        }
        path.write_text(json.dumps(manifest), encoding="utf-8")
        service = FakeGitHub()

        initialize_local_manifest(repo, path, service=service)

        comment = service.existing_comment_with_marker(IssueRef("acme/repo", 40), ANALYSIS_MARKER)
        self.assertIsNotNone(comment)
        body = str(comment["body"])
        self.assertIn("<!-- coferlandia-contract-coverage:v1 -->", body)
        self.assertIn('"REQ-001"', body)
        self.assertEqual(body.count("coferlandia-contract-coverage:v1"), 1)

    def test_local_coverage_mismatch_fails_before_github_mutation(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        manifest = json.loads(path.read_text(encoding="utf-8"))
        manifest["source"]["contract_revision"] = 2
        manifest["contract_coverage"] = {
            "version": 1,
            "requirements": [{
                "id": "REQ-001",
                "source": "Authoritative requirement.",
                "disposition": "assigned",
                "tasks": ["TASK-001"],
            }],
        }
        path.write_text(json.dumps(manifest), encoding="utf-8")
        analysis_path = path.parent / "ANALYSIS.md"
        conflicting = {
            "version": 1,
            "requirements": [{
                "id": "REQ-999",
                "source": "Conflicting requirement.",
                "disposition": "assigned",
                "tasks": ["TASK-001"],
            }],
        }
        analysis_path.write_text(
            "# Analysis\n\n<!-- coferlandia-contract-coverage:v1 -->\n"
            + ("`" * 3) + "json\n"
            + json.dumps(conflicting)
            + "\n" + ("`" * 3) + "\n",
            encoding="utf-8",
        )
        service = FakeGitHub()
        with self.assertRaisesRegex(ValidationError, "does not match frozen manifest coverage"):
            initialize_local_manifest(repo, path, service=service)
        self.assertEqual(service.issues, [])
    def test_second_initialization_reuses_issue_mapping_without_new_writes(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        service = FakeGitHub()
        initialize_local_manifest(repo, path, service=service)
        issue_count = len(service.issues)
        comment_count = sum(len(comments) for comments in service.comments_by_issue.values())
        result = initialize_local_manifest(repo, path, service=service)
        self.assertEqual(len(service.issues), issue_count)
        self.assertEqual(sum(len(comments) for comments in service.comments_by_issue.values()), comment_count)
        self.assertFalse(result["performed"])

    def test_partial_retry_recovers_marked_epic_and_creates_only_missing_task(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo, task_count=2)
        service = FakeGitHub()
        epic_marker = "<!-- coferlandia-contract-id: epic:EPIC-demo -->"
        service.issues.append({"id": 1040, "number": 40, "title": "Demo Epic", "body": epic_marker, "state": "OPEN", "url": "https://github.test/40", "parent": None})
        service.next_number = 41
        result = initialize_local_manifest(repo, path, service=service)
        self.assertFalse(result["created_epic"])
        self.assertEqual(result["created_tasks"], [41, 42])
        self.assertEqual(len(service.issues), 3)

    def test_dry_run_performs_no_external_or_manifest_writes(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        service = FakeGitHub()
        before = path.read_text(encoding="utf-8")
        result = initialize_local_manifest(repo, path, service=service, dry_run=True)
        self.assertTrue(result["required"])
        self.assertEqual(service.issues, [])
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_marker_collision_blocks_before_creating_more_issues(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        service = FakeGitHub()
        marker = "<!-- coferlandia-contract-id: epic:EPIC-demo -->"
        service.issues = [{"number": 1, "body": marker}, {"number": 2, "body": marker}]
        with self.assertRaises(ValidationError):
            initialize_local_manifest(repo, path, service=service)
        self.assertEqual(len(service.issues), 2)

    def test_existing_mapping_requires_parent_linkage(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        service = FakeGitHub()
        initialize_local_manifest(repo, path, service=service)
        task = next(item for item in service.issues if "task:TASK-001" in item["body"])
        task["body"] = task["body"].replace("Parent Epic: #40\n", "")
        with self.assertRaises(ValidationError):
            initialize_local_manifest(repo, path, service=service)

    def test_existing_mapping_requires_contract_marker(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo)
        service = FakeGitHub()
        initialize_local_manifest(repo, path, service=service)
        task = next(item for item in service.issues if "task:TASK-001" in item["body"])
        task["body"] = task["body"].replace("<!-- coferlandia-contract-id: task:TASK-001 -->\n", "")
        with self.assertRaises(ValidationError):
            initialize_local_manifest(repo, path, service=service)

    def test_local_fallback_never_resolves_or_writes_github(self) -> None:
        repo = Path(tempfile.mkdtemp())
        path = write_local(repo, strategy=LOCAL_STRATEGY)
        service = FakeGitHub()
        result = initialize_local_manifest(repo, path, service=service)
        self.assertEqual(result["tracking"], "local")
        self.assertEqual(service.repository_calls, 0)
        self.assertEqual(service.issues, [])

    def test_legacy_local_manifest_without_strategy_remains_compatible(self) -> None:
        repo = Path(tempfile.mkdtemp())
        work = repo / ".agent/work-items/legacy"
        (work / "tasks").mkdir(parents=True)
        (work / "EPIC.md").write_text("# Legacy\n", encoding="utf-8")
        (work / "tasks/TASK-A.md").write_text("# A\n", encoding="utf-8")
        manifest = {
            "schema_version": 2,
            "execution_mode": "task-execution",
            "source": {"kind": "local"},
            "epic": {"id": "LEGACY", "path": ".agent/work-items/legacy/EPIC.md"},
            "tasks": [{"id": "TASK-A", "path": ".agent/work-items/legacy/tasks/TASK-A.md", "depends_on": []}],
        }
        path = work / "manifest.json"
        path.write_text(json.dumps(manifest), encoding="utf-8")
        result = initialize_local_manifest(repo, path, service=FakeGitHub())
        self.assertTrue(result["legacy"])
        self.assertEqual(result["tracking"], "local")

    def test_direct_spec_dry_run_reports_required_initialization_without_issue_ids(self) -> None:
        repo = Path(tempfile.mkdtemp())
        spec = repo / "plan.md"
        spec.write_text(f"# Direct plan\n\n{DIRECT_GITHUB_STRATEGY}", encoding="utf-8")
        manifest_path, result = initialize_local_spec(repo, spec, dry_run=True, service=FakeGitHub())
        self.assertIsNone(manifest_path)
        self.assertTrue(result["required"])
        self.assertNotIn("epic_issue", result["manifest"]["source"])
        self.assertFalse((repo / ".agent").exists())


class GitHubLabelFallbackServiceTests(unittest.TestCase):
    def test_missing_fallback_label_is_created_then_applied(self) -> None:
        class MissingLabelService(GitHubService):
            def __init__(self) -> None:
                self.add_attempts = 0
                self.created: list[tuple[str, ...]] = []
                self.applied = False

            def try_add_issue_label(self, ref: IssueRef, label: str) -> bool:
                self.add_attempts += 1
                if self.add_attempts > 1:
                    self.applied = True
                    return True
                return False

            def issue(self, ref: IssueRef) -> dict:
                return {"number": ref.number, "labels": [{"name": "type:task"}] if self.applied else []}

            def _json(self, *args: str):
                self.created.append(tuple(args))
                return {"name": "type:task"}

        service = MissingLabelService()
        service.ensure_issue_label(IssueRef("acme/repo", 7), "type:task")

        self.assertEqual(service.add_attempts, 2)
        self.assertTrue(any("repos/acme/repo/labels" in call for call in service.created))

    def test_silently_dropped_fallback_label_is_permission_failure(self) -> None:
        class SilentLabelService(GitHubService):
            def __init__(self) -> None:
                pass

            def try_add_issue_label(self, ref: IssueRef, label: str) -> bool:
                return True

            def issue(self, ref: IssueRef) -> dict:
                return {"number": ref.number, "labels": []}

        with self.assertRaises(DependencyError):
            SilentLabelService().ensure_issue_label(IssueRef("acme/repo", 7), "type:task")

    def test_fallback_label_creation_dependency_failure_is_hard(self) -> None:
        class DeniedLabelService(GitHubService):
            def __init__(self) -> None:
                pass

            def try_add_issue_label(self, ref: IssueRef, label: str) -> bool:
                return False

            def _json(self, *args: str):
                raise DependencyError("missing scope")

        with self.assertRaises(DependencyError):
            DeniedLabelService().ensure_issue_label(IssueRef("acme/repo", 7), "type:task")


class GitHubIssueTypeServiceTests(unittest.TestCase):
    def test_personal_repo_without_native_issue_types_is_non_fatal(self) -> None:
        class PersonalRepoService(GitHubService):
            def __init__(self) -> None:
                self._issue_types_cache = {}

            def _json(self, *args: str):
                raise OrchestratorError("HTTP 404: Not Found")

        service = PersonalRepoService()
        self.assertIsNone(service.issue_types("personal-owner/repo"))
        self.assertFalse(service.try_set_issue_type(IssueRef("personal-owner/repo", 7), "task"))

    def test_issue_type_auth_scope_failure_remains_hard(self) -> None:
        class AuthFailureService(GitHubService):
            def __init__(self) -> None:
                pass

            def issue_types(self, repository: str):
                raise DependencyError("missing scope")

        with self.assertRaises(DependencyError):
            AuthFailureService().try_set_issue_type(IssueRef("acme/repo", 7), "task")

    def test_silently_dropped_issue_type_is_treated_as_permission_failure(self) -> None:
        class SilentDropService(GitHubService):
            def __init__(self) -> None:
                pass

            def issue_types(self, repository: str):
                return ["Task"]

            def _json(self, *args: str):
                return {"number": 7, "type": None}

        with self.assertRaises(DependencyError):
            SilentDropService().try_set_issue_type(IssueRef("acme/repo", 7), "task")


if __name__ == "__main__":
    unittest.main()
