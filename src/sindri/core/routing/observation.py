"""Minimal facts read from the repository. Only looks at names: never opens or writes files."""
from __future__ import annotations

from dataclasses import dataclass

from sindri.config.loader import Config
from sindri.core.paths import safe_join
from sindri.core.routing.assessment import Assessment
from sindri.errors import AssessmentError, SindriError


@dataclass(frozen=True)
class Observation:
    existing: tuple[str, ...]
    directories: tuple[str, ...]
    locations: dict[str, tuple[str, ...]]  # declared path -> itself and, if it is a link, its target
    modules: tuple[str, ...]               # declared, plus the owners of the paths
    unregistered: tuple[str, ...]          # declared modules that sindri.yaml does not define


def observe(config: Config, assessment: Assessment) -> Observation:
    root = config.root.resolve()
    existing, directories, problems = [], [], []
    locations: dict[str, tuple[str, ...]] = {}
    modules = set(assessment.modules)
    for path in assessment.paths:
        try:
            target = safe_join(root, path)
            real = target.resolve().relative_to(root).as_posix()
            if target.exists():
                existing.append(path)
            if target.is_dir():
                directories.append(path)
        except SindriError as exc:
            problems.append(f"paths: {exc}")
            continue
        except (OSError, RuntimeError, ValueError):  # too long, or a loop of links
            problems.append(f"paths: '{path}' cannot be resolved")
            continue
        locations[path] = tuple(dict.fromkeys((path, real)))
        owners = [config.module_for(location) for location in locations[path]]
        modules |= {m.name for m in owners if m}
    if problems:
        raise AssessmentError(problems)
    registered = {m.name for m in config.modules}
    return Observation(tuple(existing), tuple(directories), locations, tuple(sorted(modules)),
                       tuple(m for m in assessment.modules if m not in registered))
