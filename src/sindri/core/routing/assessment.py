"""Structured description of a request. Whatever is not stated is explicitly unknown."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from pathlib import PurePosixPath
from typing import Any, Callable, Optional

from sindri.config.schema import NAME_RE, validate
from sindri.core.paths import relative_problem
from sindri.errors import AssessmentError

SCHEMA_VERSION = 1
MAX_BYTES = 256 * 1024
UNKNOWN = "unknown"
TYPES = ("bugfix", "feature", "refactor", "docs", "test", "dependency", "chore", "migration",
         "greenfield", UNKNOWN)
LEVELS = ("low", "medium", "high", UNKNOWN)
SCOPES = ("local", "module", "cross_module", "system", UNKNOWN)
ANSWERS = ("yes", "no", UNKNOWN)
RISKS = ("authentication", "authorization", "secrets", "payments", "critical_data", "migrations",
         "public_contract", "infrastructure")
REPOSITORY_SOURCES = ("code", "tests", "docs", "history")
SOURCES = (*REPOSITORY_SOURCES, "user")


@dataclass(frozen=True)
class Evidence:
    source: str
    detail: str


@dataclass(frozen=True)
class Assessment:
    request: str
    type: str
    complexity: str
    scope: str
    ambiguity: str
    paths: tuple[str, ...]
    modules: tuple[str, ...]
    risks: dict[str, str]
    evidence: tuple[Evidence, ...]

    @property
    def digest(self) -> str:
        return fingerprint({"schema_version": SCHEMA_VERSION, **asdict(self)})


def fingerprint(data: Any) -> str:
    text = json.dumps(data, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(text.encode("ascii")).hexdigest()


def _version(value: Any) -> Optional[str]:
    ok = value == SCHEMA_VERSION and isinstance(value, int) and not isinstance(value, bool)
    return None if ok else f"must be {SCHEMA_VERSION}, got {value!r}"


def _text(value: Any) -> Optional[str]:
    return None if isinstance(value, str) and value.strip() else "must be text and not be empty"


def _choice(options: tuple[str, ...]) -> Callable[[Any], Optional[str]]:
    def check(value: Any) -> Optional[str]:
        ok = isinstance(value, str) and value in options
        return None if ok else f"must be one of {', '.join(options)}, got {value!r}"
    return check


def _each(check: Callable[[Any], Optional[str]]) -> Callable[[Any], Optional[str]]:
    def check_all(value: Any) -> Optional[str]:
        if not isinstance(value, list):
            return "must be a list"
        return next((p for p in map(check, value) if p), None)
    return check_all


def _path(value: Any) -> Optional[str]:
    return relative_problem(value) if isinstance(value, str) else "must be a list of paths"


def _module(value: Any) -> Optional[str]:
    ok = isinstance(value, str) and NAME_RE.match(value)
    return None if ok else f"invalid module name {value!r}"


def _evidence(value: Any) -> Optional[str]:
    if not isinstance(value, dict) or not {"source", "detail"} <= set(value):
        return "each entry needs a source and a detail"
    return next(iter(validate(value, {"source": _choice(SOURCES), "detail": _text})), None)


SHAPE: dict[str, Any] = {
    "schema_version": _version, "request": _text, "type": _choice(TYPES),
    "complexity": _choice(LEVELS), "scope": _choice(SCOPES), "ambiguity": _choice(LEVELS),
    "paths": _each(_path), "modules": _each(_module),
    "risks": {name: _choice(ANSWERS) for name in RISKS}, "evidence": _each(_evidence),
}


def from_text(request: str) -> Assessment:
    """A sentence alone is not evidence, so everything else stays unknown."""
    return from_data({"schema_version": SCHEMA_VERSION, "request": request})


def parse(text: str) -> Assessment:
    if len(text.encode("utf-8", "replace")) > MAX_BYTES:
        raise AssessmentError([f"is larger than {MAX_BYTES // 1024} KB"])
    try:
        data = json.loads(text, object_pairs_hook=_unique)
    except json.JSONDecodeError as exc:
        raise AssessmentError([f"is not valid JSON: line {exc.lineno}, {exc.msg}"]) from exc
    except (ValueError, RecursionError) as exc:
        reason = "is nested too deeply" if isinstance(exc, RecursionError) else str(exc)
        raise AssessmentError([reason]) from exc
    return from_data(data)


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """Reject repeated keys: the last one would silently win and could hide a risk."""
    result = dict(pairs)
    if len(result) != len(pairs):
        names = [k for k, _ in pairs]
        raise ValueError(f"{next(k for k in names if names.count(k) > 1)}: the key is repeated")
    return result


def from_data(data: Any) -> Assessment:
    problems = validate(data, SHAPE)
    if isinstance(data, dict):
        problems += [f"{k}: is required" for k in ("schema_version", "request") if k not in data]
    if problems:
        raise AssessmentError(problems)
    risks = data.get("risks", {})
    evidence = {(e["source"], " ".join(e["detail"].split())) for e in data.get("evidence", [])}
    return Assessment(
        request=" ".join(data["request"].split()),
        type=data.get("type", UNKNOWN), complexity=data.get("complexity", UNKNOWN),
        scope=data.get("scope", UNKNOWN), ambiguity=data.get("ambiguity", UNKNOWN),
        paths=tuple(sorted({_normalize(p) for p in data.get("paths", [])})),
        modules=tuple(sorted(set(data.get("modules", [])))),
        risks={name: risks.get(name, UNKNOWN) for name in RISKS},
        evidence=tuple(Evidence(*e) for e in sorted(evidence)))


def _normalize(path: str) -> str:
    return PurePosixPath(path.strip().replace("\\", "/")).as_posix()
