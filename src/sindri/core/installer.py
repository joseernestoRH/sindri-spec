"""Idempotent file installation tracked by a manifest of content hashes.

A file is only replaced or removed when its content is exactly what Sindri wrote. Anything
the user created or edited is reported as a conflict and left alone.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from sindri import __version__
from sindri.core.paths import STATE_DIR, atomic_write, safe_join
from sindri.errors import SindriError

MANIFEST = f"{STATE_DIR}/manifest.json"


@dataclass
class Changes:
    created: list[str] = field(default_factory=list)
    updated: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    backups: list[str] = field(default_factory=list)


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _hash_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_manifest(root: Path) -> dict[str, Any]:
    path = root / MANIFEST
    if not path.is_file():
        return {"version": None, "files": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        files = data["files"]
        if not all(isinstance(k, str) and isinstance(v, str) for k, v in files.items()):
            raise ValueError
    except (ValueError, KeyError, TypeError, AttributeError) as exc:
        raise SindriError(f"{MANIFEST} is corrupt.",
                          "Restore it from git, or delete it and run `sindri update`.") from exc
    return data


def sync(root: Path, desired: dict[str, str], force: bool = False, dry_run: bool = False) -> Changes:
    """Bring managed files to ``desired`` (path -> content) and retire the stale ones."""
    known = dict(read_manifest(root)["files"])
    changes = Changes()
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    for name, content in sorted(desired.items()):
        path = safe_join(root, name)
        if not path.exists():
            changes.created.append(name)
        elif path.is_dir():
            changes.conflicts.append(name)
            continue
        elif _hash_file(path) == _hash(content):
            changes.unchanged.append(name)
            known[name] = _hash(content)
            continue
        elif known.get(name) == _hash_file(path):
            changes.updated.append(name)
        elif force:
            backup = f"{STATE_DIR}/backups/{stamp}/{name}"
            changes.backups.append(backup)
            changes.updated.append(name)
            if not dry_run:
                target = safe_join(root, backup)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(path.read_bytes())
        else:
            changes.conflicts.append(name)
            continue
        if not dry_run:
            atomic_write(path, content)
        known[name] = _hash(content)
    for name in sorted(set(known) - set(desired)):
        _retire(root, name, known, changes, dry_run)
    if not dry_run:
        _write_manifest(root, known)
    return changes


def uninstall(root: Path, dry_run: bool = False) -> Changes:
    """Remove every managed file that the user did not edit, then the manifest."""
    known = dict(read_manifest(root)["files"])
    changes = Changes()
    for name in sorted(known):
        _retire(root, name, known, changes, dry_run)
    if not dry_run:
        (root / MANIFEST).unlink(missing_ok=True)
        _prune(root, root / STATE_DIR)
    return changes


def status(root: Path, desired: dict[str, str]) -> dict[str, list[str]]:
    """Compare the disk with what should be installed. Read only."""
    known = read_manifest(root)["files"]
    result: dict[str, list[str]] = {"ok": [], "missing": [], "outdated": [], "modified": []}
    for name, content in sorted(desired.items()):
        path = safe_join(root, name)
        if not path.is_file():
            result["missing"].append(name)
        elif _hash_file(path) == _hash(content):
            result["ok"].append(name)
        elif known.get(name) == _hash_file(path):
            result["outdated"].append(name)
        else:
            result["modified"].append(name)
    return result


def _retire(root: Path, name: str, known: dict[str, str], changes: Changes, dry_run: bool) -> None:
    path = safe_join(root, name)
    if path.is_file():
        if _hash_file(path) == known[name]:
            changes.removed.append(name)
            if not dry_run:
                path.unlink()
                _prune(root, path.parent)
        else:
            changes.conflicts.append(name)
    known.pop(name)


def _prune(root: Path, folder: Path) -> None:
    """Remove empty directories upwards, never the project root."""
    while folder != root and root in folder.parents and folder.is_dir() and not any(folder.iterdir()):
        folder.rmdir()
        folder = folder.parent


def _write_manifest(root: Path, files: dict[str, str]) -> None:
    data = {"version": __version__, "files": dict(sorted(files.items()))}
    atomic_write(root / MANIFEST, json.dumps(data, indent=2) + "\n")
