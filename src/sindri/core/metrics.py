"""Optional local run summaries. Disabled metrics write nothing. Unknown usage stays unknown."""
from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any, Optional

from sindri.config.loader import Config
from sindri.core.paths import STATE_DIR, atomic_write

FOLDER = f"{STATE_DIR}/metrics"


def enabled(config: Config) -> bool:
    return bool(config.get("metrics.enabled"))


def record(config: Config, summary: dict[str, Any]) -> Optional[Path]:
    if not enabled(config):
        return None
    clean = sanitize(summary)
    folder = config.root / FOLDER
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{int(time.time() * 1000)}.json"
    atomic_write(path, json.dumps(clean, indent=2, ensure_ascii=False) + "\n")
    return path


def sanitize(summary: dict[str, Any]) -> dict[str, Any]:
    actual = summary.get("actual_tokens")
    known = isinstance(actual, int) and not isinstance(actual, bool) and actual >= 0
    return {
        "strategy": summary.get("strategy"),
        "steps": summary.get("steps"),
        "validation": summary.get("validation"),
        "duration_ms": summary.get("duration_ms"),
        "bundle_bytes": summary.get("bundle_bytes"),
        "estimated_tokens": summary.get("estimated_tokens"),
        "estimator": summary.get("estimator"),
        "actual_tokens": actual if known else None,
        "actual_tokens_status": "provided" if known else "unknown",
        "cost": None,
    }
