from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
INSTALLER = ROOT / "_protocol" / "scripts" / "install_global_skills.py"


def run_installer(
    source: Path,
    destinations: list[Path],
    *,
    dry_run: bool = False,
) -> subprocess.CompletedProcess[str]:
    command = [sys.executable, str(INSTALLER), "--source", str(source)]
    for destination in destinations:
        command.extend(["--destination", str(destination)])
    if dry_run:
        command.append("--dry-run")
    return subprocess.run(command, capture_output=True, text=True, check=False)


def _write_source_skill(source: Path, *, skill_text: str = "new") -> None:
    source_skill = source / "engineering" / "software-development"
    source_skill.mkdir(parents=True)
    (source_skill / "SKILL.md").write_text(skill_text, encoding="utf-8")
    (source_skill / "agents").mkdir()
    (source_skill / "agents" / "openai.yaml").write_text("ui", encoding="utf-8")


def test_installer_overwrites_skills_and_removes_legacy_names(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _write_source_skill(source)

    destinations = [tmp_path / "agents" / "skills", tmp_path / "codex" / "skills"]
    for destination in destinations:
        old = destination / "coferlandia-software-dev"
        old.mkdir(parents=True)
        (old / "SKILL.md").write_text("old", encoding="utf-8")
        current = destination / "software-development"
        current.mkdir(parents=True)
        (current / "SKILL.md").write_text("stale", encoding="utf-8")

    result = run_installer(source, destinations)

    assert result.returncode == 0, result.stderr
    for destination in destinations:
        assert not (destination / "coferlandia-software-dev").exists()
        assert (destination / "software-development" / "SKILL.md").read_text(encoding="utf-8") == "new"
        assert (destination / "software-development" / "agents" / "openai.yaml").read_text(encoding="utf-8") == "ui"


def test_installer_preserves_unrelated_skill_directories(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _write_source_skill(source)

    destination = tmp_path / "runtime" / "skills"
    unrelated = destination / "user-owned-skill"
    unrelated.mkdir(parents=True)
    (unrelated / "SKILL.md").write_text("keep-me", encoding="utf-8")

    result = run_installer(source, [destination])

    assert result.returncode == 0, result.stderr
    assert (unrelated / "SKILL.md").read_text(encoding="utf-8") == "keep-me"
    assert (destination / "software-development" / "SKILL.md").read_text(encoding="utf-8") == "new"


def test_installer_second_run_reproduces_same_skill_bytes(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _write_source_skill(source)

    destination = tmp_path / "runtime" / "skills"
    first = run_installer(source, [destination])
    assert first.returncode == 0, first.stderr

    first_skill = (destination / "software-development" / "SKILL.md").read_bytes()
    first_ui = (destination / "software-development" / "agents" / "openai.yaml").read_bytes()

    second = run_installer(source, [destination])
    assert second.returncode == 0, second.stderr

    assert (destination / "software-development" / "SKILL.md").read_bytes() == first_skill
    assert (destination / "software-development" / "agents" / "openai.yaml").read_bytes() == first_ui


def test_installer_dry_run_does_not_mutate_destination(tmp_path: Path) -> None:
    source = tmp_path / "source"
    _write_source_skill(source)

    destination = tmp_path / "runtime" / "skills"
    existing = destination / "software-development"
    existing.mkdir(parents=True)
    (existing / "SKILL.md").write_text("stale", encoding="utf-8")

    result = run_installer(source, [destination], dry_run=True)

    assert result.returncode == 0, result.stderr
    assert (existing / "SKILL.md").read_text(encoding="utf-8") == "stale"
    assert "remove" in result.stdout
    assert "copy" in result.stdout


def test_installer_rejects_missing_source(tmp_path: Path) -> None:
    result = run_installer(tmp_path / "missing", [tmp_path / "destination"])

    assert result.returncode != 0
    assert "source" in result.stderr.lower()
