"""Mandatory risk policy. It knows nothing about the classifier and always wins over it.

Names and words found in the request can only raise the risk. They never prove its absence.
Change POLICY_VERSION whenever the same input could get a different answer.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from typing import Any, Optional

from sindri.core.routing.assessment import REPOSITORY_SOURCES, RISKS, UNKNOWN, Assessment
from sindri.core.routing.observation import Observation

POLICY_VERSION = 1
ODD, SDD, FACTORY = STRATEGIES = ("odd", "sdd", "factory")
DOC_SUFFIXES = (".md", ".rst", ".adoc")

SIGNALS: dict[str, tuple[str, ...]] = {
    "authentication": (
        "auth", "authn", "authentication", "authenticate", "oauth", "oauth2", "oidc", "saml", "sso",
        "jwt", "mfa", "2fa", "otp", "login", "logout", "signin", "signup", "session", "sessions",
        "password", "passwords", "autenticacion", "autenticar", "contrasena", "contrasenas",
        "sesion", "sesiones"),
    "authorization": (
        "authz", "authorization", "authorize", "permission", "permissions", "role", "roles", "rbac",
        "acl", "autorizacion", "autorizar", "permiso", "permisos"),
    "secrets": (
        "secret", "secrets", "credential", "credentials", "vault", "keystore", "apikey", "api key",
        "api keys", "private key", "access token", "refresh token", "api token", "env", "pem",
        "secreto", "secretos", "credencial", "credenciales"),
    "payments": (
        "payment", "payments", "billing", "invoice", "invoices", "checkout", "refund", "refunds",
        "payout", "payouts", "pago", "pagos", "factura", "facturas", "facturacion", "cobro",
        "cobros", "reembolso", "reembolsos"),
    "critical_data": (
        "pii", "gdpr", "personal data", "critical data", "data loss", "encryption", "backup",
        "backups", "ledger", "datos personales", "datos criticos", "cifrado"),
    "migrations": (
        "migration", "migrations", "migrate", "alembic", "flyway", "liquibase", "alter table",
        "drop table", "migracion", "migraciones", "migrar"),
    "public_contract": (
        "openapi", "swagger", "asyncapi", "graphql", "proto", "wsdl", "contract", "contracts",
        "public api", "breaking change", "contrato", "contratos", "api publica"),
    "infrastructure": (
        "infra", "infrastructure", "terraform", "tf", "tfvars", "kubernetes", "k8s", "helm",
        "dockerfile", "docker compose", "ansible", "pulumi", "jenkinsfile", "github workflows",
        "gitlab ci", "deploy", "deployment", "infraestructura", "despliegue", "desplegar"),
}
_SECURITY = ("security_review", "Review the change against the project's security rules.")
_ROLLBACK = ("rollback_plan", "Write and review how to undo the change without losing data.")
_CONTRACT = ("contract_compatibility", "Check compatibility for every consumer of the contract.")
AREA_CONTROLS = {
    "authentication": _SECURITY, "authorization": _SECURITY, "secrets": _SECURITY,
    "payments": _SECURITY, "critical_data": _ROLLBACK, "migrations": _ROLLBACK,
    "public_contract": _CONTRACT, "infrastructure": _ROLLBACK,
}


@dataclass(frozen=True)
class Note:
    """A stable code for programs and a sentence for people."""

    code: str
    message: str


@dataclass(frozen=True)
class PolicyResult:
    allowed: tuple[str, ...]
    reasons: tuple[Note, ...]
    clarify: tuple[str, ...]    # fields that a person must answer before going on
    sensitive: tuple[str, ...]  # affected areas, including the ones set in sindri.yaml


def evaluate(assessment: Assessment, seen: Observation,
             sensitive_paths: tuple[str, ...] = ()) -> PolicyResult:
    """Decide which strategies are allowed. SDD always is."""
    reasons: list[Note] = []
    clarify: list[str] = []
    sensitive: list[str] = []

    for area in RISKS:
        cause = _cause(area, assessment, seen)
        if cause:
            sensitive.append(area)
            reasons.append(Note(f"sensitive_{area}", f"Affects {area.replace('_', ' ')}: {cause}."))
        elif assessment.risks[area] == UNKNOWN:
            clarify.append(f"risks.{area}")
    for path, locations in seen.locations.items():
        if any(_overlaps(loc, rule) for loc in locations for rule in sensitive_paths):
            sensitive.append("project")
            reasons.append(Note("sensitive_project", f"{path} is covered by adaptive.sensitive_paths."))
    if clarify:
        reasons.append(Note("unknown_risk", "It is unknown whether the change affects "
                            + ", ".join(c.split(".")[1].replace("_", " ") for c in clarify) + "."))

    if assessment.ambiguity in ("high", UNKNOWN):
        clarify.append("ambiguity")
    if assessment.ambiguity != "low":
        reasons.append(Note("ambiguous", f"The ambiguity of the request is {assessment.ambiguity}."))
    if assessment.complexity in ("high", UNKNOWN):
        reasons.append(Note("complex", f"The complexity is {assessment.complexity}."))
    if assessment.scope not in ("local", "module"):
        reasons.append(Note("unbounded_scope", f"The scope is {assessment.scope}."))
    elif len(seen.modules) > 1:
        reasons.append(Note("unbounded_scope", f"The scope is stated as {assessment.scope}, but it "
                                               f"covers {', '.join(seen.modules)}."))
    if not assessment.paths:
        reasons.append(Note("unknown_paths", "The affected files are unknown."))
    if seen.directories:
        reasons.append(Note("unknown_paths", f"{', '.join(seen.directories)}: a directory does not "
                                             "say which files change."))
    if not any(e.source in REPOSITORY_SOURCES for e in assessment.evidence):
        reasons.append(Note("no_evidence", "No evidence from the repository supports the assessment."))

    allowed = (SDD, FACTORY) if reasons else STRATEGIES
    return PolicyResult(allowed, tuple(reasons), tuple(clarify), tuple(dict.fromkeys(sensitive)))


def _cause(area: str, assessment: Assessment, seen: Observation) -> Optional[str]:
    if assessment.risks[area] == "yes":
        return "stated in the assessment"
    if area == "migrations" and assessment.type == "migration":
        return "the change is a migration"
    if _only_documentation(assessment, seen):
        return None
    against = ", although the assessment says no" if assessment.risks[area] == "no" else ""
    for path, locations in seen.locations.items():
        for location in locations:
            word = _signal(area, location)
            if word:
                return f"{path} matches '{word}'{against}"
    word = _signal(area, assessment.request)
    return f"the request mentions '{word}'{against}" if word else None


def _only_documentation(assessment: Assessment, seen: Observation) -> bool:
    """Writing about logins is not changing them. Links are judged by what they point to."""
    names = [name.lower() for locations in seen.locations.values() for name in locations]
    return (assessment.type == "docs" and bool(names) and not seen.directories
            and all(name.endswith(DOC_SUFFIXES) for name in names))


def _signal(area: str, text: str) -> Optional[str]:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    camel = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", plain)       # OAuth2Config -> OAuth2 Config
    acronym = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", camel)  # JWTFilter -> JWT Filter
    words = " | ".join(" ".join(re.findall(r"[a-z0-9]+", t.lower())) for t in (plain, camel, acronym))
    return next((s for s in SIGNALS[area] if f" {s} " in f" {words} "), None)


def _overlaps(path: str, rule: str) -> bool:
    """True when the path is inside the rule. Case is ignored, as some file systems do."""
    parts = [p for p in path.lower().split("/") if p != "."]
    limit = [p for p in rule.replace("\\", "/").lower().split("/") if p not in ("", ".")]
    return parts[:len(limit)] == limit


def controls(strategy: str, result: PolicyResult, quality: dict[str, Any]) -> tuple[Note, ...]:
    """What has to happen before delivery. Sensitive changes ignore a relaxed ``quality``."""
    strict = bool(result.sensitive or result.clarify)
    found = []
    if result.clarify:
        found.append(Note("clarification", "A person answers the open questions before any code changes."))
    if strategy == ODD:
        found.append(Note("scope_approval", "A person approves the outcome and the files to change."))
    else:
        found.append(Note("specification", "Write the specification and the plan."))
        if strict or quality["require_acceptance_criteria"]:
            found.append(Note("acceptance_criteria", "Every requirement has acceptance criteria."))
        found.append(Note("work_unit_approval", "A person approves the Work Units."))
        found.append(Note("traceability", "`sindri check` passes."))
    if strict or quality["require_tests"]:
        found.append(Note("tests", "The project's checks run and pass."))
    if strict or quality["require_code_review"]:
        found.append(Note("code_review", "The change has an approved review."))
    found += [Note(*AREA_CONTROLS.get(area, _SECURITY)) for area in result.sensitive]
    return tuple(dict.fromkeys(found))
