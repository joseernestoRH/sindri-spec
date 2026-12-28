"""In-scope repair. Reuses Work Unit approval and evidence; it does not create units."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Optional

from sindri.config.loader import Config
from sindri.core import execution, features, git, runner, scope, trace, workunits
from sindri.core.paths import atomic_write, relative_problem, safe_join
from sindri.core.workflows import record as workflow_record
from sindri.errors import SindriError

FILE = "repairs.json"
CLASSES = ("in_scope", "scope_change", "non_blocking")
STATUSES = ("open", "in_progress", "done", "blocked", "deferred")
FINDING_RE = re.compile(r"^F-\d{3,}$")
REPAIR_RE = re.compile(r"^FX-\d{3,}$")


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
    existing = next((row for row in store["repairs"] if row["finding"] == item["finding"]
                     and row["status"] not in ("done", "deferred")), None)
    if existing:
        return existing
    item["id"] = _next_id(store)
    item["status"] = "deferred" if item["class"] == "non_blocking" else "open"
    item["cycles"] = 0
    item["history"] = [{"event": "recorded", "class": item["class"]}]
    store["repairs"].append(item)
    _save(feature, store)
    return item


def plan(config: Config, feature: features.Feature, finding: Optional[str] = None,
         resume: bool = False) -> dict[str, Any]:
    _odd(config)
    execution._branch(config, feature)
    data = workunits.load(feature)
    store = load_optional(feature)
    repairs = store["repairs"]
    blocked = [row for row in repairs if row["status"] == "blocked"]
    active = [row for row in repairs if row["status"] == "in_progress"]
    chosen = []
    if finding:
        chosen = [row for row in repairs if row["finding"] == finding.upper() or row["id"] == finding.upper()]
        if not chosen:
            raise SindriError(f"{finding} is not a recorded finding.")
    elif resume or active:
        chosen = active[:1] or [row for row in repairs if row["status"] == "open"][:1]
    else:
        chosen = [row for row in repairs if row["status"] == "open"]
    reason = "No open repair."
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
    return {
        "feature": feature.id,
        "approved": workunits.is_approved(data),
        "paused": bool(blocked),
        "selected": [row["id"] for row in chosen if row["class"] == "in_scope" and row["status"] in ("open", "in_progress")],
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
    import sys
    _guard(config, feature)
    store = load_optional(feature)
    item = _find(store, repair_id)
    if item["status"] != "in_progress":
        raise SindriError(f"{item['id']} is not in progress.")
    _scope_check(config, feature, item)
    unit = workunits.find(workunits.load(feature), item["wu"])
    steps = [step for name in runner.QUALITY_ORDER for step in runner.plan(config, name, unit.get("module"))]
    if config.get("quality.require_tests") and not steps:
        raise SindriError("A test command is required, but none is defined.")
    results = []
    for step in steps:
        print(f"$ {step.command}   ({step.label}, in {step.cwd})",
              file=sys.stderr if quiet else sys.stdout, flush=True)
        ran = runner.run(step)
        results.append({"command": step.command, "module": step.module, "exit": ran.code, "test": step.command})
    passed = bool(results) and all(row["exit"] == 0 for row in results)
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


def done(config: Config, feature: features.Feature, repair_id: str) -> dict[str, Any]:
    _guard(config, feature)
    store = load_optional(feature)
    item = _find(store, repair_id)
    if item["status"] != "in_progress":
        raise SindriError(f"{item['id']} is not in progress.")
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
    return [row["id"] for row in store["repairs"]
            if row.get("class") == "in_scope" and row.get("status") in ("open", "in_progress", "blocked")]


def _guard(config: Config, feature: features.Feature) -> None:
    _odd(config)
    _ready(config, feature)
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
    execution._branch(config, feature)
    report_errors = trace.check(config, feature, "tasks").errors
    if report_errors:
        raise SindriError("The feature is not ready to repair:\n" + "\n".join(f"  - {item}" for item in report_errors))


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
    allowed = {entry["path"]: entry["action"] for entry in unit.get("files", [])}
    allowed.update({path: "modify" for path in unit.get("tests", [])})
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
            elif path not in allowed:
                problems.append(f"{path} is outside {unit['id']}")
            elif action not in ("create", "modify", "delete"):
                problems.append(f"{path} needs an action")
    return problems


def _scope_check(config: Config, feature: features.Feature, item: dict[str, Any]) -> None:
    allowed = {entry["path"] for entry in item.get("files", [])}
    baseline = set(execution._baseline(feature, item["id"]))
    prefix = feature.dir.relative_to(config.root).as_posix()
    for path in execution._changed(config.root):
        if path in baseline or path in allowed or path.startswith(prefix):
            continue
        raise SindriError(f"{path} is outside {item['id']}.",
                          "Keep the repair inside the approved files, or stop and ask.")


def _fingerprint(config: Config, feature: features.Feature, item: dict[str, Any]) -> str:
    digest = hashlib.sha256()
    digest.update(json.dumps(item.get("files"), sort_keys=True).encode())
    for entry in item.get("files", []):
        target = safe_join(config.root, entry["path"])
        digest.update(entry["path"].encode())
        digest.update(target.read_bytes() if target.is_file() else b"")
    return digest.hexdigest()


def _find(store: dict[str, Any], repair_id: str) -> dict[str, Any]:
    wanted = repair_id.upper()
    for row in store["repairs"]:
        if row["id"] == wanted or row["finding"] == wanted:
            return row
    raise SindriError(f"{repair_id} does not exist in {FILE}.")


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
