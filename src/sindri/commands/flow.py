"""Commands used while developing a feature. The agent prompts call these."""
from __future__ import annotations

import argparse
import contextlib
import json
import sys
import time
from typing import Any, Optional

from sindri.commands.project import _dump
from sindri.config import loader, profiles
from sindri.core import (benchmark, budget, changelog, context, execution, features, git, metrics,
                         repair, routing, runner, scope, templates, trace, workflows, workunits)
from sindri.core.workflows import record as workflow_record
from sindri.core.paths import STATE_DIR, atomic_write, find_root, safe_join
from sindri.errors import SindriError


def _emit(args: argparse.Namespace, data: Any, text: str) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False) if getattr(args, "json", False) else text)


def _paths(config: loader.Config, feature: features.Feature) -> dict[str, Any]:
    names = ("spec.md", "plan.md", "tasks.md", "work-units.json", "research.md", "data-model.md",
             "quickstart.md", "contracts", "review.md", "validation.md", "delivery.md")
    return {"feature": feature.id, "root": str(config.root), "dir": str(feature.dir),
            "spec": str(feature.path("spec.md")),
            "existing": [n for n in names if feature.path(n).exists()],
            "missing": [n for n in names if not feature.path(n).exists()]}


# --- routing ---------------------------------------------------------------
def route(args: argparse.Namespace) -> int:
    config = loader.load()
    if args.input is None:
        assessment = routing.from_text(args.request)
    else:
        assessment = routing.parse(_read_input(config, args.input))
    decision = routing.route(config, assessment, args.strategy)
    _emit(args, decision.to_dict(), _decision_text(decision))
    if decision.rejected:
        print(f"Error: the mandatory policy does not allow {args.strategy.upper()} for this change.",
              file=sys.stderr)
    return 1 if decision.rejected else 0


def _read_input(config: loader.Config, name: str) -> str:
    limit = routing.MAX_BYTES + 1  # enough for the parser to notice that there is too much
    try:
        if name == "-":
            return sys.stdin.read(limit)
        path = safe_join(config.root, name)
        if not path.is_file():
            raise SindriError(f"{name} is not a file.", "The path is relative to the project root.")
        with path.open(encoding="utf-8") as handle:
            return handle.read(limit)
    except UnicodeDecodeError as exc:
        raise SindriError("The assessment is not UTF-8 text.") from exc


def _decision_text(decision: routing.Decision) -> str:
    lines = [f"Strategy:   {decision.strategy.upper()} (recommendation; nothing was executed)",
             f"Confidence: {decision.confidence} (heuristic, not a probability)"]
    if decision.strategy != decision.recommended:
        lines.insert(1, f"Sindri recommended {decision.recommended.upper()}")
    sections = (("Reasons", [r.message for r in decision.reasons]),
                ("Evidence", [f"[{e['origin']}: {e['source']}] {e['detail']}" for e in decision.evidence]),
                ("Uncertainty", [f"{u['field']}: {u['message']}" for u in decision.uncertainty]),
                ("Required controls", [c.message for c in decision.required_controls]))
    for title, items in sections:
        lines += ["", f"{title}:", *[f"  - {i}" for i in items or ["none"]]]
    return "\n".join([*lines, "", f"Next: {decision.next_step}"])


# --- feature ---------------------------------------------------------------
def feature_new(args: argparse.Namespace) -> int:
    config = loader.load()
    feature, branched = features.create(config, args.description, args.name,
                                        False if args.no_branch else None)
    branch = f" on branch {feature.id}" if branched else ""
    _emit(args, {**_paths(config, feature), "branch_created": branched},
          f"Created {feature.id}{branch}\nSpec: {feature.path('spec.md')}")
    return 0


def feature_list(args: argparse.Namespace) -> int:
    config = loader.load()
    found = features.list_features(config)
    _emit(args, [f.id for f in found], "\n".join(f.id for f in found) or "There are no features yet.")
    return 0


def feature_use(args: argparse.Namespace) -> int:
    config = loader.load()
    feature = features.get(config, args.feature)
    features.select(config, feature)
    print(f"Active feature: {feature.id}")
    active = features.current(config).id
    if active != feature.id:
        print(f"Note: {active} still wins because of SINDRI_FEATURE or the current git branch.")
    return 0


def feature_paths(args: argparse.Namespace) -> int:
    config = loader.load()
    data = _paths(config, features.current(config, args.feature))
    _emit(args, data, "\n".join(f"{k}: {', '.join(v) if isinstance(v, list) else v}" for k, v in data.items()))
    return 0


def artifact(args: argparse.Namespace) -> int:
    config = loader.load()
    if args.kind == "constitution":
        name = config.module(args.module).name if args.module else None
        target = config.root / (context.module_constitution(name) if name else context.CONSTITUTION)
        values = {"title": name or config.get("project.name")}
    else:
        feature = features.current(config, args.feature)
        target = feature.path(templates.FEATURE_ARTIFACTS[args.kind])
        values = {"feature_id": feature.id, "title": feature.id}
    template = "constitution.md" if args.kind == "constitution" else templates.FEATURE_ARTIFACTS[args.kind]
    created = templates.create(config.root, target, template, values)
    print(f"{'Created' if created else 'Already exists'}: {target}")
    return 0


# --- work units ------------------------------------------------------------
def wu(args: argparse.Namespace) -> int:
    config = loader.load()
    feature = features.current(config, args.feature)
    if args.action in ("show", "start", "done", "block", "reset", "verify") and not args.id:
        raise SindriError(f"`sindri wu {args.action}` needs a Work Unit id, for example WU-001.")
    chosen = [name for name in ("next", "all", "resume", "parallel") if getattr(args, name, False)]
    if chosen and args.action != "plan":
        raise SindriError("Execution modes belong to `sindri wu plan`.")
    if args.action == "plan":
        mode = chosen[0] if chosen else "next"
        report = execution.plan(config, feature, mode, args.id)
        _emit(args, report, _plan_text(report))
        return 0 if report["approved"] or report["complete"] else 1
    if args.action == "verify":
        record = execution.verify(config, feature, args.id, quiet=getattr(args, "json", False))
        _emit(args, record, f"{record['id']}: checks {'PASSED' if record['passed'] else 'FAILED'}")
        return 0 if record["passed"] else 1
    if args.action == "reconcile":
        changed = execution.reconcile(feature)
        print("Reconciled tasks.md." if changed else "tasks.md already matches the Work Units.")
        return 0
    if args.action == "approve":
        data = workunits.approve(feature)
        print(f"Approved {len(data['work_units'])} Work Units of {feature.id}.")
        return 0
    states = {"start": "in_progress", "done": "done", "block": "blocked", "reset": "pending"}
    if args.action in states:
        before = workunits.find(workunits.load(feature), args.id).get("status", "pending")
        unit = workunits.set_status(feature, args.id, states[args.action],
                                    config.get("quality.require_tests"))
        if args.action == "start" and before != "in_progress":
            execution.remember_baseline(config, feature, unit["id"])
        print(f"{unit['id']}: {unit['status']}")
        return 0
    data = workunits.load(feature)
    if args.action == "show":
        unit = workunits.find(data, args.id)
        print(json.dumps(unit, indent=2, ensure_ascii=False))
        return 0
    if args.action == "validate":
        approved = "approved" if workunits.is_approved(data) else "not approved"
        print(f"{len(data['work_units'])} Work Units are valid ({approved}).")
        return 0
    units = workunits.ready(data) if args.action == "next" else data["work_units"]
    lines = [f"{u['id']}  {u.get('status', 'pending'):<12} {u['title']}" for u in units]
    _emit(args, units, "\n".join(lines) or "No Work Unit is ready.")
    return 0


def _plan_text(report: dict) -> str:
    lines = [f"Feature:  {report['feature']}",
             f"Mode:     {report['mode']}",
             f"Approved: {'yes' if report['approved'] else 'no'}",
             f"Selected: {', '.join(report['selected']) or 'none'}",
             f"Reason:   {report['reason']}"]
    if report["mode"] == "parallel":
        lines.append("Parallel: unavailable")
    lines += ["", "Units:"]
    lines += [f"  - {row['id']}  {row['state']}: {row['reason']}" for row in report["units"]]
    if report["complete"]:
        lines += ["", f"Validation: {report['validation'] or 'not run'}"]
    return "\n".join(lines)


# --- verification ----------------------------------------------------------
def _odd(config: loader.Config, feature: Optional[str]) -> Optional[dict[str, Any]]:
    """An unfinished ODD workflow, unless the caller asked for a feature."""
    if feature:
        return None
    workflow_id = workflow_record.selected(config)
    if not workflow_id:
        return None
    data = workflows.load(config, workflow_id)
    if data["strategy"] == "odd" and data["state"] != "escalated":
        return workflows.reassess(config, data)
    return None


def fix(args: argparse.Namespace) -> int:
    config = loader.load()
    repair._odd(config)
    feature = features.current(config, args.feature)
    if args.action == "record":
        files = [{"path": path, "action": args.file_action} for path in (args.path or [])]
        item = repair.record(config, feature, {
            "finding": args.finding, "class": args.finding_class, "wu": args.wu,
            "requirement": args.requirement, "acceptance": args.accept, "summary": args.summary,
            "files": files})
        _emit(args, item, f"{item['id']} {item['finding']}: {item['status']}")
        return 0
    if args.action == "plan":
        report = repair.plan(config, feature, args.id, args.resume, getattr(args, "all", False))
        _emit(args, report, f"Selected: {', '.join(report['selected']) or 'none'}\nReason: {report['reason']}")
        return 1 if report["paused"] or not report["approved"] else 0
    if args.action == "verify" and args.all:
        if args.id:
            raise SindriError("Use a repair id or --all with `sindri fix verify`, not both.")
        report = repair.verify_all(config, feature, quiet=args.json)
        lines = [f"{row['id']}: checks {'PASSED' if row['passed'] else 'FAILED'}"
                 + (f" ({row['problem']})" if row.get("problem") else "") for row in report["refreshed"]]
        lines.append(f"Refreshed {len(report['refreshed'])} with {len(report['executions'])} execution(s)."
                     if lines else "No completed evidence needs a refresh.")
        _emit(args, report, "\n".join(lines))
        return 0 if report["passed"] else 1
    if args.action in ("start", "verify", "done", "fail", "defer") and not args.id:
        raise SindriError(f"`sindri fix {args.action}` needs a repair or finding id.")
    if args.action == "start":
        item = repair.start(config, feature, args.id)
        print(f"{item['id']}: {item['status']}")
        return 0
    if args.action == "verify":
        record_ = repair.verify(config, feature, args.id, quiet=getattr(args, "json", False))
        _emit(args, record_, f"{record_['id']}: checks {'PASSED' if record_['passed'] else 'FAILED'}"
              + (f" ({record_['problem']})" if record_.get("problem") else ""))
        return 0 if record_["passed"] else 1
    if args.action == "done":
        item = repair.done(config, feature, args.id)
        print(f"{item['id']}: {item['status']}")
        return 0
    if args.action == "fail":
        item = repair.fail(config, feature, args.id)
        print(f"{item['id']}: {item['status']} ({item['cycles']} cycles)")
        return 1 if item["status"] == "blocked" else 0
    if args.action == "defer":
        item = repair.defer(config, feature, args.id, args.wu, args.summary)
        print(f"{item['id']}: {item['status']}")
        return 0
    store = repair.load_optional(feature)
    _emit(args, store, "\n".join(f"{row['id']}  {row['status']:<12} {row['finding']}" for row in store["repairs"])
          or "There are no repairs.")
    return 0


def check(args: argparse.Namespace) -> int:
    config = loader.load()
    odd = _odd(config, args.feature)
    if odd:
        stage = {"specify": "approve", "plan": "approve", "tasks": "approve",
                 "implement": "implement", "review": "review", "deliver": "deliver"}[args.stage]
        problems = workflows.check(config, odd, stage)
        _emit(args, {"workflow": odd["id"], "stage": args.stage, "ok": not problems,
                     "errors": problems, "warnings": []},
              "\n".join([f"{odd['id']}: stage {args.stage} {'passed' if not problems else 'failed'}",
                         *[f"  error: {item}" for item in problems]]))
        return 0 if not problems else 1
    report = trace.check(config, features.current(config, args.feature), args.stage)
    lines = [f"{report.feature}: stage {report.stage} {'passed' if report.ok else 'failed'}"]
    lines += [f"  error: {e}" for e in report.errors] + [f"  warning: {w}" for w in report.warnings]
    _emit(args, {"feature": report.feature, "stage": report.stage, "ok": report.ok,
                 "errors": report.errors, "warnings": report.warnings}, "\n".join(lines))
    return 0 if report.ok else 1


def matrix(args: argparse.Namespace) -> int:
    config = loader.load()
    odd = _odd(config, args.feature)
    if odd:
        rows = workflows.trace(odd)
        lines = ["| Acceptance | Files | Validated | Reviewed |", "|---|---|---|---|"]
        for row in rows:
            lines.append(f"| {row['acceptance']} | {', '.join(row['files']) or '-'} | "
                         f"{'yes' if row['validated'] else 'no'} | "
                         f"{'yes' if row['reviewed'] else 'no'} |")
        _emit(args, rows, "\n".join(lines))
        return 0
    rows = trace.check(config, features.current(config, args.feature), "tasks").matrix
    lines = ["| Requirement | Tasks | Work Units | Files | Tests | Evidence | Done |",
             "|---|---|---|---|---|---|---|"]
    for row in rows:
        cells = [", ".join(row[k]) or "-" for k in ("tasks", "work_units", "files", "tests")]
        lines.append(f"| {row['requirement']} | {' | '.join(cells)} | {row.get('evidence', 'none')} | "
                     f"{'yes' if row['done'] else 'no'} |")
    _emit(args, rows, "\n".join(lines))
    return 0


def run(args: argparse.Namespace) -> int:
    config = loader.load()
    steps = runner.plan(config, args.name, args.module)
    if not steps:
        defined = sorted({n for d in [config.data, *[m.data for m in config.modules]] for n in d["commands"]})
        raise SindriError(f"The command '{args.name}' is not defined.",
                          f"Defined in sindri.yaml or its profiles: {', '.join(defined) or 'none'}.")
    return 0 if all(r.code == 0 for r in _execute(steps, args.dry_run)) else 1


def validate(args: argparse.Namespace) -> int:
    config = loader.load()
    steps = [s for name in runner.QUALITY_ORDER for s in runner.plan(config, name)]
    if config.get("quality.require_tests") and not any(s.name == "test" for s in steps):
        raise SindriError("quality.require_tests is on, but no `test` command is defined.",
                          "Add commands.test to sindri.yaml.")
    odd = _odd(config, args.feature)
    if odd:
        data = workflows.validate(config, odd, args.dry_run)
        if args.dry_run:
            return 0
        passed = bool((data.get("validation") or {}).get("passed"))
        print(f"\nValidation {'PASSED' if passed else 'FAILED'}")
        return 0 if passed else 1
    try:
        feature = features.current(config, args.feature)
    except SindriError:
        if args.feature:
            raise
        feature = None
    results = _execute(steps, args.dry_run)
    if args.dry_run:
        return 0
    report = trace.check(config, feature, "implement") if feature else None
    passed = all(r.code == 0 for r in results) and (report is None or report.ok)
    if feature and report:
        atomic_write(feature.path("validation.md"), _validation(feature.id, results, report, passed))
        if passed and trace.review_status(feature) == "APPROVED":
            scope.clear_stale(feature)
        print(f"\nReport: {feature.path('validation.md')}")
        for error in report.errors:
            print(f"  error: {error}")
    print(f"\nValidation {'PASSED' if passed else 'FAILED'}")
    return 0 if passed else 1


def _execute(steps: list[runner.Step], dry_run: bool) -> list[runner.Result]:
    results = []
    for step in steps:
        print(f"$ {step.command}   ({step.label}, in {step.cwd})", flush=True)
        if not dry_run:
            results.append(runner.run(step))
    return results


def _validation(feature_id: str, results: list[runner.Result], report: trace.Report, passed: bool) -> str:
    lines = [f"# Validation: {feature_id}", "", f"**Status**: {'PASSED' if passed else 'FAILED'}", "",
             "<!-- Generated by `sindri validate`. Do not edit. -->", "",
             "| Step | Command | Result |", "|---|---|---|"]
    lines += [f"| {r.step.label} | `{r.step.command}` | "
              f"{'passed' if r.code == 0 else f'failed (exit {r.code})'} |" for r in results]
    lines += ["", "## Traceability", ""]
    lines += [f"- {e}" for e in report.errors] or ["Every requirement is covered and done."]
    return "\n".join(lines) + "\n"


# --- context, status, discovery, changelog, profiles -------------------------
def show_context(args: argparse.Namespace) -> int:
    config = loader.load()
    if args.file:
        safe_join(config.root, args.file)
    module = config.module(args.module) if args.module else (
        config.module_for(args.file) if args.file else None)
    if not args.bundle:
        print(context.full(config, module), end="")
        return 0
    paths = list(args.path or [])
    if args.file and args.file not in paths:
        paths.append(args.file)
    started = time.monotonic()
    bundle = budget.build(config, paths, args.module, {
        "max_tokens": args.max_tokens, "max_bytes": args.max_bytes, "max_files": args.max_files})
    if args.actual_tokens is not None:
        bundle["actual_tokens"] = args.actual_tokens
        bundle["actual_tokens_status"] = "provided"
    metrics.record(config, {
        "strategy": None, "steps": None, "validation": None,
        "duration_ms": int((time.monotonic() - started) * 1000),
        "bundle_bytes": bundle["bytes"], "estimated_tokens": bundle["estimated_tokens"],
        "estimator": bundle["estimator"], "actual_tokens": bundle["actual_tokens"]})
    public = {k: v for k, v in bundle.items() if k != "text"}
    _emit(args, public, budget.render(bundle))
    return 0


def benchmark_cmd(args: argparse.Namespace) -> int:
    report = benchmark.run()
    _emit(args, report, _benchmark_text(report))
    return 1 if report["summary"]["critical_regressions"] else 0


def _benchmark_text(report: dict) -> str:
    summary = report["summary"]
    lines = ["Benchmark of estimated context. Actual model tokens: unknown.",
             f"Cases: {summary['cases']}",
             f"Failed runs: {', '.join(summary['failed_runs']) or 'none'}",
             f"Critical regressions: {', '.join(summary['critical_regressions']) or 'none'}",
             f"Median estimated token reduction on ODD cases: {summary['median_estimated_token_reduction']}",
             f"Median step reduction on ODD cases: {summary['median_step_reduction']}",
             summary["note"]]
    for case in report["cases"]:
        lines.append(f"{case['id']} {case['kind']} {case['strategy']} {case['validation']} "
                     f"sdd~{case['sdd']['estimated_tokens']} adaptive~{case['adaptive']['estimated_tokens']}")
    return "\n".join(lines)


def status(args: argparse.Namespace) -> int:
    config = loader.load()
    odd = _odd(config, args.feature)
    if odd:
        view = workflows.present(odd)
        _emit(args, view, f"Workflow:  {view['id']}\nStrategy:  {view['strategy'].upper()}\n"
                          f"State:     {view['state']}\nNext:      {view['next']}")
        return 0
    feature = features.current(config, args.feature)
    data = workunits.load_optional(feature)
    stage = next((s for s in trace.STAGES if not trace.check(config, feature, s).ok), None)
    commands = {"specify": "/sindri.specify or /sindri.clarify", "deliver": "/sindri.validate or /sindri.deliver"}
    following = commands.get(stage, f"/sindri.{stage}") if stage else "open the pull request"
    info = {"feature": feature.id, "branch": git.current_branch(config.root),
            "approved": bool(data and workunits.is_approved(data)),
            "progress": workunits.progress(data) if data else None, "next": following}
    progress = ", ".join(f"{v} {k}" for k, v in info["progress"].items()) if data else "no Work Units yet"
    _emit(args, info, f"Feature:    {feature.id}\nWork Units: {progress}"
                      f"{' (approved)' if info['approved'] else ''}\nNext:       {following}")
    return 0


def discover(args: argparse.Namespace) -> int:
    from sindri.core.discovery import graph, indexer

    root = find_root()
    target = safe_join(root, args.path)
    if not target.is_dir():
        raise SindriError(f"{args.path} is not a directory.")
    with contextlib.redirect_stdout(sys.stderr):
        index = indexer.scan(target.resolve())
    result = graph.build_graph(index, target.resolve())
    for data in (index, result):
        data["meta"]["project_path"] = args.path
    folder = root / STATE_DIR / "discovery"
    for name, data in (("index.json", index), ("graph.json", result)):
        atomic_write(folder / name, json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    stats = {**index["stats"], "file_edges": result["file_level"]["stats"]["edges"]}
    _emit(args, stats, f"{stats['total_files']} files, {stats['total_modules']} modules, "
                       f"{stats['file_edges']} internal dependencies\n"
                       f"Written to {STATE_DIR}/discovery/. Continue with /sindri.discover.")
    return 0


def changelog_cmd(args: argparse.Namespace) -> int:
    root = find_root()
    if args.action == "add":
        added = changelog.add(root, args.type, args.summary, args.feature)
        print("Recorded." if added else "That change was already recorded.")
    elif args.action == "release":
        changelog.release(root, args.version)
        print(f"Updated {changelog.compile_file(root)}")
    elif args.action == "compile":
        print(f"Updated {changelog.compile_file(root)}")
    else:
        print(changelog.render(changelog.read(root)), end="")
    return 0


def profile(args: argparse.Namespace) -> int:
    try:
        root = find_root()
    except SindriError:
        root = None
    if args.action == "show":
        chain = profiles.load_chain(args.name, root)
        for item in chain:
            print(f"# {item.name}: {item.description} ({item.source})")
            print(_dump({**item.config, "commands": item.commands}))
        return 0
    for name in profiles.profile_files(root):
        print(f"{name:<14} {profiles.load_profile(name, root).description}")
    return 0
