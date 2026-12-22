"""Bounded context for one request. Mandatory rules are never dropped to fit the budget."""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any, Optional

from sindri.config.loader import Config, Module
from sindri.core import context
from sindri.core.discovery.indexer import EXCLUDE_DIRS
from sindri.core.paths import relative_problem, safe_join
from sindri.core.routing.assessment import fingerprint
from sindri.errors import SindriError

SCHEMA_VERSION = 1
ESTIMATOR = "ceil(utf8_bytes / 4)"
SECRET_NAMES = {".env", "credentials.json", "secrets.json", "id_rsa", "id_ed25519"}
SECRET_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".env")
BINARY_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".ico", ".pdf", ".zip", ".gz",
                   ".woff", ".woff2", ".ttf", ".exe", ".dll", ".so", ".dylib", ".class",
                   ".pyc", ".o", ".a", ".bin", ".wasm"}
CONTRACT_NAMES = {"openapi.yaml", "openapi.yml", "openapi.json", "swagger.yaml", "swagger.json"}
TEST_PREFIXES = ("test_",)
TEST_SUFFIXES = ("_test.py", ".test.ts", ".test.js", "Test.java", "Tests.cs", "_test.go")


def estimate_tokens(text: str) -> int:
    """Documented estimator. It is not a tokenizer and not a measurement of model usage."""
    size = len(text.encode("utf-8"))
    return (size + 3) // 4


def limits(config: Config, overrides: dict[str, Optional[int]]) -> dict[str, int]:
    base = config.get("context")
    chosen = {}
    for key in ("max_tokens", "max_bytes", "max_files", "snippet_lines"):
        value = overrides.get(key)
        chosen[key] = base[key] if value is None else value
        if not isinstance(chosen[key], int) or isinstance(chosen[key], bool) or chosen[key] < 1:
            raise SindriError(f"context.{key} must be a positive whole number.")
    return chosen


def build(config: Config, paths: list[str], module: Optional[str] = None,
          overrides: Optional[dict[str, Optional[int]]] = None) -> dict[str, Any]:
    """Return a deterministic bundle. Raises when the mandatory rules do not fit."""
    budget = limits(config, overrides or {})
    chosen_module = _module(config, module, paths)
    mandatory = context.full(config, chosen_module)
    mandatory_tokens = estimate_tokens(mandatory)
    mandatory_bytes = len(mandatory.encode("utf-8"))
    if (mandatory_tokens > budget["max_tokens"] or mandatory_bytes > budget["max_bytes"]):
        raise SindriError(
            "The mandatory rules and controls do not fit in the context budget.",
            "Narrow the scope, or raise context.max_tokens and context.max_bytes. "
            "No control was omitted.")

    included = [{"path": None, "kind": "mandatory", "reason": "rules, constitution and gates",
                 "bytes": mandatory_bytes, "estimated_tokens": mandatory_tokens,
                 "sha256": _hash(mandatory), "truncated": False, "text": mandatory}]
    omitted: list[dict[str, str]] = []
    used_tokens, used_bytes, used_files = mandatory_tokens, mandatory_bytes, 0
    seen: set[str] = set()

    for path, kind, reason in _candidates(config, paths, chosen_module):
        if path in seen:
            continue
        seen.add(path)
        problem = _excluded(config, path)
        if problem:
            omitted.append({"path": path, "reason": problem})
            continue
        if used_files >= budget["max_files"]:
            omitted.append({"path": path, "reason": "file budget"})
            continue
        text, truncated, digest = _snippet(config.root, path, budget["snippet_lines"])
        tokens, size = estimate_tokens(text), len(text.encode("utf-8"))
        if used_tokens + tokens > budget["max_tokens"] or used_bytes + size > budget["max_bytes"]:
            omitted.append({"path": path, "reason": "budget"})
            continue
        included.append({"path": path, "kind": kind, "reason": reason, "bytes": size,
                         "estimated_tokens": tokens, "sha256": digest, "truncated": truncated,
                         "text": text})
        used_tokens += tokens
        used_bytes += size
        used_files += 1

    body = {
        "schema_version": SCHEMA_VERSION,
        "estimator": ESTIMATOR,
        "budget": budget,
        "module": chosen_module.name if chosen_module else None,
        "included": [_public(item) for item in included],
        "omitted": omitted,
        "bytes": used_bytes,
        "estimated_tokens": used_tokens,
        "actual_tokens": None,
        "actual_tokens_status": "unknown",
        "mandatory_kept": True,
    }
    body["bundle_hash"] = fingerprint({k: body[k] for k in body if k != "bundle_hash"})
    body["text"] = "\n".join(item["text"] for item in included)
    return body


def render(bundle: dict[str, Any]) -> str:
    lines = [f"Estimated tokens: {bundle['estimated_tokens']} ({bundle['estimator']})",
             "Actual tokens: unknown",
             f"Bytes: {bundle['bytes']}",
             f"Files: {sum(1 for item in bundle['included'] if item['path'])}",
             f"Bundle: {bundle['bundle_hash']}",
             "", "Included:"]
    for item in bundle["included"]:
        name = item["path"] or "mandatory rules"
        lines.append(f"  - {name} [{item['kind']}] {item['estimated_tokens']} estimated tokens")
    lines += ["", "Omitted:"]
    lines += [f"  - {item['path']}: {item['reason']}" for item in bundle["omitted"]] or ["  - none"]
    lines += ["", bundle["text"].rstrip(), ""]
    return "\n".join(lines)


def _public(item: dict[str, Any]) -> dict[str, Any]:
    return {k: item[k] for k in ("path", "kind", "reason", "bytes", "estimated_tokens",
                                 "sha256", "truncated")}


def _module(config: Config, name: Optional[str], paths: list[str]) -> Optional[Module]:
    if name:
        return config.module(name)
    owners = [config.module_for(path) for path in paths]
    found = [owner for owner in owners if owner]
    return found[0] if len({owner.name for owner in found}) == 1 else None


def _candidates(config: Config, paths: list[str], module: Optional[Module]) -> list[tuple[str, str, str]]:
    found: list[tuple[str, str, str]] = []
    for path in paths:
        problem = relative_problem(path)
        if problem:
            raise SindriError(f"Unsafe path: {problem}.")
        found.append((path.replace("\\", "/"), "source", "named in the request"))
    for path in list(paths):
        found += [(test, "test", f"related to {path}") for test in _related_tests(config, path)]
    found += [(item, "contract", "contract near the scoped files")
              for item in _contracts(config, paths, module)]
    if module:
        found.append((f"{module.path}".rstrip("/") + "/", "module", "module folder"))
    # The folder marker is not a file. Drop it; the module rules are already mandatory.
    return [(path, kind, reason) for path, kind, reason in found if not path.endswith("/")]


def _related_tests(config: Config, path: str) -> list[str]:
    stem = Path(path).stem
    roots = config.get("paths.tests")
    roots = roots if isinstance(roots, list) else [roots]
    names = {f"test_{stem}.py", f"{stem}_test.py", f"{stem}.test.ts", f"{stem}.test.js",
             f"{stem}Test.java", f"{stem}Tests.cs", f"{stem}_test.go"}
    found = []
    for root in roots:
        folder = config.root / root
        if not folder.is_dir():
            continue
        for dirpath, dirs, files in os.walk(folder, followlinks=False):
            dirs[:] = [name for name in dirs if name not in EXCLUDE_DIRS]
            for name in files:
                if name in names or (name.startswith(TEST_PREFIXES) and stem in name):
                    found.append(Path(dirpath, name).relative_to(config.root).as_posix())
    return sorted(set(found))


def _contracts(config: Config, paths: list[str], module: Optional[Module]) -> list[str]:
    roots = [config.root]
    if module:
        roots = [config.root / module.path]
    parents = {str(Path(path).parent) for path in paths}
    found = []
    for root in roots:
        if not root.is_dir():
            continue
        for dirpath, dirs, files in os.walk(root, followlinks=False):
            dirs[:] = [name for name in dirs if name not in EXCLUDE_DIRS and name != ".sindri"]
            relative_dir = Path(dirpath).relative_to(config.root).as_posix()
            if parents and relative_dir not in parents and not any(
                    relative_dir.startswith(parent.rstrip("/") + "/") or parent == "."
                    for parent in parents):
                if "contract" not in relative_dir and Path(dirpath).name not in ("contracts", "api"):
                    continue
            for name in files:
                if name.lower() in CONTRACT_NAMES or name.endswith((".proto", ".wsdl")):
                    found.append(Path(dirpath, name).relative_to(config.root).as_posix())
    return sorted(set(found))


def _excluded(config: Config, path: str) -> Optional[str]:
    name = Path(path).name
    if name in SECRET_NAMES or name.startswith(".env.") or name.endswith(SECRET_SUFFIXES):
        return "secret"
    if Path(path).suffix.lower() in BINARY_SUFFIXES:
        return "binary"
    if any(part in EXCLUDE_DIRS or part in {".git", ".sindri"} for part in Path(path).parts):
        return "ignored"
    raw = config.root / path
    if raw.is_symlink():
        return "symlink"
    try:
        target = safe_join(config.root, path)
    except SindriError:
        return "outside"
    if not target.is_file():
        return "missing"
    try:
        raw = target.read_bytes()
    except OSError:
        return "unreadable"
    if b"\0" in raw:
        return "binary"
    try:
        raw.decode("utf-8")
    except UnicodeDecodeError:
        return "binary"
    return None


def _snippet(root: Path, path: str, lines: int) -> tuple[str, bool, str]:
    text = (root / path).read_text(encoding="utf-8")
    digest = _hash(text)
    parts = text.splitlines()
    truncated = len(parts) > lines
    body = "\n".join(parts[:lines])
    header = f"# {path}" + (" (truncated)" if truncated else "")
    return f"{header}\n\n{body}\n", truncated, digest


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
