"""Traceability: requirement -> task -> Work Unit -> file -> test, plus stage gates."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sindri.config.loader import Config
from sindri.core import repair, scope, workunits
from sindri.core.features import Feature
from sindri.core.paths import safe_join

STAGES = ("specify", "plan", "tasks", "implement", "review", "deliver")
_REQ = re.compile(r"\b(?:FR|NFR)-\d{3,}\b")
_REQ_DEF = re.compile(r"(?m)^\s*[-*]\s+\*\*((?:FR|NFR)-\d{3,})\*\*")
_TASK = re.compile(r"(?m)^\s*- \[[ xX]\] (T\d{3,})\b(.*)$")
_SCENARIO = re.compile(r"\*\*Given\*\*.*?\*\*When\*\*.*?\*\*Then\*\*", re.IGNORECASE | re.DOTALL)
_CRITERION = re.compile(r"(?m)^\s*[-*]\s+\*\*SC-\d{3,}\*\*")
_PLACEHOLDER = re.compile(r"\{\{[a-z_]+\}\}|\[(?:Brief title|initial state|specific capability"
                          r"|Measurable outcome|FILL IN)[^\]]*\]", re.IGNORECASE)
_STATUS = re.compile(r"(?m)^\*\*Status\*\*:\s*([A-Z_]+)\s*$")


@dataclass
class Report:
    feature: str
    stage: str
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)
    matrix: list[dict[str, Any]] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def read(path: Path) -> str:
    """File content without HTML comments, or an empty string."""
    if not path.is_file():
        return ""
    return re.sub(r"<!--.*?-->", "", path.read_text(encoding="utf-8"), flags=re.DOTALL)


def review_status(feature: Feature) -> str:
    match = _STATUS.search(read(feature.path("review.md")))
    return match[1] if match else "MISSING"


def check(config: Config, feature: Feature, stage: str = "deliver") -> Report:
    """Verify every requirement of the workflow up to and including ``stage``."""
    report = Report(feature.id, stage)
    level = STAGES.index(stage)
    spec = read(feature.path("spec.md"))
    _check_spec(config, spec, report)
    if level >= STAGES.index("plan"):
        _check_document(feature, "plan.md", report)
    if level >= STAGES.index("tasks"):
        _check_tasks(config, feature, sorted(set(_REQ_DEF.findall(spec))), report, level)
    if level >= STAGES.index("implement"):
        data = workunits.load_optional(feature)
        problem = scope.drift(feature, data) if data else None
        if problem:
            report.errors.append(problem)
        for unit_id in repair.open_blockers(feature):
            report.errors.append(f"{unit_id}: repair is not finished")
    if level >= STAGES.index("review") and config.get("quality.require_code_review"):
        status = review_status(feature)
        if status != "APPROVED":
            report.errors.append(f"review.md: the status is {status}, APPROVED is required")
    if level >= STAGES.index("deliver"):
        _check_document(feature, "delivery.md", report)
        _check_validation(feature, report)
        stale = scope.acceptance_stale(feature)
        if stale:
            report.errors.append(stale)
        _check_evidence(config, feature, report)
        for problem in repair.delivery_problems(config, feature):
            report.errors.append(problem)
    return report


def _check_document(feature: Feature, name: str, report: Report) -> None:
    text = read(feature.path(name))
    if not text.strip():
        report.errors.append(f"{name}: is missing or empty")
        return
    if "NEEDS CLARIFICATION" in text:
        report.errors.append(f"{name}: has unresolved NEEDS CLARIFICATION markers")
    if _PLACEHOLDER.search(text):
        report.errors.append(f"{name}: still has template placeholders")


def _check_spec(config: Config, spec: str, report: Report) -> None:
    if not spec.strip():
        report.errors.append("spec.md: is missing or empty")
        return
    if not _REQ_DEF.search(spec):
        report.errors.append("spec.md: defines no requirement (- **FR-001**: ...)")
    ids = _REQ_DEF.findall(spec)
    for repeated in sorted({i for i in ids if ids.count(i) > 1}):
        report.errors.append(f"spec.md: {repeated} is defined more than once")
    if config.get("quality.require_acceptance_criteria"):
        if not _SCENARIO.search(spec):
            report.errors.append("spec.md: has no Given/When/Then acceptance scenario")
        if not _CRITERION.search(spec):
            report.warnings.append("spec.md: has no measurable success criterion (SC-001)")
    pending = spec.count("NEEDS CLARIFICATION")
    if pending:
        report.errors.append(f"spec.md: {pending} unresolved NEEDS CLARIFICATION marker(s)")
    if _PLACEHOLDER.search(spec):
        report.errors.append("spec.md: still has template placeholders")


def _check_tasks(config: Config, feature: Feature, requirements: list[str], report: Report,
                 level: int) -> None:
    found = _TASK.findall(read(feature.path("tasks.md")))
    if not found:
        report.errors.append("tasks.md: has no task (- [ ] T001 ...)")
    names = [task for task, _ in found]
    for repeated in sorted({t for t in names if names.count(t) > 1}):
        report.errors.append(f"tasks.md: {repeated} is repeated")
    by_task = {task: set(_REQ.findall(text)) for task, text in found}
    for task, refs in by_task.items():
        for unknown in sorted(refs - set(requirements)):
            report.errors.append(f"tasks.md: {task} refers to {unknown}, which is not in spec.md")

    data = workunits.load_optional(feature)
    units = data["work_units"] if data else []
    if data is None:
        report.errors.append(f"{workunits.FILE}: is missing")
    elif not workunits.is_approved(data):
        message = "the Work Units are not approved, or changed after the approval"
        (report.errors if level >= STAGES.index("implement") else report.warnings).append(message)
    for unit in units:
        for task in unit.get("tasks", []):
            if task not in by_task:
                report.errors.append(f"{unit['id']}: refers to {task}, which is not in tasks.md")
        for req in unit.get("requirements", []):
            if req not in requirements:
                report.errors.append(f"{unit['id']}: refers to {req}, which is not in spec.md")
        if level >= STAGES.index("implement"):
            _check_done(config, unit, report)
    covered = {t for u in units for t in u.get("tasks", [])}
    for task in names:
        if data and task not in covered:
            report.errors.append(f"tasks.md: {task} belongs to no Work Unit")
    for req in requirements:
        tasks = [t for t, refs in by_task.items() if req in refs]
        owners = [u for u in units if req in u.get("requirements", []) or set(tasks) & set(u.get("tasks", []))]
        if not tasks and not owners:
            report.errors.append(f"{req}: no task or Work Unit covers it")
        tests = sorted({t for u in owners for t in u.get("tests", [])})
        mapped = _mapped_scenarios(feature, req)
        report.matrix.append({
            "requirement": req, "tasks": tasks, "work_units": [u["id"] for u in owners],
            "files": sorted({f["path"] for u in owners for f in u["files"]}),
            "tests": tests,
            "scenarios": mapped or scope.scenarios(read(feature.path("spec.md"))),
            "evidence": _evidence_label(config, feature, owners),
            "done": bool(owners) and all(u.get("status") == "done" for u in owners),
        })


def _check_done(config: Config, unit: dict[str, Any], report: Report) -> None:
    if unit.get("status") != "done":
        report.errors.append(f"{unit['id']}: is {unit.get('status', 'pending')}, not done")
        return
    for entry in unit["files"]:
        exists = safe_join(config.root, entry["path"]).exists()
        if exists == (entry["action"] == "delete"):
            state = "still exists" if exists else "does not exist"
            report.errors.append(f"{unit['id']}: {entry['path']} {state}")
    for test in unit.get("tests", []):
        if not safe_join(config.root, test).exists():
            report.errors.append(f"{unit['id']}: the test {test} does not exist")
    if config.get("quality.require_tests") and not unit.get("tests") and not unit.get("tests_waived"):
        report.errors.append(f"{unit['id']}: declares no tests")


def _check_validation(feature: Feature, report: Report) -> None:
    match = _STATUS.search(read(feature.path("validation.md")))
    if not match or match[1] != "PASSED":
        report.errors.append("validation.md: run `sindri validate` until it passes")


def _evidence_label(config: Config, feature: Feature, owners: list[dict[str, Any]]) -> str:
    labels = []
    for unit in owners:
        path = feature.path("evidence") / f"{unit['id']}.json"
        if not path.is_file():
            labels.append("none")
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            labels.append("unreadable")
            continue
        labels.append("passed" if record.get("passed") else "failed")
    if not labels:
        return "none"
    if any(item != "passed" for item in labels):
        return "incomplete"
    return "passed"


def _check_evidence(config: Config, feature: Feature, report: Report) -> None:
    data = workunits.load_optional(feature)
    if not data or "contract" not in (data.get("approval") or {}):
        return
    approval = data["approval"]
    if approval.get("scenarios") != scope.scenarios(read(feature.path("spec.md"))):
        report.errors.append("approved scenarios changed")
    from sindri.core.execution import evidence_problem
    from sindri.core import runner
    for unit in data["work_units"]:
        path = feature.path("evidence") / f"{unit['id']}.json"
        if not path.is_file():
            report.errors.append(f"{unit['id']} has no verification evidence.")
            continue
        problem = evidence_problem(config, feature, data, unit)
        if problem:
            report.errors.append(problem)
            continue
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            report.errors.append(f"{unit['id']} has unreadable evidence.")
            continue
        expected = {(step.module, step.name, step.command)
                    for step in runner.plan(config, "test", unit.get("module"))}
        recorded = {(step.get("module"), step.get("name") or "test", step.get("command"))
                    for step in record.get("steps") or [] if isinstance(step, dict)}
        if expected and not expected <= recorded:
            report.errors.append(f"{unit['id']} evidence does not match the current test command.")
        if config.get("quality.require_tests") and not unit.get("tests_waived") and not any(
                isinstance(step, dict) and (step.get("name") == "test" or step.get("command") in
                                            {item[2] for item in expected})
                for step in record.get("steps") or []):
            report.errors.append(f"{unit['id']} evidence has no required test command.")
    _check_scenarios(config, feature, data, approval, report)
    for row in report.matrix:
        if row["requirement"] and not row["tests"]:
            report.errors.append(f"{row['requirement']}: required scenario evidence is missing")


def _check_scenarios(config: Config, feature: Feature, units: dict[str, Any],
                     approval: dict[str, Any], report: Report) -> None:
    approved = approval.get("scenarios") or []
    if not approved:
        return
    path = feature.path("scenarios.json")
    if not path.is_file():
        report.errors.append("scenario mapping is missing")
        return
    try:
        mapped = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        report.errors.append("scenarios.json is unreadable")
        return
    rows = mapped.get("scenarios") if isinstance(mapped, dict) else None
    if not isinstance(rows, list):
        report.errors.append("scenario mapping is missing")
        return
    by_text = {" ".join(str(row.get("text", "")).split()): row for row in rows if isinstance(row, dict)}
    for scenario in approved:
        row = by_text.get(scenario)
        if not row:
            report.errors.append(f"scenario is not mapped: {scenario}")
            continue
        tests = row.get("tests") or []
        if not tests or row.get("relevance") != "reviewed":
            report.errors.append(f"scenario relevance review is missing: {scenario}")
            continue
        missing = [test for test in tests if not _test_exists(feature, test)]
        if missing:
            report.errors.append("scenario test is missing: " + ", ".join(missing))
            continue
        status = row.get("status")
        if status not in ("passed", "manual"):
            report.errors.append(f"scenario evidence is {status or 'unverified'}: {scenario}")
            continue
        if status == "manual":
            manual = row.get("manual") if isinstance(row.get("manual"), dict) else {}
            if manual.get("verified") is not True or not str(manual.get("note") or "").strip():
                report.errors.append(f"scenario manual evidence is unverified: {scenario}")
            continue
        if not _scenario_execution(config, feature, units, row):
            report.errors.append(f"scenario evidence is not linked to a current passing test: {scenario}")


def _scenario_execution(config: Config, feature: Feature, units: dict[str, Any],
                        row: dict[str, Any]) -> bool:
    from sindri.core.execution import evidence_problem
    link = row.get("evidence") if isinstance(row.get("evidence"), dict) else {}
    unit_id = str(link.get("wu") or "")
    if not unit_id:
        return False
    try:
        unit = workunits.find(units, unit_id)
    except Exception:
        return False
    if evidence_problem(config, feature, units, unit):
        return False
    path = feature.path("evidence") / f"{unit['id']}.json"
    if not path.is_file():
        return False
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return False
    if not record.get("passed"):
        return False
    declared = set(unit.get("tests") or [])
    mapped = set(row.get("tests") or [])
    return bool(mapped) and mapped <= declared and link.get("status") == "passed"


def _test_exists(feature: Feature, test: str) -> bool:
    from sindri.core.paths import find_root
    try:
        return safe_join(find_root(feature.dir), test).is_file()
    except Exception:
        return False


def _mapped_scenarios(feature: Feature, requirement: str) -> list[str]:
    path = feature.path("scenarios.json")
    if not path.is_file():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return []
    rows = data.get("scenarios") if isinstance(data, dict) else []
    return [" ".join(str(row.get("text", "")).split()) for row in rows
            if isinstance(row, dict) and row.get("requirement") == requirement]
