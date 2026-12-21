"""Append-only event ledger compiled into CHANGELOG.md. Deterministic, no AI involved."""
from __future__ import annotations

import datetime as dt
import json
import re
from pathlib import Path
from typing import Any, Optional

from sindri.core.paths import STATE_DIR, atomic_write
from sindri.errors import SindriError

CHANGE_TYPES = ("Added", "Changed", "Deprecated", "Removed", "Fixed", "Security")
START = "<!-- sindri:changelog:start -->"
END = "<!-- sindri:changelog:end -->"
_VERSION = re.compile(r"^[0-9A-Za-z][0-9A-Za-z.+-]*$")


def ledger_path(root: Path) -> Path:
    return root / STATE_DIR / "history" / "changelog.jsonl"


def read(root: Path) -> list[dict[str, Any]]:
    path = ledger_path(root)
    if not path.is_file():
        return []
    events = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        if line.strip():
            try:
                events.append(json.loads(line))
            except json.JSONDecodeError as exc:
                raise SindriError(f"{path.name}: line {number} is corrupt.",
                                  "Fix or remove that line; the ledger is never rewritten for you.") from exc
    return events


def add(root: Path, change_type: str, summary: str, feature: Optional[str] = None) -> bool:
    """Record a change. Returns False when the same pending entry already exists."""
    if change_type not in CHANGE_TYPES:
        raise SindriError(f"Unknown change type '{change_type}'.", f"Use one of: {', '.join(CHANGE_TYPES)}.")
    summary = " ".join(summary.split())
    if not summary:
        raise SindriError("The summary is empty.")
    event = {"event": "change", "type": change_type, "summary": summary, "feature": feature}
    pending, _ = _split(read(root))
    if any({k: e.get(k) for k in event} == event for e in pending):
        return False
    _append(root, event)
    return True


def release(root: Path, version: str) -> None:
    if not _VERSION.match(version):
        raise SindriError(f"'{version}' is not a valid version.")
    pending, released = _split(read(root))
    if version in [v for v, _, _ in released]:
        raise SindriError(f"Version {version} was already released.")
    if not pending:
        raise SindriError("There are no unreleased changes.")
    _append(root, {"event": "release", "version": version, "date": dt.date.today().isoformat()})


def render(events: list[dict[str, Any]]) -> str:
    pending, released = _split(events)
    lines = ["## [Unreleased]", "", *_section(pending)]
    for version, date, changes in released:
        lines += [f"## [{version}] - {date}", "", *_section(changes)]
    return "\n".join(lines).rstrip() + "\n"


def compile_file(root: Path) -> Path:
    """Write CHANGELOG.md. Text outside the markers belongs to the user and is kept."""
    path = root / "CHANGELOG.md"
    block = f"{START}\n{render(read(root))}{END}"
    if not path.exists():
        atomic_write(path, f"# Changelog\n\n{block}\n")
        return path
    text = path.read_text(encoding="utf-8")
    if text.count(START) == 1 and text.count(END) == 1 and text.index(START) < text.index(END):
        before, rest = text.split(START)
        atomic_write(path, before + block + rest.split(END)[1])
        return path
    raise SindriError("CHANGELOG.md exists and has no Sindri section, so it was left untouched.",
                      f"Add these two lines where the generated section should go:\n{START}\n{END}")


def _append(root: Path, event: dict[str, Any]) -> None:
    path = ledger_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    stamp = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with path.open("a", encoding="utf-8", newline="\n") as handle:
        handle.write(json.dumps({"ts": stamp, **event}, ensure_ascii=False) + "\n")


def _split(events: list[dict[str, Any]]):
    released, current = [], []
    for event in events:
        if event.get("event") == "release":
            released.insert(0, (event["version"], event["date"], current))
            current = []
        else:
            current.append(event)
    return current, released


def _section(changes: list[dict[str, Any]]) -> list[str]:
    lines = []
    for kind in CHANGE_TYPES:
        entries = [c for c in changes if c.get("type") == kind]
        if entries:
            lines += [f"### {kind}", ""]
            lines += [f"- {c['summary']}" + (f" ({c['feature']})" if c.get("feature") else "")
                      for c in entries]
            lines.append("")
    return lines
