"""Install Sindri in a copy of every example, as a user would."""
import shutil

import pytest

from conftest import EXAMPLES

IGNORED = shutil.ignore_patterns("node_modules", ".next", "target", ".sindri", "__pycache__")
CASES = {
    "spring-boot-api": ("java-spring", "mvn -B test"),
    "go-service": ("go", "go test ./..."),
    "nextjs-app": ("nextjs", "npm test"),
    "existing-cursor-rules": ("python", "python3 -m unittest discover -s tests"),
    "adaptive": ("python", "python3 -m unittest discover -s tests"),
    "factory-small": ("python", "python3 -m unittest discover -s tests"),
    "factory-monorepo": ("python", "python3 -m unittest discover -s tests"),
    "factory-modules": ("python", "python3 -m unittest discover -s tests"),
}


def copy(project, name, with_config=True):
    shutil.copytree(EXAMPLES / name, project.root, dirs_exist_ok=True, ignore=IGNORED)
    if not with_config:
        (project.root / "sindri.yaml").unlink()


def test_every_example_is_covered():
    assert {p.name for p in EXAMPLES.iterdir() if p.is_dir()} == set(CASES)


@pytest.mark.parametrize("name", CASES)
def test_install_update_and_uninstall(project, name):
    copy(project, name)
    before = project.tree()
    project.run("init")
    installed = project.tree()
    assert {k: installed[k] for k in before} == before
    assert (project.root / ".cursor/commands/sindri.specify.md").is_file()
    project.run("init")
    project.run("update")
    assert project.tree() == installed
    assert CASES[name][1] in project.run("run", "test", "--dry-run")
    project.run("uninstall")
    assert project.tree() == before


@pytest.mark.parametrize("name", CASES)
def test_profile_is_detected_without_config(project, name):
    copy(project, name, with_config=False)
    project.run("init")
    assert f"- {CASES[name][0]}\n" in project.read("sindri.yaml")


def test_go_example_is_traceable(project):
    copy(project, "go-service")
    project.run("check", "--stage", "implement", "--feature", "1")
    assert all(row["done"] and row["tests"] for row in project.json("trace", "--feature", "1"))
