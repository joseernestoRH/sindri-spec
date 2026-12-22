"""Deterministic classifier: which strategy fits the size and shape of the work.

It only proposes. What is mandatory lives in policy.py, so its limits can be overridden by hand.
"""
from __future__ import annotations

from dataclasses import dataclass

from sindri.core.routing.assessment import UNKNOWN, Assessment
from sindri.core.routing.observation import Observation
from sindri.core.routing.policy import FACTORY, ODD, SDD, Note

MAX_ODD_FILES = 3
BROAD_MODULES = 3


@dataclass(frozen=True)
class Proposal:
    strategy: str
    reasons: tuple[Note, ...]


def classify(assessment: Assessment, seen: Observation) -> Proposal:
    if assessment.scope == "system":
        return Proposal(FACTORY, (Note("broad_work", "The work covers the whole system."),))
    if assessment.scope == "cross_module" and (
            assessment.type == "greenfield" or len(seen.modules) >= BROAD_MODULES):
        what = "a new system" if assessment.type == "greenfield" else f"{len(seen.modules)} modules"
        return Proposal(FACTORY, (Note("broad_work", f"The work covers {what} across modules."),))

    limits = []
    if assessment.type in ("greenfield", "migration", UNKNOWN):
        limits.append(Note("type_needs_design", f"A change of type {assessment.type} needs a design."))
    if assessment.complexity != "low":
        limits.append(Note("not_simple", f"The complexity is {assessment.complexity}, not low."))
    if assessment.ambiguity != "low":
        limits.append(Note("not_clear", f"The ambiguity is {assessment.ambiguity}, not low."))
    if assessment.scope != "local":
        limits.append(Note("not_local", f"The scope is {assessment.scope}, not local."))
    if len(assessment.paths) > MAX_ODD_FILES:
        limits.append(Note("many_files", f"It changes {len(assessment.paths)} files; a small change "
                                         f"has {MAX_ODD_FILES} at most."))
    if not seen.existing:
        limits.append(Note("no_existing_file", "None of the affected files exists yet."))
    if any(answer != "no" for answer in assessment.risks.values()):
        limits.append(Note("not_low_risk", "Not every risk was ruled out."))
    if limits:
        return Proposal(SDD, tuple(limits))
    return Proposal(ODD, (Note("small_and_clear", f"A clear, local {assessment.type} change of low "
                                                  f"complexity in {len(assessment.paths)} file(s), "
                                                  "with every risk ruled out."),))
