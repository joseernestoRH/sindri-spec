import json
import sys

import pytest

SPEC = """# Spec
1. **Given** a balance, **When** I transfer, **Then** it moves
- **FR-001**: The system MUST move money
- **SC-001**: 95% of transfers finish in 2 seconds
"""
TASKS = "- [ ] T001 [US1] Write the transfer in src/transfer.py (FR-001)\n"
FEATURE = "specs/001-money-transfers"


def unit(**extra):
    return {"id": "WU-001", "title": "Transfer", "tasks": ["T001"], "requirements": ["FR-001"],
            "files": [{"path": "src/transfer.py", "action": "create"}],
            "acceptance": ["Money moves"], "tests": ["tests/test_transfer.py"], **extra}


@pytest.fixture
def flow(project):
    python = sys.executable.replace("\\", "/")
    project.write("sindri.yaml", "version: 1\ncommands:\n  test: '\"%s\" -c \"print(1)\"'\n" % python)
    project.run("feature", "new", "Money transfers")
    project.write(f"{FEATURE}/spec.md", SPEC)
    project.write(f"{FEATURE}/plan.md", "# Plan\nUse a service.\n")
    project.write(f"{FEATURE}/tasks.md", TASKS)
    project.write(f"{FEATURE}/work-units.json", json.dumps({"work_units": [unit()]}))
    return project


def test_complete_flow(flow):
    flow.run("check", "--stage", "tasks")
    flow.run("wu", "start", "WU-001", code=1)
    assert "not approved" in flow.err
    flow.run("wu", "approve")
    flow.run("wu", "start", "WU-001")
    flow.write("src/transfer.py")
    flow.write("tests/test_transfer.py")
    flow.run("wu", "verify", "WU-001")
    flow.run("wu", "done", "WU-001")
    approval = json.loads(flow.read(f"{FEATURE}/work-units.json"))["approval"]
    flow.write(f"{FEATURE}/scenarios.json", json.dumps({
        "scenarios": [{"text": text, "requirement": "FR-001",
                       "tests": ["tests/test_transfer.py"], "relevance": "reviewed",
                       "status": "passed", "evidence": {"wu": "WU-001", "status": "passed"}}
                      for text in approval.get("scenarios") or []]
    }))
    assert "- [x] T001" in flow.read(f"{FEATURE}/tasks.md")
    flow.run("validate")
    assert "**Status**: PASSED" in flow.read(f"{FEATURE}/validation.md")
    flow.run("check", "--stage", "review", code=1)
    flow.run("artifact", "review")
    review = flow.read(f"{FEATURE}/review.md")
    flow.write(f"{FEATURE}/review.md", review.replace("**Status**: PENDING", "**Status**: APPROVED"))
    flow.write(f"{FEATURE}/delivery.md", "# Done\n")
    flow.run("check")
    assert flow.json("status")["next"] == "open the pull request"
    row = flow.json("trace")[0]
    assert row["done"] and row["files"] == ["src/transfer.py"] and row["tests"]


def test_changing_the_scope_cancels_the_approval(flow):
    flow.run("wu", "approve")
    path = f"{FEATURE}/work-units.json"
    data = json.loads(flow.read(path))
    data["work_units"][0]["files"].append({"path": "src/other.py", "action": "create"})
    flow.write(path, json.dumps(data))
    flow.run("wu", "start", "WU-001", code=1)


def test_untracked_requirement_fails(flow):
    flow.write(f"{FEATURE}/spec.md", SPEC + "- **FR-002**: The system MUST notify\n")
    assert "FR-002: no task" in flow.run("check", "--stage", "tasks", code=1)


@pytest.mark.parametrize("change, expected", [
    ({"files": [{"path": "../x", "action": "create"}]}, ".."),
    ({"files": [{"path": "x", "action": "run"}]}, "action"),
    ({"depends_on": ["WU-009"]}, "WU-009"),
    ({"depends_on": ["WU-001"]}, "WU-001"),
    ({"acceptance": []}, "acceptance"),
    ({"extra": 1}, "extra"),
])
def test_invalid_work_units(flow, change, expected):
    flow.write(f"{FEATURE}/work-units.json", json.dumps({"work_units": [unit(**change)]}))
    flow.run("wu", "validate", code=1)
    assert expected in flow.err


def test_work_unit_without_tests_needs_a_reason(flow):
    path = f"{FEATURE}/work-units.json"
    flow.write(path, json.dumps({"work_units": [unit(tests=[])]}))
    flow.run("wu", "approve")
    flow.run("wu", "done", "WU-001", code=1)
    flow.write(path, json.dumps({"work_units": [unit(tests=[], tests_waived="Only docs")]}))
    flow.run("wu", "approve")
    flow.run("wu", "done", "WU-001")


def test_new_spec_is_not_ready(project):
    project.run("init")
    project.run("feature", "new", "Money transfers")
    out = project.run("check", "--stage", "specify", code=1)
    assert "placeholders" in out


@pytest.mark.parametrize("evil", ["x; touch pwned", "$(touch pwned)", "`touch pwned`", "../../pwned"])
def test_feature_name_cannot_inject(project, evil):
    project.run("init")
    project.git("init", "-q")
    project.run("feature", "new", evil)
    assert not list(project.root.parent.rglob("pwned"))
    assert [p.parent.name for p in project.root.glob("specs/*/spec.md")]


def test_branches_and_selection(project):
    project.git("init", "-q", "-b", "main")
    project.run("init")
    assert project.json("feature", "new", "Money transfers")["branch_created"] is True
    assert project.json("feature", "new", "Send notices", "--no-branch")["feature"] == "002-send-notices"
    assert project.json("feature", "paths")["feature"] == "001-money-transfers"
    assert project.json("feature", "paths", "--feature", "2")["feature"] == "002-send-notices"
    project.git("checkout", "-q", "--orphan", "other")
    project.run("feature", "use", "1")
    assert project.json("feature", "paths")["feature"] == "001-money-transfers"


def test_failing_command_fails_validation(flow):
    python = sys.executable.replace("\\", "/")
    flow.write("sindri.yaml", "version: 1\ncommands:\n  test: '\"%s\" -c \"raise SystemExit(3)\"'\n" % python)
    assert "FAILED" in flow.run("validate", code=1)
    assert "exit 3" in flow.read(f"{FEATURE}/validation.md")


def test_run_does_not_use_a_shell(project):
    project.write("sindri.yaml", "version: 1\ncommands: {show: 'echo $HOME `id`'}\n")
    assert "$HOME `id`" in project.run("run", "show", "--dry-run")
    project.run("run", "missing", code=1)
    assert "show" in project.err


def test_missing_program_is_explained(project):
    project.write("sindri.yaml", "version: 1\ncommands: {test: no-such-program-x}\n")
    project.run("run", "test", code=1)
    assert "no-such-program-x" in project.err


def test_changelog(project):
    project.run("init")
    project.run("changelog", "add", "added", "Transfers")
    project.run("changelog", "add", "Added", "Transfers")
    project.run("changelog", "release", "1.0.0")
    text = project.read("CHANGELOG.md")
    assert text.count("- Transfers") == 1 and "[1.0.0]" in text


def test_changelog_respects_an_existing_file(project):
    project.run("init")
    project.write("CHANGELOG.md", "mine")
    project.run("changelog", "add", "Fixed", "Bug")
    project.run("changelog", "compile", code=1)
    assert project.read("CHANGELOG.md") == "mine"


def test_context_includes_module_and_constitution(project):
    project.write("sindri.yaml", "version: 1\nmodules: [{name: api, path: api, profiles: [go]}]\n")
    project.write(".sindri/constitution.md", "GLOBAL PRINCIPLE")
    project.write(".sindri/constitutions/api.md", "API PRINCIPLE")
    out = project.run("context", "--file", "api/main.go")
    assert "GLOBAL PRINCIPLE" in out and "API PRINCIPLE" in out
    assert "API PRINCIPLE" not in project.run("context")
    project.run("context", "--file", "../x", code=1)


def test_custom_template(project):
    project.run("init")
    project.write(".sindri/templates/spec.md", "Custom {{feature_id}}")
    project.run("feature", "new", "Money transfers")
    assert project.read(f"{FEATURE}/spec.md") == "Custom 001-money-transfers"


@pytest.mark.parametrize("files, edge", [
    ({"go.mod": "module acme.dev/app\n", "main.go": 'package main\nimport "acme.dev/app/db"\n',
      "db/db.go": "package db\n"}, ("main.go", "db/db.go")),
    ({"src/main/java/py/acme/A.java": "package py.acme;\nimport py.acme.b.B;\n",
      "src/main/java/py/acme/b/B.java": "package py.acme.b;\n"},
     ("src/main/java/py/acme/A.java", "src/main/java/py/acme/b/B.java")),
    ({"src/a.ts": "import { b } from './b';\n", "src/b.ts": "export const b = 1;\n"}, ("src/a.ts", "src/b.ts")),
    ({"app/__init__.py": "", "app/a.py": "from app.b import x\n", "app/b.py": "x = 1\n"},
     ("app/a.py", "app/b.py")),
])
def test_discover(project, files, edge):
    for name, text in files.items():
        project.write(name, text)
    project.write("sindri.yaml", "version: 1\n")
    assert project.json("discover")["total_files"] >= 2
    graph = project.read(".sindri/discovery/graph.json")
    assert str(project.root) not in graph + project.read(".sindri/discovery/index.json")
    assert edge in [(e["from"], e["to"]) for e in json.loads(graph)["file_level"]["edges"]]
