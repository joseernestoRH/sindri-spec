"""Context budget, local metrics and the savings benchmark. AC names belong to SS-005."""
import json
from pathlib import Path

import pytest

from sindri.config import loader
from sindri.core import budget, context, metrics
from sindri.errors import SindriError

REPO = Path(__file__).resolve().parent.parent


@pytest.fixture
def repo(project):
    project.write("sindri.yaml", "version: 1\n")
    project.write("src/pricing/discount.py", "def apply():\n    return 1\n")
    project.write("tests/test_discount.py", "def test_apply():\n    assert True\n")
    project.write(".sindri/constitution.md", "Prices are integers.\n")
    for index in range(25):
        project.write(f"noise/file{index}.py", "N = 1\n" + "# pad\n" * 30)
    project.write(".env", "SECRET=do-not-export\n")
    project.write("notes.bin", "a\0b")
    (project.root / "node_modules").mkdir()
    project.write("node_modules/pkg.js", "module.exports = 1\n")
    return project


def bundle(repo, *paths, **limits):
    config = loader.load(repo.root)
    return budget.build(config, list(paths), overrides=limits or None)


def test_ac01_small_task_in_a_large_repo_stays_inside_the_budget(repo):
    first = bundle(repo, "src/pricing/discount.py", max_tokens=800, max_bytes=4000, max_files=4)
    second = bundle(repo, "src/pricing/discount.py", max_tokens=800, max_bytes=4000, max_files=4)
    paths = [item["path"] for item in first["included"] if item["path"]]
    assert paths == [item["path"] for item in second["included"] if item["path"]]
    assert "src/pricing/discount.py" in paths and "tests/test_discount.py" in paths
    assert not any(path.startswith("noise/") for path in paths)
    assert first["estimated_tokens"] <= 800 and first["bytes"] <= 4000
    assert len(paths) <= 4
    assert first["bundle_hash"] == second["bundle_hash"]
    assert first["estimator"] == "ceil(utf8_bytes / 4)"
    assert first["actual_tokens"] is None and first["actual_tokens_status"] == "unknown"


def test_ac02_mandatory_overflow_keeps_every_control(repo):
    repo.write("sindri.yaml", "version: 1\nrules:\n- " + ("Keep this rule. " * 80) + "\n")
    with pytest.raises(SindriError, match="mandatory rules"):
        bundle(repo, "src/pricing/discount.py", max_tokens=20, max_bytes=80, max_files=4)
    repo.run("context", "--bundle", "--path", "src/pricing/discount.py",
             "--max-tokens", "20", "--max-bytes", "80", code=1)
    assert "No control was omitted" in repo.err
    assert "Keep this rule" in context.full(loader.load(repo.root))


def test_ac03_secrets_binaries_and_escapes_are_not_exported(repo, tmp_path):
    outside = tmp_path / "outside.txt"
    outside.write_text("outside\n", encoding="utf-8")
    (repo.root / "link.txt").symlink_to(outside)
    data = repo.json("context", "--bundle", "--path", "src/pricing/discount.py",
                     "--path", ".env", "--path", "notes.bin", "--path", "node_modules/pkg.js",
                     "--path", "link.txt")
    exported = json.dumps(data)
    assert "do-not-export" not in exported and "SECRET=" not in exported
    reasons = {item["path"]: item["reason"] for item in data["omitted"]}
    assert reasons[".env"] == "secret"
    assert reasons["notes.bin"] == "binary"
    assert reasons["node_modules/pkg.js"] == "ignored"
    assert reasons["link.txt"] == "symlink"
    before = data["bundle_hash"]
    repo.write("src/pricing/discount.py", "def apply():\n    return 2\n")
    after = repo.json("context", "--bundle", "--path", "src/pricing/discount.py")
    assert after["bundle_hash"] != before
    repo.run("context", "--bundle", "--path", "../outside.txt", code=1)


def test_ac04_metrics_stay_local_and_unknown_usage_is_not_invented(repo):
    repo.run("context", "--bundle", "--path", "src/pricing/discount.py")
    assert not (repo.root / ".sindri/metrics").exists()
    repo.write("sindri.yaml", "version: 1\nmetrics: {enabled: true}\n")
    shown = repo.json("context", "--bundle", "--path", "src/pricing/discount.py")
    assert shown["actual_tokens"] is None and shown["actual_tokens_status"] == "unknown"
    assert "cost" not in shown or shown.get("cost") is None
    files = list((repo.root / ".sindri/metrics").glob("*.json"))
    assert len(files) == 1
    saved = json.loads(files[0].read_text(encoding="utf-8"))
    assert saved["estimated_tokens"] == shown["estimated_tokens"]
    assert saved["actual_tokens"] is None and saved["actual_tokens_status"] == "unknown"
    assert saved["cost"] is None
    assert "def apply" not in files[0].read_text(encoding="utf-8")
    provided = repo.json("context", "--bundle", "--path", "src/pricing/discount.py",
                         "--actual-tokens", "12")
    assert provided["actual_tokens"] == 12 and provided["actual_tokens_status"] == "provided"
    assert provided["estimated_tokens"] != 12 or provided["estimator"]


def test_ac05_benchmark_is_reproducible_and_separates_estimates(repo):
    first = repo.json("benchmark")
    second = repo.json("benchmark")
    assert len(first["cases"]) >= 10
    assert {case["kind"] for case in first["cases"]} >= {"simple", "high-risk", "ambiguous", "business"}
    assert first["method"]["actual_tokens"].startswith("unknown")
    assert first["summary"]["actual_tokens_status"] == "unknown"
    assert first["summary"]["cost"] is None
    assert "B11" in first["summary"]["failed_runs"]
    assert first["summary"]["critical_regressions"] == []
    stable = ("id", "kind", "strategy", "validation", "failed")
    assert [{k: case[k] for k in stable} for case in first["cases"]] == [
        {k: case[k] for k in stable} for case in second["cases"]]
    assert [case["sdd"]["estimated_tokens"] for case in first["cases"]] == [
        case["sdd"]["estimated_tokens"] for case in second["cases"]]
    assert all(case["sdd"]["actual_tokens"] is None for case in first["cases"])
    odd = [case for case in first["cases"] if case["strategy"] == "odd" and not case["failed"]]
    assert odd and all(case["adaptive"]["estimated_tokens"] < case["sdd"]["estimated_tokens"]
                       for case in odd)
    text = repo.run("benchmark")
    assert "Actual model tokens: unknown" in text
    assert "not Cursor usage" in text


def test_ac06_legacy_context_is_unchanged(repo):
    config = loader.load(repo.root)
    assert repo.run("context") == context.full(config)
    assert repo.run("context", "--file", "src/pricing/discount.py") == context.full(
        config, config.module_for("src/pricing/discount.py"))
    assert "adaptive:" not in repo.read("sindri.yaml")
    assert loader.load(repo.root).get("metrics.enabled") is False


def test_metrics_sanitize_drops_prompt_text():
    clean = metrics.sanitize({"estimated_tokens": 4, "prompt": "secret", "actual_tokens": "nope"})
    assert "prompt" not in clean and clean["actual_tokens_status"] == "unknown"


@pytest.mark.parametrize("text, expected", [
    ("max_tokens: 0", "context.max_tokens: must be a positive whole number"),
    ("enabled: maybe", "metrics.enabled: must be true or false"),
])
def test_budget_configuration_is_validated(text, expected):
    key = "metrics" if text.startswith("enabled") else "context"
    with pytest.raises(Exception, match=expected):
        loader.parse(f"version: 1\n{key}: {{{text}}}\n")
