"""Work Units: small, reviewable pieces of work stored in work-units.json."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
from typing import Any, Optional

from sindri.core.features import Feature
from sindri.core.paths import atomic_write, relative_problem
from sindri.errors import SindriError

FILE = "work-units.json"
STATUSES = ("pending", "in_progress", "done", "blocked")
ACTIONS = ("create", "modify", "delete")
WU_RE = re.compile(r"^WU-\d{3,}$")
TASK_RE = re.compile(r"^T\d{3,}$")
REQ_RE = re.compile(r"^(?:FR|NFR)-\d{3,}$")
FIELDS = {"id", "title", "files", "tasks", "requirements", "depends_on", "subtasks",
          "acceptance", "tests", "tests_waived", "status", "module", "notes"}


def load(feature: Feature) -> dict[str, Any]:
    path = feature.path(FILE)
    if not path.is_file():
        raise SindriError(f"{feature.id} has no {FILE}.", "Run /sindri.tasks first.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SindriError(f"{FILE} is not valid JSON: line {exc.lineno}, {exc.msg}.") from exc
    problems = validate(data)
    if problems:
        raise SindriError(f"{FILE} has problems:\n" + "\n".join(f"  - {p}" for p in problems))
    return data


def validate(data: Any) -> list[str]:
    if not isinstance(data, dict) or not isinstance(data.get("work_units"), list):
        return ["must be an object with a 'work_units' list"]
    units = data["work_units"]
    if not units:
        return ["'work_units' is empty"]
    problems: list[str] = []
    ids: list[str] = []
    for index, unit in enumerate(units):
        if not isinstance(unit, dict):
            problems.append(f"work_units[{index}]: must be an object")
            continue
        label = str(unit.get("id", f"work_units[{index}]"))
        ids.append(label)
        problems += [f"{label}: {p}" for p in _unit_problems(unit)]
    problems += [f"{i}: the id is repeated" for i in sorted({i for i in ids if ids.count(i) > 1})]
    if problems:
        return problems
    for unit in units:
        for dep in unit.get("depends_on", []):
            if dep not in ids:
                problems.append(f"{unit['id']}: depends on '{dep}', which does not exist")
    return problems or _cycle(units)


def _unit_problems(unit: dict[str, Any]) -> list[str]:
    problems = [f"unknown field '{k}'" for k in unit if k not in FIELDS]
    if not WU_RE.match(str(unit.get("id", ""))):
        problems.append("the id must look like WU-001")
    if not isinstance(unit.get("title"), str) or not unit["title"].strip():
        problems.append("title is required")
    if unit.get("status", "pending") not in STATUSES:
        problems.append(f"status must be one of {', '.join(STATUSES)}")
    files = unit.get("files")
    if not isinstance(files, list) or not files:
        problems.append("files needs at least one entry")
    else:
        for entry in files:
            path = entry.get("path") if isinstance(entry, dict) else None
            if not isinstance(path, str) or entry.get("action") not in ACTIONS:
                problems.append("each file needs a path and an action: " + ", ".join(ACTIONS))
            elif relative_problem(path):
                problems.append(f"file path {relative_problem(path)}")
    for key, pattern in (("tasks", TASK_RE), ("requirements", REQ_RE), ("depends_on", WU_RE),
                         ("subtasks", None), ("acceptance", None), ("tests", None)):
        value = unit.get(key, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            problems.append(f"{key} must be a list of text values")
        elif pattern:
            problems += [f"{key}: '{v}' has the wrong format" for v in value if not pattern.match(v)]
        elif key == "tests":
            problems += [f"tests: {relative_problem(v)}" for v in value if relative_problem(v)]
    if not unit.get("acceptance"):
        problems.append("acceptance needs at least one verifiable criterion")
    return problems


def _cycle(units: list[dict[str, Any]]) -> list[str]:
    pending = {u["id"]: set(u.get("depends_on", [])) for u in units}
    while pending:
        free = [i for i, deps in pending.items() if not deps & pending.keys()]
        if not free:
            return ["dependency loop between " + ", ".join(sorted(pending))]
        for unit_id in free:
            del pending[unit_id]
    return []


def digest(data: dict[str, Any]) -> str:
    """Fingerprint of the approved scope. Progress (status) does not change it."""
    scope = [{k: v for k, v in u.items() if k not in ("status", "notes")} for u in data["work_units"]]
    return hashlib.sha256(json.dumps(scope, sort_keys=True).encode()).hexdigest()


def is_approved(data: dict[str, Any]) -> bool:
    approval = data.get("approval")
    return isinstance(approval, dict) and approval.get("digest") == digest(data)


def approve(feature: Feature) -> dict[str, Any]:
    data = load(feature)
    from sindri.core.scope import freeze
    data["approval"] = {"at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
                        "digest": digest(data), **freeze(feature, data)}
    _save(feature, data)
    return data


def find(data: dict[str, Any], unit_id: str) -> dict[str, Any]:
    for unit in data["work_units"]:
        if unit["id"] == unit_id.upper():
            return unit
    raise SindriError(f"{unit_id} does not exist in {FILE}.")


def ready(data: dict[str, Any]) -> list[dict[str, Any]]:
    """Pending units whose dependencies are done."""
    done = {u["id"] for u in data["work_units"] if u.get("status") == "done"}
    return [u for u in data["work_units"]
            if u.get("status", "pending") == "pending" and set(u.get("depends_on", [])) <= done]


def set_status(feature: Feature, unit_id: str, status: str, require_tests: bool) -> dict[str, Any]:
    data = load(feature)
    unit = find(data, unit_id)
    if status in ("in_progress", "done"):
        if not is_approved(data):
            raise SindriError("The Work Units are not approved, or changed after the approval.",
                              "Review them and run `sindri wu approve`.")
        states = {u["id"]: u.get("status", "pending") for u in data["work_units"]}
        waiting = [d for d in unit.get("depends_on", []) if states[d] != "done"]
        if waiting:
            raise SindriError(f"{unit['id']} still depends on {', '.join(waiting)}.")
    if status == "done" and require_tests and not unit.get("tests") and not unit.get("tests_waived"):
        raise SindriError(f"{unit['id']} declares no tests.",
                          "Add them to 'tests', or explain why not in 'tests_waived'.")
    if status == "in_progress" and unit.get("status") == "in_progress":
        return unit
    if status == "done":
        from sindri.config import loader
        from sindri.core.execution import evidence_problem
        problem = evidence_problem(loader.load(), feature, data, unit)
        if problem:
            raise SindriError(problem, "Fix the checks and run `sindri wu verify` again.")
    unit["status"] = status
    _save(feature, data)
    if status == "done":
        _tick_tasks(feature, data)
    return unit


def _tick_tasks(feature: Feature, data: dict[str, Any]) -> None:
    """Check a task in tasks.md once every Work Unit that covers it is done."""
    path = feature.path("tasks.md")
    if not path.is_file():
        return
    unfinished = {t for u in data["work_units"] if u.get("status") != "done" for t in u.get("tasks", [])}
    finished = {t for u in data["work_units"] for t in u.get("tasks", [])} - unfinished

    def tick(match: re.Match) -> str:
        return f"{match[1]}[x] {match[2]}" if match[2] in finished else match[0]

    text = path.read_text(encoding="utf-8")
    atomic_write(path, re.sub(r"(?m)^(\s*- )\[ \] (T\d{3,})\b", tick, text))


def progress(data: dict[str, Any]) -> dict[str, int]:
    states = [u.get("status", "pending") for u in data["work_units"]]
    return {s: states.count(s) for s in STATUSES}


def _save(feature: Feature, data: dict[str, Any]) -> None:
    atomic_write(feature.path(FILE), json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def load_optional(feature: Feature) -> Optional[dict[str, Any]]:
    return load(feature) if feature.path(FILE).is_file() else None
