"""Start, approve, authorize, validate, review, deliver and escalate a workflow."""
from __future__ import annotations

import datetime as dt
from typing import Any, Optional

from sindri.config.loader import Config
from sindri.core import features, presets, routing, runner
from sindri.core.paths import safe_join
from sindri.core.routing.assessment import Assessment
from sindri.core.routing.policy import DOC_SUFFIXES, FACTORY, ODD, SDD
from sindri.core.workflows import observe, record
from sindri.errors import SindriError

FAILURES_BEFORE_PAUSE = 2
STEPS = {
    ODD: ("Confirm the objective and the acceptance criteria.",
          "A person approves the scope.",
          "Implement only the approved files.",
          "Run the project's checks and record the real result.",
          "Review the change.",
          "Deliver only when every required control has evidence."),
    SDD: ("Continue with the existing Spec-Driven flow: /sindri.specify.",),
    FACTORY: ("Follow the selected preset. SDD stages reuse the existing feature flow.",),
}


def start(config: Config, assessment: Assessment, strategy: Optional[str] = None,
          workflow: Optional[str] = None) -> dict[str, Any]:
    decision = routing.route(config, assessment, strategy)
    if decision.rejected:
        raise SindriError(f"The mandatory policy does not allow {strategy.upper()} for this change.",
                          "Use the recommended strategy, or clarify the request.")
    chosen = decision.strategy
    configured = (config.get("adaptive").get("workflow") or "").strip() or None
    if workflow:
        preset = presets.load(workflow, config.root)
        if strategy and preset["strategy"] != strategy:
            raise SindriError(
                f"Workflow '{workflow}' is a {preset['strategy'].upper()} preset, but "
                f"{strategy.upper()} was selected.",
                "Choose a preset of the selected strategy.")
        probe = routing.route(config, assessment, preset["strategy"])
        if probe.rejected:
            raise SindriError(f"The mandatory policy does not allow workflow '{workflow}'.",
                              "Choose a preset that respects the risk policy.")
        presets.accept(preset, assessment.type)
        chosen = preset["strategy"]
        decision = probe
    else:
        selected = None
        if configured:
            candidate = presets.load(configured, config.root)
            if candidate["strategy"] == chosen:
                selected = configured
        preset = presets.choose(chosen, selected, None, assessment.type, config.root)
    workflow_id = record.next_id(config)
    state = ("clarify" if decision.needs_clarification else
             "assessed" if chosen == ODD else "ready")
    data = {
        "schema_version": record.SCHEMA_VERSION,
        "id": workflow_id,
        "strategy": chosen,
        "state": state,
        "preset": preset,
        "stage": preset["stages"][0],
        "objective": assessment.request,
        "acceptance": [],
        "paths": list(assessment.paths),
        "modules": list(assessment.modules),
        "assessment": _assessment(assessment),
        "decision": decision.to_dict(),
        "approval": None,
        "baseline": None,
        "tests_waived": None,
        "validation": None,
        "review": None,
        "delivery": None,
        "failures": 0,
        "pause": None,
        "escalation": None,
    }
    record.save(config, data)
    record.select(config, workflow_id)
    return data


def present(data: dict[str, Any]) -> dict[str, Any]:
    decision = data["decision"]
    return {
        "id": data["id"],
        "strategy": data["strategy"],
        "state": data["state"],
        "objective": data["objective"],
        "scope": {"paths": data["paths"], "modules": data["modules"], "acceptance": data["acceptance"]},
        "reasons": decision["reasons"],
        "evidence": decision["evidence"],
        "uncertainty": decision["uncertainty"],
        "required_controls": decision["required_controls"],
        "steps": list((data.get("preset") or {}).get("stages") or STEPS[data["strategy"]]),
        "preset": data.get("preset"),
        "gates": (data.get("preset") or {}).get("gates"),
        "stage": data.get("stage"),
        "needs_clarification": decision["needs_clarification"],
        "executed": False,
        "feature": (data.get("escalation") or {}).get("feature") or data.get("feature"),
        "next": next_step(data),
    }


def next_step(data: dict[str, Any]) -> str:
    if data["state"] == "clarify":
        return "Answer the open questions, then start again with a complete assessment."
    if data["state"] == "escalated":
        feature = (data.get("escalation") or {}).get("feature") or data.get("feature")
        return (f"Continue the existing SDD flow for {feature}." if feature
                else "Use /sindri.specify. SDD was not replaced.")
    if data["strategy"] in (SDD, FACTORY) or data["state"] in ("sdd", "ready"):
        if data["state"] in ("ready", "clarify") or not record.is_approved(data):
            return "Review the stages and gates, then approve with `sindri workflow approve`."
        from sindri.core.workflows import factory
        stage = data.get("stage") or "specify"
        hint = factory.NEXT.get(stage, "Continue with the existing SDD commands.")
        feature = data.get("feature")
        return f"{feature}: {hint}" if feature else hint
    if data["state"] == "paused":
        return "ODD is paused. Run `sindri workflow escalate` after a person approves SDD."
    if data["state"] == "assessed":
        return "Set the acceptance criteria, then wait for a person to approve the scope."
    if data["state"] == "approved":
        return "Run `sindri workflow authorize`, then implement only the approved files."
    if data["state"] == "implementing":
        return "Run `sindri workflow validate`."
    if data["state"] == "validated":
        return "Review the change and record the result with `sindri workflow review`."
    if data["state"] == "reviewed":
        return "Run `sindri workflow deliver`."
    return "This workflow is delivered."


def set_scope(config: Config, data: dict[str, Any], objective: Optional[str],
              acceptance: list[str], paths: list[str], waive: Optional[str]) -> dict[str, Any]:
    record.require_odd(data)
    if data["state"] not in ("assessed", "approved"):
        raise SindriError(f"{data['id']} can no longer change its scope in state {data['state']}.")
    if objective is not None:
        if not objective.strip():
            raise SindriError("The objective must not be empty.")
        data["objective"] = " ".join(objective.split())
    if acceptance:
        data["acceptance"] = [" ".join(item.split()) for item in acceptance if item.strip()]
    if paths:
        data["paths"] = [_safe(config, path) for path in paths]
    if waive is not None:
        data["tests_waived"] = waive.strip() or None
    if data["approval"]:
        data["approval"] = None
        data["baseline"] = None
        data["state"] = "assessed"
    record.save(config, data)
    return data


def approve(config: Config, data: dict[str, Any]) -> dict[str, Any]:
    if data["strategy"] != ODD:
        from sindri.core.workflows import factory
        return factory.approve(config, data)
    record.require_odd(data)
    if data["state"] == "clarify" or data["decision"]["needs_clarification"]:
        raise SindriError("The request still needs clarification.",
                          "Start again with a complete assessment.")
    if not data["acceptance"]:
        raise SindriError("ODD needs at least one acceptance criterion before approval.",
                          "Add them with `sindri workflow scope --accept`.")
    if not data["paths"]:
        raise SindriError("ODD needs the files that may change.")
    for path in data["paths"]:
        _safe(config, path)
    _docs_waiver(data)
    data["approval"] = {"at": _now(), "digest": record.scope_digest(data)}
    data["baseline"] = observe.snapshot(config.root)
    data["state"] = "approved"
    data["pause"] = None
    record.save(config, data)
    return data


def authorize(config: Config, data: dict[str, Any]) -> dict[str, Any]:
    record.require_odd(data)
    _guard(config, data)
    if data["state"] not in ("approved", "implementing"):
        raise SindriError(f"{data['id']} is not approved for implementation.",
                          "A person must approve the current scope first.")
    data["state"] = "implementing"
    record.save(config, data)
    return data


def validate(config: Config, data: dict[str, Any], dry_run: bool = False) -> dict[str, Any]:
    record.require_odd(data)
    _guard(config, data)
    if data["state"] not in ("implementing", "validated", "reviewed"):
        raise SindriError("Validate only after implementation was authorized.")
    waive = _docs_waiver(data)
    needs_tests = _needs(data, "tests")
    steps = [step for name in runner.QUALITY_ORDER for step in runner.plan(config, name)
             if not (waive and step.name == "test")]
    if needs_tests and not waive and not any(step.name == "test" for step in steps):
        raise SindriError("A test command is required, but none is defined.",
                          "Add commands.test to sindri.yaml.")
    results = []
    for step in steps:
        print(f"$ {step.command}   ({step.label}, in {step.cwd})", flush=True)
        if not dry_run:
            results.append(runner.run(step))
    if dry_run:
        return data
    ran_test = any(item.step.name == "test" for item in results)
    passed = all(item.code == 0 for item in results) and (not needs_tests or bool(waive) or ran_test)
    data["validation"] = {
        "at": _now(),
        "passed": passed,
        "waived": waive,
        "steps": [{"name": item.step.label, "command": item.step.command,
                   "exit": item.code, "ran": True} for item in results],
    }
    if passed:
        data["state"] = "validated"
        data["failures"] = 0
    else:
        data["failures"] = data.get("failures", 0) + 1
        data["state"] = "implementing"
        if data["failures"] >= FAILURES_BEFORE_PAUSE:
            _pause(data, ["Validation failed twice. ODD stops so the scope can be reconsidered."])
    record.save(config, data)
    return data


def review(config: Config, data: dict[str, Any], status: str, notes: str) -> dict[str, Any]:
    record.require_odd(data)
    _guard(config, data)
    if status not in ("APPROVED", "CHANGES"):
        raise SindriError("Review status must be APPROVED or CHANGES.")
    if _needs(data, "tests") and not (data.get("validation") or {}).get("passed"):
        raise SindriError("Review needs a recorded validation that actually ran.",
                          "Run `sindri workflow validate` first.")
    data["review"] = {"at": _now(), "status": status, "notes": notes.strip()}
    data["state"] = "reviewed" if status == "APPROVED" else "implementing"
    record.save(config, data)
    return data


def deliver(config: Config, data: dict[str, Any]) -> dict[str, Any]:
    record.require_odd(data)
    problems = check(config, data, "deliver")
    if problems:
        raise SindriError("Delivery is blocked:\n" + "\n".join(f"  - {item}" for item in problems))
    data["delivery"] = {"at": _now(), "summary": data["objective"]}
    data["state"] = "delivered"
    record.save(config, data)
    return data


def escalate(config: Config, data: dict[str, Any]) -> dict[str, Any]:
    if data["strategy"] != ODD:
        raise SindriError("Only an ODD workflow escalates to SDD.")
    if data["state"] not in ("paused", "approved", "implementing", "validated", "reviewed"):
        raise SindriError(f"{data['id']} cannot escalate from {data['state']}.")
    feature, _ = features.create(config, data["objective"], None, False)
    data["approval"] = None
    data["state"] = "escalated"
    data["strategy"] = SDD
    data["preset"] = presets.choose(SDD, None, None, data["assessment"]["type"], config.root)
    data["escalation"] = {"feature": feature.id, "from": "odd",
                          "kept": data["paths"], "evidence": {
                              "validation": data.get("validation"), "review": data.get("review")}}
    data["feature"] = feature.id
    record.save(config, data)
    return data


def check(config: Config, data: dict[str, Any], stage: str) -> list[str]:
    if data["strategy"] != ODD or data["state"] in ("paused", "escalated", "sdd", "blocked", "clarify"):
        if data["state"] == "paused":
            return list((data.get("pause") or {}).get("reasons") or ["ODD is paused."])
        if data["strategy"] != ODD:
            return []
    problems = []
    order = record.ODD_STAGES
    if stage not in order:
        raise SindriError(f"Unknown ODD stage '{stage}'.")
    level = order.index(stage)
    if level >= order.index("approve"):
        if not data["acceptance"]:
            problems.append("acceptance: at least one criterion is required")
        if not record.is_approved(data):
            problems.append("approval: the scope is not approved, or it changed after approval")
    if level >= order.index("implement") and data["state"] in ("assessed",):
        problems.append("implement: scope approval is required")
    if level >= order.index("validate"):
        problems += _drift_now(config, data)
        validation = data.get("validation")
        if _needs(data, "tests"):
            if not validation:
                problems.append("validation: the checks were not run")
            elif not validation.get("passed"):
                problems.append("validation: the checks did not pass")
            elif validation.get("waived"):
                pass
            elif not validation.get("waived") and not any(
                    step.get("ran") and (step.get("name") == "test"
                                         or str(step.get("name", "")).endswith(":test"))
                    for step in validation.get("steps") or []):
                problems.append("validation: the test command was not executed")
    if level >= order.index("review") and _needs(data, "code_review"):
        status = (data.get("review") or {}).get("status")
        if status != "APPROVED":
            problems.append(f"review: the status is {status or 'MISSING'}, APPROVED is required")
    if level >= order.index("deliver") and data["state"] != "delivered" and problems:
        pass
    return problems


def trace(data: dict[str, Any]) -> list[dict[str, Any]]:
    validation = data.get("validation") or {}
    return [{"acceptance": item, "files": data["paths"],
             "validated": bool(validation.get("passed")),
             "reviewed": (data.get("review") or {}).get("status") == "APPROVED"}
            for item in data["acceptance"]]


def reassess(config: Config, data: dict[str, Any]) -> dict[str, Any]:
    from sindri.core.workflows import factory
    data = factory.sync(config, data)
    if data["strategy"] == ODD and data["state"] in (
            "approved", "implementing", "validated", "reviewed"):
        reasons = _drift_now(config, data)
        if reasons:
            _pause(data, reasons)
            record.save(config, data)
    elif data["strategy"] in (SDD, FACTORY) and data.get("feature"):
        data["stage"] = factory.next_stage(config, data)
        record.save(config, data)
    return data


def _guard(config: Config, data: dict[str, Any]) -> None:
    reassess(config, data)
    if data["state"] == "paused":
        raise SindriError("ODD is paused because the scope or the risk changed.",
                          "Existing work was kept. Approve escalation with `sindri workflow escalate`.")
    if not record.is_approved(data):
        raise SindriError("The scope is not approved, or it changed after the approval.",
                          "Review it and run `sindri workflow approve`.")


def _drift_now(config: Config, data: dict[str, Any]) -> list[str]:
    if not data.get("baseline"):
        return []
    return observe.drift(config, data)


def _pause(data: dict[str, Any], reasons: list[str]) -> None:
    data["state"] = "paused"
    data["approval"] = None
    data["pause"] = {"at": _now(), "reasons": reasons}


def _needs(data: dict[str, Any], code: str) -> bool:
    return any(item["code"] == code for item in data["decision"]["required_controls"])


def _docs_waiver(data: dict[str, Any]) -> Optional[str]:
    assessment = data["assessment"]
    paths = data["paths"]
    docs = (assessment.get("type") == "docs" and paths
            and all(path.lower().endswith(DOC_SUFFIXES) for path in paths))
    if data.get("tests_waived") and not docs:
        raise SindriError("Tests can be waived only for a documentation-only change.",
                          "Remove the waiver, or limit the scope to documentation files.")
    if docs and _needs(data, "tests") and not data.get("tests_waived"):
        return None
    return data.get("tests_waived") if docs else None


def _safe(config: Config, path: str) -> str:
    return safe_join(config.root, path).relative_to(config.root.resolve()).as_posix()


def _assessment(assessment: Assessment) -> dict[str, Any]:
    return {"request": assessment.request, "type": assessment.type, "complexity": assessment.complexity,
            "scope": assessment.scope, "ambiguity": assessment.ambiguity,
            "paths": list(assessment.paths), "modules": list(assessment.modules),
            "risks": assessment.risks,
            "evidence": [{"source": item.source, "detail": item.detail} for item in assessment.evidence]}


def _now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
