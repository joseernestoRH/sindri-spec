"""Artifact templates. A project overrides one by adding .sindri/templates/<name>."""
from __future__ import annotations

import datetime as dt
from pathlib import Path

from sindri.core.paths import STATE_DIR, atomic_write
from sindri.errors import SindriError

BUILTIN_DIR = Path(__file__).resolve().parent.parent / "templates"
FEATURE_ARTIFACTS = {
    "plan": "plan.md", "tasks": "tasks.md", "checklist": "checklist.md",
    "review": "review.md", "delivery": "delivery.md", "milestone": "milestone.md",
}


def render(root: Path, name: str, values: dict[str, str]) -> str:
    """Fill ``{{key}}`` markers. Plain replacement: template content is never executed."""
    custom = root / STATE_DIR / "templates" / name
    path = custom if custom.is_file() else BUILTIN_DIR / name
    if not path.is_file():
        raise SindriError(f"Template '{name}' not found.")
    text = path.read_text(encoding="utf-8")
    for key, value in {"date": dt.date.today().isoformat(), **values}.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def create(root: Path, target: Path, name: str, values: dict[str, str]) -> bool:
    """Write the artifact unless it exists. Returns whether it was created."""
    if target.exists():
        return False
    atomic_write(target, render(root, name, values))
    return True
