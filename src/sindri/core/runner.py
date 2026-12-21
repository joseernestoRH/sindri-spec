"""Run commands declared in sindri.yaml. No shell, no commands from any other source."""
from __future__ import annotations

import shlex
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from sindri.config.loader import Config
from sindri.core.paths import safe_join
from sindri.errors import SindriError

QUALITY_ORDER = ("build", "lint", "typecheck", "test")


@dataclass
class Step:
    name: str
    module: Optional[str]
    command: str
    cwd: Path

    @property
    def label(self) -> str:
        return f"{self.module}:{self.name}" if self.module else self.name


@dataclass
class Result:
    step: Step
    code: int
    seconds: float


def _lines(command: Any) -> list[str]:
    return command if isinstance(command, list) else [command]


def plan(config: Config, name: str, module: Optional[str] = None) -> list[Step]:
    """Steps for ``name`` in one module, or in the root and every module that defines it."""
    scopes: list[tuple[Optional[str], str, dict[str, Any]]] = []
    if module is None:
        scopes.append((None, ".", config.data))
        scopes += [(m.name, m.path, m.data) for m in config.modules]
    else:
        chosen = config.module(module)
        scopes.append((chosen.name, chosen.path, chosen.data))
    return [Step(name, scope, line, safe_join(config.root, path))
            for scope, path, data in scopes if name in data["commands"]
            for line in _lines(data["commands"][name])]


def argv(step: Step) -> list[str]:
    parts = shlex.split(step.command)
    # A leading ./ always means "relative to the module", on every platform.
    if parts[0].startswith(("./", ".\\")):
        parts[0] = str(safe_join(step.cwd, parts[0]))
    return parts


def run(step: Step) -> Result:
    started = time.monotonic()
    try:
        code = subprocess.run(argv(step), cwd=step.cwd, check=False).returncode
    except FileNotFoundError as exc:
        raise SindriError(f"{step.label}: '{shlex.split(step.command)[0]}' was not found.",
                          "Install it or change the command in sindri.yaml.") from exc
    except OSError as exc:
        raise SindriError(f"{step.label}: could not start: {exc.strerror}.") from exc
    return Result(step, code, time.monotonic() - started)
