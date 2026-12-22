"""Reproducible comparison of legacy SDD context and the adaptive bundle. Estimates only."""
from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Optional

from sindri.config import loader
from sindri.core import budget, context, routing
from sindri.core.discovery.indexer import EXCLUDE_DIRS

CASES = Path(__file__).resolve().parent.parent / "benchmarks" / "cases.json"
SDD_STEPS = ("specify", "clarify", "plan", "tasks", "implement", "validate", "review", "deliver")
ODD_STEPS = ("assess", "approve", "implement", "validate", "review", "deliver")


def load_cases() -> list[dict[str, Any]]:
    return json.loads(CASES.read_text(encoding="utf-8"))


def run() -> dict[str, Any]:
    cases = load_cases()
    results = [_one(case) for case in cases]
    odd = [item for item in results if item["adaptive"]["strategy"] == "odd" and not item["failed"]]
    return {
        "schema_version": 1,
        "method": {
            "sdd_context": "legacy sindri context plus every eligible text file",
            "adaptive_context": "mandatory rules plus the scoped bundle",
            "estimator": budget.ESTIMATOR,
            "actual_tokens": "unknown; this benchmark does not read Cursor usage",
            "steps": "workflow stages required by Sindri, not observed agent turns",
            "hypotheses": {"estimated_tokens": "at least 30% lower", "steps": "at least 40% lower",
                           "status": "hypotheses, not guarantees"},
        },
        "cases": results,
        "summary": _summary(results, odd),
    }


def _one(case: dict[str, Any]) -> dict[str, Any]:
    started = time.monotonic()
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        _fixture(root, broken=case.get("broken_test", False))
        config = loader.resolve(loader.parse(
            "version: 1\ncommands:\n  test: python3 -m unittest discover -s tests\n"
            "context: {max_tokens: 1200, max_bytes: 8000, max_files: 6, snippet_lines: 20}\n"), root)
        assessment = routing.from_data(case["assessment"])
        decision = routing.route(config, assessment)
        sdd_text = _legacy(config)
        if decision.strategy == "odd":
            bundle = budget.build(config, list(assessment.paths))
            adaptive_tokens, adaptive_bytes = bundle["estimated_tokens"], bundle["bytes"]
            steps = ODD_STEPS
        else:
            adaptive_tokens, adaptive_bytes = budget.estimate_tokens(sdd_text), len(sdd_text.encode())
            steps = SDD_STEPS
        test = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", "tests"],
                              cwd=root, capture_output=True, text=True, check=False)
        failed = test.returncode != 0
        return {
            "id": case["id"],
            "kind": case["kind"],
            "strategy": decision.strategy,
            "failed": failed,
            "validation": "failed" if failed else "passed",
            "review": "not run",
            "sdd": {"steps": len(SDD_STEPS), "estimated_tokens": budget.estimate_tokens(sdd_text),
                    "bytes": len(sdd_text.encode()), "actual_tokens": None,
                    "actual_tokens_status": "unknown"},
            "adaptive": {"strategy": decision.strategy, "steps": len(steps),
                         "estimated_tokens": adaptive_tokens, "bytes": adaptive_bytes,
                         "actual_tokens": None, "actual_tokens_status": "unknown"},
            "duration_ms": int((time.monotonic() - started) * 1000),
        }


def _legacy(config: loader.Config) -> str:
    parts = [context.full(config)]
    for path in sorted(config.root.rglob("*")):
        if not path.is_file() or path.is_symlink():
            continue
        relative = path.relative_to(config.root)
        if any(part in EXCLUDE_DIRS or part.startswith(".") for part in relative.parts):
            continue
        if path.name.startswith(".env") or path.suffix.lower() in budget.BINARY_SUFFIXES:
            continue
        try:
            parts.append(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
    return "\n".join(parts)


def _summary(results: list[dict[str, Any]], odd: list[dict[str, Any]]) -> dict[str, Any]:
    def median(values: list[float]) -> Optional[float]:
        if not values:
            return None
        ordered = sorted(values)
        mid = len(ordered) // 2
        return ordered[mid] if len(ordered) % 2 else (ordered[mid - 1] + ordered[mid]) / 2

    token_gain = []
    step_gain = []
    for item in odd:
        if item["sdd"]["estimated_tokens"]:
            token_gain.append(1 - item["adaptive"]["estimated_tokens"] / item["sdd"]["estimated_tokens"])
        step_gain.append(1 - item["adaptive"]["steps"] / item["sdd"]["steps"])
    regressions = [item["id"] for item in results if item["failed"] and item["kind"] != "failing"]
    return {
        "cases": len(results),
        "failed_runs": [item["id"] for item in results if item["failed"]],
        "critical_regressions": regressions,
        "odd_cases": len(odd),
        "median_estimated_token_reduction": median(token_gain),
        "median_step_reduction": median(step_gain),
        "actual_tokens_status": "unknown",
        "cost": None,
        "note": "Reductions are estimates from this fixture. They are not Cursor usage or cost.",
    }


def _fixture(root: Path, broken: bool) -> None:
    (root / "src/pricing").mkdir(parents=True)
    (root / "tests").mkdir()
    (root / "docs").mkdir()
    (root / "noise").mkdir()
    (root / "src/pricing/discount.py").write_text("def apply():\n    return 1\n", encoding="utf-8")
    (root / "tests/test_discount.py").write_text(
        "import unittest\n\nclass T(unittest.TestCase):\n"
        f"    def test_ok(self):\n        self.assertEqual({0 if broken else 1}, 1)\n",
        encoding="utf-8")
    (root / "docs/guide.md").write_text("# Guide\n", encoding="utf-8")
    (root / ".env").write_text("SECRET=do-not-export\n", encoding="utf-8")
    (root / "noise/unrelated.py").write_text("VALUE = '" + ("x" * 400) + "'\n", encoding="utf-8")
    for index in range(30):
        (root / "noise" / f"file{index}.py").write_text(f"N = {index}\n" + ("# pad\n" * 20),
                                                        encoding="utf-8")
    (root / "sindri.yaml").write_text("version: 1\n", encoding="utf-8")