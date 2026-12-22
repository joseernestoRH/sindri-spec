"""Errors that are shown to the user without a traceback."""
from __future__ import annotations

from typing import Optional


class SindriError(Exception):
    """An expected failure, with an optional hint on how to fix it."""

    exit_code = 1

    def __init__(self, message: str, hint: Optional[str] = None):
        super().__init__(message)
        self.hint = hint


class AssessmentError(SindriError):
    """The input of `sindri route` is invalid. Carries every problem found."""

    exit_code = 2

    def __init__(self, problems: list[str]):
        self.problems = problems
        super().__init__("Invalid assessment:\n" + "\n".join(f"  - {p}" for p in problems),
                         "See docs/ROUTING.md of the Sindri-Spec repository for the format.")


class ConfigError(SindriError):
    """sindri.yaml or a profile is invalid. Carries every problem found."""

    exit_code = 2

    def __init__(self, source: str, problems: list[str], hint: Optional[str] = None):
        self.source = source
        self.problems = problems
        lines = "\n".join(f"  - {p}" for p in problems)
        super().__init__(f"Invalid configuration in {source}:\n{lines}", hint)
