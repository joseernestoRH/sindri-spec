"""SS-012: refresh the evidence of completed repairs without reopening them."""
import json
import sys

import pytest
import yaml

FEATURE = "specs/001-ingest"
SPEC = """# Spec
1. **Given** a tenant **When** another tenant id is sent **Then** the request is rejected
- **FR-001**: The system MUST isolate tenant events
- **SC-001**: a foreign tenant id is rejected
"""
CHECKER = """import runpy, sys
from pathlib import Path
log, name, checked = Path(sys.argv[1]), sys.argv[2], sys.argv[3]
with log.open("a") as handle:
    handle.write(name + "\\n")
module = runpy.run_path(checked)
if module["MUTATE"]:
    target = Path(module["MUTATE"])
    target.write_text(target.read_text() + "# mutated\\n")
ok = module["accept"]("b", "a") is False and module["accept"]("a", "a") is True
sys.exit(0 if ok else 3)
"""
SHARED = "src/ingest.py"


def source(revision=0, ok=True, mutate=""):
    body = "tenant == owner" if ok else "True"
    return f"REVISION = {revision}\nMUTATE = {mutate!r}\n\ndef accept(tenant, owner):\n    return {body}\n"


def command(project, name="suite", checked=SHARED):
    outside = project.root.parent
    return f'"{sys.executable}" "{outside / "checker.py"}" "{outside / "runs.log"}" {name} {checked}'


def runs(project):
    log = project.root.parent / "runs.log"
    return log.read_text().split() if log.exists() else []


def forget_runs(project):
    (project.root.parent / "runs.log").write_text("")


def configure(project, modules=(), **commands):
    project.write("sindri.yaml", yaml.safe_dump({"version": 1, "commands": commands, "modules": list(modules)}))


def unit(uid="WU-001", folder="src", files=("ingest.py",), **extra):
    return {"id": uid, "title": "Ingest", "tasks": ["T00" + uid[-1]], "requirements": ["FR-001"],
            "files": [{"path": f"{folder}/{name}", "action": "create"} for name in files],
            "acceptance": ["Foreign tenant is rejected"], "tests": [f"{folder}/test_ingest.py"], **extra}


def load(project, name):
    return json.loads(project.read(f"{FEATURE}/{name}"))


def repairs(project):
    return load(project, "repairs.json")["repairs"]


def evidence(project, name):
    return load(project, f"evidence/{name}.json")


def build(project, units=None, branch=None):
    units = units or [unit()]
    if branch:
        project.git("init", "-q", "-b", branch)
    project.run("feature", "new", "Ingest", "--no-branch")
    project.write(f"{FEATURE}/spec.md", SPEC)
    project.write(f"{FEATURE}/plan.md", "# Plan\nReject a foreign tenant.\n")
    project.write(f"{FEATURE}/tasks.md", "".join(f"- [ ] {u['tasks'][0]} Work (FR-001)\n" for u in units))
    project.write(f"{FEATURE}/work-units.json", json.dumps({"work_units": units}))
    project.run("wu", "approve")
    for u in units:
        project.run("wu", "start", u["id"])
        for entry in u["files"]:
            project.write(entry["path"], source())
        project.write(u["tests"][0], "# the assertions live in checker.py\n")
        project.run("wu", "verify", u["id"])
        project.run("wu", "done", u["id"])
    project.write(f"{FEATURE}/scenarios.json", json.dumps({"scenarios": [
        {"text": text, "requirement": "FR-001", "tests": units[0]["tests"], "relevance": "reviewed",
         "status": "passed", "evidence": {"wu": units[0]["id"], "status": "passed"}}
        for text in load(project, "work-units.json")["approval"]["scenarios"]]}))
    project.write(f"{FEATURE}/delivery.md", "# Delivery\n")
    return project


def record(project, finding, *paths, wu="WU-001", kind="in_scope"):
    args = ["fix", "record", "--finding", finding, "--class", kind, "--wu", wu, "--requirement", "FR-001",
            "--accept", "Foreign tenant is rejected", "--summary", "Tenant check is wrong"]
    for path in paths:
        args += ["--path", path]
    return project.json(*args)


def repair(project, finding, revision, path=SHARED, wu="WU-001"):
    item = record(project, finding, path, wu=wu)
    project.run("fix", "start", item["id"])
    project.write(path, source(revision))
    project.run("fix", "verify", item["id"])
    project.run("fix", "done", item["id"])


def accept(project):
    project.write(f"{FEATURE}/review.md", "# Review\n\n**Status**: APPROVED\n")
    project.run("validate")


@pytest.fixture
def base(project):
    (project.root.parent / "checker.py").write_text(CHECKER)
    configure(project, test=command(project))
    return project


@pytest.fixture
def stale(base):
    build(base)
    repair(base, "F-001", 1)
    repair(base, "F-002", 2)
    forget_runs(base)
    return base


def test_refresh_keeps_a_done_repair_closed(stale):
    accept(stale)
    assert "FX-001 evidence is stale" in stale.run("check", code=1)
    before, units = repairs(stale)[0], stale.read(f"{FEATURE}/work-units.json")
    old = evidence(stale, "FX-001")["fingerprint"]
    forget_runs(stale)

    result = stale.json("fix", "verify", "FX-001")

    assert runs(stale) == ["suite"]
    assert result["passed"] is True and result["fingerprint"] != old
    assert result["steps"][0]["exit"] == 0
    assert evidence(stale, "FX-001") == result
    after = repairs(stale)[0]
    assert {k: v for k, v in after.items() if k != "history"} == {k: v for k, v in before.items() if k != "history"}
    assert after["history"][:-1] == before["history"]
    assert after["history"][-1]["event"] == "refreshed" and after["history"][-1]["passed"] is True
    assert stale.read(f"{FEATURE}/work-units.json") == units
    assert stale.read(SHARED) == source(2)
    stale.run("check")

    stale.write(SHARED, source(3))
    assert "FX-001 evidence is stale" in stale.run("check", code=1)


def test_refresh_does_not_approve_the_review(stale):
    stale.run("fix", "verify", "FX-001")
    assert not (stale.root / FEATURE / "review.md").exists()
    assert load(stale, "acceptance.json")["stale"] is True


def test_refresh_ignores_the_historical_baseline(base):
    build(base, [unit(files=("ingest.py", "other.py"))], branch="custom-work")
    repair(base, "F-001", 1)
    repair(base, "F-002", 2, path="src/other.py")
    base.run("fix", "verify", "FX-001")
    assert evidence(base, "FX-001")["passed"] is True


def test_failed_refresh_blocks_without_consuming_a_cycle(stale):
    accept(stale)
    stale.write(SHARED, source(3, ok=False))
    result = stale.json("fix", "verify", "FX-001", code=1)
    assert result["passed"] is False and result["steps"][0]["exit"] == 3
    item = repairs(stale)[0]
    assert (item["status"], item["cycles"]) == ("done", 0)
    assert item["history"][-1]["event"] == "refreshed" and item["history"][-1]["passed"] is False
    assert "FX-001 checks did not pass" in stale.run("check", code=1)


def test_refresh_that_cannot_run_replaces_an_earlier_pass(stale):
    configure(stale, test="no-such-program-x")
    result = stale.json("fix", "verify", "FX-002", code=1)
    assert result["passed"] is False
    assert evidence(stale, "FX-002")["passed"] is False
    assert evidence(stale, "WU-001")["passed"] is False


@pytest.mark.parametrize("target", ["FX-001", "--all"])
def test_refresh_preserves_the_gates(base, target):
    build(base, branch="custom-work")
    base.git("add", ".")
    base.git("commit", "-q", "-m", "base")
    repair(base, "F-001", 1)
    repair(base, "F-002", 2)
    forget_runs(base)
    stored = base.tree()

    base.write(f"{FEATURE}/spec.md", SPEC.replace("isolate", "share"))
    base.run("fix", "verify", target, code=1)
    assert "changed" in base.err
    base.write(f"{FEATURE}/spec.md", SPEC)

    base.git("checkout", "-q", "-b", "elsewhere")
    base.run("fix", "verify", target, code=1)
    assert "branch" in base.err
    base.git("checkout", "-q", "custom-work")

    units = load(base, "work-units.json")
    units["work_units"][0]["title"] = "Changed"
    base.write(f"{FEATURE}/work-units.json", json.dumps(units))
    base.run("fix", "verify", target, code=1)
    assert "not approved" in base.err
    (base.root / FEATURE / "work-units.json").write_bytes(stored[f"{FEATURE}/work-units.json"])

    tampered = load(base, "repairs.json")
    tampered["repairs"][0]["files"][0]["action"] = "delete"
    base.write(f"{FEATURE}/repairs.json", json.dumps(tampered))
    base.run("fix", "verify", target, code=1)
    assert "action" in base.err
    (base.root / FEATURE / "repairs.json").write_bytes(stored[f"{FEATURE}/repairs.json"])

    configure(base, lint=command(base, "lint"))
    base.run("fix", "verify", target, code=1)
    assert "test command is required" in base.err
    (base.root / "sindri.yaml").write_bytes(stored["sindri.yaml"])

    assert runs(base) == []
    assert base.tree() == stored


def test_refresh_requires_workflow_approval(base):
    from test_ss011_review import FACTORY
    build(base)
    repair(base, "F-001", 1)
    base.write("factory.json", json.dumps(FACTORY))
    base.run("start", "--input", "factory.json", "--strategy", "factory")
    path = ".sindri/workflows/WF-001/change.json"
    flow = json.loads(base.read(path))
    flow.update(feature="001-ingest", approval=None)
    base.write(path, json.dumps(flow))
    for target in ("FX-001", "--all"):
        base.run("fix", "verify", target, "--feature", "1", code=1)
        assert "WF-001 is not approved" in base.err


def test_refresh_waits_for_an_active_repair(stale):
    record(stale, "F-003", SHARED)
    stale.run("fix", "verify", "F-003", code=1)
    assert "not in progress" in stale.err
    stale.run("fix", "start", "F-003")
    for target in ("FX-001", "--all"):
        stale.run("fix", "verify", target, code=1)
        assert "in progress" in stale.err


def test_genuine_recurrence_still_consumes_cycles(stale):
    stale.run("fix", "verify", "FX-001")
    assert record(stale, "F-001", SHARED)["cycles"] == 1
    stale.run("fix", "start", "F-001")
    stale.run("fix", "verify", "F-001")
    stale.run("fix", "done", "F-001")
    again = record(stale, "F-001", SHARED)
    assert (again["cycles"], again["status"]) == (2, "blocked")
    stale.run("fix", "verify", "--all", code=1)
    assert "paused" in stale.err


@pytest.mark.parametrize("branch", [None, "custom-work"])
def test_batch_runs_identical_checks_once(base, branch):
    shared = unit("WU-002", files=("ingest.py",))
    shared["files"][0]["action"] = "modify"
    build(base, [unit(), shared], branch=branch)
    repair(base, "F-001", 1)
    repair(base, "F-002", 2)
    repair(base, "F-003", 3)
    forget_runs(base)

    report = base.json("fix", "verify", "--all")

    assert runs(base) == ["suite"]
    assert report["passed"] is True and len(report["executions"]) == 1
    assert sorted(row["id"] for row in report["refreshed"]) == ["FX-001", "FX-002", "WU-002"]
    linked = [evidence(base, name) for name in ("FX-001", "FX-002", "WU-001", "WU-002")]
    assert {row["batch"] for row in linked} == {report["batch"]}
    assert {row["steps"][0]["execution"] for row in linked} == {1}
    assert [row["cycles"] for row in repairs(base)] == [0, 0, 0]
    accept(base)
    base.run("check")

    forget_runs(base)
    assert base.json("fix", "verify", "--all")["refreshed"] == []
    assert runs(base) == []


def test_batch_failure_is_shared_as_failure(stale):
    stale.write(SHARED, source(3, ok=False))
    report = stale.json("fix", "verify", "--all", code=1)
    assert runs(stale) == ["suite"]
    assert report["passed"] is False
    assert all(evidence(stale, name)["passed"] is False for name in ("FX-001", "FX-002", "WU-001"))


def test_batch_separates_modules_and_commands(base):
    same = command(base, "suite", "ingest.py")
    configure(base, modules=[{"name": name, "path": name, "commands": {"test": same}} for name in ("api", "web")])
    build(base, [unit(folder="api", module="api"), unit("WU-002", folder="web", module="web")])
    repair(base, "F-001", 1, "api/ingest.py")
    repair(base, "F-002", 1, "web/ingest.py", wu="WU-002")
    base.write("api/ingest.py", source(2))
    base.write("web/ingest.py", source(2))
    forget_runs(base)
    report = base.json("fix", "verify", "--all")
    assert runs(base) == ["suite", "suite"]
    assert sorted(row["module"] for row in report["executions"]) == ["api", "web"]

    other = command(base, "other", "ingest.py")
    configure(base, modules=[{"name": "api", "path": "api", "commands": {"test": other}},
                             {"name": "web", "path": "web", "commands": {"test": same}}])
    forget_runs(base)
    report = base.json("fix", "verify", "--all")
    assert runs(base) == ["other"]
    assert [row["id"] for row in report["refreshed"]] == ["FX-001"]


@pytest.mark.parametrize("use_git", [False, True])
def test_batch_does_not_share_after_the_tree_changes(stale, use_git):
    if use_git:
        stale.git("init", "-q")
    stale.write("notes.txt", "outside the approved files\n")
    stale.write(SHARED, source(3, mutate="notes.txt"))
    stale.json("fix", "verify", "--all")
    assert runs(stale) == ["suite", "suite"]


def test_source_changed_during_refresh_is_not_a_pass(stale):
    stale.write(SHARED, source(3, mutate=SHARED))
    result = stale.json("fix", "verify", "FX-001", code=1)
    assert result["passed"] is False
    assert evidence(stale, "WU-001")["passed"] is False


def test_batch_rejects_an_id_and_accepts_projects_without_repairs(base):
    build(base)
    base.run("fix", "verify", "FX-001", "--all", code=1)
    data = load(base, "work-units.json")
    data["approval"] = {k: data["approval"][k] for k in ("at", "digest")}
    base.write(f"{FEATURE}/work-units.json", json.dumps(data))
    (base.root / FEATURE / "evidence/WU-001.json").unlink()
    forget_runs(base)
    assert base.json("fix", "verify", "--all")["refreshed"] == []
    assert runs(base) == []


def test_defer_links_a_completed_amendment(base):
    build(base, [unit(), unit("WU-002", files=("retention.py",))])
    record(base, "F-009", kind="scope_change")
    base.run("fix", "defer", "F-009", "--wu", "WU-002", code=1)
    base.write("src/retention.py", source(1))
    base.run("fix", "defer", "F-009", "--wu", "WU-002", "--summary", "Amended", code=1)
    assert "stale" in base.err
    base.run("wu", "verify", "WU-002")
    base.run("fix", "defer", "F-009", "--wu", "WU-002", "--summary", "Amended")
    item = repairs(base)[0]
    assert item["status"] == "deferred"
    event = item["history"][-1]
    assert (event["resolved_by"], event["summary"]) == ("WU-002", "Amended")
    assert event["contract"] == load(base, "work-units.json")["approval"]["contract"]
