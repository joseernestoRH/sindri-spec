"""SS-011 review regressions. Each test asserts the required gate, not the current defect."""
import json
import sys
from pathlib import Path

import pytest

SPEC = """# Spec
**Status**: DRAFT
1. **Given** a tenant lists only its own events **When** another tenant id is sent **Then** the request is rejected
- **FR-001**: The system MUST isolate tenant events
- **SC-001**: a foreign tenant id is rejected

## Scope
**Out of scope**: No public API

## Success Criteria
- **SC-001**: a foreign tenant id is rejected
"""
PLAN = """# Plan
**Status**: DRAFT
Reject a foreign tenant.
"""
FEATURE = "specs/001-ingest"
FACTORY = {
    "schema_version": 1, "request": "Isolate tenant events", "type": "feature",
    "complexity": "high", "scope": "module", "ambiguity": "low", "paths": ["src/ingest.py"],
    "modules": [],
    "risks": {name: "no" for name in (
        "authentication", "authorization", "secrets", "payments", "critical_data",
        "migrations", "public_contract", "infrastructure")},
    "evidence": [{"source": "code", "detail": "ingest ignores tenant"}],
}


def unit(**extra):
    return {"id": "WU-001", "title": "Ingest", "tasks": ["T001"], "requirements": ["FR-001"],
            "files": [{"path": "src/ingest.py", "action": "create"}],
            "acceptance": ["Foreign tenant is rejected"], "tests": ["tests/test_ingest.py"], **extra}


def pytest_cmd():
    return '"%s" -m pytest -q tests/test_ingest.py' % sys.executable.replace("\\", "/")


def write_mapping(project, text=None):
    approval = json.loads(project.read(f"{FEATURE}/work-units.json")).get("approval") or {}
    scenarios = [text] if text else list(approval.get("scenarios") or [])
    project.write(f"{FEATURE}/scenarios.json", json.dumps({
        "scenarios": [{
            "text": scenario,
            "requirement": "FR-001",
            "tests": ["tests/test_ingest.py"],
            "relevance": "reviewed",
            "status": "passed",
            "evidence": {"wu": "WU-001", "status": "passed"},
        } for scenario in scenarios]
    }))


def real_test():
    return (
        "import sys\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, str(Path('src').resolve()))\n"
        "from ingest import accept\n\n"
        "def test_rejects_other_tenant():\n"
        "    assert accept('tenant-b', 'tenant-a') is False\n\n"
        "def test_accepts_owner():\n"
        "    assert accept('tenant-a', 'tenant-a') is True\n"
    )


@pytest.fixture
def ready(project):
    project.write("sindri.yaml", "version: 1\ncommands:\n  test: '%s'\n" % pytest_cmd())
    project.run("feature", "new", "Ingest", "--no-branch")
    project.write(f"{FEATURE}/spec.md", SPEC)
    project.write(f"{FEATURE}/plan.md", PLAN)
    project.write(f"{FEATURE}/tasks.md", "- [ ] T001 Reject a foreign tenant (FR-001)\n")
    project.write(f"{FEATURE}/work-units.json", json.dumps({"work_units": [unit()]}))
    project.run("wu", "approve")
    project.run("wu", "start", "WU-001")
    project.write("src/ingest.py", "def accept(tenant, owner):\n    return True\n")
    project.write("tests/test_ingest.py", real_test().replace(
        "assert accept('tenant-b', 'tenant-a') is False",
        "assert accept('tenant-b', 'tenant-a') is True"))
    project.run("wu", "verify", "WU-001")
    project.run("wu", "done", "WU-001")
    write_mapping(project)
    project.run("validate")
    project.write(f"{FEATURE}/review.md", "# Review\n\n**Status**: APPROVED\n")
    project.write(f"{FEATURE}/delivery.md", "# Delivery\n")
    return project


def record(project, **extra):
    args = ["fix", "record", "--finding", extra.pop("finding", "F-001"), "--class",
            extra.pop("finding_class", "in_scope"), "--wu", "WU-001",
            "--requirement", "FR-001", "--accept", extra.pop("accept", "Foreign tenant is rejected"),
            "--summary", extra.pop("summary", "Happy path ignores the tenant"),
            "--path", extra.pop("path", "src/ingest.py")]
    if extra.get("file_action"):
        args.extend(["--file-action", extra.pop("file_action")])
    if extra.get("test", True) is not False:
        args.extend(["--path", "tests/test_ingest.py"])
    extra.pop("test", None)
    return project.run(*args, code=extra.pop("code", 0))


def repair_ok(project):
    record(project)
    project.run("fix", "start", "FX-001")
    project.write("src/ingest.py", "def accept(tenant, owner):\n    return tenant == owner\n")
    project.write("tests/test_ingest.py", real_test())
    project.run("fix", "verify", "FX-001")
    project.run("fix", "done", "FX-001")


def test_action_mismatch_and_invented_acceptance_are_rejected(ready):
    ready.run("fix", "record", "--finding", "F-001", "--class", "in_scope", "--wu", "WU-001",
              "--requirement", "FR-001", "--accept", "Foreign tenant is rejected",
              "--summary", "Delete the ingest module", "--path", "src/ingest.py",
              "--file-action", "delete", code=1)
    assert "action" in ready.err
    ready.run("fix", "record", "--finding", "F-002", "--class", "in_scope", "--wu", "WU-001",
              "--requirement", "FR-001", "--accept", "Invented public API",
              "--summary", "Widen the contract", "--path", "src/ingest.py", code=1)
    assert "acceptance" in ready.err
    record(ready)
    stored = json.loads(ready.read(f"{FEATURE}/repairs.json"))["repairs"][0]
    assert stored["files"][0]["action"] == "modify"


def test_wrong_main_and_custom_branch_are_rejected(ready):
    ready.git("init", "-q", "-b", "main")
    ready.git("add", ".")
    ready.git("commit", "-q", "-m", "base")
    ready.git("checkout", "-q", "-b", "001-ingest")
    ready.run("wu", "approve")
    record(ready)
    ready.git("checkout", "-q", "main")
    ready.run("fix", "start", "FX-001", code=1)
    assert "branch" in ready.err
    ready.git("checkout", "-q", "-b", "repair-work")
    ready.run("fix", "start", "FX-001", code=1)
    assert "branch" in ready.err
    ready.git("checkout", "-q", "001-ingest")
    ready.run("fix", "start", "FX-001")


def test_legitimate_custom_branch_stays_allowed(project):
    project.write("sindri.yaml", "version: 1\ncommands:\n  test: '%s'\n" % pytest_cmd())
    project.git("init", "-q", "-b", "main")
    project.run("feature", "new", "Ingest", "--no-branch")
    project.git("checkout", "-q", "-b", "repair-work")
    project.write(f"{FEATURE}/spec.md", SPEC)
    project.write(f"{FEATURE}/plan.md", PLAN)
    project.write(f"{FEATURE}/tasks.md", "- [ ] T001 Reject a foreign tenant (FR-001)\n")
    project.write(f"{FEATURE}/work-units.json", json.dumps({"work_units": [unit()]}))
    project.run("wu", "approve")
    project.run("wu", "start", "WU-001")
    project.write("src/ingest.py", "def accept(tenant, owner):\n    return True\n")
    project.write("tests/test_ingest.py", real_test().replace(
        "assert accept('tenant-b', 'tenant-a') is False",
        "assert accept('tenant-b', 'tenant-a') is True"))
    project.run("wu", "verify", "WU-001")
    project.run("wu", "done", "WU-001")
    record(project)
    project.run("fix", "start", "FX-001")
    approval = json.loads(project.read(f"{FEATURE}/work-units.json"))["approval"]
    assert approval.get("branch") == "repair-work"


def test_missing_workflow_approval_blocks_repair(project):
    project.write("sindri.yaml", "version: 1\ncommands:\n  test: '%s'\n" % pytest_cmd())
    project.write("factory.json", json.dumps(FACTORY))
    project.run("start", "--input", "factory.json", "--strategy", "factory")
    project.run("workflow", "approve")
    feature = json.loads(project.read(".sindri/workflows/WF-001/change.json"))["feature"]
    project.write(f"specs/{feature}/spec.md", SPEC)
    project.write(f"specs/{feature}/plan.md", PLAN)
    project.write(f"specs/{feature}/tasks.md", "- [ ] T001 Reject a foreign tenant (FR-001)\n")
    project.write(f"specs/{feature}/work-units.json", json.dumps({"work_units": [unit()]}))
    project.run("wu", "approve")
    project.run("wu", "start", "WU-001")
    project.write("src/ingest.py", "def accept(tenant, owner):\n    return True\n")
    project.write("tests/test_ingest.py", real_test().replace(
        "assert accept('tenant-b', 'tenant-a') is False",
        "assert accept('tenant-b', 'tenant-a') is True"))
    project.run("wu", "verify", "WU-001")
    project.run("wu", "done", "WU-001")
    record_json = json.loads(project.read(".sindri/workflows/WF-001/change.json"))
    record_json["approval"] = None
    project.write(".sindri/workflows/WF-001/change.json", json.dumps(record_json))
    project.run("fix", "record", "--finding", "F-001", "--class", "in_scope", "--wu", "WU-001",
                "--requirement", "FR-001", "--accept", "Foreign tenant is rejected",
                "--summary", "Happy path ignores the tenant", "--path", "src/ingest.py")
    project.run("fix", "start", "FX-001", code=1)
    assert "approv" in project.err.lower()


def test_predirty_unrelated_change_and_late_edit_block_repair(ready):
    ready.git("init", "-q", "-b", "main")
    ready.write("notes.txt", "before\n")
    ready.git("add", ".")
    ready.git("commit", "-q", "-m", "base")
    ready.write("notes.txt", "dirty before repair\n")
    record(ready)
    ready.run("fix", "start", "FX-001")
    ready.write("src/ingest.py", "def accept(tenant, owner):\n    return tenant == owner\n")
    ready.write("tests/test_ingest.py", real_test())
    ready.write("notes.txt", "changed again during repair\n")
    ready.run("fix", "verify", "FX-001", code=1)
    assert "notes.txt" in ready.err
    ready.write("notes.txt", "dirty before repair\n")
    ready.run("fix", "verify", "FX-001")
    ready.write("outside.txt", "late edit\n")
    ready.run("fix", "done", "FX-001", code=1)
    assert "outside.txt" in ready.err or "outside" in ready.err


def test_feature_prefix_is_component_bounded(ready):
    ready.git("init", "-q", "-b", "main")
    ready.git("add", ".")
    ready.git("commit", "-q", "-m", "base")
    record(ready)
    ready.run("fix", "start", "FX-001")
    ready.write("src/ingest.py", "def accept(tenant, owner):\n    return tenant == owner\n")
    ready.write("tests/test_ingest.py", real_test())
    ready.write("specs/001-ingest-notes/secret.py", "TOKEN = 1\n")
    ready.run("fix", "verify", "FX-001", code=1)
    assert "secret.py" in ready.err or "outside" in ready.err


def test_exclusion_and_multiline_scope_mutations_are_drift(ready):
    approval = json.loads(ready.read(f"{FEATURE}/work-units.json"))["approval"]
    ready.write(f"{FEATURE}/spec.md", SPEC.replace("No public API", "Allow public API"))
    out = ready.run("check", "--stage", "implement", code=1)
    assert "changed" in out
    assert approval.get("contract_version") == 2
    ready.write(f"{FEATURE}/spec.md", SPEC.replace(
        "- **FR-001**: The system MUST isolate tenant events",
        "- **FR-001**: The system MUST isolate tenant events\n  and reject a foreign tenant id"))
    out = ready.run("check", "--stage", "implement", code=1)
    assert "changed" in out
    ready.write(f"{FEATURE}/spec.md", SPEC.replace(
        "the request is rejected",
        "the request is rejected\n  and the event is not stored"))
    out = ready.run("check", "--stage", "implement", code=1)
    assert "changed" in out
    ready.write(f"{FEATURE}/spec.md", SPEC.replace("**Status**: DRAFT", "**Status**: APPROVED"))
    ready.run("check", "--stage", "implement")
    current = json.loads(ready.read(f"{FEATURE}/work-units.json"))["approval"]
    assert current["contract"] == approval["contract"]


def test_legacy_approval_without_contract_stays_valid(ready):
    path = f"{FEATURE}/work-units.json"
    data = json.loads(ready.read(path))
    data["approval"].pop("contract", None)
    data["approval"].pop("scenarios", None)
    data["approval"].pop("contract_version", None)
    ready.write(path, json.dumps(data))
    (ready.root / FEATURE / "evidence" / "WU-001.json").unlink()
    ready.run("check", "--stage", "deliver")


def test_missing_evidence_and_changed_command_block_delivery(ready):
    (ready.root / FEATURE / "evidence" / "WU-001.json").unlink()
    out = ready.run("check", "--stage", "deliver", code=1)
    assert "evidence" in out


def test_lint_only_cannot_pass_repair(ready):
    python = sys.executable.replace("\\", "/")
    record(ready)
    ready.run("fix", "start", "FX-001")
    ready.write("src/ingest.py", "def accept(tenant, owner):\n    return tenant == owner\n")
    ready.write("tests/test_ingest.py", real_test())
    ready.write("sindri.yaml", "version: 1\ncommands:\n  lint: '\"%s\" -c \"print(1)\"'\n" % python)
    ready.run("fix", "verify", "FX-001", code=1)
    assert "test" in ready.err


def test_missing_scenario_mapping_blocks_delivery(ready):
    (ready.root / FEATURE / "scenarios.json").unlink()
    out = ready.run("check", "--stage", "deliver", code=1)
    assert "scenario" in out


def test_stale_change_after_verify_blocks_done(ready):
    record(ready)
    ready.run("fix", "start", "FX-001")
    ready.write("src/ingest.py", "def accept(tenant, owner):\n    return tenant == owner\n")
    ready.write("tests/test_ingest.py", real_test())
    ready.run("fix", "verify", "FX-001")
    ready.write("src/ingest.py", "def accept(tenant, owner):\n    return True\n")
    ready.run("fix", "done", "FX-001", code=1)
    assert "stale" in ready.err


def test_changed_test_command_blocks_delivery(ready):
    python = sys.executable.replace("\\", "/")
    ready.write("sindri.yaml", "version: 1\ncommands:\n  test: '\"%s\" -c \"print(1)\"'\n" % python)
    out = ready.run("check", "--stage", "deliver", code=1)
    assert "command" in out or "stale" in out or "evidence" in out


def test_two_work_units_sharing_a_file_can_be_revalidated(project):
    project.write("sindri.yaml", "version: 1\ncommands:\n  test: '%s'\n" % pytest_cmd())
    project.run("feature", "new", "Ingest", "--no-branch")
    project.write(f"{FEATURE}/spec.md", SPEC)
    project.write(f"{FEATURE}/plan.md", PLAN)
    project.write(f"{FEATURE}/tasks.md",
                  "- [ ] T001 Reject a foreign tenant (FR-001)\n- [ ] T002 Keep the owner path (FR-001)\n")
    units = [
        unit(),
        unit(id="WU-002", title="Owner path", tasks=["T002"],
             files=[{"path": "src/ingest.py", "action": "modify"}],
             acceptance=["Owner is accepted"], tests=["tests/test_ingest.py"],
             depends_on=["WU-001"]),
    ]
    project.write(f"{FEATURE}/work-units.json", json.dumps({"work_units": units}))
    project.run("wu", "approve")
    project.run("wu", "start", "WU-001")
    project.write("src/ingest.py", "def accept(tenant, owner):\n    return tenant == owner\n")
    project.write("tests/test_ingest.py", real_test())
    project.run("wu", "verify", "WU-001")
    project.run("wu", "done", "WU-001")
    project.run("wu", "start", "WU-002")
    project.write("src/ingest.py",
                  "def accept(tenant, owner):\n    return bool(tenant) and tenant == owner\n")
    project.run("wu", "verify", "WU-002")
    project.run("wu", "done", "WU-002")
    write_mapping(project)
    project.write(f"{FEATURE}/review.md", "# Review\n\n**Status**: APPROVED\n")
    project.write(f"{FEATURE}/delivery.md", "# Delivery\n")
    project.run("validate")
    out = project.run("check", "--stage", "deliver", code=1)
    assert "WU-001" in out and "stale" in out
    before = json.loads(project.read(f"{FEATURE}/work-units.json"))
    project.run("wu", "verify", "WU-001")
    after = json.loads(project.read(f"{FEATURE}/work-units.json"))
    assert after["approval"]["digest"] == before["approval"]["digest"]
    assert after["work_units"][0]["status"] == "done"
    project.run("validate")
    project.run("check", "--stage", "deliver")


def test_module_evidence_uses_the_work_unit_module(project):
    python = sys.executable.replace("\\", "/")
    project.write("sindri.yaml", """
version: 1
modules:
  - name: backend
    path: backend
    commands:
      test: '"%s" -c "print(1)"'
  - name: frontend
    path: frontend
    commands:
      test: '"%s" -c "print(2)"'
""" % (python, python))
    project.write("backend/src/api.py", "VALUE = 1\n")
    project.write("frontend/src/app.py", "VALUE = 2\n")
    project.run("feature", "new", "Ingest", "--no-branch")
    project.write(f"{FEATURE}/spec.md", SPEC)
    project.write(f"{FEATURE}/plan.md", PLAN)
    project.write(f"{FEATURE}/tasks.md", "- [ ] T001 Reject a foreign tenant (FR-001)\n")
    project.write(f"{FEATURE}/work-units.json", json.dumps({"work_units": [unit(
        module="backend",
        files=[{"path": "backend/src/api.py", "action": "modify"}],
        tests=["backend/tests/test_api.py"])]}))
    project.run("wu", "approve")
    project.run("wu", "start", "WU-001")
    project.write("backend/src/api.py", "VALUE = 3\n")
    project.write("backend/tests/test_api.py", "def test_api():\n    assert 1 + 1 == 2\n")
    verified = project.json("wu", "verify", "WU-001")
    assert verified["passed"] is True
    assert [step["module"] for step in verified["steps"]] == ["backend"]
    assert all(step["command"].endswith('print(1)"') or "print(1)" in step["command"]
               for step in verified["steps"])
    project.run("wu", "done", "WU-001")
    approval = json.loads(project.read(f"{FEATURE}/work-units.json"))["approval"]
    project.write(f"{FEATURE}/scenarios.json", json.dumps({
        "scenarios": [{"text": text, "requirement": "FR-001",
                       "tests": ["backend/tests/test_api.py"], "relevance": "reviewed",
                       "status": "passed", "evidence": {"wu": "WU-001", "status": "passed"}}
                      for text in approval.get("scenarios") or []]
    }))
    project.write(f"{FEATURE}/review.md", "# Review\n\n**Status**: APPROVED\n")
    project.write(f"{FEATURE}/delivery.md", "# Delivery\n")
    project.run("validate")
    project.run("check", "--stage", "deliver")
    project.write("sindri.yaml", """
version: 1
modules:
  - name: backend
    path: backend
    commands:
      test: '"%s" -c "print(9)"'
  - name: frontend
    path: frontend
    commands:
      test: '"%s" -c "print(2)"'
""" % (python, python))
    out = project.run("check", "--stage", "deliver", code=1)
    assert "command" in out


def test_skipped_or_unverified_scenario_evidence_blocks_delivery(ready):
    path = f"{FEATURE}/scenarios.json"
    data = json.loads(ready.read(path))
    data["scenarios"][0]["status"] = "skipped"
    ready.write(path, json.dumps(data))
    out = ready.run("check", "--stage", "deliver", code=1)
    assert "scenario" in out
    data["scenarios"][0]["status"] = "unverified"
    ready.write(path, json.dumps(data))
    out = ready.run("check", "--stage", "deliver", code=1)
    assert "scenario" in out
    data["scenarios"][0]["status"] = "passed"
    data["scenarios"][0]["evidence"] = {"wu": "WU-001", "status": "passed"}
    ready.write(path, json.dumps(data))
    ready.run("check", "--stage", "deliver")


def test_recurrence_after_done_consumes_cycles_until_the_limit(ready):
    repair_ok(ready)
    record(ready)
    first = json.loads(ready.read(f"{FEATURE}/repairs.json"))["repairs"][0]
    assert first["id"] == "FX-001"
    assert first["cycles"] == 1
    assert first["status"] == "open"
    ready.run("fix", "record", "--finding", "F-001", "--class", "in_scope", "--wu", "WU-001",
              "--requirement", "FR-001", "--accept", "Foreign tenant is rejected",
              "--summary", "Happy path ignores the tenant", "--path", "src/ingest.py",
              "--path", "tests/test_ingest.py")
    again = json.loads(ready.read(f"{FEATURE}/repairs.json"))["repairs"]
    assert len(again) == 1 and again[0]["cycles"] == 1
    ready.run("fix", "start", "FX-001")
    ready.write("src/ingest.py", "def accept(tenant, owner):\n    return tenant == owner\n")
    ready.write("tests/test_ingest.py", real_test())
    ready.run("fix", "verify", "FX-001")
    ready.run("fix", "done", "FX-001")
    record(ready)
    blocked = json.loads(ready.read(f"{FEATURE}/repairs.json"))["repairs"]
    assert len(blocked) == 1
    assert blocked[0]["cycles"] == 2
    assert blocked[0]["status"] == "blocked"
    assert "PAUSED" in ready.read(f"{FEATURE}/convergence.md")
    assert len(json.loads(ready.read(f"{FEATURE}/work-units.json"))["work_units"]) == 1
    ready.run("fix", "start", "FX-001", code=1)


def test_recurring_finding_keeps_history_and_targets_the_active_repair(ready):
    repair_ok(ready)
    first = json.loads(ready.read(f"{FEATURE}/repairs.json"))["repairs"][0]
    assert first["status"] == "done"
    record(ready)
    store = json.loads(ready.read(f"{FEATURE}/repairs.json"))["repairs"]
    assert len(store) == 1
    assert store[0]["id"] == "FX-001"
    assert store[0]["cycles"] == first["cycles"] + 1
    assert any(event.get("event") == "done" for event in store[0]["history"])
    ready.run("fix", "start", "F-001")
    active = json.loads(ready.read(f"{FEATURE}/repairs.json"))["repairs"][0]
    assert active["status"] == "in_progress"
    assert active["id"] == "FX-001"
    ready.run("fix", "fail", "F-001", code=1)
    failed = json.loads(ready.read(f"{FEATURE}/repairs.json"))["repairs"][0]
    assert failed["cycles"] == 2
    assert failed["status"] == "blocked"


def test_unresolved_scope_change_blocks_delivery(ready):
    ready.run("fix", "record", "--finding", "F-009", "--class", "scope_change", "--wu", "WU-001",
              "--requirement", "FR-001", "--accept", "Foreign tenant is rejected",
              "--summary", "Add retention policy")
    out = ready.run("check", "--stage", "deliver", code=1)
    assert "F-009" in out or "scope" in out or "FX-" in out
    ready.run("fix", "defer", "F-009")
    ready.run("check", "--stage", "deliver")


def test_first_finding_plan_all_and_resume_match_the_cli(ready):
    plan = ready.json("fix", "plan", "F-001")
    assert plan["selected"] == []
    assert "record" in plan["reason"].lower()
    record(ready)
    chosen = ready.json("fix", "plan", "--all")
    assert chosen["selected"] == ["FX-001"]
    ready.run("fix", "start", "FX-001")
    ready.run("fix", "fail", "FX-001")
    ready.run("fix", "fail", "FX-001", code=1)
    paused = json.loads(ready.read(f"{FEATURE}/repairs.json"))["repairs"][0]
    assert paused["cycles"] == 2
    ready.run("fix", "plan", "--resume", code=1)
    again = json.loads(ready.read(f"{FEATURE}/repairs.json"))["repairs"][0]
    assert again["cycles"] == 2
    prompt = Path(__file__).resolve().parents[1] / "src/sindri/prompts/commands/fix.md"
    text = prompt.read_text(encoding="utf-8")
    assert "sindri fix record" in text
    assert text.index("sindri fix record") < text.index("sindri fix plan")
    assert "sindri fix plan --all" in text


def _setup_pilot(project, folder):
    project.cd(folder)
    project.write("sindri.yaml", "version: 1\ncommands:\n  test: '%s'\n" % (
        '"%s" -m pytest -q tests/test_ingest.py' % sys.executable.replace("\\", "/")))
    project.run("feature", "new", "Ingest", "--no-branch")
    project.write(f"{FEATURE}/spec.md", SPEC)
    project.write(f"{FEATURE}/plan.md", PLAN)
    project.write(f"{FEATURE}/tasks.md", "- [ ] T001 Reject a foreign tenant (FR-001)\n")
    project.write(f"{FEATURE}/work-units.json", json.dumps({"work_units": [unit()]}))
    project.run("wu", "approve")
    project.run("wu", "start", "WU-001")
    project.write("src/__init__.py", "")
    project.write("src/ingest.py", (
        "EVENTS = []\nACKED = set()\n\n"
        "def accept(tenant, owner):\n    return True\n\n"
        "def ingest(tenant, owner, event_id):\n"
        "    EVENTS.append({'tenant': tenant, 'id': event_id})\n"
        "    return 'stored'\n\n"
        "def ack(event_id):\n    return 'acked'\n"))
    project.write("tests/test_ingest.py", (
        "import sys\nfrom pathlib import Path\n"
        "sys.path.insert(0, str(Path('src').resolve()))\n"
        "from ingest import accept, ingest, ack, EVENTS\n\n"
        "def test_rejects_other_tenant():\n"
        "    assert accept('tenant-b', 'tenant-a') is True\n"))
    project.run("wu", "verify", "WU-001")
    project.run("wu", "done", "WU-001")
    write_mapping(project)


FIXED = (
    "EVENTS = []\nACKED = set()\n\n"
    "def accept(tenant, owner):\n    return tenant == owner\n\n"
    "def ingest(tenant, owner, event_id):\n"
    "    if tenant != owner:\n        raise PermissionError('rejected')\n"
    "    if any(item['id'] == event_id for item in EVENTS):\n        return 'duplicate'\n"
    "    EVENTS.append({'tenant': tenant, 'id': event_id})\n"
    "    return 'stored'\n\n"
    "def ack(event_id):\n"
    "    if event_id not in {item['id'] for item in EVENTS}:\n"
    "        raise LookupError('missing evidence')\n"
    "    ACKED.add(event_id)\n"
    "    return 'acked'\n"
)
FIXED_TEST = (
    "import sys\nfrom pathlib import Path\n"
    "sys.path.insert(0, str(Path('src').resolve()))\n"
    "from ingest import accept, ingest, ack, EVENTS, ACKED\n\n"
    "def test_rejects_other_tenant():\n"
    "    assert accept('tenant-b', 'tenant-a') is False\n\n"
    "def test_collision_keeps_one_event():\n"
    "    EVENTS.clear()\n"
    "    assert ingest('tenant-a', 'tenant-a', 'e1') == 'stored'\n"
    "    assert ingest('tenant-a', 'tenant-a', 'e1') == 'duplicate'\n"
    "    assert len(EVENTS) == 1\n\n"
    "def test_lost_ack_and_missing_evidence():\n"
    "    EVENTS.clear(); ACKED.clear()\n"
    "    ingest('tenant-a', 'tenant-a', 'e2')\n"
    "    try:\n        ack('missing')\n        raise AssertionError('missing evidence must fail')\n"
    "    except LookupError:\n        pass\n"
    "    assert ack('e2') == 'acked'\n"
    "    assert ack('e2') == 'acked'\n"
)


def _child(project, name):
    from tests.conftest import Project
    root = project.root / name
    root.mkdir()
    child = Project(root, project._capsys, project._monkeypatch)
    child.cd(".")
    return child


def _run_fixture_tests(project):
    import subprocess
    ran = subprocess.run([sys.executable, "-m", "pytest", "-q", "tests/test_ingest.py"],
                         cwd=project.root, capture_output=True, text=True)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    return ran.stdout


def test_comparative_pilot_executes_legacy_and_repair(project):
    path = f"{FEATURE}/work-units.json"
    legacy = _child(project, "legacy")
    _setup_pilot(legacy, ".")
    before = json.loads(legacy.read(path))
    data = json.loads(legacy.read(path))
    data["work_units"].append(unit(
        id="WU-002", title="Repair tenant isolation", tasks=["T002"],
        files=[{"path": "src/ingest.py", "action": "modify"}],
        acceptance=["Foreign tenant is rejected"], tests=["tests/test_ingest.py"],
        depends_on=["WU-001"]))
    legacy.write(f"{FEATURE}/tasks.md",
                 "- [x] T001 Reject a foreign tenant (FR-001)\n"
                 "- [ ] T002 Repair tenant isolation (FR-001)\n")
    legacy.write(path, json.dumps({"work_units": data["work_units"]}))
    legacy.run("wu", "approve")
    after = json.loads(legacy.read(path))
    legacy_amendments = 1 if after["approval"]["digest"] != before["approval"]["digest"] else 0
    legacy.run("wu", "start", "WU-002")
    legacy.write("src/ingest.py", FIXED)
    legacy.write("tests/test_ingest.py", FIXED_TEST)
    legacy_verify = legacy.json("wu", "verify", "WU-002")
    legacy.run("wu", "done", "WU-002")
    legacy.run("validate")
    legacy_units = len(json.loads(legacy.read(path))["work_units"])
    legacy_commands = len(legacy_verify["steps"])
    _run_fixture_tests(legacy)

    repair = _child(project, "repair")
    _setup_pilot(repair, ".")
    repair_before = json.loads(repair.read(path))
    record(repair)
    repair.run("fix", "start", "FX-001")
    repair.write("src/ingest.py", FIXED)
    repair.write("tests/test_ingest.py", FIXED_TEST)
    verified = repair.json("fix", "verify", "FX-001")
    assert verified["passed"] is True
    assert verified["steps"]
    assert all(step["exit"] == 0 for step in verified["steps"])
    repair.run("fix", "done", "FX-001")
    repair.run("validate")
    repaired = json.loads(repair.read(path))
    repair_units = len(repaired["work_units"])
    repair_amendments = 0 if repaired["approval"]["digest"] == repair_before["approval"]["digest"] else 1
    repair_commands = len(verified["steps"])
    _run_fixture_tests(repair)

    assert legacy_verify["passed"] is True
    assert legacy_units == len(after["work_units"])
    assert repair_units == len(repair_before["work_units"])
    assert legacy_amendments == 1
    assert repair_amendments == 0
    assert legacy_commands >= 1 and repair_commands >= 1
    assert "test_collision_keeps_one_event" in repair.read("tests/test_ingest.py")
    assert "missing evidence" in repair.read("src/ingest.py")
    report = {
        "legacy_work_units": legacy_units,
        "repair_work_units": repair_units,
        "legacy_amendments": legacy_amendments,
        "repair_amendments": repair_amendments,
        "legacy_commands": legacy_commands,
        "repair_commands": repair_commands,
        "tokens": "unknown",
    }
    assert report["repair_work_units"] < report["legacy_work_units"]
    assert report["legacy_amendments"] > report["repair_amendments"]
    assert report["tokens"] == "unknown"
