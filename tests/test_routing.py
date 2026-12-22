"""Strategy router. The AC-0x names are the acceptance criteria of SS-001."""
import io
import json
import re
import socket
import subprocess
from pathlib import Path

import pytest

from sindri.config import loader
from sindri.core import routing
from sindri.core.routing.assessment import RISKS
from sindri.core.routing.classifier import Proposal
from sindri.core.routing.policy import SIGNALS, Note
from sindri.errors import AssessmentError, SindriError

FILE = "src/pricing/discount.py"
SAFE = {name: "no" for name in RISKS}
REPO = Path(__file__).resolve().parent.parent


def assessment(**changes):
    risks = {**SAFE, **changes.pop("risks", {})}
    return {"schema_version": 1, "request": "Round the discount down", "type": "bugfix",
            "complexity": "low", "scope": "local", "ambiguity": "low", "paths": [FILE],
            "risks": risks, "evidence": [{"source": "code", "detail": "apply() rounds up"}], **changes}


GREENFIELD = {"type": "greenfield", "scope": "system", "complexity": "high", "paths": [],
              "request": "Build a catalogue with an API and a web client"}


@pytest.fixture
def repo(project):
    project.write("sindri.yaml", "version: 1\n")
    project.write(FILE, "x = 1\n")
    return project


@pytest.fixture
def decide(repo):
    def run(override=None, config="", classifier=None, **changes):
        resolved = loader.resolve(loader.parse("version: 1\n" + config), repo.root)
        extra = {"classifier": classifier} if classifier else {}
        return routing.route(resolved, routing.from_data(assessment(**changes)), override, **extra)
    return run


def send(repo, data, *args, code=0):
    repo.write("in.json", data if isinstance(data, str) else json.dumps(data))
    return repo.run("route", "--input", "in.json", *args, code=code)


def codes(decision):
    return {r.code for r in decision.reasons}


# --- AC-01: clear, local and low risk ----------------------------------------
@pytest.mark.parametrize("kind", ["bugfix", "feature", "refactor", "docs", "test", "dependency", "chore"])
def test_ac01_small_clear_change_is_odd(decide, kind):
    decision = decide(type=kind)
    assert (decision.strategy, decision.confidence) == ("odd", "high")
    assert codes(decision) == {"small_and_clear"} and not decision.uncertainty
    assert {e["origin"] for e in decision.evidence} == {"stated", "observed"}
    assert {c.code for c in decision.required_controls} == {"scope_approval", "tests", "code_review"}


# --- AC-02: ambiguous or sensitive --------------------------------------------
@pytest.mark.parametrize("area", RISKS)
@pytest.mark.parametrize("answer", ["yes", "unknown"])
def test_ac02_risk_forbids_odd(decide, area, answer):
    decision = decide("odd", risks={area: answer})
    assert decision.strategy == "sdd" and decision.rejected
    assert decision.needs_clarification == (answer == "unknown")


@pytest.mark.parametrize("changes, code", [
    ({"ambiguity": "medium"}, "ambiguous"),
    ({"ambiguity": "high"}, "ambiguous"),
    ({"ambiguity": "unknown"}, "ambiguous"),
    ({"complexity": "high"}, "complex"),
    ({"complexity": "unknown"}, "complex"),
    ({"scope": "cross_module"}, "unbounded_scope"),
    ({"scope": "unknown"}, "unbounded_scope"),
    ({"modules": ["api", "web"]}, "unbounded_scope"),
    ({"paths": []}, "unknown_paths"),
    ({"paths": ["."]}, "unknown_paths"),
    ({"paths": ["src"]}, "unknown_paths"),
    ({"evidence": []}, "no_evidence"),
    ({"evidence": [{"source": "user", "detail": "it is easy"}]}, "no_evidence"),
    ({"type": "migration"}, "sensitive_migrations"),
])
def test_ac02_odd_needs_a_clear_and_bounded_change(decide, changes, code):
    decision = decide("odd", **changes)
    assert decision.strategy == "sdd" and decision.rejected and code in codes(decision)


@pytest.mark.parametrize("path, area", [
    ("src/auth/token.py", "authentication"),
    ("src/LoginController.java", "authentication"),
    ("src/OAuth2Config.java", "authentication"),
    ("src/JWTFilter.java", "authentication"),
    ("src/user_permissions.py", "authorization"),
    (".env", "secrets"),
    ("src/billing/total.py", "payments"),
    ("src/PersonalData.cs", "critical_data"),
    ("db/migrations/0002.sql", "migrations"),
    ("api/openapi.yaml", "public_contract"),
    (".github/workflows/ci.yml", "infrastructure"),
    ("Dockerfile", "infrastructure"),
])
def test_ac02_a_sensitive_path_beats_a_statement_of_no_risk(decide, path, area):
    decision = decide("odd", paths=[path])
    assert decision.strategy == "sdd" and decision.rejected
    assert f"sensitive_{area}" in codes(decision)
    assert any("although the assessment says no" in r.message for r in decision.reasons)


@pytest.mark.parametrize("text, area", [
    ("Change one line of the login check", "authentication"),
    ("Cambiar la contraseña mínima", "authentication"),
    ("Agregar una migración de la tabla", "migrations"),
    ("Rotate the API key", "secrets"),
])
def test_ac02_sensitive_words_in_the_request(decide, text, area):
    assert f"sensitive_{area}" in codes(decide(request=text))


@pytest.mark.parametrize("path", ["src/author.py", "src/tokenizer.py", "src/environment.py"])
def test_similar_words_are_not_signals(decide, path):
    assert not any(c.startswith("sensitive") for c in codes(decide(paths=[path])))


def test_signals_are_written_as_they_are_compared():
    for words in SIGNALS.values():
        assert all(re.fullmatch(r"[a-z0-9]+( [a-z0-9]+)*", w) for w in words)


def test_documentation_about_a_sensitive_topic_can_be_odd(decide, repo):
    repo.write("docs/login.md")
    request = "Fix a typo in the login guide"
    assert decide(type="docs", request=request, paths=["docs/login.md"]).strategy == "odd"
    assert decide(type="docs", request=request, paths=["docs/login.md", FILE]).strategy == "sdd"
    assert decide(type="docs", paths=["docs/login.md"], risks={"secrets": "yes"}).strategy == "sdd"


def test_a_link_is_judged_by_its_target(decide, repo):
    repo.write("src/auth/check.py")
    (repo.root / "src/plain.py").symlink_to(repo.root / "src/auth/check.py")
    assert "sensitive_authentication" in codes(decide(paths=["src/plain.py"]))


def test_ac02_text_alone_needs_clarification(repo):
    data = repo.json("route", "Fix a small typo")
    assert data["strategy"] == "sdd" and data["needs_clarification"] and data["confidence"] == "low"
    assert {"type", "ambiguity", "paths", "evidence", "risks.secrets"} <= {
        u["field"] for u in data["uncertainty"]}
    assert data["required_controls"][0]["code"] == "clarification"


def test_ac02_rejected_override_is_reported_and_fails(repo):
    data = json.loads(send(repo, assessment(risks={"secrets": "yes"}), "--strategy", "odd", "--json", code=1))
    assert data["override"] == {"requested": "odd", "accepted": False} and data["strategy"] == "sdd"
    assert "does not allow ODD" in repo.err


def test_the_policy_does_not_depend_on_the_classifier(decide):
    def always_odd(*_):
        return Proposal("odd", (Note("x", "x"),))
    assert decide(classifier=always_odd).strategy == "odd"
    assert decide(classifier=always_odd, risks={"authorization": "yes"}).strategy == "sdd"
    source = Path(routing.__file__).with_name("policy.py").read_text(encoding="utf-8")
    assert not re.search(r"(?m)^\s*(?:from|import) .*(?:classif|router)", source)


def test_sensitive_changes_keep_their_controls_when_quality_is_relaxed(decide):
    relaxed = ("quality: {require_tests: false, require_code_review: false, "
               "require_acceptance_criteria: false}\n")
    assert {c.code for c in decide(config=relaxed).required_controls} == {"scope_approval"}
    strict = {c.code for c in decide(config=relaxed, risks={"migrations": "yes"}).required_controls}
    assert {"tests", "code_review", "acceptance_criteria", "rollback_plan"} <= strict


# --- manual choice ---------------------------------------------------------------
@pytest.mark.parametrize("changes", [
    {"complexity": "medium"}, {"scope": "module"}, {"paths": ["src/new.py"]},
    {"paths": [f"src/f{i}.py" for i in range(4)]}])
def test_a_judgement_of_the_classifier_can_be_overridden(decide, changes):
    assert decide(**changes).strategy == "sdd"
    decision = decide("odd", **changes)
    assert (decision.strategy, decision.recommended, decision.rejected) == ("odd", "sdd", False)


@pytest.mark.parametrize("strategy", ["sdd", "factory"])
def test_a_stricter_strategy_can_always_be_selected(decide, strategy):
    assert decide(strategy).strategy == strategy
    sensitive = decide(strategy, risks={"payments": "yes"})
    assert sensitive.strategy == strategy
    assert "security_review" in {c.code for c in sensitive.required_controls}


# --- AC-03: Factory ----------------------------------------------------------------
def test_ac03_broad_greenfield_is_factory_and_is_not_executed(repo):
    before = repo.tree()
    data = json.loads(send(repo, assessment(**GREENFIELD), "--json"))
    assert data["strategy"] == "factory" and data["executed"] is False
    assert "Routing does not execute it" in data["next_step"]
    assert set(repo.tree()) - set(before) == {"in.json"}


def test_ac03_work_across_many_modules_is_factory(decide):
    config = "modules: [{name: a, path: a}, {name: b, path: b}, {name: c, path: c}]\n"
    paths = ["a/x.py", "b/x.py", "c/x.py"]
    assert decide(config=config, scope="cross_module", paths=paths).strategy == "factory"
    assert decide(config=config, scope="cross_module", paths=paths[:2]).strategy == "sdd"
    assert "unbounded_scope" in codes(decide(config=config, paths=paths[:2]))


def test_ac03_configured_preference_only_applies_when_eligible(decide):
    config = "adaptive: {preference: factory}\n"
    decision = decide(config=config)
    assert decision.strategy == "factory" and "project_preference" in codes(decision)
    assert decide(config=config, risks={"payments": "unknown"}).strategy == "sdd"


def test_ac03_factory_is_not_proposed_while_risks_are_unknown(decide):
    decision = decide(**GREENFIELD, risks={"infrastructure": "unknown"})
    assert decision.strategy == "sdd" and decision.needs_clarification


# --- AC-04: stable output --------------------------------------------------------
def test_ac04_equivalent_inputs_give_identical_json(repo):
    repo.write("src/b.py")
    first = assessment(paths=[FILE, "src/b.py"])
    second = dict(reversed(list(assessment(
        paths=["./src//b.py", "src\\pricing\\discount.py", "src/b.py"],
        request="  Round the   discount down ").items())))
    outputs = {send(repo, data, "--json") for data in (first, first, second)}
    assert len(outputs) == 1
    data = json.loads(outputs.pop())
    assert data["schema_version"] == 1 and data["policy_version"] == 1
    assert str(repo.root) not in json.dumps(data)


def test_ac04_the_json_contract_is_fixed(repo):
    assert set(json.loads(send(repo, assessment(), "--json"))) == {
        "schema_version", "policy_version", "executed", "strategy", "recommended", "override",
        "needs_clarification", "confidence", "reasons", "evidence", "uncertainty", "required_controls",
        "next_step", "input_hash", "settings", "decision_hash"}


def test_ac04_hashes_follow_the_input_and_the_policy(decide):
    base, other = decide(), decide(request="Something else")
    configured = decide(config="adaptive: {sensitive_paths: [infra]}\n")
    assert base.input_hash != other.input_hash
    assert base.input_hash == configured.input_hash
    assert base.to_dict()["decision_hash"] != configured.to_dict()["decision_hash"]


def test_ac04_routing_never_writes_connects_or_executes(repo, monkeypatch):
    def forbidden(*_, **__):
        raise AssertionError("not allowed while routing")
    repo.write("in.json", json.dumps(assessment()))
    before = repo.tree()
    monkeypatch.setattr(socket, "socket", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    repo.run("route", "--input", "in.json")
    repo.run("route", "Fix it", "--json")
    assert repo.tree() == before


# --- AC-05: invalid input and old projects ----------------------------------------
@pytest.mark.parametrize("data, expected", [
    ("{", "not valid JSON"),
    ("", "not valid JSON"),
    ("[]", "must be a mapping"),
    ("[" * 100000, "nested too deeply"),
    ('{"schema_version": 1, "request": "x", "request": "y"}', "request: the key is repeated"),
    ({}, "request: is required"),
    (assessment(schema_version=2), "schema_version: must be 1"),
    (assessment(schema_version=True), "schema_version: must be 1"),
    (assessment(request=" "), "request: must be text"),
    (assessment(type="hotfix"), "type: must be one of"),
    (assessment(complexity=["low"]), "complexity: must be one of"),
    (assessment(risks={"secrets": False}), "risks.secrets: must be one of"),
    (assessment(risks={"secret": "yes"}), "Did you mean 'secrets'"),
    (assessment(paths="src"), "paths: must be a list"),
    (assessment(paths=["../x"]), "must not contain '..'"),
    (assessment(paths=["/etc/passwd"]), "must be relative"),
    (assessment(paths=["src\\..\\..\\x"]), "must not contain '..'"),
    (assessment(paths=["C:\\x"]), "must be relative"),
    (assessment(paths=["a" * 5000]), "cannot be resolved"),
    (assessment(modules=["../a"]), "invalid module name"),
    (assessment(evidence=["x"]), "needs a source and a detail"),
    (assessment(evidence=[{"source": "guess", "detail": "x"}]), "source: must be one of"),
    (assessment(request="x" * 300000), "larger than 256 KB"),
])
def test_ac05_invalid_input_fails_safely(repo, data, expected):
    assert send(repo, data, "--json", code=2) == ""
    assert expected in repo.err and "Traceback" not in repo.err


def test_ac05_every_problem_is_reported_at_once():
    with pytest.raises(AssessmentError) as info:
        routing.from_data(assessment(type="x", scope="y", paths=["../z"]))
    assert len(info.value.problems) == 3


def test_ac05_links_cannot_leave_the_project(repo, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "in.json").write_text(json.dumps(assessment()))
    (repo.root / "link").symlink_to(outside)
    send(repo, assessment(paths=["link/x.py"]), code=2)
    assert "leaves the project" in repo.err
    repo.run("route", "--input", "link/in.json", code=1)
    repo.run("route", "--input", "../outside/in.json", code=1)


def test_ac05_input_file_problems_are_explained(repo):
    repo.run("route", "--input", "nothing.json", code=1)
    assert "is not a file" in repo.err
    (repo.root / "bad.json").write_bytes(b"\xff\xfe{")
    repo.run("route", "--input", "bad.json", code=1)
    assert "not UTF-8" in repo.err


def test_input_from_standard_input(repo, monkeypatch):
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(assessment())))
    assert repo.json("route", "--input", "-")["strategy"] == "odd"


@pytest.mark.parametrize("args", [[], ["text", "--input", "in.json"], ["x", "--strategy", "fast"]])
def test_wrong_usage(repo, args):
    repo.run("route", *args, code=2)


def test_text_output(repo):
    out = send(repo, assessment())
    assert "Strategy:   ODD" in out and "nothing was executed" in out
    assert all(t in out for t in ("Reasons:", "Evidence:", "Uncertainty:", "Required controls:"))


def test_ac05_old_configuration_keeps_working(repo):
    assert loader.load(repo.root).get("adaptive") == {
        "preference": "auto", "sensitive_paths": [], "workflow": ""}
    repo.run("init")
    installed = repo.tree()
    assert "adaptive:" not in repo.read("sindri.yaml")
    repo.run("configure", "--set", "adaptive.preference=factory")
    changed = {k for k, v in repo.tree().items() if installed.get(k) != v}
    assert changed == {"sindri.yaml"}


# --- configuration -------------------------------------------------------------------
@pytest.mark.parametrize("text, expected", [
    ("preference: odd", "adaptive.preference: must be auto or factory"),
    ("sensitive_paths: [../x]", "must not contain '..'"),
    ("sensitive_paths: x", "must be a list"),
    ("allow_odd: true", "adaptive.allow_odd: unknown option"),
])
def test_adaptive_configuration_is_validated(text, expected):
    with pytest.raises(SindriError, match=re.escape(expected)):
        loader.parse(f"version: 1\nadaptive: {{{text}}}\n")


@pytest.mark.parametrize("rule, path, match", [
    ("src/pricing", FILE, True), ("./src/pricing/", FILE, True), ("SRC/Pricing", FILE, True),
    (FILE, FILE, True), ("src/pric", FILE, False)])
def test_project_sensitive_paths(decide, rule, path, match):
    decision = decide("odd", config=f"adaptive: {{sensitive_paths: ['{rule}']}}\n", paths=[path])
    assert decision.rejected == match and ("sensitive_project" in codes(decision)) == match


def test_documented_assessment_is_valid(repo):
    text = (REPO / "docs/ROUTING.md").read_text(encoding="utf-8")
    data = json.loads(re.search(r"```json\n(.*?)```", text, re.DOTALL)[1])
    assert set(data["risks"]) == set(RISKS)
    repo.write(data["paths"][0])
    assert json.loads(send(repo, data, "--json"))["strategy"] == "odd"
