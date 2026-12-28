"""Declarative schema and validator for sindri.yaml and profiles."""
from __future__ import annotations

import difflib
import re
import shlex
from typing import Any, Optional

from sindri.core.paths import relative_problem

SUPPORTED_VERSION = 1
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")
SHELL_TOKENS = {"&&", "||", "|", ";", "&", ">", ">>", "<", "2>&1"}

DEFAULTS: dict[str, Any] = {
    "version": SUPPORTED_VERSION,
    "project": {"name": "", "description": ""},
    "profiles": [],
    "stack": {"languages": [], "frameworks": []},
    "architecture": {"style": "unspecified", "rules": []},
    "paths": {"source": "src", "tests": "tests", "specs": "specs", "docs": "docs"},
    "commands": {},
    "rules": [],
    "security": {
        "standards": ["OWASP Top 10"],
        "rules": [
            "Never hardcode or log secrets, tokens or personal data.",
            "Validate every external input on the server side.",
            "Use parameterized queries; never build SQL or shell commands from user input.",
            "Check authentication and object ownership on every data access.",
        ],
    },
    "git": {
        "base_branch": "main",
        "create_branch": True,
        "commit_convention": "conventional",
        "pull_request": True,
    },
    "quality": {
        "require_tests": True,
        "require_code_review": True,
        "require_acceptance_criteria": True,
        "max_review_iterations": 5,
        "max_repair_cycles": 2,
        "criteria": [],
    },
    "adaptive": {"preference": "auto", "sensitive_paths": [], "workflow": ""},
    "context": {"max_tokens": 4000, "max_bytes": 65536, "max_files": 20, "snippet_lines": 40},
    "metrics": {"enabled": False},
    "modules": [],
    "integrations": {"cursor": {"enabled": True}},
}


# --- leaf checks: each returns a problem description or None ----------------
def _string(value: Any) -> Optional[str]:
    return None if isinstance(value, str) else f"must be text, got {_kind(value)}"


def _boolean(value: Any) -> Optional[str]:
    return None if isinstance(value, bool) else f"must be true or false, got {_kind(value)}"


def _iterations(value: Any) -> Optional[str]:
    ok = isinstance(value, int) and not isinstance(value, bool) and 1 <= value <= 20
    return None if ok else "must be a whole number between 1 and 20"


def _strings(value: Any) -> Optional[str]:
    if isinstance(value, list) and all(isinstance(v, str) for v in value):
        return None
    return f"must be a list of text values, got {_kind(value)}"


def _path(value: Any) -> Optional[str]:
    return _string(value) or relative_problem(value)


def _path_list(value: Any) -> Optional[str]:
    return _strings(value) or next((p for p in map(_path, value) if p), None)


def _preference(value: Any) -> Optional[str]:
    return None if value in ("auto", "factory") else f"must be auto or factory, got {value!r}"


def _workflow(value: Any) -> Optional[str]:
    if value == "" or (isinstance(value, str) and NAME_RE.match(value)):
        return None
    return f"must be a workflow id or empty, got {value!r}"


def _positive(value: Any) -> Optional[str]:
    ok = isinstance(value, int) and not isinstance(value, bool) and value >= 1
    return None if ok else "must be a positive whole number"


def _paths(value: Any) -> Optional[str]:
    if isinstance(value, list):
        if not value:
            return "must not be an empty list"
        return next((p for p in map(_path, value) if p), None)
    return _path(value)


def command_problem(value: Any) -> Optional[str]:
    """A command is one line, or a list of lines executed in order. Never a shell script."""
    items = value if isinstance(value, list) else [value]
    if not items:
        return "must not be an empty list"
    for item in items:
        if not isinstance(item, str) or not item.strip():
            return "must be a command or a list of commands"
        try:
            tokens = shlex.split(item)
        except ValueError as exc:
            return f"cannot be parsed ({exc}): {item}"
        used = [t for t in tokens if t in SHELL_TOKENS or t.endswith(";")]
        if used:
            return (f"uses the shell operator '{used[0]}', which is not supported. "
                    "Use a list to run several commands in order")
    return None


def _kind(value: Any) -> str:
    names = {type(None): "nothing", dict: "a mapping", list: "a list", str: "text",
             bool: "a boolean", int: "a number", float: "a number"}
    return names.get(type(value), type(value).__name__)


SHAPE: dict[str, Any] = {
    "version": lambda v: None if v == SUPPORTED_VERSION and not isinstance(v, bool)
    else f"must be {SUPPORTED_VERSION}, got {v!r}",
    "project": {"name": _string, "description": _string},
    "profiles": _strings,
    "stack": {"languages": _strings, "frameworks": _strings},
    "architecture": {"style": _string, "rules": _strings},
    "paths": {"source": _paths, "tests": _paths, "specs": _path, "docs": _path},
    "commands": "commands",
    "rules": _strings,
    "security": {"standards": _strings, "rules": _strings},
    "git": {"base_branch": _string, "create_branch": _boolean,
            "commit_convention": _string, "pull_request": _boolean},
    "quality": {"require_tests": _boolean, "require_code_review": _boolean,
                "require_acceptance_criteria": _boolean,
                "max_review_iterations": _iterations, "max_repair_cycles": _iterations,
                "criteria": _strings},
    "adaptive": {"preference": _preference, "sensitive_paths": _path_list, "workflow": _workflow},
    "context": {"max_tokens": _positive, "max_bytes": _positive, "max_files": _positive,
                "snippet_lines": _positive},
    "metrics": {"enabled": _boolean},
    "modules": "modules",
    "integrations": "integrations",
}
MODULE_SHAPE: dict[str, Any] = {
    "name": _string, "path": _path, "profiles": _strings,
    **{k: SHAPE[k] for k in ("stack", "architecture", "paths", "commands", "rules")},
}


def validate(data: Any, shape: dict[str, Any] = SHAPE, prefix: str = "") -> list[str]:
    """Return every problem in ``data``; an empty list means it is valid."""
    if not isinstance(data, dict):
        return [f"{prefix.rstrip('.') or 'the file'} must be a mapping, got {_kind(data)}"]
    problems: list[str] = []
    for key, value in data.items():
        where = f"{prefix}{key}"
        rule = shape.get(key)
        if rule is None:
            close = difflib.get_close_matches(str(key), shape, n=1)
            problems.append(f"{where}: unknown option"
                            + (f". Did you mean '{close[0]}'?" if close else ""))
        elif isinstance(rule, dict):
            problems += validate(value, rule, f"{where}.")
        elif rule == "commands":
            problems += _validate_commands(value, where)
        elif rule == "modules":
            problems += _validate_modules(value, where)
        elif rule == "integrations":
            problems += _validate_integrations(value, where)
        else:
            problem = rule(value)
            if problem:
                problems.append(f"{where}: {problem}")
    return problems


def _validate_commands(value: Any, where: str) -> list[str]:
    if not isinstance(value, dict):
        return [f"{where}: must be a mapping of name to command, got {_kind(value)}"]
    problems = []
    for name, command in value.items():
        if not isinstance(name, str) or not NAME_RE.match(name):
            problems.append(f"{where}: invalid command name {name!r}")
            continue
        problem = command_problem(command)
        if problem:
            problems.append(f"{where}.{name}: {problem}")
    return problems


def _validate_modules(value: Any, where: str) -> list[str]:
    if not isinstance(value, list):
        return [f"{where}: must be a list, got {_kind(value)}"]
    problems: list[str] = []
    seen: set[str] = set()
    for index, module in enumerate(value):
        spot = f"{where}[{index}]"
        problems += validate(module, MODULE_SHAPE, f"{spot}.")
        if not isinstance(module, dict):
            continue
        for required in ("name", "path"):
            if required not in module:
                problems.append(f"{spot}.{required}: is required")
        name = module.get("name")
        if isinstance(name, str):
            if not NAME_RE.match(name):
                problems.append(f"{spot}.name: use letters, numbers, '.', '_' or '-'")
            if name in seen:
                problems.append(f"{spot}.name: '{name}' is repeated")
            seen.add(name)
    return problems


def _validate_integrations(value: Any, where: str) -> list[str]:
    from sindri.integrations import INTEGRATIONS

    shape = {name: {"enabled": _boolean} for name in INTEGRATIONS}
    return validate(value, shape, f"{where}.")
