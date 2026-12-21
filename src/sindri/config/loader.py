"""Load sindri.yaml and resolve it: defaults, then profiles, then user values."""
from __future__ import annotations

import copy
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

import yaml

from sindri.config.profiles import load_chain, pick_commands
from sindri.config.schema import DEFAULTS, validate
from sindri.core.paths import CONFIG_NAME, find_root, safe_join
from sindri.errors import ConfigError, SindriError


@dataclass
class Module:
    """A part of a monorepo with its own profiles, commands and rules."""

    name: str
    path: str
    data: dict[str, Any]


@dataclass
class Config:
    root: Path
    data: dict[str, Any]
    modules: list[Module]
    raw: dict[str, Any]

    def get(self, dotted: str) -> Any:
        value: Any = self.data
        for key in dotted.split("."):
            value = value[key]
        return value

    @property
    def specs_dir(self) -> Path:
        return safe_join(self.root, self.get("paths.specs"))

    def module(self, name: str) -> Module:
        for module in self.modules:
            if module.name == name:
                return module
        known = ", ".join(m.name for m in self.modules) or "none"
        raise SindriError(f"Unknown module '{name}'.", f"Modules in {CONFIG_NAME}: {known}.")

    def module_for(self, file_path: str) -> Optional[Module]:
        """The most specific module that contains ``file_path``."""
        parts = Path(file_path).parts
        owners = [m for m in self.modules if parts[:len(Path(m.path).parts)] == Path(m.path).parts]
        return max(owners, key=lambda m: len(Path(m.path).parts), default=None)


def merge(base: dict[str, Any], extra: dict[str, Any]) -> dict[str, Any]:
    """Deep merge: mappings merge, rule lists append without repeats, the rest replaces.

    ``paths`` and ``commands`` replace key by key, so a project can fully override a profile.
    """
    result = copy.deepcopy(base)
    for key, value in extra.items():
        current = result.get(key)
        if isinstance(current, dict) and isinstance(value, dict):
            result[key] = ({**current, **value} if key in ("commands", "paths")
                           else merge(current, value))
        elif isinstance(current, list) and isinstance(value, list):
            result[key] = current + [v for v in value if v not in current]
        else:
            result[key] = copy.deepcopy(value)
    return result


def _with_profiles(base: dict[str, Any], names: list[str], root: Path, where: Path) -> dict[str, Any]:
    applied: set[str] = set()
    for name in names:
        for profile in load_chain(name, root):
            if profile.name in applied:  # a shared parent must not undo a more specific profile
                continue
            applied.add(profile.name)
            base = merge(base, {**profile.config, "commands": pick_commands(profile, where)})
    return base


def resolve(raw: dict[str, Any], root: Path) -> Config:
    data = _with_profiles(copy.deepcopy(DEFAULTS), raw.get("profiles", []), root, root)
    data = merge(data, raw)
    data["project"]["name"] = data["project"]["name"] or root.name
    modules = []
    for entry in raw.get("modules", []):
        where = safe_join(root, entry["path"])
        base = {k: copy.deepcopy(DEFAULTS[k])
                for k in ("stack", "architecture", "paths", "commands", "rules")}
        resolved = merge(_with_profiles(base, entry.get("profiles", []), root, where), entry)
        modules.append(Module(entry["name"], entry["path"], resolved))
    return Config(root, data, modules, raw)


def parse(text: str) -> dict[str, Any]:
    try:
        raw = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        spot = f"line {mark.line + 1}, column {mark.column + 1}: " if mark else ""
        detail = getattr(exc, "problem", None) or str(exc)
        raise ConfigError(CONFIG_NAME, [f"{spot}{detail}"], "Check indentation and quotes.") from exc
    raw = {} if raw is None else raw
    problems = validate(raw)
    if isinstance(raw, dict) and "version" not in raw:
        problems.insert(0, "version: is required. Add `version: 1`")
    if problems:
        raise ConfigError(CONFIG_NAME, problems, "See docs/CONFIGURATION.md for every option.")
    return raw


def load(start: Optional[Path] = None) -> Config:
    root = find_root(start)
    return resolve(parse((root / CONFIG_NAME).read_text(encoding="utf-8")), root)
