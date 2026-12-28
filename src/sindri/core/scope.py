"""Frozen approval contract. Legacy approvals without a contract stay valid."""
from __future__ import annotations

import hashlib
import json
import os
import re
from typing import Any, Optional

from sindri.core import git, workunits
from sindri.core.features import Feature
from sindri.core.paths import atomic_write, find_root

CONTRACT_VERSION = 2
_REQ = re.compile(r"(?m)^\s*[-*]\s+\*\*((?:FR|NFR)-\d{3,})\*\*:(.*)$")
_SCENARIO = re.compile(r"\*\*Given\*\*.*?\*\*When\*\*.*?\*\*Then\*\*.*", re.IGNORECASE)
_SCENARIO_V2 = re.compile(
    r"\*\*Given\*\*[\s\S]*?\*\*When\*\*[\s\S]*?\*\*Then\*\*[^\n]*(?:\n[ \t]+\S[^\n]*)*",
    re.IGNORECASE)
_CRITERION = re.compile(r"(?m)^\s*[-*]\s+\*\*(SC-\d{3,})\*\*:(.*)$")
_STATUS = re.compile(r"(?m)^(\*\*Status\*\*:\s*)([A-Z_]+)\s*$")
_STATUS_LINE = re.compile(r"(?m)^\*\*Status\*\*:.*$")


def scenarios(spec: str) -> list[str]:
    return [" ".join(match.group(0).split()) for match in _SCENARIO_V2.finditer(spec)]


def _scenarios_v1(spec: str) -> list[str]:
    return [" ".join(match.group(0).split()) for match in _SCENARIO.finditer(spec)]


def contract(feature: Feature, data: dict[str, Any]) -> dict[str, Any]:
    return _contract_v2(feature, data)


def freeze(feature: Feature, data: dict[str, Any]) -> dict[str, Any]:
    frozen = _contract_v2(feature, data)
    approval = {"contract": frozen["digest"], "contract_version": CONTRACT_VERSION,
                "scenarios": frozen["scenarios"], "requirements": frozen["requirements"]}
    branch = git.current_branch(find_root(feature.dir))
    if branch:
        approval["branch"] = branch
    return approval


def drift(feature: Feature, data: dict[str, Any]) -> Optional[str]:
    approval = data.get("approval")
    if not isinstance(approval, dict) or "contract" not in approval:
        return None
    if approval.get("contract_version") == CONTRACT_VERSION:
        current = _contract_v2(feature, data)
    else:
        current = _contract_v1(feature, data)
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


def _contract_v1(feature: Feature, data: dict[str, Any]) -> dict[str, Any]:
    spec = feature.path("spec.md").read_text(encoding="utf-8") if feature.path("spec.md").is_file() else ""
    files = sorted({entry["path"] for unit in data["work_units"] for entry in unit.get("files", [])})
    body = {
        "requirements": [{"id": req, "text": " ".join(text.split())} for req, text in _REQ.findall(spec)],
        "scenarios": _scenarios_v1(spec),
        "criteria": [{"id": item, "text": " ".join(text.split())} for item, text in _CRITERION.findall(spec)],
        "files": files,
        "units": workunits.digest(data),
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return {"digest": digest, "scenarios": body["scenarios"],
            "requirements": [item["id"] for item in body["requirements"]]}


def _contract_v2(feature: Feature, data: dict[str, Any]) -> dict[str, Any]:
    spec = _read(feature, "spec.md")
    files = sorted({entry["path"] for unit in data["work_units"] for entry in unit.get("files", [])})
    body = {
        "version": CONTRACT_VERSION,
        "spec": _substantive(spec),
        "plan": _substantive(_read(feature, "plan.md")),
        "contracts": _contracts(feature),
        "policy": _policy(feature),
        "files": files,
        "units": workunits.digest(data),
        "scenarios": scenarios(spec),
        "requirements": _requirement_ids(spec),
    }
    digest = hashlib.sha256(json.dumps(body, sort_keys=True).encode()).hexdigest()
    return {"digest": digest, "scenarios": body["scenarios"], "requirements": body["requirements"]}


def _requirement_ids(spec: str) -> list[str]:
    return [req for req, _ in _REQ.findall(spec)]


def _substantive(text: str) -> str:
    text = re.sub(r"<!--.*?-->", "", text, flags=re.DOTALL)
    lines = [_STATUS_LINE.sub("", line).rstrip() for line in text.splitlines()]
    return "\n".join(line for line in lines if line.strip() or line == "").strip()


def _contracts(feature: Feature) -> list[dict[str, str]]:
    folder = feature.path("contracts")
    if not folder.is_dir():
        return []
    found = []
    for path in sorted(folder.rglob("*")):
        if path.is_symlink():
            found.append({"path": path.relative_to(folder).as_posix(),
                          "digest": "symlink:" + os.readlink(path)})
        elif path.is_file():
            found.append({"path": path.relative_to(folder).as_posix(),
                          "digest": hashlib.sha256(path.read_bytes()).hexdigest()})
    return found


def _policy(feature: Feature) -> dict[str, Any]:
    from sindri.config import loader
    try:
        config = loader.load(find_root(feature.dir))
    except Exception:
        return {}
    return {
        "require_tests": config.get("quality.require_tests"),
        "require_code_review": config.get("quality.require_code_review"),
        "require_acceptance_criteria": config.get("quality.require_acceptance_criteria"),
        "max_repair_cycles": config.get("quality.max_repair_cycles"),
        "criteria": list(config.get("quality.criteria") or []),
    }


def _read(feature: Feature, name: str) -> str:
    path = feature.path(name)
    return path.read_text(encoding="utf-8") if path.is_file() else ""


def _replace_status(feature: Feature, name: str, old: str, new: str) -> None:
    path = feature.path(name)
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    updated, count = _STATUS.subn(lambda match: match.group(1) + (new if match.group(2) == old else match.group(2)),
                                  text, count=1)
    if count and updated != text:
        atomic_write(path, updated)
