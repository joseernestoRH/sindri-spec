"""CLI for the adaptive entry point. `sindri run` stays the configured-command runner."""
from __future__ import annotations

import argparse
import json

from sindri.commands.flow import _emit, _read_input
from sindri.config import loader
from sindri.core import features, presets, routing, trace, workflows
from sindri.core.workflows import factory
from sindri.errors import SindriError


def start(args: argparse.Namespace) -> int:
    config = loader.load()
    if args.resume is not None:
        data = workflows.current(config, args.resume or None)
        workflows.select(config, data["id"])
        data = workflows.reassess(config, data)
        _emit(args, workflows.present(data), _text(data))
        return 0
    if args.input is None and not args.request:
        raise SindriError("Describe the request, or pass --input.",
                          "Example: sindri start \"Round the discount down\"")
    assessment = (routing.parse(_read_input(config, args.input)) if args.input
                  else routing.from_text(args.request))
    data = workflows.start(config, assessment, args.strategy, args.workflow)
    _emit(args, workflows.present(data), _text(data))
    return 0


def preset(args: argparse.Namespace) -> int:
    try:
        config = loader.load()
        root = config.root
    except SindriError:
        root = None
    if args.action == "list":
        rows, errors = [], []
        for name in presets.names(root):
            try:
                rows.append(presets.load(name, root))
            except SindriError as exc:
                errors.append(str(exc))
        text = "\n".join(f"{item['id']}  {item['strategy']}  {item['description']}" for item in rows)
        _emit(args, rows, text or "There are no workflow presets.")
        if errors:
            raise SindriError("Some workflow presets are invalid:\n" + "\n".join(errors))
        return 0
    item = presets.load(args.id, root)
    _emit(args, item, _preset_text(item))
    return 0


def command(args: argparse.Namespace) -> int:
    config = loader.load()
    if args.action == "list":
        ids = workflows.list_ids(config)
        _emit(args, ids, "\n".join(ids) or "There are no workflows yet.")
        return 0
    data = workflows.current(config, args.id)
    if args.action == "resume":
        workflows.select(config, data["id"])
    data = workflows.reassess(config, data)
    if args.action in ("show", "resume"):
        _emit(args, {**workflows.present(data), "record": data}, _text(data))
        return 0
    if args.action == "scope":
        data = workflows.set_scope(config, data, args.objective, args.accept or [],
                                   args.path or [], args.waive_tests)
    elif args.action == "approve":
        data = workflows.approve(config, data)
        print(f"Approved the scope of {data['id']}.")
        if data.get("feature"):
            print(f"Feature: {data['feature']}")
        return 0
    elif args.action == "authorize":
        data = workflows.authorize(config, data)
        print(f"{data['id']}: implementation authorized for {', '.join(data['paths'])}.")
        return 0
    elif args.action == "advance":
        data = factory.advance(config, data)
        print(f"{data['id']}: next stage is {data['stage']}.")
        return 0
    elif args.action == "validate":
        if data["strategy"] == "odd":
            data = workflows.validate(config, data, args.dry_run)
        else:
            data = factory.validate(config, data, args.dry_run)
        if args.dry_run:
            return 0
        passed = bool((data.get("validation") or {}).get("passed"))
        print(f"Validation {'PASSED' if passed else 'FAILED'}")
        return 0 if passed else 1
    elif args.action == "review":
        data = workflows.review(config, data, args.status, args.notes or "")
        print(f"{data['id']}: review {args.status}.")
        return 0
    elif args.action == "deliver":
        data = workflows.deliver(config, data) if data["strategy"] == "odd" else factory.deliver(config, data)
        print(f"{data['id']}: delivered. No commit, push or merge was made.")
        return 0
    elif args.action == "escalate":
        data = workflows.escalate(config, data)
        print(f"{data['id']}: escalated to SDD feature {data['feature']}. "
              "Existing changes were kept. Approve the SDD Work Units before implementing.")
        return 0
    elif args.action == "link":
        return _link(config, data, args.feature)
    elif args.action == "check":
        return _check(config, data, args)
    elif args.action == "trace":
        rows = workflows.trace(data) if data["strategy"] == "odd" else _sdd_trace(config, data)
        _emit(args, rows, json.dumps(rows, indent=2, ensure_ascii=False))
        return 0
    _emit(args, workflows.present(data), _text(data))
    return 0


def _link(config: loader.Config, data: dict, feature_id: str) -> int:
    if data["strategy"] not in ("sdd", "factory"):
        raise SindriError("Only an SDD or Factory workflow links to a feature.")
    feature = features.get(config, feature_id)
    data["feature"] = feature.id
    from sindri.core.workflows.record import save
    save(config, data)
    print(f"{data['id']} is linked to {feature.id}.")
    return 0


def _check(config: loader.Config, data: dict, args: argparse.Namespace) -> int:
    if data["strategy"] in ("sdd", "factory"):
        problems = factory.check(config, data)
        _emit(args, {"id": data["id"], "ok": not problems, "errors": problems},
              "\n".join(problems) or f"{data['id']}: checks passed.")
        return 0 if not problems else 1
    stage = args.stage or "deliver"
    stage = {"specify": "approve", "plan": "approve", "tasks": "approve",
             "implement": "implement", "review": "review", "deliver": "deliver"}.get(stage, stage)
    problems = workflows.check(config, data, stage)
    _emit(args, {"id": data["id"], "ok": not problems, "errors": problems},
          "\n".join(problems) or f"{data['id']}: checks passed.")
    return 0 if not problems else 1


def _sdd_trace(config: loader.Config, data: dict) -> list:
    if not data.get("feature"):
        raise SindriError("This SDD workflow is not linked to a feature yet.",
                          "Run `sindri workflow link --feature <id>` after /sindri.specify.")
    return trace.check(config, features.get(config, data["feature"]), "tasks").matrix


def _text(data: dict) -> str:
    view = workflows.present(data)
    preset = view.get("preset") or {}
    lines = [f"Workflow:  {view['id']}",
             f"Strategy:  {view['strategy'].upper()} (nothing was executed)",
             f"Preset:    {preset.get('id', 'none')}@{preset.get('version', '-')}",
             f"State:     {view['state']}",
             f"Objective: {view['objective']}",
             f"Scope:     {', '.join(view['scope']['paths']) or 'not stated'}"]
    for title, key in (("Reasons", "reasons"), ("Required controls", "required_controls")):
        lines += ["", f"{title}:", *[f"  - {item['message']}" for item in view[key] or []]]
    lines += ["", "Stages:", *[f"  - {item}" for item in view["steps"]]]
    if view.get("gates"):
        lines += ["", "Gates:", *[f"  - {item}" for item in view["gates"]]]
    lines += ["", f"Next: {view['next']}"]
    if view["uncertainty"]:
        lines += ["", "Uncertainty:", *[f"  - {item['field']}: {item['message']}"
                                        for item in view["uncertainty"]]]
    return "\n".join(lines)


def _preset_text(item: dict) -> str:
    return "\n".join([
        f"Preset:    {item['id']}@{item['version']} ({item['source']})",
        f"Strategy:  {item['strategy']}",
        f"Hash:      {item['hash']}",
        f"About:     {item['description']}",
        "Types:     " + ", ".join(item["request_types"]),
        "Stages:    " + " → ".join(item["stages"]),
        "Artifacts: " + ", ".join(item["artifacts"]),
        "Gates:     " + ", ".join(item["gates"]),
        "Approvals: " + ", ".join(item["approvals"]),
    ])
