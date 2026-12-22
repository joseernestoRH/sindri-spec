"""Registry of AI agent adapters.

An adapter is a function that receives the resolved configuration and returns the files to
install as {relative path: content}. Installing, updating and removing them is shared code.
"""
from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Callable

from sindri.integrations import cursor

if TYPE_CHECKING:
    from sindri.config.loader import Config

PACKAGE = Path(__file__).resolve().parent.parent
INTEGRATIONS: dict[str, Callable[["Config"], dict[str, str]]] = {"cursor": cursor.files}

_GITIGNORE = """# Local state. Everything else in this directory should be committed.
/current
/current-workflow
/backups/
/discovery/*.json
/metrics/
"""


def desired_files(config: "Config") -> dict[str, str]:
    """Every file Sindri manages in the project for this configuration."""
    files = {".sindri/.gitignore": _GITIGNORE}
    for guide in sorted((PACKAGE / "prompts" / "guides").glob("*.md")):
        files[f".sindri/guides/{guide.name}"] = guide.read_text(encoding="utf-8")
    for name, adapter in INTEGRATIONS.items():
        if config.get("integrations")[name]["enabled"]:
            files.update(adapter(config))
    return files
