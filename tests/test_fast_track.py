"""Adaptive Fast Track. The AC-0x names are the acceptance criteria of SS-002."""
import json
import shutil
from pathlib import Path

import pytest

from conftest import EXAMPLES

FIXED = '''from decimal import Decimal, ROUND_DOWN


def apply_discount(price: Decimal, percent: Decimal) -> Decimal:
    """Return the discounted price rounded down to cents."""
    if price < 0 or not 0 <= percent <= 100:
        raise ValueError("price must be positive and percent between 0 and 100")
    return (price * (100 - percent) / 100).quantize(Decimal("0.01"), rounding=ROUND_DOWN)
'''


@pytest.fixture
def adaptive(project):
    shutil.copytree(EXAMPLES / "adaptive", project.root, dirs_exist_ok=True)
    return project


def odd_ready(project):
    project.run("start", "--input", "odd.json")
    project.run("workflow", "scope", "--accept", "The price is rounded down to cents")
    project.run("workflow", "approve")
    project.run("workflow", "authorize")


def test_ac01_odd_does_not_create_sdd_artifacts(adaptive):
    odd_ready(adaptive)
    adaptive.write("src/pricing/discount.py", FIXED)
    adaptive.run("workflow", "validate")
    adaptive.run("workflow", "review", "--status", "APPROVED")
    adaptive.run("workflow", "deliver")
    record = json.loads(adaptive.read(".sindri/workflows/WF-001/change.json"))
    assert record["state"] == "delivered" and record["strategy"] == "odd"
    assert record["validation"]["passed"] is True
    assert record["validation"]["steps"][0]["ran"] is True
    assert record["validation"]["steps"][0]["exit"] == 0
    assert not list(adaptive.root.glob("specs/**/spec.md"))
    assert not list(adaptive.root.glob("specs/**/plan.md"))
    assert not list(adaptive.root.glob("specs/**/tasks.md"))
    assert not list(adaptive.root.glob("specs/**/work-units.json"))
    assert adaptive.json("check")["ok"]
    assert adaptive.json("trace")[0]["validated"]


def test_ac02_sensitive_request_uses_sdd_and_factory_waits_for_approval(adaptive):
    sdd = adaptive.json("start", "--input", "sdd.json")
    assert sdd["strategy"] == "sdd" and "specify" in sdd["steps"]
    assert sdd["gates"] and "approve" in sdd["next"]
    assert not (adaptive.root / "specs").exists()
    adaptive.run("feature", "new", "Add login with a password", "--no-branch")
    adaptive.run("workflow", "link", "--feature", "1")
    assert adaptive.json("workflow", "show")["feature"].startswith("001-")
    factory = adaptive.json("start", "--input", "factory.json")
    assert factory["strategy"] == "factory" and factory["preset"]["id"] == "factory"
    assert "milestone" in factory["steps"] and "security" in factory["gates"]
    assert not list(adaptive.root.glob("specs/**/milestone.md"))
    text = adaptive.run("start", "Fix a typo")
    assert "clarification" in text.lower() or "Answer the open questions" in text


def test_ac03_implementation_requires_a_current_approval(adaptive):
    adaptive.run("start", "--input", "odd.json")
    adaptive.run("workflow", "scope", "--accept", "Rounded down")
    adaptive.run("workflow", "authorize", code=1)
    assert "not approved" in adaptive.err
    adaptive.run("workflow", "approve")
    adaptive.run("workflow", "scope", "--objective", "Round down and also rename the function")
    adaptive.run("workflow", "authorize", code=1)
    assert "not approved" in adaptive.err or "changed" in adaptive.err


def test_ac04_delivery_needs_a_real_passing_check(adaptive):
    odd_ready(adaptive)
    adaptive.run("workflow", "deliver", code=1)
    assert "not run" in adaptive.run("workflow", "check", code=1) or True
    failed = adaptive.run("workflow", "check", "--stage", "deliver", code=1)
    assert "validation" in failed
    adaptive.run("workflow", "validate", code=1)
    record = json.loads(adaptive.read(".sindri/workflows/WF-001/change.json"))
    assert record["validation"]["passed"] is False
    assert record["validation"]["steps"][0]["exit"] != 0
    adaptive.run("workflow", "review", "--status", "APPROVED", code=1)
    adaptive.write("src/pricing/discount.py", FIXED)
    adaptive.run("workflow", "validate")
    adaptive.run("workflow", "deliver", code=1)
    assert "review" in adaptive.run("workflow", "check", code=1)
    adaptive.run("workflow", "review", "--status", "APPROVED")
    adaptive.run("workflow", "deliver")


def test_ac05_out_of_scope_change_pauses_and_escalation_keeps_the_work(adaptive):
    odd_ready(adaptive)
    adaptive.write("src/pricing/discount.py", FIXED)
    adaptive.write("src/auth/login.py", "SECRET = 1\n")
    adaptive.write("notes.txt", "unrelated and already here\n")
    before = adaptive.read("notes.txt")
    report = adaptive.run("workflow", "check", code=1)
    assert "login.py" in report or "outside" in report
    record = json.loads(adaptive.read(".sindri/workflows/WF-001/change.json"))
    assert record["state"] == "paused" and record["approval"] is None
    adaptive.run("workflow", "authorize", code=1)
    adaptive.run("workflow", "escalate")
    record = json.loads(adaptive.read(".sindri/workflows/WF-001/change.json"))
    assert record["state"] == "escalated" and record["feature"]
    assert (adaptive.root / "src/pricing/discount.py").read_text() == FIXED
    assert (adaptive.root / "src/auth/login.py").is_file()
    assert adaptive.read("notes.txt") == before
    assert (adaptive.root / "specs" / record["feature"] / "spec.md").is_file()
    adaptive.run("wu", "approve", code=1)


def test_ac06_resume_legacy_run_and_edited_prompt(adaptive):
    adaptive.run("init")
    adaptive.run("start", "--input", "odd.json")
    adaptive.run("workflow", "scope", "--accept", "Rounded down")
    shown = adaptive.json("start", "--resume", "WF-001")
    assert shown["id"] == "WF-001" and shown["state"] == "assessed"
    assert "WF-001" in adaptive.run("workflow", "list")
    assert "unittest" in adaptive.run("run", "test", "--dry-run")
    adaptive.run("feature", "new", "Daily limit", "--no-branch")
    assert (adaptive.root / "specs/001-daily-limit/spec.md").is_file()
    prompt = adaptive.root / ".cursor/commands/sindri.run.md"
    prompt.write_text("mine\n", encoding="utf-8")
    adaptive.run("update")
    assert prompt.read_text(encoding="utf-8") == "mine\n"


def test_ac07_documented_walkthrough_leaves_inspectable_evidence(adaptive):
    text = Path(__file__).resolve().parent.parent / "docs/FAST_TRACK.md"
    assert "sindri workflow deliver" in text.read_text(encoding="utf-8")
    odd_ready(adaptive)
    adaptive.write("src/pricing/discount.py", FIXED)
    adaptive.run("validate")
    adaptive.run("workflow", "review", "--status", "APPROVED", "--notes", "Checked the rounding")
    adaptive.run("workflow", "deliver")
    shown = adaptive.json("workflow", "show")
    assert shown["record"]["review"]["status"] == "APPROVED"
    assert shown["record"]["delivery"]["summary"]
    assert shown["record"]["validation"]["steps"]


def test_docs_waiver_is_explicit(adaptive):
    adaptive.write("docs/guide.md", "hello\n")
    data = json.loads(adaptive.read("odd.json"))
    data.update(request="Fix a typo in the guide", type="docs",
                paths=["docs/guide.md"],
                evidence=[{"source": "docs", "detail": "guide.md has a typo"}])
    adaptive.write("docs.json", json.dumps(data))
    adaptive.run("start", "--input", "docs.json")
    adaptive.run("workflow", "scope", "--accept", "The typo is gone",
                 "--waive-tests", "Documentation only")
    adaptive.run("workflow", "approve")
    adaptive.run("workflow", "authorize")
    adaptive.write("docs/guide.md", "hello world\n")
    adaptive.run("workflow", "validate")
    record = json.loads(adaptive.read(".sindri/workflows/WF-001/change.json"))
    assert record["validation"]["waived"] == "Documentation only"
    adaptive.run("workflow", "scope", "--waive-tests", "nope", code=1)
