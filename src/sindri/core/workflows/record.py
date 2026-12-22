"""Canonical workflow record. One JSON file per request; approval is a hash of its scope."""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Optional

from sindri.config.loader import Config
from sindri.core.paths import STATE_DIR, atomic_write
from sindri.core.routing.assessment import fingerprint
from sindri.errors import SindriError

FOLDER = f"{STATE_DIR}/workflows"
MARKER = f"{STATE_DIR}/current-workflow"
ID_RE = re.compile(r"^WF-\d{3,}$")
SCHEMA_VERSION = 1
ODD_STAGES = ("assess", "approve", "implement", "validate", "review", "deliver")


def directory(config: Config) -> Path:
    return config.root / FOLDER


def path_of(config: Config, workflow_id: str) -> Path:
    return directory(config) / workflow_id / "change.json"


def list_ids(config: Config) -> list[str]:
    folder = directory(config)
    if not folder.is_dir():
        return []
    return sorted(p.name for p in folder.iterdir() if p.is_dir() and ID_RE.match(p.name))


def next_id(config: Config) -> str:
    numbers = [int(item.split("-")[1]) for item in list_ids(config)]
    return f"WF-{max(numbers, default=0) + 1:03d}"


def load(config: Config, workflow_id: str) -> dict[str, Any]:
    path = path_of(config, workflow_id)
    if not path.is_file():
        raise SindriError(f"Workflow {workflow_id} does not exist.",
                          "Run `sindri workflow list` to see the available ones.")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise SindriError(f"{workflow_id} is not valid JSON: line {exc.lineno}, {exc.msg}.") from exc
    if not isinstance(data, dict) or data.get("id") != workflow_id:
        raise SindriError(f"{workflow_id} is corrupt.", "Restore it from git.")
    return data


def save(config: Config, data: dict[str, Any]) -> None:
    atomic_write(path_of(config, data["id"]), json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def select(config: Config, workflow_id: str) -> None:
    atomic_write(config.root / MARKER, workflow_id + "\n")


def selected(config: Config) -> Optional[str]:
    marker = config.root / MARKER
    if not marker.is_file():
        return None
    workflow_id = marker.read_text(encoding="utf-8").strip()
    return workflow_id if ID_RE.match(workflow_id) and path_of(config, workflow_id).is_file() else None


def current(config: Config, explicit: Optional[str] = None) -> dict[str, Any]:
    workflow_id = explicit or selected(config)
    if not workflow_id:
        raise SindriError("There is no active workflow.",
                          "Start one with `sindri start \"...\"` or resume with `sindri workflow resume`.")
    if not ID_RE.match(workflow_id):
        raise SindriError(f"'{workflow_id}' is not a workflow id.", "Use an id such as WF-001.")
    return load(config, workflow_id)


def scope_digest(data: dict[str, Any]) -> str:
    """What a person approves. Progress and evidence do not change it."""
    return fingerprint({
        "strategy": data["strategy"],
        "objective": data["objective"],
        "acceptance": data["acceptance"],
        "paths": data["paths"],
        "modules": data["modules"],
        "input_hash": data["decision"]["input_hash"],
        "decision_hash": data["decision"]["decision_hash"],
        "tests_waived": data.get("tests_waived"),
        "preset": (data.get("preset") or {}).get("hash"),
    })


def is_approved(data: dict[str, Any]) -> bool:
    approval = data.get("approval")
    return isinstance(approval, dict) and approval.get("digest") == scope_digest(data)


def require_odd(data: dict[str, Any]) -> None:
    if data["strategy"] != "odd":
        raise SindriError(f"{data['id']} uses {data['strategy'].upper()}, not ODD.",
                          "Continue with the existing SDD commands, or escalate if it was ODD.")
    if data["state"] in ("paused", "escalated"):
        raise SindriError(f"{data['id']} is {data['state']}.",
                          "Approve the escalation to SDD, or inspect it with `sindri workflow show`.")
