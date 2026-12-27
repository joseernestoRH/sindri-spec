"""Work Unit execution modes. The AC-0x names are the acceptance criteria of SS-010."""
import json
import sys

import pytest

SPEC = """# Spec
1. **Given** a catalogue **When** it is listed **Then** items appear
- **FR-001**: The system MUST list items
- **SC-001**: listing works
"""
FEATURE = "specs/001-catalogue"


def unit(uid, title, path, task, **extra):
    return {"id": uid, "title": title, "tasks": [task], "requirements": ["FR-001"],
            "files": [{"path": path, "action": "create"}],
            "acceptance": [title], "tests": [f"tests/test_{uid[-1]}.py"], **extra}


@pytest.fixture
def graph(project):
    python = sys.executable.replace("\\", "/")
    project.write("sindri.yaml", "version: 1\ncommands:\n  test: '\"%s\" -c \"print(1)\"'\n" % python)
    project.run("feature", "new", "Catalogue", "--no-branch")
    project.write(f"{FEATURE}/spec.md", SPEC)
    project.write(f"{FEATURE}/plan.md", "# Plan\nThree units.\n")
    project.write(f"{FEATURE}/tasks.md",
                  "- [ ] T001 A (FR-001)\n- [ ] T002 B (FR-001)\n- [ ] T003 C (FR-001)\n")
    units = [
        unit("WU-001", "A", "src/a.py", "T001"),
        unit("WU-002", "B", "src/b.py", "T002", depends_on=["WU-001"]),
        unit("WU-003", "C", "src/c.py", "T003"),
    ]
    project.write(f"{FEATURE}/work-units.json", json.dumps({"work_units": units}))
    project.run("wu", "approve")
    return project


def finish(project, uid, path, test):
    project.run("wu", "start", uid)
    project.write(path, "ok\n")
    project.write(test, "ok\n")
    project.run("wu", "verify", uid)
    project.run("wu", "done", uid)


def test_ac01_all_keeps_dependency_order_and_runs_final_validation(graph):
    plan = graph.json("wu", "plan", "--all")
    assert plan["order"] == ["WU-001", "WU-002", "WU-003"]
    files = {"WU-001": ("src/a.py", "tests/test_1.py"),
             "WU-002": ("src/b.py", "tests/test_2.py"),
             "WU-003": ("src/c.py", "tests/test_3.py")}
    finished = []
    for uid in plan["order"]:
        current = graph.json("wu", "plan", "--all")
        assert current["selected"][0] == uid
        if uid == "WU-002":
            assert "WU-001" in finished
        finish(graph, uid, *files[uid])
        finished.append(uid)
    graph.run("validate")
    done = graph.json("wu", "plan", "--all")
    assert done["complete"] is True and done["validation"] == "PASSED"
    assert graph.read(f"{FEATURE}/tasks.md").count("[x]") == 3


def test_ac02_legacy_next_explicit_and_invalid_modes(graph):
    before = graph.read(f"{FEATURE}/work-units.json")
    assert graph.json("wu", "plan")["selected"] == ["WU-001"]
    assert graph.json("wu", "plan", "--next")["selected"] == ["WU-001"]
    assert graph.json("wu", "plan", "WU-003")["selected"] == ["WU-003"]
    graph.run("wu", "plan", "WU-002", code=1)
    graph.run("wu", "plan", "--all", "--resume", code=2)
    graph.run("wu", "plan", "WU-001", "--all", code=1)
    assert graph.read(f"{FEATURE}/work-units.json") == before
    assert graph.json("wu", "next")[0]["id"] == "WU-001"


def test_ac03_approval_branch_and_scope_stop_execution(graph):
    path = f"{FEATURE}/work-units.json"
    data = json.loads(graph.read(path))
    data["work_units"][0]["title"] = "Changed"
    graph.write(path, json.dumps(data))
    graph.run("wu", "plan", "--all", code=1)
    assert "Approval" in graph.run("wu", "plan", "--all", code=1)
    data["work_units"][0]["title"] = "A"
    graph.write(path, json.dumps(data))
    graph.run("wu", "approve")
    graph.git("init", "-q", "-b", "main")
    graph.git("add", ".")
    graph.git("commit", "-q", "-m", "base")
    graph.git("checkout", "-q", "-b", "002-other")
    graph.run("wu", "plan", "--feature", "1", code=1)
    assert "branch" in graph.err
    graph.git("checkout", "-q", "main")
    graph.run("wu", "start", "WU-001")
    graph.write("notes.txt", "outside\n")
    graph.run("wu", "plan", "--resume", code=1)
    assert "outside" in graph.err
    graph.write("specs/001-catalogue/plan.md", "")
    graph.run("wu", "plan", "--all", code=1)
    assert "plan.md" in graph.err


def test_ac04_failed_verify_does_not_complete_or_unblock_dependents(graph):
    python = sys.executable.replace("\\", "/")
    graph.write("sindri.yaml", "version: 1\ncommands:\n  test: '\"%s\" -c \"raise SystemExit(4)\"'\n" % python)
    graph.run("wu", "start", "WU-001")
    graph.write("src/a.py")
    graph.write("tests/test_1.py")
    graph.run("wu", "verify", "WU-001", code=1)
    graph.run("wu", "done", "WU-001", code=1)
    graph.run("wu", "block", "WU-001")
    plan = graph.json("wu", "plan", "--all")
    assert plan["complete"] is False
    assert "WU-002" not in plan["order"]
    assert any(row["id"] == "WU-001" and row["state"] == "blocked" for row in plan["units"])
    assert plan["selected"] == []
    graph.run("wu", "reset", "WU-001")
    graph.write("sindri.yaml", "version: 1\ncommands:\n  test: '\"%s\" -c \"print(1)\"'\n" % python)
    for uid, path, test in (("WU-001", "src/a.py", "tests/test_1.py"),
                            ("WU-002", "src/b.py", "tests/test_2.py"),
                            ("WU-003", "src/c.py", "tests/test_3.py")):
        finish(graph, uid, path, test)
    graph.write("sindri.yaml", "version: 1\ncommands:\n  test: '\"%s\" -c \"raise SystemExit(4)\"'\n" % python)
    graph.run("validate", code=1)
    done = graph.json("wu", "plan", "--all")
    assert done["complete"] is True and done["validation"] == "FAILED"


def test_ac05_resume_keeps_done_units_and_repairs_tasks(graph):
    finish(graph, "WU-001", "src/a.py", "tests/test_1.py")
    graph.run("wu", "start", "WU-003")
    graph.write("src/c.py", "partial\n")
    graph.write(f"{FEATURE}/tasks.md", "- [ ] T001 A (FR-001)\n- [x] T002 B (FR-001)\n- [ ] T003 C (FR-001)\n")
    plan = graph.json("wu", "plan", "--resume")
    assert plan["selected"] == ["WU-003"]
    graph.run("wu", "reconcile")
    text = graph.read(f"{FEATURE}/tasks.md")
    assert "- [x] T001" in text and "- [ ] T002" in text and "- [ ] T003" in text
    graph.write("tests/test_3.py")
    graph.run("wu", "verify", "WU-003")
    graph.write("src/c.py", "changed after verify\n")
    graph.run("wu", "done", "WU-003", code=1)
    graph.run("wu", "verify", "WU-003")
    graph.run("wu", "done", "WU-003")
    again = graph.json("wu", "plan", "--resume")
    assert again["selected"] == ["WU-002"]
    assert json.loads(graph.read(f"{FEATURE}/work-units.json"))["work_units"][0]["status"] == "done"


def test_ac06_parallel_waves_exclude_conflicts_and_reject_cycles(graph):
    path = f"{FEATURE}/work-units.json"
    data = json.loads(graph.read(path))
    data["work_units"][2]["files"] = [{"path": "src/a.py", "action": "modify"}]
    graph.write(path, json.dumps(data))
    graph.run("wu", "approve")
    report = graph.json("wu", "plan", "--parallel")
    assert report["waves"][0] == ["WU-001"]
    assert "WU-003" not in report["waves"][0]
    assert any(item["reason"].startswith("overlapping path") for item in report["exclusions"])
    data["work_units"][0]["depends_on"] = ["WU-002"]
    graph.write(path, json.dumps(data))
    graph.run("wu", "plan", "--parallel", code=1)
    assert "loop" in graph.err


def test_ac07_parallel_is_explicitly_unavailable(graph):
    plan = graph.json("wu", "plan", "--parallel")
    assert plan["parallel"]["available"] is False
    assert plan["parallel"]["fallback"] == "--all"
    assert "unavailable" in plan["reason"]
    text = graph.run("wu", "plan", "--parallel")
    assert "unavailable" in text


def test_ac08_completed_modes_do_not_start_new_work(graph):
    for uid, path, test in (("WU-001", "src/a.py", "tests/test_1.py"),
                            ("WU-002", "src/b.py", "tests/test_2.py"),
                            ("WU-003", "src/c.py", "tests/test_3.py")):
        finish(graph, uid, path, test)
    before = graph.tree()
    for args in (("wu", "plan"), ("wu", "plan", "--next"), ("wu", "plan", "--all"),
                 ("wu", "plan", "--resume"), ("wu", "plan", "--parallel")):
        report = graph.json(*args)
        assert report["complete"] is True and report["selected"] == []
    assert graph.tree() == before


def test_ac09_legacy_done_and_edited_prompt_stay_compatible(graph):
    graph.run("init")
    prompt = graph.root / ".cursor/commands/sindri.implement.md"
    prompt.write_text("mine\n", encoding="utf-8")
    graph.run("update")
    assert prompt.read_text(encoding="utf-8") == "mine\n"
    graph.run("wu", "start", "WU-001")
    graph.write("src/a.py")
    graph.write("tests/test_1.py")
    graph.run("wu", "done", "WU-001")
    assert graph.json("wu", "list")[0]["status"] == "done"


def test_ac10_monorepo_module_checks_are_recorded(project):
    python = sys.executable.replace("\\", "/")
    project.write("sindri.yaml", """version: 1
modules:
  - name: api
    path: api
    commands: {test: '"%s" -c "print(1)"'}
  - name: web
    path: web
    commands: {test: '"%s" -c "print(1)"'}
""" % (python, python))
    project.run("feature", "new", "Storefront", "--no-branch")
    feature = "specs/001-storefront"
    project.write(f"{feature}/spec.md", SPEC)
    project.write(f"{feature}/plan.md", "# Plan\nAPI and web.\n")
    project.write(f"{feature}/tasks.md", "- [ ] T001 A (FR-001)\n- [ ] T002 B (FR-001)\n")
    (project.root / "api").mkdir()
    (project.root / "web").mkdir()
    project.write(f"{feature}/work-units.json", json.dumps({"work_units": [
        unit("WU-001", "API", "api/main.go", "T001", module="api", tests=["api/main_test.go"]),
        unit("WU-002", "Web", "web/page.tsx", "T002", module="web", tests=["web/page.test.tsx"]),
    ]}))
    project.run("wu", "approve")
    for uid, path, test in (("WU-001", "api/main.go", "api/main_test.go"),
                            ("WU-002", "web/page.tsx", "web/page.test.tsx")):
        project.run("wu", "start", uid)
        project.write(path)
        project.write(test)
        record = project.json("wu", "verify", uid)
        assert record["passed"] is True and record["steps"][0]["exit"] == 0
        assert record["steps"][0]["module"] in ("api", "web")
        project.run("wu", "done", uid)
    project.run("validate")
    assert "**Status**: PASSED" in project.read(f"{feature}/validation.md")
    assert (project.root / feature / "evidence" / "WU-001.json").is_file()
