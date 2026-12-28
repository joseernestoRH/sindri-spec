"""Deterministic Work Unit planning. Cursor writes the code; this module only selects and checks."""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Any, Optional

from sindri.config.loader import Config
from sindri.core import features, git, runner, scope, trace, workunits
from sindri.core.paths import safe_join
from sindri.core.workflows import record as workflow_record
from sindri.errors import SindriError

MODES = ("next", "all", "resume", "parallel")
WORKERS = 2
MAX_WORKERS = 4
SHARED = ("sindri.yaml", "openapi", "swagger", "migration", "migrations", "contracts/")
PARALLEL_REASON = ("Parallel execution is unavailable: this adapter cannot run isolated workers "
                   "or coordinate canonical Work Unit state. Use sequential --all.")


def plan(config: Config, feature: features.Feature, mode: str = "next",
         unit_id: Optional[str] = None) -> dict[str, Any]:
    """Read-only execution plan. Does not start, approve or change files."""
    if mode not in MODES:
        raise SindriError(f"Unknown execution mode '{mode}'.",
                          "Use --next, --all, --resume or --parallel.")
    if unit_id and mode != "next":
        raise SindriError("A Work Unit id can be combined only with the default mode or --next.",
                          "Choose one mode.")
    _branch(config, feature)
    _gates(config, feature)
    data = workunits.load(feature)
    approved = workunits.is_approved(data)
    rows = [_row(config, feature, unit, data) for unit in data["work_units"]]
    ready = sorted((row["id"] for row in rows if row["state"] == "runnable"))
    active = [row["id"] for row in rows if row["state"] == "in_progress"]
    blocked = [row["id"] for row in rows if row["state"] == "blocked"]
    selected: list[str] = []
    if not approved:
        reason = "Work Units are not approved, or the scope changed after approval."
    elif unit_id:
        unit = workunits.find(data, unit_id)
        row = next(item for item in rows if item["id"] == unit["id"])
        if row["state"] not in ("runnable", "in_progress"):
            raise SindriError(f"{unit['id']} cannot start: {row['reason']}.")
        selected = [unit["id"]]
        reason = _resume_reason(row) if row["state"] == "in_progress" else row["reason"]
    elif active:
        selected = active[:1]
        reason = _resume_reason(next(row for row in rows if row["id"] == active[0]))
    elif blocked and mode in ("all", "resume", "parallel"):
        reason = "A Work Unit is blocked. Resolve it explicitly before continuing."
    elif mode == "resume":
        selected = ready[:1]
        reason = "Continue pending work." if selected else _idle(rows)
    elif mode == "all":
        selected = _sequence(data)
        reason = "Sequential order. Recompute the plan after each completed unit."
    elif mode == "parallel":
        selected = _waves(data)[0] if ready else []
        reason = PARALLEL_REASON
    else:
        selected = ready[:1]
        reason = "Next ready Work Unit." if selected else _idle(rows)
    if approved and selected and mode != "parallel":
        _scope(config, feature, data, selected[0])
    complete = all(row["state"] == "done" for row in rows)
    return {
        "feature": feature.id,
        "mode": mode,
        "approved": approved,
        "complete": complete,
        "selected": selected if approved else [],
        "reason": reason if approved else "Approval is required before any unit starts.",
        "units": rows,
        "order": _sequence(data) if approved else [],
        "waves": _waves(data),
        "exclusions": _exclusions(data),
        "changed": _changed(config.root),
        "parallel": {"available": False, "workers": WORKERS, "max_workers": MAX_WORKERS,
                     "reason": PARALLEL_REASON, "fallback": "--all"},
        "review_iterations": config.get("quality.max_review_iterations"),
        "validation": _validation(feature),
    }


def verify(config: Config, feature: features.Feature, unit_id: str, quiet: bool = False) -> dict[str, Any]:
    """Run the configured checks for one in-progress unit and store the real exit codes."""
    _branch(config, feature)
    _gates(config, feature)
    data = workunits.load(feature)
    if not workunits.is_approved(data):
        raise SindriError("The Work Units are not approved, or changed after the approval.",
                          "Review them and run `sindri wu approve`.")
    unit = workunits.find(data, unit_id)
    status = unit.get("status")
    if status not in ("in_progress", "done"):
        raise SindriError(f"{unit['id']} is not in progress.",
                          "Start it with `sindri wu start` before verifying.")
    if status == "in_progress":
        _scope(config, feature, data, unit["id"])
    module = unit.get("module")
    steps = [step for name in runner.QUALITY_ORDER for step in runner.plan(config, name, module)]
    if config.get("quality.require_tests") and not unit.get("tests_waived") and not any(
            step.name == "test" for step in steps):
        raise SindriError("A test command is required, but none is defined.",
                          "Add commands.test to sindri.yaml.")
    if not steps and not unit.get("tests_waived"):
        raise SindriError(f"{unit['id']} has no configured check to run.")
    results = []
    for step in steps:
        print(f"$ {step.command}   ({step.label}, in {step.cwd})",
              file=sys.stderr if quiet else sys.stdout, flush=True)
        ran = runner.run(step)
        results.append({"command": step.command, "module": step.module, "exit": ran.code, "name": step.name})
    passed = all(item["exit"] == 0 for item in results)
    record = {"id": unit["id"], "digest": workunits.digest(data), "fingerprint": fingerprint(config, feature, unit),
              "revision": git.output(config.root, "rev-parse", "HEAD") or "none",
              "passed": passed,
              "steps": [{**item, "test": item["command"]} for item in results]}
    _write_evidence(feature, record)
    return record


def remember_baseline(config: Config, feature: features.Feature, unit_id: str) -> None:
    """Record the dirty paths that already existed when the unit started."""
    from sindri.core.paths import atomic_write
    changed = _changed(config.root)
    atomic_write(_baseline_path(feature, unit_id),
                 json.dumps({"changed": changed, "state": path_state(config.root, changed)}, indent=2) + "\n")


def reconcile(feature: features.Feature) -> list[str]:
    """Make tasks.md match canonical Work Unit status. Does not change unit status."""
    data = workunits.load(feature)
    path = feature.path("tasks.md")
    if not path.is_file():
        return []
    done = {unit["id"] for unit in data["work_units"] if unit.get("status") == "done"}
    finished = {task for unit in data["work_units"] if unit["id"] in done for task in unit.get("tasks", [])}
    unfinished = {task for unit in data["work_units"] if unit["id"] not in done for task in unit.get("tasks", [])}
    finished -= unfinished
    changed = []
    lines = []
    for line in path.read_text(encoding="utf-8").splitlines():
        updated = line
        for task in finished:
            updated = updated.replace(f"- [ ] {task}", f"- [x] {task}")
        for task in unfinished:
            updated = updated.replace(f"- [x] {task}", f"- [ ] {task}")
            updated = updated.replace(f"- [X] {task}", f"- [ ] {task}")
        if updated != line:
            changed.append(updated.strip())
        lines.append(updated)
    if changed:
        from sindri.core.paths import atomic_write
        atomic_write(path, "\n".join(lines) + "\n")
    return changed


def evidence_problem(config: Config, feature: features.Feature, data: dict[str, Any],
                     unit: dict[str, Any]) -> Optional[str]:
    path = _evidence_path(feature, unit["id"])
    if not path.is_file():
        return None
    record = _read_evidence(path)
    if record is None:
        return f"{unit['id']} has unreadable evidence."
    if record.get("digest") != workunits.digest(data):
        return f"{unit['id']} evidence does not match the approved scope."
    if record.get("fingerprint") and record.get("fingerprint") != fingerprint(config, feature, unit):
        return f"{unit['id']} evidence is stale."
    if not record.get("passed"):
        return f"{unit['id']} checks did not pass."
    return None


def fingerprint(config: Config, feature: features.Feature, unit: dict[str, Any]) -> str:
    digest = hashlib.sha256()
    digest.update(workunits.digest(workunits.load(feature)).encode())
    for path in _paths(unit):
        target = safe_join(config.root, path)
        digest.update(path.encode())
        digest.update(target.read_bytes() if target.is_file() else b"")
    return digest.hexdigest()


def _row(config: Config, feature: features.Feature, unit: dict[str, Any],
         data: dict[str, Any]) -> dict[str, Any]:
    status = unit.get("status", "pending")
    states = {item["id"]: item.get("status", "pending") for item in data["work_units"]}
    waiting = [dep for dep in unit.get("depends_on", []) if states.get(dep) != "done"]
    evidence = _evidence_state(config, feature, data, unit)
    if status == "done":
        state, reason = "done", "Already completed."
    elif status == "blocked":
        state, reason = "blocked", unit.get("notes") or "Blocked. Reset only after an explicit decision."
    elif status == "in_progress":
        state = "in_progress"
        reason = ("Interrupted or still running. Inspect changes and revalidate."
                  if evidence != "passed" else "In progress. Checks already passed; finish or revalidate.")
    elif waiting:
        state, reason = "waiting", "Depends on " + ", ".join(waiting)
    else:
        state, reason = "runnable", "Dependencies are done."
    return {"id": unit["id"], "title": unit["title"], "state": state, "reason": reason,
            "depends_on": list(unit.get("depends_on", [])), "evidence": evidence}


def _sequence(data: dict[str, Any]) -> list[str]:
    remaining = {unit["id"]: unit for unit in data["work_units"] if unit.get("status") != "done"}
    done = {unit["id"] for unit in data["work_units"] if unit.get("status") == "done"}
    order = []
    while remaining:
        ready = sorted(unit_id for unit_id, unit in remaining.items()
                       if unit.get("status") != "blocked"
                       and set(unit.get("depends_on", [])) <= done)
        if not ready:
            break
        chosen = ready[0]
        order.append(chosen)
        done.add(chosen)
        del remaining[chosen]
    return order


def _waves(data: dict[str, Any]) -> list[list[str]]:
    units = {unit["id"]: unit for unit in data["work_units"]}
    pending = [unit_id for unit_id in _sequence(data)]
    waves = []
    placed: set[str] = set()
    while pending:
        wave: list[str] = []
        deferred = []
        for unit_id in pending:
            unit = units[unit_id]
            deps_ready = set(unit.get("depends_on", [])) <= (
                placed | {item["id"] for item in data["work_units"] if item.get("status") == "done"})
            if deps_ready and all(_independent(unit, units[other]) for other in wave):
                wave.append(unit_id)
            else:
                deferred.append(unit_id)
        if not wave:
            waves.append(pending)
            break
        waves.append(wave)
        placed.update(wave)
        pending = deferred
    return waves


def _independent(left: dict[str, Any], right: dict[str, Any]) -> bool:
    return _conflict(left, right) is None


def _conflict(left: dict[str, Any], right: dict[str, Any]) -> Optional[str]:
    if left["id"] in right.get("depends_on", []) or right["id"] in left.get("depends_on", []):
        return "dependency"
    shared_tasks = sorted(set(left.get("tasks", [])) & set(right.get("tasks", [])))
    if shared_tasks:
        return "shared task " + ", ".join(shared_tasks)
    left_paths, right_paths = _paths(left), _paths(right)
    for first in left_paths:
        for second in right_paths:
            if _overlap(first, second):
                return f"overlapping path {first} and {second}"
    for path in left_paths + right_paths:
        if _shared(path):
            return f"shared resource {path}"
    return None


def _exclusions(data: dict[str, Any]) -> list[dict[str, Any]]:
    units = [unit for unit in data["work_units"] if unit.get("status") != "done"]
    found = []
    for index, left in enumerate(units):
        for right in units[index + 1:]:
            reason = _conflict(left, right)
            if reason:
                found.append({"units": [left["id"], right["id"]], "reason": reason})
    return found


def _paths(unit: dict[str, Any]) -> list[str]:
    files = [entry["path"].replace("\\", "/") for entry in unit.get("files", [])]
    return sorted(set(files + [item.replace("\\", "/") for item in unit.get("tests", [])]))


def _overlap(left: str, right: str) -> bool:
    a, b = left.strip("/").lower(), right.strip("/").lower()
    return a == b or a.startswith(b + "/") or b.startswith(a + "/")


def _shared(path: str) -> bool:
    text = path.lower()
    return any(token in text for token in SHARED)


def _branch(config: Config, feature: features.Feature) -> None:
    branch = git.current_branch(config.root)
    if branch and features.ID_RE.match(branch) and branch != feature.id:
        raise SindriError(f"The current branch is {branch}, not {feature.id}.",
                          "Check out the feature branch, or pass the matching --feature.")


def _gates(config: Config, feature: features.Feature) -> None:
    report = trace.check(config, feature, "tasks")
    if report.errors:
        raise SindriError("The feature is not ready to implement:\n" +
                          "\n".join(f"  - {item}" for item in report.errors))
    data = workunits.load_optional(feature)
    problem = scope.drift(feature, data) if data and workunits.is_approved(data) else None
    if problem:
        raise SindriError(problem, "Use /sindri.amend and approve the new scope.")
    workflow_id = workflow_record.selected(config)
    if not workflow_id:
        return
    from sindri.core import workflows
    data = workflows.load(config, workflow_id)
    if data.get("feature") == feature.id and data.get("strategy") != "odd" and not workflow_record.is_approved(data):
        raise SindriError(f"{workflow_id} is not approved, or the approved scope changed.",
                          "Ask the user, then run `sindri workflow approve`.")


def _resume_reason(row: dict[str, Any]) -> str:
    if row.get("evidence") == "passed":
        return f"{row['id']} is already in progress. Resume it; do not start it again."
    return f"{row['id']} is already in progress. Inspect changes and revalidate; do not start it again."


def _evidence_state(config: Config, feature: features.Feature, data: dict[str, Any],
                    unit: dict[str, Any]) -> str:
    path = _evidence_path(feature, unit["id"])
    if not path.is_file():
        return "none"
    record = _read_evidence(path)
    if record is None:
        return "unreadable"
    if record.get("digest") != workunits.digest(data):
        return "stale"
    if record.get("fingerprint") and record.get("fingerprint") != fingerprint(config, feature, unit):
        return "stale"
    return "passed" if record.get("passed") else "failed"


def _read_evidence(path: Path) -> Optional[dict[str, Any]]:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return None
    return record if isinstance(record, dict) else None


def _scope(config: Config, feature: features.Feature, data: dict[str, Any], unit_id: str) -> None:
    unit = workunits.find(data, unit_id)
    if unit.get("status") != "in_progress":
        active = [item["id"] for item in data["work_units"] if item.get("status") == "in_progress"]
        if active and unit_id not in active:
            raise SindriError(f"{active[0]} is already in progress.",
                              "Resume that unit before starting another.")
        return
    allowed = set(_paths(unit))
    baseline = set(_baseline(feature, unit_id))
    prefix = feature.dir.relative_to(config.root).as_posix()
    for path in _changed(config.root):
        if path in baseline or path in allowed or path.startswith(prefix):
            continue
        raise SindriError(f"{path} is outside {unit_id}.",
                          "Keep the change inside the unit, or stop and ask.")


def _changed(root: Path) -> list[str]:
    text = git.output(root, "status", "--porcelain", "-uall")
    if not text:
        return []
    found = []
    for line in text.splitlines():
        path = line[3:].strip().strip('"')
        if " -> " in path:
            path = path.split(" -> ", 1)[1].strip().strip('"')
        if path:
            found.append(path.replace("\\", "/"))
    return found


def _idle(rows: list[dict[str, Any]]) -> str:
    if all(row["state"] == "done" for row in rows):
        return "Every Work Unit is done."
    if any(row["state"] == "blocked" for row in rows):
        return "No unit is ready because a Work Unit is blocked."
    return "No unit is ready. A dependency is still waiting."


def _validation(feature: features.Feature) -> Optional[str]:
    path = feature.path("validation.md")
    if not path.is_file():
        return None
    text = path.read_text(encoding="utf-8")
    if "**Status**: PASSED" in text:
        return "PASSED"
    if "**Status**: FAILED" in text:
        return "FAILED"
    return "UNKNOWN"


def _evidence_path(feature: features.Feature, unit_id: str) -> Path:
    return feature.path("evidence") / f"{unit_id}.json"


def _baseline_path(feature: features.Feature, unit_id: str) -> Path:
    return feature.path("evidence") / f"{unit_id}.baseline.json"


def path_state(root: Path, paths: list[str]) -> dict[str, dict[str, str]]:
    return {path: _one_state(root, path) for path in paths}


def _one_state(root: Path, path: str) -> dict[str, str]:
    target = root / path
    try:
        if target.is_symlink():
            resolved = target.resolve()
            base = root.resolve()
            if resolved != base and base not in resolved.parents:
                return {"kind": "escape"}
            digest = hashlib.sha256(target.read_bytes()).hexdigest() if target.is_file() else ""
            return {"kind": "symlink", "target": os.readlink(target), "digest": digest}
        if target.is_file():
            return {"kind": "file", "digest": hashlib.sha256(target.read_bytes()).hexdigest()}
        if target.is_dir():
            return {"kind": "dir"}
        return {"kind": "missing"}
    except OSError:
        return {"kind": "unreadable"}


def baseline_record(feature: features.Feature, unit_id: str) -> dict[str, Any]:
    path = _baseline_path(feature, unit_id)
    if not path.is_file():
        return {"changed": [], "state": {}}
    record = _read_evidence(path) or {}
    changed = record.get("changed") if isinstance(record.get("changed"), list) else []
    state = record.get("state") if isinstance(record.get("state"), dict) else {}
    return {"changed": [item for item in changed if isinstance(item, str)], "state": state}


def _baseline(feature: features.Feature, unit_id: str) -> list[str]:
    return baseline_record(feature, unit_id)["changed"]


def _write_evidence(feature: features.Feature, record: dict[str, Any]) -> None:
    from sindri.core.paths import atomic_write
    atomic_write(_evidence_path(feature, record["id"]), json.dumps(record, indent=2) + "\n")
