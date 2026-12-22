"""Validated workflow presets. A preset is an ordered list of known stages, not a script."""
from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

import yaml

from sindri.config.schema import NAME_RE
from sindri.core.paths import STATE_DIR, relative_problem, safe_join
from sindri.core.routing.assessment import fingerprint
from sindri.errors import SindriError

BUILTIN = Path(__file__).resolve().parent.parent / "workflows"
STAGES = ("intake", "clarify", "specify", "plan", "milestone", "tasks", "assess", "approve",
          "implement", "validate", "review", "deliver")
GATES = ("approval", "tests", "code_review", "security")
STRATEGIES = ("odd", "sdd", "factory")
KEYS = {"id", "version", "description", "strategy", "request_types", "stages", "artifacts",
        "gates", "approvals"}
FORBIDDEN = {"commands", "run", "script", "shell", "exec"}
DEFAULT = {"odd": "quick", "sdd": "structured", "factory": "factory"}
REQUEST_TYPES = ("bugfix", "feature", "refactor", "docs", "test", "dependency", "chore",
                 "migration", "greenfield", "unknown")


def files(root: Optional[Path]) -> dict[str, Path]:
    found = {path.stem: path for path in sorted(BUILTIN.glob("*.yaml"))}
    if root:
        custom = root / STATE_DIR / "workflows"
        if custom.is_dir():
            for path in sorted(custom.glob("*.yaml")):
                found[path.stem] = safe_join(root, f"{STATE_DIR}/workflows/{path.name}")
    return found


def names(root: Optional[Path]) -> list[str]:
    return list(files(root))


def load(name: str, root: Optional[Path]) -> dict[str, Any]:
    if not NAME_RE.match(name or ""):
        raise SindriError(f"Unknown workflow '{name}'.", "Use a preset id such as factory.")
    path = files(root).get(name)
    if path is None:
        known = ", ".join(files(root)) or "none"
        raise SindriError(f"Unknown workflow '{name}'.", f"Available: {known}.")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise SindriError(f"Workflow '{name}' is not valid YAML.") from exc
    problems = validate(raw, name)
    if problems:
        raise SindriError(f"Invalid workflow '{name}':\n" + "\n".join(f"  - {item}" for item in problems))
    preset = {key: raw[key] for key in ("id", "version", "description", "strategy", "request_types",
                                        "stages", "artifacts", "approvals")}
    preset["gates"] = list(dict.fromkeys([*raw["gates"], *GATES]))
    preset["hash"] = fingerprint({k: preset[k] for k in preset if k != "hash"})
    custom = bool(root) and path.parent == root / STATE_DIR / "workflows"
    preset["source"] = "custom" if custom else "builtin"
    return preset


def validate(raw: Any, name: str) -> list[str]:
    if not isinstance(raw, dict):
        return ["must be a mapping"]
    problems = [f"{key}: unknown option" for key in raw if key not in KEYS]
    problems += [f"{key}: arbitrary execution is not allowed" for key in raw if key in FORBIDDEN]
    for key in ("id", "description", "strategy"):
        if not isinstance(raw.get(key), str) or not str(raw.get(key)).strip():
            problems.append(f"{key}: is required")
    if raw.get("id") not in (None, name) and isinstance(raw.get("id"), str):
        problems.append(f"id: must match the file name '{name}'")
    if isinstance(raw.get("id"), str) and not NAME_RE.match(raw["id"]):
        problems.append("id: use letters, numbers, '.', '_' or '-'")
    version = raw.get("version")
    if not isinstance(version, int) or isinstance(version, bool) or version < 1:
        problems.append("version: must be a positive whole number")
    if raw.get("strategy") not in STRATEGIES:
        problems.append("strategy: must be odd, sdd or factory")
    for key in ("request_types", "stages", "artifacts", "gates", "approvals"):
        if not isinstance(raw.get(key), list) or not raw.get(key) or not all(
                isinstance(item, str) and item.strip() for item in raw.get(key) or []):
            problems.append(f"{key}: must be a non-empty list of text")
    types = raw.get("request_types") if isinstance(raw.get("request_types"), list) else []
    problems += [f"request_types: unknown type '{item}'" for item in types if item not in REQUEST_TYPES]
    stages = raw.get("stages") if isinstance(raw.get("stages"), list) else []
    problems += [f"stages: unknown stage '{stage}'" for stage in stages if stage not in STAGES]
    if len(stages) != len(set(stages)):
        problems.append("stages: a stage is repeated")
    if stages and stages[-1] != "deliver":
        problems.append("stages: the last stage must be deliver")
    artifacts = raw.get("artifacts") if isinstance(raw.get("artifacts"), list) else []
    for item in artifacts:
        problem = relative_problem(item) if isinstance(item, str) else "must be text"
        if problem or (isinstance(item, str) and ("/" in item or "\\" in item)):
            problems.append(f"artifacts: '{item}' must be a file name inside the feature")
    gates = raw.get("gates") if isinstance(raw.get("gates"), list) else []
    problems += [f"gates: unknown gate '{gate}'" for gate in gates if gate not in GATES]
    problems += [f"gates: cannot remove required gate '{gate}'" for gate in GATES if gate not in gates]
    return problems


def choose(strategy: str, requested: Optional[str], configured: Optional[str],
           request_type: str, root: Path) -> dict[str, Any]:
    name = requested or configured or DEFAULT[strategy]
    preset = load(name, root)
    if preset["strategy"] != strategy:
        raise SindriError(
            f"Workflow '{name}' is a {preset['strategy'].upper()} preset, but the strategy is "
            f"{strategy.upper()}.",
            "Choose a preset of the selected strategy.")
    accept(preset, request_type)
    return preset


def accept(preset: dict[str, Any], request_type: str) -> None:
    if request_type not in preset["request_types"]:
        raise SindriError(
            f"Workflow '{preset['id']}' does not accept request type '{request_type}'.",
            "Choose another preset, or add that type to request_types.")
