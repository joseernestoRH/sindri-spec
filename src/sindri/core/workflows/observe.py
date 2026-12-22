"""Files that changed after approval. Names and hashes only; never writes."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

from sindri.config.loader import Config
from sindri.core.routing.policy import SIGNALS

SKIP_DIRS = {".git", "__pycache__", ".pytest_cache", ".ruff_cache", ".venv", "node_modules",
             "dist", "build", ".sindri"}
DEPENDENCY = {"pyproject.toml", "requirements.txt", "setup.py", "setup.cfg", "Pipfile",
              "package.json", "package-lock.json", "pnpm-lock.yaml", "yarn.lock",
              "go.mod", "go.sum", "pom.xml", "build.gradle", "Cargo.toml", "Cargo.lock",
              "Gemfile", "composer.json"}
CONTRACT = ("openapi.yaml", "openapi.yml", "openapi.json", "swagger.yaml", "swagger.yml",
            "swagger.json", ".proto", ".wsdl")


def snapshot(root: Path) -> dict[str, str]:
    found: dict[str, str] = {}
    for folder, dirs, files in os.walk(root, followlinks=False):
        dirs[:] = [name for name in dirs if name not in SKIP_DIRS]
        for name in files:
            path = Path(folder) / name
            if path.is_symlink() or not path.is_file():
                continue
            found[path.relative_to(root).as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def changed(before: dict[str, str], after: dict[str, str]) -> list[str]:
    names = set(before) | set(after)
    return sorted(path for path in names if before.get(path) != after.get(path))


def drift(config: Config, data: dict) -> list[str]:
    """Reasons the approved ODD scope is no longer valid. Empty means it still holds."""
    touched = changed(data.get("baseline") or {}, snapshot(config.root))
    allowed = set(data["paths"])
    problems = []
    extra = [path for path in touched if path not in allowed]
    if extra:
        problems.append("Files outside the approved scope changed: " + ", ".join(extra) + ".")
    for path in touched:
        if _sensitive(path):
            problems.append(f"{path} looks sensitive.")
        if Path(path).name in DEPENDENCY and path not in allowed:
            problems.append(f"{path} changes a dependency that was not approved.")
        if _contract(path) and path not in allowed:
            problems.append(f"{path} changes a public contract that was not approved.")
        owner = config.module_for(path)
        if owner and owner.name not in data["modules"]:
            problems.append(f"{path} belongs to module {owner.name}, which was not in scope.")
    return list(dict.fromkeys(problems))


def _sensitive(path: str) -> bool:
    text = " " + path.lower().replace("/", " ").replace("-", " ").replace("_", " ").replace(".", " ") + " "
    return any(f" {word} " in text for words in SIGNALS.values() for word in words)


def _contract(path: str) -> bool:
    name = Path(path).name.lower()
    return name in CONTRACT or name.endswith((".proto", ".wsdl"))
