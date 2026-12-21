"""Project root lookup and safe path handling."""
from __future__ import annotations

import os
import tempfile
from pathlib import Path
from typing import Optional

from sindri.errors import SindriError

CONFIG_NAME = "sindri.yaml"
STATE_DIR = ".sindri"


def find_root(start: Optional[Path] = None) -> Path:
    """Walk up from ``start`` until a directory containing sindri.yaml is found."""
    current = (start or Path.cwd()).resolve()
    for candidate in (current, *current.parents):
        if (candidate / CONFIG_NAME).is_file():
            return candidate
    raise SindriError(
        f"No {CONFIG_NAME} found in {current} or any parent directory.",
        "Run `sindri init` in the root of your project.",
    )


def relative_problem(value: str) -> Optional[str]:
    """Explain why ``value`` is not a safe project-relative path, or return None."""
    if not value.strip():
        return "must not be empty"
    normalized = value.replace("\\", "/")
    if normalized.startswith(("/", "~")) or (len(value) > 1 and value[1] == ":"):
        return f"must be relative to the project, got '{value}'"
    if ".." in normalized.split("/"):
        return f"must not contain '..', got '{value}'"
    if "\0" in value or "\n" in value:
        return "contains control characters"
    return None


def safe_join(root: Path, relative: str) -> Path:
    """Join and guarantee the result stays inside ``root``, symlinks included."""
    problem = relative_problem(relative)
    if problem:
        raise SindriError(f"Unsafe path: {problem}.")
    base = root.resolve()
    target = (base / relative).resolve()
    if target != base and base not in target.parents:
        raise SindriError(f"Unsafe path: '{relative}' leaves the project through a symlink.")
    return base / relative


def atomic_write(path: Path, text: str) -> None:
    """Write through a temporary file so an interruption never truncates ``path``."""
    path.parent.mkdir(parents=True, exist_ok=True)
    mode = path.stat().st_mode & 0o777 if path.exists() else 0o644
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".sindri-", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.chmod(tmp, mode)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise
