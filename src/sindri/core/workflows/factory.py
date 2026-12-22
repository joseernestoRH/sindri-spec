"""Advance a Factory or structured preset by reusing the existing SDD feature state."""
from __future__ import annotations

import datetime as dt
from typing import Any

from sindri.config.loader import Config
from sindri.core import features, presets, runner, templates, trace, workunits
from sindri.core.paths import atomic_write
from sindri.core.workflows import record
from sindri.errors import SindriError

NEXT = {
    "intake": "Confirm the request.",
    "clarify": "Use /sindri.clarify if questions remain.",
    "specify": "Use /sindri.specify.",
    "plan": "Use /sindri.plan, or `sindri workflow advance` to create plan.md once.",
    "milestone": "Record the milestones, or `sindri workflow advance` to create milestone.md once.",
    "tasks": "Use /sindri.tasks, or `sindri workflow advance` to create tasks.md once.",
    "implement": "Use /sindri.implement for the next ready Work Unit.",
    "validate": "Run `sindri validate` or `sindri workflow validate`.",
    "review": "Use /sindri.review.",
    "deliver": "Run `sindri workflow deliver`.",
}
TEMPLATES = {"plan": "plan.md", "milestone": "milestone.md", "tasks": "tasks.md"}


def sync(config: Config, data: dict[str, Any]) -> dict[str, Any]:
    """Reload the preset. A changed hash clears the approval and keeps the artifacts."""
    if not data.get("preset"):
        return data
    live = presets.load(data["preset"]["id"], config.root)
    if live["hash"] == data["preset"]["hash"]:
        return data
    data["preset"] = live
    data["approval"] = None
    if data["strategy"] != "odd" and data["state"] not in ("clarify", "delivered"):
        data["state"] = "ready"
    record.save(config, data)
    return data


def approve(config: Config, data: dict[str, Any]) -> dict[str, Any]:
    data = sync(config, data)
    if data["state"] == "clarify" or data["decision"]["needs_clarification"]:
        raise SindriError("The request still needs clarification.",
                          "Start again with a complete assessment.")
    if not data.get("feature"):
        feature, _ = features.create(config, data["objective"])
        data["feature"] = feature.id
    else:
        features.get(config, data["feature"])
    data["approval"] = {"at": _now(), "digest": record.scope_digest(data)}
    data["state"] = "approved"
    data["stage"] = next_stage(config, data)
    record.save(config, data)
    return data


def advance(config: Config, data: dict[str, Any]) -> dict[str, Any]:
    """Create the next missing template once. A second call does not duplicate it."""
    _require(config, data)
    feature = features.get(config, data["feature"])
    stage = next_stage(config, data)
    name = TEMPLATES.get(stage)
    if name:
        templates.create(config.root, feature.path(name), name,
                         {"feature_id": feature.id, "title": feature.id})
    data["stage"] = next_stage(config, data)
    record.save(config, data)
    return data


def next_stage(config: Config, data: dict[str, Any]) -> str:
    stages = data["preset"]["stages"]
    if data["state"] in ("ready", "clarify") or not data.get("feature"):
        return "approve" if data["state"] == "ready" else stages[0]
    if not record.is_approved(data):
        return "approve"
    feature = features.get(config, data["feature"])
    for stage in stages:
        if stage in ("intake", "clarify", "assess", "approve"):
            continue
        if not _done(feature, stage):
            return stage
    return "deliver"


def check(config: Config, data: dict[str, Any]) -> list[str]:
    data = sync(config, data)
    if data["state"] == "escalated" and data.get("feature"):
        return list(trace.check(config, features.get(config, data["feature"]), "deliver").errors)
    problems = []
    if not record.is_approved(data):
        problems.append("approval: the scope or the preset changed after approval")
    if not data.get("feature"):
        problems.append("feature: the SDD feature has not been created")
        return problems
    feature = features.get(config, data["feature"])
    if "milestone" in data["preset"]["stages"]:
        text = feature.path("milestone.md").read_text(encoding="utf-8") if feature.path(
            "milestone.md").is_file() else ""
        if not text.strip() or "FILL IN" in text:
            problems.append("milestone.md: is missing or still has a placeholder")
    units = workunits.load_optional(feature)
    if units:
        states = {unit["id"]: unit.get("status", "pending") for unit in units["work_units"]}
        for unit in units["work_units"]:
            waiting = [dep for dep in unit.get("depends_on", []) if states.get(dep) != "done"]
            if waiting and unit.get("status") != "done":
                problems.append(f"{unit['id']}: still depends on {', '.join(waiting)}")
    report = trace.check(config, feature, "deliver")
    problems += report.errors
    validation = data.get("validation")
    if validation and not validation.get("passed"):
        problems.append("validation: the checks did not pass")
    return problems


def validate(config: Config, data: dict[str, Any], dry_run: bool = False) -> dict[str, Any]:
    _require(config, data)
    feature = features.get(config, data["feature"])
    units = workunits.load_optional(feature)
    if not units:
        raise SindriError("Validate needs the Work Units of the linked feature.",
                          "Finish /sindri.tasks first.")
    if not workunits.is_approved(units):
        raise SindriError("The Work Units are not approved.",
                          "Review them and run `sindri wu approve`.")
    steps = [step for name in runner.QUALITY_ORDER for step in runner.plan(config, name)]
    if not any(step.name == "test" for step in steps):
        raise SindriError("A test command is required, but none is defined.",
                          "Add commands.test to sindri.yaml.")
    results = []
    for step in steps:
        print(f"$ {step.command}   ({step.label}, in {step.cwd})", flush=True)
        if not dry_run:
            results.append(runner.run(step))
    if dry_run:
        return data
    report = trace.check(config, feature, "implement")
    passed = all(item.code == 0 for item in results) and report.ok
    data["validation"] = {"at": _now(), "passed": passed, "steps": [
        {"name": item.step.label, "command": item.step.command, "exit": item.code, "ran": True}
        for item in results]}
    lines = [f"# Validation: {feature.id}", "",
             f"**Status**: {'PASSED' if passed else 'FAILED'}", "",
             "<!-- Generated by `sindri workflow validate`. Do not edit. -->", ""]
    lines += [f"- {item.step.label}: exit {item.code}" for item in results]
    lines += ["", "## Traceability", ""]
    lines += [f"- {error}" for error in report.errors] or ["Every requirement is covered and done."]
    atomic_write(feature.path("validation.md"), "\n".join(lines) + "\n")
    data["state"] = "validated" if passed else "approved"
    data["stage"] = next_stage(config, data)
    record.save(config, data)
    return data


def deliver(config: Config, data: dict[str, Any]) -> dict[str, Any]:
    _require(config, data)
    problems = check(config, data)
    if problems:
        raise SindriError("Delivery is blocked:\n" + "\n".join(f"  - {item}" for item in problems))
    data["delivery"] = {"at": _now(), "summary": data["objective"]}
    data["state"] = "delivered"
    data["stage"] = "deliver"
    record.save(config, data)
    return data


def _done(feature: features.Feature, stage: str) -> bool:
    if stage == "specify":
        path = feature.path("spec.md")
        return path.is_file() and "FILL IN" not in path.read_text(encoding="utf-8") and (
            "NEEDS CLARIFICATION" not in path.read_text(encoding="utf-8"))
    if stage in TEMPLATES:
        path = feature.path(TEMPLATES[stage])
        return path.is_file() and "FILL IN" not in path.read_text(encoding="utf-8")
    if stage == "implement":
        units = workunits.load_optional(feature)
        return bool(units and workunits.is_approved(units)
                    and all(unit.get("status") == "done" for unit in units["work_units"]))
    if stage == "validate":
        path = feature.path("validation.md")
        return path.is_file() and "**Status**: PASSED" in path.read_text(encoding="utf-8")
    if stage == "review":
        return trace.review_status(feature) == "APPROVED"
    if stage == "deliver":
        return feature.path("delivery.md").is_file()
    return False


def _require(config: Config, data: dict[str, Any]) -> None:
    data = sync(config, data)
    if data["strategy"] == "odd":
        raise SindriError(f"{data['id']} uses ODD.", "Continue with the ODD commands.")
    if not record.is_approved(data):
        raise SindriError("The scope is not approved, or the preset changed.",
                          "Run `sindri workflow approve`.")
    if not data.get("feature"):
        raise SindriError("This workflow is not linked to a feature yet.")


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
