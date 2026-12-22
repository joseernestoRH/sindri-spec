"""Combine the mandatory policy, the classifier and the choices of a person into one decision."""
from __future__ import annotations

from dataclasses import asdict, dataclass
from typing import Any, Callable, Optional

from sindri.config.loader import Config
from sindri.core.routing import policy
from sindri.core.routing.assessment import SCHEMA_VERSION, UNKNOWN, Assessment, fingerprint
from sindri.core.routing.classifier import Proposal, classify
from sindri.core.routing.observation import Observation, observe
from sindri.core.routing.policy import FACTORY, ODD, SDD, Note

NEXT = {
    ODD: "Use /sindri.refactor. A dedicated ODD flow is not available yet.",
    SDD: "Use /sindri.specify.",
    FACTORY: "Factory cannot be executed yet. Use /sindri.specify and split the work into features.",
}


@dataclass(frozen=True)
class Decision:
    """A recommendation. Making it does not run anything."""

    strategy: str
    recommended: str
    override: Optional[dict[str, Any]]
    needs_clarification: bool
    confidence: str
    reasons: tuple[Note, ...]
    evidence: tuple[dict[str, str], ...]
    uncertainty: tuple[dict[str, str], ...]
    required_controls: tuple[Note, ...]
    next_step: str
    input_hash: str
    settings: dict[str, Any]

    @property
    def rejected(self) -> bool:
        return bool(self.override and not self.override["accepted"])

    def to_dict(self) -> dict[str, Any]:
        """The versioned JSON contract. Contains no dates or absolute paths, so it is repeatable."""
        body = {"schema_version": SCHEMA_VERSION, "policy_version": policy.POLICY_VERSION,
                "executed": False, **asdict(self)}
        return {**body, "decision_hash": fingerprint(body)}


def route(config: Config, assessment: Assessment, override: Optional[str] = None,
          classifier: Callable[[Assessment, Observation], Proposal] = classify) -> Decision:
    settings = config.get("adaptive")
    seen = observe(config, assessment)
    result = policy.evaluate(assessment, seen, tuple(settings["sensitive_paths"]))
    proposal = classifier(assessment, seen)
    reasons = list(result.reasons)
    if not reasons or proposal.strategy == FACTORY:  # otherwise the policy already explains the SDD
        reasons += proposal.reasons

    recommended = proposal.strategy
    if result.clarify or recommended not in result.allowed:
        recommended = SDD
    elif settings["preference"] == FACTORY and recommended != FACTORY:
        recommended = FACTORY
        reasons.append(Note("project_preference", "sindri.yaml prefers Factory for eligible changes."))

    strategy, choice = recommended, None
    if override:
        accepted = override in result.allowed
        choice = {"requested": override, "accepted": accepted}
        if accepted:
            strategy = override
            reasons.append(Note("manual_choice", f"{override.upper()} was selected by hand."))
        else:
            reasons.append(Note("override_rejected", f"{override.upper()} was requested, but the "
                                                     "mandatory policy does not allow it."))

    uncertainty = _uncertainty(assessment, seen)
    confidence = "low" if result.clarify else "medium" if uncertainty else "high"
    return Decision(strategy, recommended, choice, bool(result.clarify), confidence, tuple(reasons),
                    _evidence(assessment, seen), uncertainty,
                    policy.controls(strategy, result, config.get("quality")),
                    ("Answer the open questions first. " if result.clarify else "") + NEXT[strategy],
                    assessment.digest,
                    {"preference": settings["preference"],
                     "sensitive_paths": sorted(settings["sensitive_paths"])})


def _evidence(assessment: Assessment, seen: Observation) -> tuple[dict[str, str], ...]:
    """Keep apart what somebody stated and what Sindri saw."""
    found = [{"origin": "stated", "source": e.source, "detail": e.detail} for e in assessment.evidence]
    if assessment.paths:
        found.append({"origin": "observed", "source": "repository",
                      "detail": f"{len(seen.existing)} of {len(assessment.paths)} affected paths exist."})
    if seen.modules:
        found.append({"origin": "observed", "source": "configuration",
                      "detail": f"Modules involved: {', '.join(seen.modules)}."})
    return tuple(found)


def _uncertainty(assessment: Assessment, seen: Observation) -> tuple[dict[str, str], ...]:
    fields = [(name, getattr(assessment, name)) for name in ("type", "complexity", "scope", "ambiguity")]
    fields += [(f"risks.{name}", answer) for name, answer in assessment.risks.items()]
    found = [(name, "It was not stated.") for name, value in fields if value == UNKNOWN]
    if assessment.ambiguity in ("medium", "high"):
        found.append(("ambiguity", f"The request has {assessment.ambiguity} ambiguity."))
    if not assessment.paths:
        found.append(("paths", "It was not stated."))
    missing = [p for p in assessment.paths if p not in seen.existing]
    if missing:
        found.append(("paths", f"Do not exist yet: {', '.join(missing)}."))
    if seen.directories:
        found.append(("paths", f"Are directories: {', '.join(seen.directories)}."))
    if not assessment.evidence:
        found.append(("evidence", "It was not stated."))
    if seen.unregistered:
        found.append(("modules", f"Are not in sindri.yaml: {', '.join(seen.unregistered)}."))
    return tuple({"field": name, "message": message} for name, message in found)
