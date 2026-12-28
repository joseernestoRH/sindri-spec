"""Frozen approval contract. Legacy approvals without a contract stay valid."""
from __future__ import annotations

import hashlib
import json
import re
from typing import Any, Optional

from sindri.core import workunits
from sindri.core.features import Feature
from sindri.core.paths import atomic_write

_REQ = re.compile(r"(?m)^\s*[-*]\s+\*\*((?:FR|NFR)-\d{3,})\*\*:(.*)$")
_SCENARIO = re.compile(r"\*\*Given\*\*.*?\*\*When\*\*.*?\*\*Then\*\*.*", re.IGNORECASE)
_CRITERION = re.compile(r"(?m)^\s*[-*]\s+\*\*(SC-\d{3,})\*\*:(.*)$")
_STATUS = re.compile(r"(?m)^(\*\*Status\*\*:\s*)([A-Z_]+)\s*$")


def scenarios(spec: str) -> list[str]:
    return [" ".join(match.group(0).split()) for match in _SCENARIO.finditer(spec)]


def contract(feature: Feature, data: dict[str, Any]) -> dict[str, Any]:
    spec = feature.path("spec.md").read_text(encoding="utf-8") if feature.path("spec.md").is_file() else ""
    files = sorted({entry["path"] for unit in data["work_units"] for entry in unit.get("files", [])})
    body = {
        "requirements": [{"id": req, "text": " ".join(text.split())} for req, text in _REQ.findall(spec)],
        "scenarios": scenarios(spec),
        "criteria": [{"id": item, "text": " ".join(text.split())} for item, text in _CRITERION.findall(spec)],
        "files": files,
        "units": workunits.digest(data),
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return {"digest": digest, "scenarios": body["scenarios"], "requirements": [item["id"] for item in body["requirements"]]}


def freeze(feature: Feature, data: dict[str, Any]) -> dict[str, Any]:
    frozen = contract(feature, data)
    return {"contract": frozen["digest"], "scenarios": frozen["scenarios"],
            "requirements": frozen["requirements"]}


def drift(feature: Feature, data: dict[str, Any]) -> Optional[str]:
    approval = data.get("approval")
    if not isinstance(approval, dict) or "contract" not in approval:
        return None
    current = contract(feature, data)
    if current["digest"] != approval.get("contract"):
        return "The approved requirements, scenarios or file boundaries changed."
    return None


def invalidate(feature: Feature, reason: str) -> None:
    """Mark validation and review stale. Keep the previous text."""
    _replace_status(feature, "validation.md", "PASSED", "STALE")
    _replace_status(feature, "review.md", "APPROVED", "STALE")
    path = feature.path("acceptance.json")
    atomic_write(path, json.dumps({"stale": True, "reason": reason}, indent=2) + "\n")


def acceptance_stale(feature: Feature) -> Optional[str]:
    path = feature.path("acceptance.json")
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        return "acceptance.json is unreadable."
    if isinstance(data, dict) and data.get("stale"):
        return str(data.get("reason") or "Review and delivery are stale.")
    return None


def clear_stale(feature: Feature) -> None:
    path = feature.path("acceptance.json")
    if path.is_file():
        atomic_write(path, json.dumps({"stale": False}, indent=2) + "\n")


def _replace_status(feature: Feature, name: str, old: str, new: str) -> None:
    path = feature.path(name)
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    updated, count = _STATUS.subn(lambda match: match.group(1) + (new if match.group(2) == old else match.group(2)),
                                  text, count=1)
    if count and updated != text:
        atomic_write(path, updated)
