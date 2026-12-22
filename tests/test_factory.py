"""Configurable Software Factory. The AC-0x names are the acceptance criteria of SS-006."""
import json
from pathlib import Path

import pytest
import yaml

from sindri.core import presets

ROOT = Path(__file__).resolve().parent.parent
FACTORY = {
    "schema_version": 1,
    "request": "Build a catalogue with an API and a web client",
    "type": "greenfield",
    "complexity": "high",
    "scope": "system",
    "ambiguity": "low",
    "paths": [],
    "modules": [],
    "risks": {name: "no" for name in (
        "authentication", "authorization", "secrets", "payments", "critical_data",
        "migrations", "public_contract", "infrastructure")},
    "evidence": [{"source": "docs", "detail": "the request asks for a new system"}],
}
SENSITIVE = {
    **FACTORY,
    "request": "Add login with a password",
    "type": "feature",
    "complexity": "high",
    "scope": "module",
    "paths": ["src/app.py"],
    "risks": {**FACTORY["risks"], "authentication": "yes"},
    "evidence": [{"source": "code", "detail": "there is no login module yet"}],
}
TEAM = """id: team
version: 2
description: Team preset used by the tests.
strategy: factory
request_types: [greenfield, feature, unknown]
stages: [intake, specify, plan, milestone, tasks, implement, validate, review, deliver]
artifacts: [spec.md, plan.md, milestone.md, tasks.md, work-units.json, review.md, delivery.md]
gates: [approval, tests, code_review, security]
approvals: [work_units]
"""


@pytest.fixture
def repo(project):
    project.write("sindri.yaml", "version: 1\ncommands:\n  test: python3 -c 'print(1)'\n")
    project.write("src/app.py", "VALUE = 1\n")
    project.write("factory.json", json.dumps(FACTORY))
    project.write("sensitive.json", json.dumps(SENSITIVE))
    return project


def test_ac01_selected_preset_shows_stages_gates_and_strategy(repo):
    shown = repo.json("start", "--input", "factory.json", "--workflow", "factory")
    assert shown["strategy"] == "factory"
    assert shown["preset"]["id"] == "factory"
    assert shown["steps"][-1] == "deliver" and "milestone" in shown["steps"]
    assert set(shown["gates"]) >= {"approval", "tests", "code_review", "security"}
    assert "approve" in shown["next"]
    assert not (repo.root / "specs").exists()
    listed = repo.run("preset", "list")
    assert "quick" in listed and "structured" in listed and "team" in listed


def test_ac02_invalid_presets_are_rejected(repo):
    folder = repo.root / ".sindri/workflows"
    folder.mkdir(parents=True)
    cases = {
        "broken.yaml": "id: [\n",
        "weird.yaml": TEAM.replace("id: team", "id: weird").replace("milestone, ", "deploy, "),
        "shell.yaml": TEAM.replace("id: team", "id: shell") + "commands: [rm -rf /]\n",
        "loose.yaml": TEAM.replace("id: team", "id: loose").replace(
            "gates: [approval, tests, code_review, security]", "gates: [approval]"),
    }
    for name, text in cases.items():
        (folder / name).write_text(text, encoding="utf-8")
        repo.run("preset", "show", Path(name).stem, code=1)
    repo.run("start", "--input", "factory.json", "--workflow", "shell", code=1)
    assert "arbitrary execution" in repo.err or "Invalid workflow" in repo.err
    repo.write(".sindri/workflows/team.yaml", TEAM)
    loaded = presets.load("team", repo.root)
    assert loaded["source"] == "custom" and loaded["version"] == 2
    assert set(loaded["gates"]) >= set(presets.GATES)


def test_ac02_policy_rejects_an_odd_preset_for_a_sensitive_change(repo):
    repo.run("start", "--input", "sensitive.json", "--workflow", "quick", code=1)
    assert "does not allow" in repo.err
    repo.run("start", "--input", "sensitive.json", "--strategy", "odd", code=1)


def test_ac03_factory_reuses_one_feature_and_the_existing_flow(repo):
    repo.run("start", "--input", "factory.json", "--strategy", "factory")
    repo.run("workflow", "approve")
    record = json.loads(repo.read(".sindri/workflows/WF-001/change.json"))
    feature = record["feature"]
    assert feature and (repo.root / "specs" / feature / "spec.md").is_file()
    assert len(list((repo.root / "specs").iterdir())) == 1
    repo.run("workflow", "advance")
    repo.run("workflow", "advance")
    specs = list((repo.root / "specs").glob("*/spec.md"))
    assert len(specs) == 1
    shown = repo.json("workflow", "show")
    assert shown["feature"] == feature
    assert "specify" in shown["next"] or shown["stage"] in shown["steps"]


def test_ac04_failed_check_or_changed_preset_blocks_delivery(repo):
    repo.write(".sindri/workflows/team.yaml", TEAM)
    repo.run("start", "--input", "factory.json", "--workflow", "team")
    repo.run("workflow", "approve")
    repo.run("workflow", "deliver", code=1)
    assert "blocked" in repo.err.lower() or "approval" in repo.run("workflow", "check", code=1)
    repo.write(".sindri/workflows/team.yaml", TEAM.replace("version: 2", "version: 3"))
    resumed = repo.json("workflow", "show")
    assert resumed["record"]["approval"] is None or "approve" in resumed["next"]
    repo.run("workflow", "advance", code=1)
    assert "approve" in repo.err or "preset" in repo.err


def test_ac04_unmet_dependency_is_reported(repo):
    repo.run("start", "--input", "factory.json")
    repo.run("workflow", "approve")
    feature = json.loads(repo.read(".sindri/workflows/WF-001/change.json"))["feature"]
    repo.write(f"specs/{feature}/work-units.json", json.dumps({"work_units": [
        {"id": "WU-001", "title": "API", "tasks": ["T001"], "requirements": ["FR-001"],
         "files": [{"path": "src/app.py", "action": "modify"}],
         "acceptance": ["API exists"], "tests": ["tests/test_app.py"]},
        {"id": "WU-002", "title": "Web", "tasks": ["T002"], "requirements": ["FR-001"],
         "files": [{"path": "src/app.py", "action": "modify"}], "depends_on": ["WU-001"],
         "acceptance": ["Web exists"], "tests": ["tests/test_app.py"]},
    ]}))
    report = repo.run("workflow", "check", code=1)
    assert "WU-002" in report and "WU-001" in report


def test_ac05_resume_does_not_duplicate_and_does_not_publish(repo):
    repo.git("init")
    repo.run("start", "--input", "factory.json")
    repo.run("workflow", "approve")
    first = json.loads(repo.read(".sindri/workflows/WF-001/change.json"))["feature"]
    repo.run("workflow", "advance")
    before = sorted(p.name for p in (repo.root / "specs" / first).iterdir())
    repo.run("start", "--resume", "WF-001")
    repo.run("workflow", "resume")
    repo.run("workflow", "advance")
    record = json.loads(repo.read(".sindri/workflows/WF-001/change.json"))
    assert record["feature"] == first
    assert len(list((repo.root / "specs").iterdir())) == 1
    assert len(list((repo.root / ".sindri/workflows").glob("WF-*"))) == 1
    after = sorted(p.name for p in (repo.root / "specs" / first).iterdir())
    assert after.count("plan.md") <= 1 and after.count("milestone.md") <= 1
    assert set(before) <= set(after)
    status = repo.run("workflow", "deliver", code=1)
    assert "commit" not in status.lower()
    log = repo.root / ".git"
    assert log.exists()


def test_ac06_legacy_config_and_packaged_presets(repo):
    repo.write("sindri.yaml", "version: 1\n")
    repo.run("configure")
    assert repo.json("preset", "show", "quick")["id"] == "quick"
    builtin = Path(presets.__file__).resolve().parent.parent / "workflows"
    assert {path.stem for path in builtin.glob("*.yaml")} >= {"quick", "structured", "factory", "team"}
    for path in builtin.glob("*.yaml"):
        assert presets.validate(yaml.safe_load(path.read_text(encoding="utf-8")), path.stem) == []
    repo.run("feature", "new", "Legacy feature", "--no-branch")
    assert (repo.root / "specs").is_dir()


def test_configured_factory_preset_does_not_replace_an_odd_decision(repo):
    odd = {
        **SENSITIVE,
        "request": "Round the discount",
        "type": "bugfix",
        "complexity": "low",
        "scope": "local",
        "risks": {name: "no" for name in SENSITIVE["risks"]},
        "evidence": [{"source": "code", "detail": "app.py returns the raw value"}],
    }
    repo.write("odd.json", json.dumps(odd))
    repo.write("sindri.yaml", "version: 1\ncommands:\n  test: python3 -c 'print(1)'\n"
               "adaptive:\n  workflow: team\n")
    shown = repo.json("start", "--input", "odd.json")
    assert shown["strategy"] == "odd" and shown["preset"]["id"] == "quick"
    repo.run("start", "--input", "odd.json", "--strategy", "odd")


def test_escalation_keeps_the_sdd_feature_and_structured_preset(repo):
    odd = {
        **SENSITIVE,
        "request": "Round the discount",
        "type": "bugfix",
        "complexity": "low",
        "scope": "local",
        "risks": {name: "no" for name in SENSITIVE["risks"]},
        "evidence": [{"source": "code", "detail": "app.py returns the raw value"}],
    }
    repo.write("odd.json", json.dumps(odd))
    repo.run("start", "--input", "odd.json")
    repo.run("workflow", "scope", "--accept", "Rounded down")
    repo.run("workflow", "approve")
    repo.run("workflow", "authorize")
    repo.write("src/other.py", "Y = 2\n")
    repo.run("workflow", "check", code=1)
    repo.run("workflow", "escalate")
    shown = repo.json("workflow", "show")
    assert shown["strategy"] == "sdd" and shown["state"] == "escalated"
    assert shown["preset"]["id"] == "structured"
    assert "SDD flow" in shown["next"] and shown["feature"]
    assert len(list((repo.root / "specs").iterdir())) == 1
    repo.run("workflow", "check", code=1)
    assert "approval:" not in repo.run("workflow", "check", code=1)


def test_custom_preset_symlink_cannot_leave_the_project(repo, tmp_path):
    outside = tmp_path / "secret.yaml"
    outside.write_text(TEAM.replace("id: team", "id: leak"), encoding="utf-8")
    folder = repo.root / ".sindri/workflows"
    folder.mkdir(parents=True)
    (folder / "leak.yaml").symlink_to(outside)
    repo.run("preset", "show", "leak", code=1)
    assert "symlink" in repo.err or "Unsafe path" in repo.err


def test_failed_factory_validation_blocks_delivery(repo):
    repo.write("sindri.yaml", "version: 1\ncommands:\n  test: python3 -c 'raise SystemExit(2)'\n")
    repo.run("start", "--input", "factory.json")
    repo.run("workflow", "approve")
    feature = json.loads(repo.read(".sindri/workflows/WF-001/change.json"))["feature"]
    repo.write(f"specs/{feature}/spec.md",
               "# Spec\n1. **Given** a **When** b **Then** c\n- **FR-001**: MUST list\n- **SC-001**: works\n")
    repo.write(f"specs/{feature}/plan.md", "# Plan\nUse a module.\n")
    repo.write(f"specs/{feature}/milestone.md", "# Milestones\n- [x] M1: done\n")
    repo.write(f"specs/{feature}/tasks.md", "- [x] T001 [US1] List in src/app.py (FR-001)\n")
    repo.write("tests/test_app.py", "def test_ok():\n    assert True\n")
    repo.write(f"specs/{feature}/work-units.json", json.dumps({"work_units": [{
        "id": "WU-001", "title": "List", "tasks": ["T001"], "requirements": ["FR-001"],
        "files": [{"path": "src/app.py", "action": "modify"}],
        "acceptance": ["lists"], "tests": ["tests/test_app.py"], "status": "done"}]}))
    repo.run("wu", "approve")
    repo.run("workflow", "validate", code=1)
    report = repo.run("workflow", "deliver", code=1)
    assert "validation" in report or "validation" in repo.err


def test_examples_are_selectable():
    for name in ("factory-small", "factory-monorepo", "factory-modules"):
        assert (ROOT / "examples" / name / "sindri.yaml").is_file()
        assert (ROOT / "examples" / name / "assessment.json").is_file()
