"""Profiles: reusable, data-only configuration for a technology."""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Optional

import yaml

from sindri.config.schema import NAME_RE, SHAPE, _kind, command_problem, validate
from sindri.core.paths import STATE_DIR, relative_problem, safe_join
from sindri.errors import ConfigError, SindriError

BUILTIN_DIR = Path(__file__).resolve().parent.parent / "profiles"
MAX_PROBE_BYTES = 1_000_000
CONFIG_KEYS = ("stack", "architecture", "paths", "rules", "security", "quality")
PROFILE_KEYS = {"name", "description", "extends", "detect", "commands", *CONFIG_KEYS}


@dataclass
class Profile:
    name: str
    description: str
    source: str
    extends: Optional[str] = None
    detect: list[dict] = field(default_factory=list)
    commands: dict[str, list[dict]] = field(default_factory=dict)
    config: dict[str, Any] = field(default_factory=dict)


def profile_files(root: Optional[Path]) -> dict[str, Path]:
    """Built-in profiles, overridden by .sindri/profiles/*.yaml when names match."""
    found = {p.stem: p for p in sorted(BUILTIN_DIR.glob("*.yaml"))}
    if root:
        found.update({p.stem: p for p in sorted((root / STATE_DIR / "profiles").glob("*.yaml"))})
    return found


def load_profile(name: str, root: Optional[Path]) -> Profile:
    files = profile_files(root)
    if name not in files:
        raise SindriError(f"Unknown profile '{name}'.",
                          f"Available: {', '.join(files)}. "
                          f"Add your own in {STATE_DIR}/profiles/{name}.yaml.")
    path = files[name]
    label = f"profile '{name}' ({path.name})"
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as exc:
        raise ConfigError(label, [f"not valid YAML: {exc}"]) from exc
    problems = _problems(data, name)
    if problems:
        raise ConfigError(label, problems)
    commands = {k: _candidates(v) for k, v in data.get("commands", {}).items()}
    return Profile(name, data.get("description", ""), str(path), data.get("extends"),
                   data.get("detect", []), commands,
                   {k: data[k] for k in CONFIG_KEYS if k in data})


def load_chain(name: str, root: Optional[Path]) -> list[Profile]:
    """The profile preceded by everything it extends, base first."""
    chain: list[Profile] = []
    seen: list[str] = []
    current: Optional[str] = name
    while current:
        if current in seen:
            raise SindriError(f"Profiles extend each other in a loop: {' -> '.join([*seen, current])}")
        seen.append(current)
        profile = load_profile(current, root)
        chain.insert(0, profile)
        current = profile.extends
    return chain


def matches(condition: dict, base: Path) -> bool:
    """Evaluate ``if_file`` (a path or a glob such as *.sln) and ``if_contains``."""
    name = condition.get("if_file")
    if name and not (any(base.glob(name)) if "*" in name else (base / name).exists()):
        return False
    for name, needle in condition.get("if_contains", {}).items():
        target = safe_join(base, name)
        if not target.is_file() or target.stat().st_size > MAX_PROBE_BYTES:
            return False
        if needle not in target.read_text(encoding="utf-8", errors="ignore"):
            return False
    return True


def pick_commands(profile: Profile, base: Path) -> dict[str, Any]:
    """For each command, the first candidate whose conditions hold in ``base``."""
    picked = {}
    for name, candidates in profile.commands.items():
        chosen = next((c["run"] for c in candidates if matches(c, base)), None)
        if chosen is not None:
            picked[name] = chosen
    return picked


def detect(base: Path, root: Optional[Path] = None) -> list[str]:
    """Profiles whose ``detect`` rules match, dropping any that another match extends."""
    hits = [n for n in profile_files(root)
            if any(matches(rule, base) for rule in load_profile(n, root).detect)]
    inherited = {p.name for n in hits for p in load_chain(n, root)[:-1]}
    return [n for n in hits if n not in inherited]


def _candidates(value: Any) -> list[dict]:
    if isinstance(value, list) and value and isinstance(value[0], dict):
        return value
    return [{"run": value}]


def _problems(data: Any, name: str) -> list[str]:
    if not isinstance(data, dict):
        return [f"must be a mapping, got {_kind(data)}"]
    problems = [f"{k}: unknown option" for k in data if k not in PROFILE_KEYS]
    if not NAME_RE.match(name):
        problems.append("the file name must use letters, numbers, '.', '_' or '-'")
    if data.get("name", name) != name:
        problems.append(f"name: must match the file name '{name}'")
    if not isinstance(data.get("extends", ""), str):
        problems.append("extends: must be the name of a profile")
    problems += validate({k: data[k] for k in CONFIG_KEYS if k in data}, SHAPE)
    detect_rules = data.get("detect", [])
    if not isinstance(detect_rules, list):
        problems.append("detect: must be a list of conditions")
    else:
        for i, rule in enumerate(detect_rules):
            problems += _condition_problems(rule, f"detect[{i}]", {"if_file", "if_contains"})
    commands = data.get("commands", {})
    if not isinstance(commands, dict):
        return problems + ["commands: must be a mapping of name to command"]
    for key, value in commands.items():
        for i, candidate in enumerate(_candidates(value)):
            where = f"commands.{key}[{i}]"
            problems += _condition_problems(candidate, where, {"run", "if_file", "if_contains"})
            if isinstance(candidate, dict):
                problem = command_problem(candidate.get("run"))
                if problem:
                    problems.append(f"{where}: {problem}")
    return problems


def _condition_problems(rule: Any, where: str, allowed: set[str]) -> list[str]:
    if not isinstance(rule, dict) or not rule:
        return [f"{where}: must be a mapping"]
    problems = [f"{where}.{k}: unknown option" for k in rule if k not in allowed]
    contains = rule.get("if_contains", {})
    if not isinstance(contains, dict) or not all(
            isinstance(k, str) and isinstance(v, str) for k, v in contains.items()):
        return problems + [f"{where}.if_contains: must map a file name to the text to find"]
    files = [*contains, *([rule["if_file"]] if "if_file" in rule else [])]
    for name in files:
        problem = relative_problem(name) if isinstance(name, str) else "must be text"
        if problem:
            problems.append(f"{where}: {problem}")
    return problems
