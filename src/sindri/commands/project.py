"""Commands that install and maintain Sindri in a project."""
from __future__ import annotations

import argparse
import json
import re
import shutil
import sys
from pathlib import Path
from typing import Any

import yaml

from sindri import __version__
from sindri.config import loader, profiles
from sindri.config.schema import NAME_RE
from sindri.core import context, git, installer, runner
from sindri.core.paths import CONFIG_NAME, atomic_write, find_root
from sindri.errors import SindriError
from sindri.integrations import desired_files

CONTAINERS = {"apps", "packages", "services", "libs", "modules", "projects"}
SKIP = {"node_modules", "vendor", "target", "build", "dist", "venv", "specs", "docs"}


def init(args: argparse.Namespace) -> int:
    root = Path(args.path).resolve()
    if not root.is_dir():
        raise SindriError(f"The directory {root} does not exist.")
    path = root / CONFIG_NAME
    if path.exists():
        print(f"{CONFIG_NAME} already exists and was not changed.")
        config = loader.load(root)
    else:
        raw = _new_config(root, args)
        config = loader.resolve(loader.parse(_dump(raw)), root)
        names = ", ".join(raw.get("profiles", [])) or "none detected"
        print(f"{'Would create' if args.dry_run else 'Created'} {CONFIG_NAME} (profiles: {names}; "
              f"modules: {len(config.modules)})")
        if not args.dry_run:
            atomic_write(path, "# Sindri-Spec configuration. Every option is in docs/CONFIGURATION.md "
                               "of the Sindri-Spec repository.\n" + _dump(raw))
    _report(installer.sync(root, desired_files(config), args.force, args.dry_run), args.dry_run)
    if not args.dry_run:
        print("\nNext: review sindri.yaml, run `sindri doctor`, then use /sindri.constitution in Cursor.")
    return 0


def _new_config(root: Path, args: argparse.Namespace) -> dict[str, Any]:
    for name in args.profile or []:
        profiles.load_profile(name, root)
    chosen = args.profile or profiles.detect(root, root)
    raw: dict[str, Any] = {"version": 1, "project": {"name": args.name or root.name}}
    if chosen:
        raw["profiles"] = chosen
    if args.modules or not chosen:
        modules = _find_modules(root)
        if modules:
            raw["modules"] = modules
    raw["integrations"] = {"cursor": {"enabled": not args.no_cursor}}
    return raw


def _find_modules(root: Path) -> list[dict[str, Any]]:
    def children(folder: Path) -> list[Path]:
        return sorted(d for d in folder.iterdir()
                      if d.is_dir() and not d.is_symlink() and not d.name.startswith(".")
                      and d.name not in SKIP)

    candidates = []
    for child in children(root):
        candidates += children(child) if child.name in CONTAINERS else [child]
    modules, used = [], set()
    for folder in candidates:
        found = profiles.detect(folder, root)
        name = re.sub(r"[^A-Za-z0-9._-]+", "-", folder.name).strip("-.")
        if found and NAME_RE.match(name):
            if name in used:
                name = f"{folder.parent.name}-{name}"
            used.add(name)
            modules.append({"name": name, "path": folder.relative_to(root).as_posix(), "profiles": found})
    return modules


def configure(args: argparse.Namespace) -> int:
    root = find_root()
    path = root / CONFIG_NAME
    if args.set or args.add_profile:
        text = path.read_text(encoding="utf-8")
        raw = loader.parse(text)
        for assignment in args.set or []:
            _assign(raw, assignment)
        for name in args.add_profile or []:
            profiles.load_profile(name, root)
            raw.setdefault("profiles", [])
            if name not in raw["profiles"]:
                raw["profiles"].append(name)
        header, body = _split_header(text)
        if "#" in body and not args.force:
            raise SindriError(f"{CONFIG_NAME} has comments or '#' characters that rewriting could lose.",
                              "Edit the file by hand and run `sindri configure`, or add --force.")
        loader.resolve(loader.parse(_dump(raw)), root)
        atomic_write(path, header + _dump(raw))
        print(f"Updated {CONFIG_NAME}")
    config = loader.load(root)
    if args.show:
        shown = {**config.data, "modules": [m.data for m in config.modules]}
        print(json.dumps(shown, indent=2, ensure_ascii=False) if args.json else _dump(shown), end="")
        return 0
    print(f"{CONFIG_NAME} is valid.")
    _report(installer.sync(root, desired_files(config)), False)
    return 0


def _assign(raw: dict[str, Any], assignment: str) -> None:
    key, separator, value = assignment.partition("=")
    if not separator or not key:
        raise SindriError(f"'{assignment}' is not a key=value pair.",
                          "Example: --set quality.require_tests=false")
    *parents, last = key.split(".")
    target = raw
    for parent in parents:
        target = target.setdefault(parent, {})
        if not isinstance(target, dict):
            raise SindriError(f"'{parent}' in '{key}' is not a mapping.")
    try:
        target[last] = yaml.safe_load(value)
    except yaml.YAMLError as exc:
        raise SindriError(f"The value of '{key}' is not valid YAML.") from exc


def _split_header(text: str) -> tuple[str, str]:
    lines = text.splitlines(keepends=True)
    count = next((i for i, line in enumerate(lines) if not line.startswith("#")), len(lines))
    return "".join(lines[:count]), "".join(lines[count:])


def update(args: argparse.Namespace) -> int:
    config = loader.load()
    before = installer.read_manifest(config.root)["version"]
    print(f"Sindri-Spec {before or 'not installed'} -> {__version__}")
    _report(installer.sync(config.root, desired_files(config), args.force, args.dry_run), args.dry_run)
    return 0


def uninstall(args: argparse.Namespace) -> int:
    root = find_root()
    _report(installer.uninstall(root, args.dry_run), args.dry_run)
    print(f"\nKept: {CONFIG_NAME}, your specifications, constitution and history. "
          "Delete them yourself if you no longer need them.")
    return 0


def doctor(args: argparse.Namespace) -> int:
    config = loader.load()
    checks: list[tuple[str, str]] = [("ok", f"{CONFIG_NAME} is valid"),
                                     ("ok", f"Sindri-Spec {__version__} on Python "
                                            f"{sys.version_info.major}.{sys.version_info.minor}")]
    on_path = shutil.which("sindri")
    checks.append(("ok", "`sindri` is on the PATH") if on_path else
                  ("error", "`sindri` is not on the PATH, so the agent cannot run it"))
    checks.append(("ok", "git repository found") if git.is_repo(config.root) else
                  ("warn", "this is not a git repository; no branch will be created per feature"))
    state = installer.status(config.root, desired_files(config))
    checks.append(("ok", f"{len(state['ok'])} managed files are up to date"))
    for kind, level, text in (("missing", "error", "is missing. Run `sindri update`"),
                              ("outdated", "warn", "is outdated. Run `sindri update`"),
                              ("modified", "warn", "was edited by you and will not be updated")):
        checks += [(level, f"{name} {text}") for name in state[kind]]
    checks += _check_commands(config) + _check_paths(config)
    if not (config.root / context.CONSTITUTION).is_file():
        checks.append(("warn", "there is no constitution yet. Use /sindri.constitution"))
    failed = any(level == "error" for level, _ in checks)
    if args.json:
        print(json.dumps({"ok": not failed, "checks": [{"level": a, "message": b} for a, b in checks]}, indent=2))
    else:
        for level, message in checks:
            print(f"[{level:>5}] {message}")
    return 1 if failed else 0


def _check_commands(config: loader.Config) -> list[tuple[str, str]]:
    results = []
    defined = {n for data in [config.data, *[m.data for m in config.modules]] for n in data["commands"]}
    if config.get("quality.require_tests") and "test" not in defined:
        results.append(("warn", "quality.require_tests is on, but no `test` command is defined"))
    for name in sorted(defined):
        for step in runner.plan(config, name):
            program = runner.argv(step)[0]
            if shutil.which(program) is None:
                results.append(("warn", f"command {step.label}: '{program}' was not found"))
    return results


def _check_paths(config: loader.Config) -> list[tuple[str, str]]:
    results = []
    for scope, base, data in [("", config.root, config.data),
                              *[(f"{m.name}: ", config.root / m.path, m.data) for m in config.modules]]:
        if config.modules and not scope:
            continue
        for key in ("source", "tests"):
            value = data["paths"][key]
            options = value if isinstance(value, list) else [value]
            if not any((base / o).exists() for o in options):
                results.append(("warn", f"{scope}paths.{key} ({', '.join(options)}) does not exist"))
    return results


def _dump(data: dict[str, Any]) -> str:
    return yaml.safe_dump(data, sort_keys=False, allow_unicode=True, default_flow_style=False)


def _report(changes: installer.Changes, dry_run: bool) -> None:
    prefix = "would be " if dry_run else ""
    for label in ("created", "updated", "removed", "backups"):
        for name in getattr(changes, label):
            print(f"  {prefix}{'backed up' if label == 'backups' else label}: {name}")
    print(f"Files: {len(changes.created)} created, {len(changes.updated)} updated, "
          f"{len(changes.removed)} removed, {len(changes.unchanged)} unchanged.")
    if changes.conflicts:
        print("Left untouched because you created or edited them:")
        for name in changes.conflicts:
            print(f"  {name}")
