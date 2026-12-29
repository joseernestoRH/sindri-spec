"""In-scope repair. Reuses Work Unit approval and evidence; it does not create units."""
from __future__ import annotations

import hashlib
import json
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any, Optional

from sindri.config import loader
from sindri.config.loader import Config
from sindri.core import execution, features, git, runner, scope, trace, workunits
from sindri.core.paths import CONFIG_NAME, STATE_DIR, atomic_write, relative_problem, safe_join
from sindri.core.workflows import observe
from sindri.core.workflows import record as workflow_record
from sindri.errors import SindriError

FILE = "repairs.json"
CLASSES = ("in_scope", "scope_change", "non_blocking")
STATUSES = ("open", "in_progress", "done", "blocked", "deferred")
FINDING_RE = re.compile(r"^F-\d{3,}$")
REPAIR_RE = re.compile(r"^FX-\d{3,}$")
ACTIVE = ("open", "in_progress", "blocked")


def load_optional(feature: features.Feature) -> dict[str, Any]:
    path = feature.path(FILE)
    if not path.is_file():
        return {"schema_version": 1, "repairs": []}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SindriError(f"{FILE} is not valid JSON: line {exc.lineno}, {exc.msg}.") from exc
    if not isinstance(data, dict) or not isinstance(data.get("repairs"), list):
        raise SindriError(f"{FILE} must contain a repairs list.")
    return data


def record(config: Config, feature: features.Feature, finding: dict[str, Any]) -> dict[str, Any]:
    _odd(config)
    _ready(config, feature)
    data = workunits.load(feature)
    item = _normalize(finding)
    problems = _finding_problems(data, item)
    if problems:
        raise SindriError("The finding cannot be recorded:\n" + "\n".join(f"  - {p}" for p in problems))
    store = load_optional(feature)
    existing = _match(store, item["finding"])
    if existing and existing["status"] in ACTIVE:
        return existing
    if existing:
        existing["class"] = item["class"]
        existing["wu"] = item["wu"]
        existing["requirement"] = item["requirement"]
        existing["acceptance"] = item["acceptance"]
        existing["summary"] = item["summary"]
        existing["files"] = item["files"]
        existing["cycles"] = int(existing.get("cycles") or 0) + 1
        existing.setdefault("history", []).append(
            {"event": "recurred", "class": item["class"], "cycles": existing["cycles"]})
        limit = int(config.get("quality.max_repair_cycles"))
        if item["class"] == "non_blocking":
            existing["status"] = "deferred"
        elif existing["cycles"] >= limit:
            existing["status"] = "blocked"
            _report(config, feature, existing)
        else:
            existing["status"] = "open"
        _save(feature, store)
        return existing
    item["id"] = _next_id(store)
    item["status"] = "deferred" if item["class"] == "non_blocking" else "open"
    item["cycles"] = 0
    item["history"] = [{"event": "recorded", "class": item["class"]}]
    store["repairs"].append(item)
    _save(feature, store)
    return item


def plan(config: Config, feature: features.Feature, finding: Optional[str] = None,
         resume: bool = False, all_repairs: bool = False) -> dict[str, Any]:
    _odd(config)
    _branch(config, feature)
    data = workunits.load(feature)
    store = load_optional(feature)
    repairs = store["repairs"]
    blocked = [row for row in repairs if row["status"] == "blocked"]
    active = [row for row in repairs if row["status"] == "in_progress"]
    chosen = []
    reason = "No open repair."
    if finding:
        chosen = [row for row in repairs if row["finding"] == finding.upper() or row["id"] == finding.upper()]
        if not chosen:
            reason = f"Record {finding.upper()} before planning it."
    elif resume or active:
        chosen = active[:1] or [row for row in repairs if row["status"] == "open"][:1]
    else:
        chosen = [row for row in repairs if row["status"] == "open"]
    if blocked:
        reason = "Repair paused after repeated failed cycles. Read convergence.md."
        chosen = []
    elif not workunits.is_approved(data):
        reason = "Approval is required before any repair starts."
        chosen = []
    elif scope.drift(feature, data):
        reason = scope.drift(feature, data) or reason
        chosen = []
    elif chosen:
        reason = "Resume the repair in progress." if chosen[0]["status"] == "in_progress" else "Open in-scope repair."
    selected = [row["id"] for row in chosen if row["class"] == "in_scope" and row["status"] in ("open", "in_progress")]
    if not all_repairs and not finding and not resume and not active:
        selected = selected[:1]
    return {
        "feature": feature.id,
        "approved": workunits.is_approved(data),
        "paused": bool(blocked),
        "selected": selected,
        "reason": reason,
        "repairs": repairs,
        "units": len(data["work_units"]),
        "contract": (data.get("approval") or {}).get("contract"),
    }


def start(config: Config, feature: features.Feature, repair_id: str) -> dict[str, Any]:
    _guard(config, feature)
    store = load_optional(feature)
    item = _find(store, repair_id)
    if item["class"] != "in_scope":
        raise SindriError(f"{item['id']} is {item['class']}.",
                          "Use /sindri.amend for a scope change, or defer a non-blocking finding.")
    if item["status"] == "in_progress":
        return item
    if item["status"] != "open":
        raise SindriError(f"{item['id']} is {item['status']}.")
    if any(row["status"] == "in_progress" for row in store["repairs"]):
        raise SindriError("Another repair is already in progress.", "Resume it with `sindri fix plan --resume`.")
    item["status"] = "in_progress"
    item["history"].append({"event": "started"})
    _save(feature, store)
    execution.remember_baseline(config, feature, item["id"])
    scope.invalidate(feature, f"{item['id']} changed the implementation.")
    return item


def verify(config: Config, feature: features.Feature, repair_id: str, quiet: bool = False) -> dict[str, Any]:
    _guard(config, feature)
    store = load_optional(feature)
    item = _find(store, repair_id)
    if _refreshable(item):
        _settled(store)
        data = workunits.load(feature)
        target = _repair_target(config, data, item)
        return _refresh(config, feature, data, store, target, _Runs(config, feature, data, quiet))
    if item["status"] != "in_progress":
        raise SindriError(f"{item['id']} is not in progress.")
    _scope_check(config, feature, item)
    _action_check(config, item)
    unit = workunits.find(workunits.load(feature), item["wu"])
    steps = [step for name in runner.QUALITY_ORDER for step in runner.plan(config, name, unit.get("module"))]
    if config.get("quality.require_tests") and not any(step.name == "test" for step in steps):
        raise SindriError("A test command is required, but none is defined.",
                          "Add commands.test to sindri.yaml.")
    if not steps:
        raise SindriError("A test command is required, but none is defined.")
    results = []
    for step in steps:
        print(f"$ {step.command}   ({step.label}, in {step.cwd})",
              file=sys.stderr if quiet else sys.stdout, flush=True)
        ran = runner.run(step)
        results.append({"command": step.command, "module": step.module, "exit": ran.code,
                        "name": step.name, "test": step.command})
    passed = bool(results) and all(row["exit"] == 0 for row in results) and any(
        row.get("name") == "test" for row in results)
    record_ = {"id": item["id"], "finding": item["finding"], "wu": item["wu"],
               "fingerprint": _fingerprint(config, feature, item),
               "revision": git.output(config.root, "rev-parse", "HEAD") or "none",
               "passed": passed, "steps": results}
    atomic_write(feature.path("evidence") / f"{item['id']}.json", json.dumps(record_, indent=2) + "\n")
    if passed:
        data = workunits.load(feature)
        unit = workunits.find(data, item["wu"])
        refreshed = {"id": unit["id"], "digest": workunits.digest(data),
                     "fingerprint": execution.fingerprint(config, feature, unit),
                     "revision": record_["revision"], "passed": True, "steps": results}
        atomic_write(feature.path("evidence") / f"{unit['id']}.json", json.dumps(refreshed, indent=2) + "\n")
    return record_


def verify_all(config: Config, feature: features.Feature, quiet: bool = False) -> dict[str, Any]:
    """Refresh every completed repair and Work Unit whose evidence is no longer valid."""
    _guard(config, feature)
    store = load_optional(feature)
    _settled(store)
    data = workunits.load(feature)
    targets = []
    for item in store["repairs"]:
        if _refreshable(item) and (evidence_problem(config, feature, item) or _commands_changed(
                config, feature, item["id"], workunits.find(data, item["wu"]))):
            targets.append(_repair_target(config, data, item))
    covered = {target["unit"]["id"] for target in targets}
    if "contract" in data["approval"]:
        for unit in data["work_units"]:
            if unit.get("status") != "done" or unit["id"] in covered:
                continue
            if _unit_problem(config, feature, data, unit):
                targets.append(_unit_target(config, unit))
    runs = _Runs(config, feature, data, quiet, uuid.uuid4().hex[:12])
    refreshed = [_refresh(config, feature, data, store, target, runs) for target in targets]
    for target, row in zip(targets, refreshed):
        if row["passed"] and _current(config, feature, target) != (row["fingerprint"], target["unit_print"]):
            _store_refresh(feature, data, target, row, "The approved files changed during the batch.")
            if target["item"]:
                target["item"]["history"][-1]["passed"] = False
                _save(feature, store)
    return {"feature": feature.id, "batch": runs.batch, "passed": all(row["passed"] for row in refreshed),
            "executions": runs.executions, "refreshed": refreshed}


def _refreshable(item: dict[str, Any]) -> bool:
    return item.get("class") == "in_scope" and item.get("status") == "done"


def _settled(store: dict[str, Any]) -> None:
    for row in store["repairs"]:
        if row.get("status") == "in_progress":
            raise SindriError(f"{row['id']} is in progress; refresh evidence once the tree is stable.",
                              "Finish it with `sindri fix plan --resume`.")


def _steps(config: Config, unit: dict[str, Any]) -> list[runner.Step]:
    return [step for name in runner.QUALITY_ORDER for step in runner.plan(config, name, unit.get("module"))]


def _repair_target(config: Config, data: dict[str, Any], item: dict[str, Any]) -> dict[str, Any]:
    """Gates of a refresh. The baseline taken when the repair started no longer applies."""
    problems = _finding_problems(data, _normalize(item))
    if problems:
        raise SindriError(f"{item['id']} cannot be refreshed:\n" + "\n".join(f"  - {p}" for p in problems))
    _action_check(config, item)
    unit = workunits.find(data, item["wu"])
    steps = _steps(config, unit)
    if not any(step.name == "test" for step in steps):
        raise SindriError("A test command is required, but none is defined.", "Add commands.test to sindri.yaml.")
    return {"item": item, "unit": unit, "steps": steps}


def _unit_target(config: Config, unit: dict[str, Any]) -> dict[str, Any]:
    steps = _steps(config, unit)
    if not unit.get("tests_waived"):
        if config.get("quality.require_tests") and not any(step.name == "test" for step in steps):
            raise SindriError("A test command is required, but none is defined.",
                              "Add commands.test to sindri.yaml.")
        if not steps:
            raise SindriError(f"{unit['id']} has no configured check to run.")
    return {"item": None, "unit": unit, "steps": steps}


def _commands_changed(config: Config, feature: features.Feature, name: str, unit: dict[str, Any]) -> bool:
    record_ = execution._read_evidence(feature.path("evidence") / f"{name}.json") or {}
    recorded = [row for row in record_.get("steps") or [] if isinstance(row, dict)]
    steps = _steps(config, unit)
    if recorded and not all(row.get("name") for row in recorded):
        seen = {(row.get("module"), row.get("command")) for row in recorded}
        return any((step.module, step.command) not in seen for step in steps if step.name == "test")
    return ([(row.get("module"), row.get("name"), row.get("command")) for row in recorded]
            != [(step.module, step.name, step.command) for step in steps])


def _unit_problem(config: Config, feature: features.Feature, data: dict[str, Any],
                  unit: dict[str, Any]) -> Optional[str]:
    if not (feature.path("evidence") / f"{unit['id']}.json").is_file():
        return f"{unit['id']} has no verification evidence."
    problem = execution.evidence_problem(config, feature, data, unit)
    if not problem and _commands_changed(config, feature, unit["id"], unit):
        return f"{unit['id']} evidence does not match the current commands."
    return problem


def _config_state(config: Config) -> str:
    return json.dumps([config.data, [[m.name, m.path, m.data] for m in config.modules]], sort_keys=True,
                      default=str)


class _Runs:
    """Executions of one invocation. A result is shared only on the same unchanged snapshot."""

    def __init__(self, config: Config, feature: features.Feature, data: dict[str, Any], quiet: bool,
                 batch: Optional[str] = None):
        self.config, self.feature, self.quiet, self.batch = config, feature, quiet, batch
        self.approved = {path for unit in data["work_units"] for path in execution._paths(unit)}
        self.cache: dict[tuple, tuple[str, int, int]] = {}
        self.executions: list[dict[str, Any]] = []

    def run(self, steps: list[runner.Step]) -> list[dict[str, Any]]:
        stream = sys.stderr if self.quiet else sys.stdout
        results, seen = [], {}
        for step in steps:
            row = {"command": step.command, "module": step.module, "name": step.name, "test": step.command}
            key = (step.name, step.module, step.command, str(step.cwd))
            seen[key] = seen.get(key, 0) + 1
            key += (seen[key],)
            before = self._snapshot() if self.batch else None
            cached = self.cache.get(key)
            if cached and cached[0] == before:
                _, number, code = cached
                print(f"= {step.command}   ({step.label}, reused from execution {number})", file=stream, flush=True)
                results.append({**row, "exit": code, "execution": number, "shared": True})
                continue
            print(f"$ {step.command}   ({step.label}, in {step.cwd})", file=stream, flush=True)
            try:
                code = runner.run(step).code
            except SindriError as exc:
                code, row["error"] = 127, str(exc)
            number = len(self.executions) + 1
            self.executions.append({"execution": number, **row, "cwd": str(step.cwd), "exit": code})
            if self.batch:
                row.update(execution=number, shared=False)
                if self._snapshot() == before:
                    self.cache[key] = (before, number, code)
                else:
                    self.cache.clear()
            results.append({**row, "exit": code})
        return results

    def _snapshot(self) -> str:
        root = self.config.root
        prefix = self.feature.dir.relative_to(root).as_posix()
        try:
            listed = git.output(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
        except UnicodeDecodeError:
            listed = None
        if not listed:
            paths = set()
            for folder, dirs, files in os.walk(root):
                dirs[:] = [name for name in dirs if name not in observe.SKIP_DIRS]
                paths.update(Path(folder, name).relative_to(root).as_posix() for name in files)
                paths.update(Path(folder, name).relative_to(root).as_posix()
                             for name in dirs if Path(folder, name).is_symlink())
        else:
            paths = {path for path in listed.split("\0") if path}
        paths = {path for path in paths if path != f"{prefix}/{FILE}" and not _inside(path, f"{prefix}/evidence")}
        paths |= self.approved | {CONFIG_NAME, f"{prefix}/spec.md", f"{prefix}/plan.md",
                                  f"{prefix}/{workunits.FILE}"}
        for folder in (f"{prefix}/contracts", f"{STATE_DIR}/profiles"):
            if (root / folder).is_dir():
                paths.update(p.relative_to(root).as_posix() for p in (root / folder).rglob("*") if p.is_file())
        state = [git.output(root, "rev-parse", "HEAD"), execution.path_state(root, sorted(paths))]
        return hashlib.sha256(json.dumps(state, sort_keys=True).encode()).hexdigest()


def _current(config: Config, feature: features.Feature, target: dict[str, Any]) -> tuple[str, str]:
    unit_print = execution.fingerprint(config, feature, target["unit"])
    item = target["item"]
    return (_fingerprint(config, feature, item) if item else unit_print), unit_print


def _refresh(config: Config, feature: features.Feature, data: dict[str, Any], store: dict[str, Any],
             target: dict[str, Any], runs: _Runs) -> dict[str, Any]:
    item, unit = target["item"], target["unit"]
    before, target["unit_print"] = _current(config, feature, target)
    results = runs.run(target["steps"])
    revision = git.output(config.root, "rev-parse", "HEAD") or "none"
    row: dict[str, Any] = ({"id": item["id"], "finding": item["finding"], "wu": item["wu"]} if item
                           else {"id": unit["id"], "digest": workunits.digest(data)})
    row.update(fingerprint=before, revision=revision, steps=results, refreshed=True,
               passed=all(step["exit"] == 0 for step in results))
    if runs.batch:
        row["batch"] = runs.batch
    problem = next((step["error"] for step in results if step.get("error")), None)
    try:
        if _config_state(loader.load(config.root)) != _config_state(config):
            problem = "The configuration changed during verification."
        else:
            _guard(config, feature)
            if _current(config, feature, target) != (before, target["unit_print"]):
                problem = "The approved files changed during verification."
    except SindriError as exc:
        problem = f"The approved state changed during verification: {exc}"
    _store_refresh(feature, data, target, row, problem)
    if item:
        item.setdefault("history", []).append(
            {"event": "refreshed", "passed": row["passed"], "fingerprint": before, "revision": revision.strip()})
        _save(feature, store)
    return row


def _store_refresh(feature: features.Feature, data: dict[str, Any], target: dict[str, Any],
                   row: dict[str, Any], problem: Optional[str]) -> None:
    if problem:
        row.update(passed=False, problem=problem)
    folder = feature.path("evidence")
    atomic_write(folder / f"{row['id']}.json", json.dumps(row, indent=2) + "\n")
    if target["item"]:
        linked = {"id": target["unit"]["id"], "digest": workunits.digest(data),
                  **{k: v for k, v in row.items() if k not in ("id", "finding", "wu")},
                  "fingerprint": target["unit_print"], "source": row["id"]}
        atomic_write(folder / f"{linked['id']}.json", json.dumps(linked, indent=2) + "\n")


def done(config: Config, feature: features.Feature, repair_id: str) -> dict[str, Any]:
    _guard(config, feature)
    store = load_optional(feature)
    item = _find(store, repair_id)
    if item["status"] != "in_progress":
        raise SindriError(f"{item['id']} is not in progress.")
    _scope_check(config, feature, item)
    _action_check(config, item)
    problem = evidence_problem(config, feature, item)
    if problem:
        raise SindriError(problem, "Fix the checks and run `sindri fix verify` again.")
    item["status"] = "done"
    item["history"].append({"event": "done"})
    _save(feature, store)
    return item


def fail(config: Config, feature: features.Feature, repair_id: str) -> dict[str, Any]:
    _ready(config, feature)
    store = load_optional(feature)
    item = _find(store, repair_id)
    item["cycles"] = int(item.get("cycles") or 0) + 1
    item["history"].append({"event": "failed", "cycles": item["cycles"]})
    limit = int(config.get("quality.max_repair_cycles"))
    if item["cycles"] >= limit:
        item["status"] = "blocked"
        _report(config, feature, item)
    elif item["status"] == "done":
        item["status"] = "open"
    _save(feature, store)
    return item


def defer(config: Config, feature: features.Feature, repair_id: str, resolved_by: Optional[str] = None,
          summary: Optional[str] = None) -> dict[str, Any]:
    _ready(config, feature)
    store = load_optional(feature)
    item = _find(store, repair_id)
    if item["class"] == "in_scope":
        raise SindriError(f"{item['id']} is in scope and cannot be deferred.",
                          "Repair it, or record a scope change and use /sindri.amend.")
    event: dict[str, Any] = {"event": "deferred"}
    if resolved_by:
        if item["class"] != "scope_change":
            raise SindriError(f"{item['id']} is {item['class']}; only a scope_change links an amendment.")
        if not (summary or "").strip():
            raise SindriError("Linking an amendment needs --summary.")
        _guard(config, feature)
        data = workunits.load(feature)
        unit = workunits.find(data, resolved_by)
        problem = (f"{unit['id']} is not done." if unit.get("status") != "done"
                   else _unit_problem(config, feature, data, unit))
        if problem:
            raise SindriError(problem, "Finish and verify the approved amendment first.")
        event.update(resolved_by=unit["id"], summary=summary.strip(), digest=data["approval"]["digest"],
                     contract=data["approval"].get("contract"))
    item["status"] = "deferred"
    item.setdefault("history", []).append(event)
    _save(feature, store)
    return item


def evidence_problem(config: Config, feature: features.Feature, item: dict[str, Any]) -> Optional[str]:
    path = feature.path("evidence") / f"{item['id']}.json"
    if not path.is_file():
        return f"{item['id']} has no verification evidence."
    try:
        record_ = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return f"{item['id']} has unreadable evidence."
    if not record_.get("passed"):
        return f"{item['id']} checks did not pass."
    if record_.get("fingerprint") != _fingerprint(config, feature, item):
        return f"{item['id']} evidence is stale."
    return None


def open_blockers(feature: features.Feature) -> list[str]:
    store = load_optional(feature)
    blocked = []
    for row in store["repairs"]:
        if row.get("class") == "in_scope" and row.get("status") in ("open", "in_progress", "blocked"):
            blocked.append(row["id"])
        elif row.get("class") == "scope_change" and row.get("status") in ("open", "in_progress", "blocked"):
            blocked.append(row["id"])
    return blocked


def delivery_problems(config: Config, feature: features.Feature) -> list[str]:
    problems = []
    store = load_optional(feature)
    for item in store["repairs"]:
        if item.get("status") == "in_progress":
            try:
                _scope_check(config, feature, item)
            except SindriError as exc:
                problems.append(str(exc))
        if item.get("status") == "done":
            problem = evidence_problem(config, feature, item)
            if problem:
                problems.append(f"{problem} Run `sindri fix verify {item['id']}` to refresh it."
                                if _refreshable(item) else problem)
    return problems


def _guard(config: Config, feature: features.Feature) -> None:
    _odd(config)
    _ready(config, feature)
    _workflow(config, feature)
    data = workunits.load(feature)
    if not workunits.is_approved(data):
        raise SindriError("The Work Units are not approved, or changed after the approval.",
                          "Review them and run `sindri wu approve`.")
    problem = scope.drift(feature, data)
    if problem:
        raise SindriError(problem, "Use /sindri.amend and approve the new scope.")
    if any(row["status"] == "blocked" for row in load_optional(feature)["repairs"]):
        raise SindriError("Repair is paused after repeated failed cycles.",
                          "Read convergence.md and decide with the user.")


def _ready(config: Config, feature: features.Feature) -> None:
    _branch(config, feature)
    report_errors = trace.check(config, feature, "tasks").errors
    if report_errors:
        raise SindriError("The feature is not ready to repair:\n" + "\n".join(f"  - {item}" for item in report_errors))


def _branch(config: Config, feature: features.Feature) -> None:
    execution._branch(config, feature)
    data = workunits.load_optional(feature)
    pinned = ((data or {}).get("approval") or {}).get("branch")
    current = git.current_branch(config.root)
    if pinned and current and current != pinned:
        raise SindriError(f"The current branch is {current}, not the approved branch {pinned}.",
                          "Check out the approved branch, or pass the matching --feature.")


def _workflow(config: Config, feature: features.Feature) -> None:
    workflow_id = workflow_record.selected(config)
    if not workflow_id:
        return
    from sindri.core import workflows
    data = workflows.load(config, workflow_id)
    if data.get("feature") == feature.id and data.get("strategy") != "odd" and not workflow_record.is_approved(data):
        raise SindriError(f"{workflow_id} is not approved, or the approved scope changed.",
                          "Ask the user, then run `sindri workflow approve`.")


def _odd(config: Config) -> None:
    workflow_id = workflow_record.selected(config)
    if not workflow_id:
        return
    from sindri.core import workflows
    data = workflows.load(config, workflow_id)
    if data.get("strategy") == "odd" and data.get("state") != "escalated":
        raise SindriError(f"{workflow_id} is an ODD change.",
                          "Keep the ODD record, or escalate to SDD before using repair.")


def _normalize(finding: dict[str, Any]) -> dict[str, Any]:
    files = finding.get("files") or []
    return {
        "finding": str(finding.get("finding", "")).upper(),
        "class": finding.get("class"),
        "wu": str(finding.get("wu", "")).upper(),
        "requirement": str(finding.get("requirement", "")).upper(),
        "acceptance": str(finding.get("acceptance", "")).strip(),
        "summary": str(finding.get("summary", "")).strip(),
        "files": files,
    }


def _finding_problems(data: dict[str, Any], item: dict[str, Any]) -> list[str]:
    problems = []
    if not FINDING_RE.match(item["finding"]):
        problems.append("finding must look like F-001")
    if item["class"] not in CLASSES:
        problems.append("class must be in_scope, scope_change or non_blocking")
    if not item["acceptance"] or not item["summary"]:
        problems.append("acceptance and summary are required")
    try:
        unit = workunits.find(data, item["wu"])
    except SindriError as exc:
        return problems + [str(exc)]
    if item["requirement"] not in unit.get("requirements", []):
        problems.append(f"{item['requirement']} is not a requirement of {unit['id']}")
    if item["acceptance"] not in unit.get("acceptance", []):
        problems.append(f"acceptance is not an approved criterion of {unit['id']}")
    allowed = {entry["path"]: entry["action"] for entry in unit.get("files", [])}
    tests = set(unit.get("tests", []))
    if item["class"] == "in_scope":
        if unit.get("status") != "done":
            problems.append(f"{unit['id']} must already be done")
        if not item["files"]:
            problems.append("an in-scope repair needs at least one file")
        for entry in item["files"]:
            path = entry.get("path") if isinstance(entry, dict) else None
            action = entry.get("action") if isinstance(entry, dict) else None
            if not isinstance(path, str) or relative_problem(path):
                problems.append("each file needs a safe relative path")
            elif path not in allowed and path not in tests:
                problems.append(f"{path} is outside {unit['id']}")
            elif action not in ("create", "modify", "delete"):
                problems.append(f"{path} needs an action")
            elif not _action_allowed(allowed.get(path), path in tests, action):
                problems.append(f"{path} action {action} does not match the approved action")
    return problems


def _action_allowed(approved: Optional[str], is_test: bool, action: str) -> bool:
    if is_test:
        return action in ("create", "modify")
    if approved == "create":
        return action in ("create", "modify")
    return action == approved


def _action_check(config: Config, item: dict[str, Any]) -> None:
    for entry in item.get("files", []):
        target = safe_join(config.root, entry["path"])
        exists = target.exists()
        if entry["action"] == "delete" and exists:
            raise SindriError(f"{entry['path']} should be deleted by {item['id']}.")
        if entry["action"] in ("create", "modify") and not exists:
            raise SindriError(f"{entry['path']} is missing after {item['id']}.")


def _scope_check(config: Config, feature: features.Feature, item: dict[str, Any]) -> None:
    allowed = {entry["path"] for entry in item.get("files", [])}
    baseline = execution.baseline_record(feature, item["id"])
    prefix = feature.dir.relative_to(config.root).as_posix()
    current = execution.path_state(config.root, execution._changed(config.root))
    for path in execution._changed(config.root):
        if path in allowed or _inside(path, prefix):
            continue
        previous = baseline["state"].get(path)
        if path in baseline["changed"] and previous and previous == current.get(path):
            continue
        raise SindriError(f"{path} is outside {item['id']}.",
                          "Keep the repair inside the approved files, or stop and ask.")
    for path, previous in baseline["state"].items():
        if path in allowed or _inside(path, prefix):
            continue
        if previous != execution.path_state(config.root, [path]).get(path):
            raise SindriError(f"{path} is outside {item['id']}.",
                              "Keep the repair inside the approved files, or stop and ask.")


def _inside(path: str, prefix: str) -> bool:
    return path == prefix or path.startswith(prefix + "/")


def _fingerprint(config: Config, feature: features.Feature, item: dict[str, Any]) -> str:
    digest = hashlib.sha256()
    digest.update(json.dumps(item.get("files"), sort_keys=True).encode())
    for entry in item.get("files", []):
        target = safe_join(config.root, entry["path"])
        digest.update(entry["path"].encode())
        digest.update(target.read_bytes() if target.is_file() else b"")
    return digest.hexdigest()


def _match(store: dict[str, Any], finding: str) -> Optional[dict[str, Any]]:
    found = [row for row in store["repairs"] if row.get("finding") == finding or row.get("id") == finding]
    return found[-1] if found else None


def _find(store: dict[str, Any], repair_id: str) -> dict[str, Any]:
    wanted = repair_id.upper()
    matches = [row for row in store["repairs"] if row["id"] == wanted or row["finding"] == wanted]
    if not matches:
        raise SindriError(f"{repair_id} does not exist in {FILE}.")
    for status in ("in_progress", "open", "blocked"):
        for row in reversed(matches):
            if row["status"] == status:
                return row
    return matches[-1]


def _next_id(store: dict[str, Any]) -> str:
    numbers = [int(row["id"].split("-")[1]) for row in store["repairs"] if REPAIR_RE.match(row.get("id", ""))]
    return f"FX-{max(numbers, default=0) + 1:03d}"


def _report(config: Config, feature: features.Feature, item: dict[str, Any]) -> None:
    evidence = feature.path("evidence") / f"{item['id']}.json"
    detail = evidence.read_text(encoding="utf-8") if evidence.is_file() else "No evidence file."
    text = "\n".join([
        f"# Convergence: {feature.id}",
        "",
        f"**Status**: PAUSED",
        "",
        f"- Finding: {item['finding']}",
        f"- Repair: {item['id']}",
        f"- Work Unit: {item['wu']}",
        f"- Cycles: {item['cycles']}",
        f"- Limit: {config.get('quality.max_repair_cycles')}",
        "",
        "## Failed evidence",
        "",
        "```json",
        detail.strip(),
        "```",
        "",
        "## Decision",
        "",
        "Fix the underlying cause, clarify the design, or defer only a non-blocking improvement.",
        "A mandatory security finding or missing required evidence cannot be approved away.",
        "",
    ])
    atomic_write(feature.path("convergence.md"), text)


def _save(feature: features.Feature, data: dict[str, Any]) -> None:
    atomic_write(feature.path(FILE), json.dumps(data, indent=2, ensure_ascii=False) + "\n")
