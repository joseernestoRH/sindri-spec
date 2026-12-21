"""Resolved project context for an AI agent, independent of which agent reads it."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from sindri.config.loader import Config, Module
from sindri.core.paths import STATE_DIR

CONSTITUTION = f"{STATE_DIR}/constitution.md"


def module_constitution(name: str) -> str:
    return f"{STATE_DIR}/constitutions/{name}.md"


def _join(value: Any) -> str:
    return ", ".join(value) if isinstance(value, list) else str(value)


def _bullets(title: str, items: list[str]) -> list[str]:
    return [f"## {title}", "", *[f"- {i}" for i in items], ""] if items else []


def _technical(data: dict[str, Any]) -> list[str]:
    rows = [("Languages", _join(data["stack"]["languages"])),
            ("Frameworks", _join(data["stack"]["frameworks"])),
            ("Architecture", data["architecture"]["style"]),
            ("Source", _join(data["paths"]["source"])), ("Tests", _join(data["paths"]["tests"]))]
    lines = [f"- **{k}**: {v}" for k, v in rows if v and v != "unspecified"]
    lines += [f"- **{name}**: `{_join(cmd)}`" for name, cmd in data["commands"].items()]
    return [*lines, ""]


def project_summary(config: Config) -> str:
    """Configuration rendered as instructions. Used for the generated agent rule."""
    data, git, quality = config.data, config.get("git"), config.get("quality")
    lines = [f"# Project: {config.get('project.name')}", ""]
    if config.get("project.description"):
        lines += [config.get("project.description"), ""]
    lines += [*_technical(data), f"- **Specifications**: {config.get('paths.specs')}/", ""]
    if config.modules:
        lines += ["## Modules", ""]
        lines += [f"- `{m.path}` ({m.name}): {_join(m.data['stack']['languages']) or 'unspecified'}"
                  for m in config.modules] + [""]
    lines += _bullets("Architecture rules", data["architecture"]["rules"])
    lines += _bullets("Development rules", data["rules"])
    lines += _bullets("Security rules", data["security"]["rules"])
    if data["security"]["standards"]:
        lines += [f"Security standards: {_join(data['security']['standards'])}.", ""]
    gates = [text for key, text in (
        ("require_acceptance_criteria", "Every specification has acceptance criteria."),
        ("require_tests", "Every Work Unit declares tests, or a written reason for not having them."),
        ("require_code_review", "Every change needs an approved review before delivery."))
        if quality[key]]
    lines += _bullets("Quality gates", gates + quality["criteria"])
    git_rules = [f"Base branch: {git['base_branch']}.", f"Commit convention: {git['commit_convention']}."]
    if git["pull_request"]:
        git_rules.append("Deliver changes through a pull request.")
    lines += _bullets("Git", git_rules)
    return "\n".join(lines).rstrip() + "\n"


def module_summary(module: Module) -> str:
    lines = [f"# Module: {module.name} (`{module.path}`)", "", *_technical(module.data)]
    lines += _bullets("Architecture rules", module.data["architecture"]["rules"])
    lines += _bullets("Development rules", module.data["rules"])
    lines += [f"Run its commands with `sindri run <command> --module {module.name}`."]
    return "\n".join(lines).rstrip() + "\n"


def full(config: Config, module: Optional[Module] = None) -> str:
    """Summary plus the global constitution and, when given, the module and its own."""
    parts = [project_summary(config), _document(config.root, CONSTITUTION, "Project constitution")]
    if module:
        parts += [module_summary(module),
                  _document(config.root, module_constitution(module.name), "Module constitution")]
    found = [f for f in ("architecture.md", "modules.md", "bounded-contexts.md")
             if (config.root / STATE_DIR / "discovery" / f).is_file()]
    if found:
        parts.append("# Discovery\n\nRead before deciding where code goes:\n\n"
                     + "\n".join(f"- {STATE_DIR}/discovery/{f}" for f in found) + "\n")
    return "\n".join(p for p in parts if p)


def _document(root: Path, relative: str, title: str) -> str:
    path = root / relative
    if not path.is_file():
        return ""
    return f"# {title} ({relative})\n\n{path.read_text(encoding='utf-8').strip()}\n"
