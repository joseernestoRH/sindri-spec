"""Command line entry point."""
from __future__ import annotations

import argparse
import sys
from typing import Optional

from sindri import __version__
from sindri.commands import flow, project
from sindri.core.changelog import CHANGE_TYPES
from sindri.core.routing import STRATEGIES
from sindri.core.templates import FEATURE_ARTIFACTS
from sindri.core.trace import STAGES
from sindri.errors import SindriError


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="sindri", description="Sindri-Spec: Spec-Driven Agentic Development Framework. "
                                   "Forge with purpose. Build with precision.")
    parser.add_argument("--version", action="version", version=f"sindri {__version__}")
    top = parser.add_subparsers(dest="command", required=True, metavar="command")

    def add(group, name: str, handler, text: str, *flags: str) -> argparse.ArgumentParser:
        sub = group.add_parser(name, help=text, description=text)
        sub.set_defaults(handler=handler)
        if "feature" in flags:
            sub.add_argument("--feature", help="feature id or number (default: the active one)")
        if "json" in flags:
            sub.add_argument("--json", action="store_true", help="machine readable output")
        if "dry" in flags:
            sub.add_argument("--dry-run", action="store_true", help="show what would happen")
        if "force" in flags:
            sub.add_argument("--force", action="store_true", help="replace edited files, after a backup")
        return sub

    p = add(top, "init", project.init, "Install Sindri in a new or existing project", "dry", "force")
    p.add_argument("path", nargs="?", default=".", help="project directory (default: current)")
    p.add_argument("--name", help="project name")
    p.add_argument("--profile", action="append", help="profile to use; repeatable (default: detect)")
    p.add_argument("--modules", action="store_true", help="also look for monorepo modules")
    p.add_argument("--no-cursor", action="store_true", help="do not install the Cursor integration")
    p = add(top, "configure", project.configure, "Validate sindri.yaml and apply it", "json")
    p.add_argument("--set", action="append", metavar="KEY=VALUE", help="change an option; repeatable")
    p.add_argument("--add-profile", action="append", metavar="NAME", help="add a profile; repeatable")
    p.add_argument("--show", action="store_true", help="print the resolved configuration")
    p.add_argument("--force", action="store_true", help="rewrite even if comments are lost")
    add(top, "doctor", project.doctor, "Check the installation", "json")
    add(top, "update", project.update, "Update managed files to this version", "dry", "force")
    add(top, "uninstall", project.uninstall, "Remove managed files and keep yours", "dry")

    p = add(top, "route", flow.route, "Recommend a strategy (ODD, SDD or Factory) without running it",
            "json")
    source = p.add_mutually_exclusive_group(required=True)
    source.add_argument("request", nargs="?", help="one sentence; without an assessment the risks are unknown")
    source.add_argument("--input", metavar="FILE",
                        help="JSON assessment: a project-relative path, or - for standard input")
    p.add_argument("--strategy", choices=STRATEGIES,
                   help="select a strategy; rejected when the mandatory policy forbids it")

    group = add(top, "feature", None, "Create and select features").add_subparsers(
        dest="action", required=True, metavar="action")
    p = add(group, "new", flow.feature_new, "Create a feature", "json")
    p.add_argument("description")
    p.add_argument("--name", help="short name used in the id")
    p.add_argument("--no-branch", action="store_true", help="do not create a git branch")
    add(group, "list", flow.feature_list, "List features", "json")
    add(group, "use", flow.feature_use, "Select the active feature").add_argument("feature")
    add(group, "paths", flow.feature_paths, "Print the artifact paths", "feature", "json")

    p = add(top, "artifact", flow.artifact, "Create an artifact from its template", "feature")
    p.add_argument("kind", choices=[*FEATURE_ARTIFACTS, "constitution"])
    p.add_argument("--module", help="module, only for constitution")
    p = add(top, "wu", flow.wu, "Manage Work Units", "feature", "json")
    p.add_argument("action", choices=["list", "show", "next", "validate", "approve",
                                      "start", "done", "block", "reset"])
    p.add_argument("id", nargs="?")
    add(top, "status", flow.status, "Show progress and the next step", "feature", "json")
    p = add(top, "check", flow.check, "Verify the artifacts up to a stage", "feature", "json")
    p.add_argument("--stage", choices=STAGES, default="deliver")
    add(top, "trace", flow.matrix, "Print the traceability matrix", "feature", "json")
    p = add(top, "context", flow.show_context, "Print rules and constitution for the agent")
    p.add_argument("--module")
    p.add_argument("--file", help="project-relative path; selects its module")
    p = add(top, "run", flow.run, "Run a command from sindri.yaml", "dry")
    p.add_argument("name")
    p.add_argument("--module")
    add(top, "validate", flow.validate, "Run build, lint, typecheck, test and traceability",
        "feature", "dry")
    p = add(top, "discover", flow.discover, "Index an existing codebase", "json")
    p.add_argument("path", nargs="?", default=".", help="project-relative directory")

    group = add(top, "changelog", None, "Record changes and build CHANGELOG.md").add_subparsers(
        dest="action", required=True, metavar="action")
    p = add(group, "add", flow.changelog_cmd, "Record a change")
    p.add_argument("type", type=str.capitalize, choices=CHANGE_TYPES)
    p.add_argument("summary")
    p.add_argument("--feature")
    add(group, "show", flow.changelog_cmd, "Print the changelog")
    add(group, "compile", flow.changelog_cmd, "Write CHANGELOG.md")
    add(group, "release", flow.changelog_cmd, "Close a version").add_argument("version")

    group = add(top, "profile", None, "Inspect profiles").add_subparsers(
        dest="action", required=True, metavar="action")
    add(group, "list", flow.profile, "List available profiles")
    add(group, "show", flow.profile, "Print a profile").add_argument("name")
    return parser


def main(argv: Optional[list[str]] = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        return args.handler(args)
    except SindriError as exc:
        print(f"Error: {exc}", file=sys.stderr)
        if exc.hint:
            print(f"Hint: {exc.hint}", file=sys.stderr)
        return exc.exit_code
    except PermissionError as exc:
        print(f"Error: no permission to access {exc.filename}.", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        return 130
