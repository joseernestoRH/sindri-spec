"""The prompts must only mention commands, files and names that exist."""
import re
import shlex
from pathlib import Path

import pytest

import sindri
from sindri.cli import build_parser

PACKAGE = Path(sindri.__file__).parent
REPO = PACKAGE.parent.parent
COMMANDS = {p.stem for p in (PACKAGE / "prompts/commands").glob("*.md")}
GUIDES = {p.name for p in (PACKAGE / "prompts/guides").glob("*.md")}
TEXTS = [p for folder in ("prompts", "templates", "integrations", "profiles")
         for p in (PACKAGE / folder).rglob("*") if p.suffix in (".md", ".mdc", ".yaml")]
DOCS = [p for p in [*REPO.glob("*.md"), *(REPO / "docs").glob("*.md")]]


def subcommands(parser):
    for action in parser._actions:
        if hasattr(action, "choices") and isinstance(action.choices, dict):
            return action.choices
    return {}


@pytest.mark.parametrize("path", TEXTS + DOCS, ids=lambda p: p.name)
def test_references_exist(path):
    text = path.read_text(encoding="utf-8")
    for name in re.findall(r"/sindri\.([a-z]+)\b(?!\.md)", text):
        assert name in COMMANDS, f"/sindri.{name}"
    for name in re.findall(r"\.sindri/guides/([a-z-]+\.md)", text):
        assert name in GUIDES, name
    known = subcommands(build_parser())
    snippets = re.findall(r"`(sindri [^`\n]+)`", text)
    for block in re.findall(r"```(?:bash|console)\n(.*?)```", text, re.DOTALL):
        snippets += re.findall(r"(?m)^\s*(?:\$ )?(sindri .+)$", block)
    for snippet in snippets:
        words = [w for w in snippet.split("#")[0].split() if w]
        assert words[1].startswith("-") or words[1].startswith("<") or words[1] in known, snippet
        if words[1] not in known:
            continue
        parser = known[words[1]]
        nested = subcommands(parser)
        if nested and len(words) > 2:
            assert words[2] in nested, snippet
            parser = nested[words[2]]
        flags = {o for a in parser._actions for o in a.option_strings}
        for flag in re.findall(r"(?<![\w-])(--[a-z-]+)", snippet):
            assert flag in flags, f"{flag} in {snippet}"


@pytest.mark.parametrize("path", [p for p in PACKAGE.rglob("*") if p.is_file() and "__pycache__" not in str(p)],
                         ids=lambda p: str(p.relative_to(PACKAGE)))
def test_package_has_no_inherited_names_or_local_paths(path):
    text = path.read_text(encoding="utf-8")
    assert not re.search(r"(?i)spec-kitt|telemetry|newrelic|/Users/|/home/", text)


def test_every_stage_has_a_command():
    assert {"constitution", "specify", "clarify", "plan", "tasks", "implement", "validate",
            "review", "deliver"} <= COMMANDS


def test_task_example_is_a_valid_work_unit_file():
    import json

    from sindri.core.workunits import validate
    text = (PACKAGE / "prompts/commands/tasks.md").read_text(encoding="utf-8")
    assert validate(json.loads(re.search(r"```json\n(.*?)```", text, re.DOTALL)[1])) == []


def test_shell_examples_are_parseable():
    for path in TEXTS:
        for snippet in re.findall(r"`(sindri [^`\n]+)`", path.read_text(encoding="utf-8")):
            shlex.split(snippet)
