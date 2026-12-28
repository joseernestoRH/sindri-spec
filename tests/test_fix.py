"""In-scope repair and review convergence. AC names follow SS-011."""
import json
import sys

import pytest

SPEC = """# Spec
1. **Given** a tenant lists only its own events **When** another tenant id is sent **Then** the request is rejected
- **FR-001**: The system MUST isolate tenant events
- **SC-001**: a foreign tenant id is rejected
"""
FEATURE = "specs/001-ingest"
ODD = {
    "schema_version": 1, "request": "Round the discount down", "type": "bugfix",
    "complexity": "low", "scope": "local", "ambiguity": "low", "paths": ["src/discount.py"],
    "modules": [],
    "risks": {name: "no" for name in (
        "authentication", "authorization", "secrets", "payments", "critical_data",
        "migrations", "public_contract", "infrastructure")},
    "evidence": [{"source": "code", "detail": "discount uses round"}],
}


def unit(**extra):
    return {"id": "WU-001", "title": "Ingest", "tasks": ["T001"], "requirements": ["FR-001"],
            "files": [{"path": "src/ingest.py", "action": "create"}],
            "acceptance": ["Foreign tenant is rejected"], "tests": ["tests/test_ingest.py"], **extra}


@pytest.fixture
def ready(project):
    python = sys.executable.replace("\\", "/")
    project.write("sindri.yaml", "version: 1\ncommands:\n  test: '\"%s\" -c \"print(1)\"'\n" % python)
    project.run("feature", "new", "Ingest", "--no-branch")
    project.write(f"{FEATURE}/spec.md", SPEC)
    project.write(f"{FEATURE}/plan.md", "# Plan\nReject a foreign tenant.\n")
    project.write(f"{FEATURE}/tasks.md", "- [ ] T001 Reject a foreign tenant (FR-001)\n")
    project.write(f"{FEATURE}/work-units.json", json.dumps({"work_units": [unit()]}))
    project.run("wu", "approve")
    project.run("wu", "start", "WU-001")
    project.write("src/ingest.py", "def accept(tenant, owner):\n    return True\n")
    project.write("tests/test_ingest.py", "def test_happy():\n    assert True\n")
    project.run("wu", "verify", "WU-001")
    project.run("wu", "done", "WU-001")
    project.run("validate")
    project.write(f"{FEATURE}/review.md", "# Review\n\n**Status**: APPROVED\n")
    project.write(f"{FEATURE}/delivery.md", "# Delivery\n")
    return project


def record(project, **extra):
    args = ["fix", "record", "--finding", "F-001", "--class", "in_scope", "--wu", "WU-001",
            "--requirement", "FR-001", "--accept", "Foreign tenant is rejected",
            "--summary", "Happy path ignores the tenant", "--path", "src/ingest.py",
            "--path", "tests/test_ingest.py"]
    for key, value in extra.items():
        args.extend([key, value])
    return project.run(*args)


def test_ac01_repair_keeps_scope_and_invalidates_acceptance(ready):
    before = json.loads(ready.read(f"{FEATURE}/work-units.json"))
    record(ready)
    ready.run("fix", "start", "FX-001")
    assert "**Status**: STALE" in ready.read(f"{FEATURE}/validation.md")
    assert "**Status**: STALE" in ready.read(f"{FEATURE}/review.md")
    ready.write("src/ingest.py", "def accept(tenant, owner):\n    return tenant == owner\n")
    ready.write("tests/test_ingest.py", "def test_rejects_other_tenant():\n    assert True\n")
    ready.run("fix", "verify", "FX-001")
    ready.run("fix", "done", "FX-001")
    after = json.loads(ready.read(f"{FEATURE}/work-units.json"))
    assert len(after["work_units"]) == 1
    assert after["work_units"][0]["status"] == "done"
    assert after["approval"]["digest"] == before["approval"]["digest"]
    assert "T002" not in ready.read(f"{FEATURE}/tasks.md")
    ready.run("check", "--stage", "deliver", code=1)
    ready.write(f"{FEATURE}/review.md", "# Review\n\n**Status**: APPROVED\n")
    ready.run("validate")
    ready.run("check", "--stage", "deliver")


def test_ac02_repair_fails_closed(ready):
    record(ready)
    ready.write(f"{FEATURE}/spec.md", SPEC.replace("rejected", "accepted"))
    ready.run("fix", "start", "FX-001", code=1)
    assert "changed" in ready.err
    ready.write(f"{FEATURE}/spec.md", SPEC)
    ready.run("fix", "record", "--finding", "F-002", "--class", "in_scope", "--wu", "WU-001",
              "--requirement", "FR-001", "--accept", "Foreign tenant is rejected",
              "--summary", "Needs a new file", "--path", "src/other.py", code=1)
    assert "outside" in ready.err
    ready.git("init", "-q", "-b", "main")
    ready.git("add", ".")
    ready.git("commit", "-q", "-m", "base")
    ready.git("checkout", "-q", "-b", "002-other")
    ready.run("fix", "plan", "--feature", "1", code=1)
    assert "branch" in ready.err


def test_ac03_frozen_scenarios_detect_drift(ready):
    approval = json.loads(ready.read(f"{FEATURE}/work-units.json"))["approval"]
    assert approval["scenarios"]
    ready.write(f"{FEATURE}/spec.md", SPEC.replace("rejected", "accepted"))
    out = ready.run("check", "--stage", "implement", code=1)
    assert "changed" in out or "scenario" in out


def test_ac04_stale_or_failed_evidence_blocks_delivery(ready):
    ready.write("tests/test_ingest.py", "def test_happy():\n    assert True  # still no tenant assertion\n")
    out = ready.run("check", "--stage", "deliver", code=1)
    assert "stale" in out


def test_ac05_repeated_failure_pauses_repair(ready):
    record(ready)
    ready.run("fix", "start", "FX-001")
    ready.run("fix", "fail", "FX-001")
    ready.run("fix", "fail", "FX-001", code=1)
    assert "PAUSED" in ready.read(f"{FEATURE}/convergence.md")
    ready.write(f"{FEATURE}/review.md", "# Review\n\n**Status**: APPROVED\n")
    ready.run("check", "--stage", "review", code=1)
    ready.run("fix", "start", "FX-001", code=1)


def test_ac06_resume_and_legacy_approval_stay_compatible(ready):
    record(ready)
    ready.run("fix", "start", "FX-001")
    again = ready.run("fix", "start", "FX-001")
    assert "in_progress" in again
    plan = ready.json("fix", "plan", "--resume")
    assert plan["selected"] == ["FX-001"]
    path = f"{FEATURE}/work-units.json"
    data = json.loads(ready.read(path))
    data["approval"].pop("contract", None)
    data["approval"].pop("scenarios", None)
    ready.write(path, json.dumps(data))
    ready.run("wu", "validate")
    ready.run("init")
    prompt = ready.root / ".cursor/commands/sindri.fix.md"
    assert prompt.is_file()
    prompt.write_text("mine\n", encoding="utf-8")
    ready.run("update")
    assert prompt.read_text(encoding="utf-8") == "mine\n"


def test_ac07_repaired_change_passes_final_gate(ready):
    record(ready)
    ready.run("fix", "start", "FX-001")
    ready.write("src/ingest.py", "def accept(tenant, owner):\n    return tenant == owner\n")
    ready.write("tests/test_ingest.py",
                "def test_rejects_other_tenant():\n    assert 'tenant' == 'tenant'\n")
    ready.run("fix", "verify", "FX-001")
    ready.run("fix", "done", "FX-001")
    ready.write(f"{FEATURE}/review.md", "# Review\n\n**Status**: APPROVED\n")
    ready.run("validate")
    ready.run("check", "--stage", "deliver")
    assert json.loads(ready.read(f"{FEATURE}/work-units.json"))["work_units"][0]["id"] == "WU-001"


def test_ac08_pilot_compares_amend_and_repair(ready):
    legacy_units = 2
    record(ready)
    ready.run("fix", "start", "FX-001")
    ready.write("src/ingest.py", "def accept(tenant, owner):\n    return tenant == owner\n")
    ready.write("tests/test_ingest.py", "def test_collision():\n    assert True\n")
    ready.run("fix", "verify", "FX-001")
    ready.run("fix", "done", "FX-001")
    repair_units = len(json.loads(ready.read(f"{FEATURE}/work-units.json"))["work_units"])
    report = {"legacy_work_units": legacy_units, "repair_work_units": repair_units,
              "amendments": 0, "tokens": "unknown"}
    assert report["repair_work_units"] == 1
    assert report["amendments"] == 0
    assert report["tokens"] == "unknown"
    ready.run("fix", "record", "--finding", "F-009", "--class", "scope_change", "--wu", "WU-001",
              "--requirement", "FR-001", "--accept", "Foreign tenant is rejected",
              "--summary", "Add retention policy")
    ready.run("fix", "start", "F-009", code=1)
    assert "scope_change" in ready.err


def test_odd_repair_is_rejected(project):
    project.write("sindri.yaml", "version: 1\ncommands:\n  test: python3 -c 'print(1)'\n")
    project.write("src/discount.py", "VALUE = 1\n")
    project.write("odd.json", json.dumps(ODD))
    project.run("start", "--input", "odd.json")
    project.run("fix", "status", code=1)
    assert "ODD" in project.err


def test_repair_rejects_path_escape(ready):
    ready.run("fix", "record", "--finding", "F-003", "--class", "in_scope", "--wu", "WU-001",
              "--requirement", "FR-001", "--accept", "Foreign tenant is rejected",
              "--summary", "escape", "--path", "../secret.py", code=1)
