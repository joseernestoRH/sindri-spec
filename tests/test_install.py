import json

import pytest

from sindri.core.paths import safe_join
from sindri.errors import SindriError


def test_init_from_empty_directory(project):
    project.run("init")
    assert "version: 1" in project.read("sindri.yaml")
    assert (project.root / ".cursor/rules/sindri-core.mdc").is_file()


def test_init_is_idempotent(project):
    project.write("go.mod", "module x")
    project.run("init")
    before = project.tree()
    assert "0 created, 0 updated, 0 removed" in project.run("init")
    assert project.tree() == before


def test_dry_run_writes_nothing(project):
    project.run("init", "--dry-run")
    assert project.tree() == {}


def test_existing_cursor_files_are_preserved(project):
    mine = {".cursor/rules/team.mdc": "team", ".cursor/commands/deploy.md": "deploy",
            ".cursor/rules/sindri-core.mdc": "mine, same name", ".gitignore": "x"}
    for name, text in mine.items():
        project.write(name, text)
    assert "Left untouched" in project.run("init")
    project.run("update")
    project.run("uninstall")
    assert {k: v.decode() for k, v in project.tree().items() if k in mine} == mine


def test_edited_file_survives_update_and_uninstall(project):
    project.run("init")
    project.write(".cursor/rules/sindri-core.mdc", "edited")
    project.run("update")
    assert project.read(".cursor/rules/sindri-core.mdc") == "edited"
    assert "was edited by you" in project.run("doctor", code=project_doctor_code())
    project.run("uninstall")
    assert project.read(".cursor/rules/sindri-core.mdc") == "edited"


def project_doctor_code():
    import shutil
    return 0 if shutil.which("sindri") else 1


def test_force_makes_a_backup(project):
    project.run("init")
    project.write(".cursor/rules/sindri-core.mdc", "edited")
    project.run("update", "--force")
    assert project.read(".cursor/rules/sindri-core.mdc") != "edited"
    backups = list((project.root / ".sindri/backups").rglob("sindri-core.mdc"))
    assert [b.read_text() for b in backups] == ["edited"]


def test_update_replaces_old_and_removes_retired_files(project):
    import hashlib
    project.run("init")
    old = project.write(".cursor/rules/sindri-core.mdc", "old version")
    project.write(".cursor/commands/sindri.retired.md", "gone")
    manifest = json.loads(project.read(".sindri/manifest.json"))
    manifest["files"][".cursor/rules/sindri-core.mdc"] = hashlib.sha256(b"old version").hexdigest()
    manifest["files"][".cursor/commands/sindri.retired.md"] = hashlib.sha256(b"gone").hexdigest()
    project.write(".sindri/manifest.json", json.dumps(manifest))
    project.run("update")
    assert old.read_text() != "old version"
    assert not (project.root / ".cursor/commands/sindri.retired.md").exists()


def test_uninstall_keeps_user_work(project):
    project.run("init")
    project.run("feature", "new", "Money transfers")
    project.run("artifact", "constitution")
    project.run("uninstall")
    left = set(project.tree())
    assert {"sindri.yaml", ".sindri/constitution.md", "specs/001-money-transfers/spec.md"} <= left
    assert not any(name.startswith(".cursor") for name in left)


def test_disabling_cursor_removes_only_its_files(project):
    project.write(".cursor/rules/team.mdc", "team")
    project.run("init")
    project.run("configure", "--set", "integrations.cursor.enabled=false", "--force")
    assert [n for n in project.tree() if n.startswith(".cursor")] == [".cursor/rules/team.mdc"]


def test_configure_set_keeps_file_when_invalid(project):
    project.run("init")
    before = project.read("sindri.yaml")
    project.run("configure", "--set", "quality.require_tests=maybe", code=2)
    assert project.read("sindri.yaml") == before


def test_configure_does_not_drop_comments(project):
    project.write("sindri.yaml", "version: 1\nrules: # important\n- x\n")
    project.run("configure", "--set", "project.name=y", code=1)
    assert "# important" in project.read("sindri.yaml")


def test_existing_config_is_never_rewritten_by_init(project):
    project.write("sindri.yaml", "version: 1 # mine\n")
    project.run("init")
    assert project.read("sindri.yaml") == "version: 1 # mine\n"


def test_monorepo_modules_get_scoped_rules(project):
    project.write("apps/api/pom.xml", "spring-boot")
    project.write("apps/web/package.json", '{"dependencies": {"next": "1"}}')
    project.write("apps/web/tsconfig.json", "{}")
    project.run("init")
    assert "globs: apps/api/**" in project.read(".cursor/rules/sindri-module-api.mdc")
    assert "next" in project.read(".cursor/rules/sindri-module-web.mdc").lower()


def test_commands_work_from_a_subdirectory(project):
    project.run("init")
    project.write("a/b/c.txt")
    project.cd("a/b")
    project.run("feature", "new", "Money transfers")
    assert (project.root / "specs/001-money-transfers/spec.md").is_file()


def test_outside_a_project_the_error_is_clear(project):
    project.run("status", code=1)
    assert "sindri init" in project.err


def test_symlink_cannot_escape_the_project(project, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (project.root / ".cursor").symlink_to(outside)
    project.run("init", code=1)
    assert list(outside.iterdir()) == []


@pytest.mark.parametrize("path", ["../x", "/etc/passwd", "a/../../x", "~/x", "C:\\x", ""])
def test_unsafe_paths_are_rejected(path, tmp_path):
    with pytest.raises(SindriError):
        safe_join(tmp_path, path)


def test_corrupt_manifest_is_explained(project):
    project.run("init")
    project.write(".sindri/manifest.json", "{")
    project.run("update", code=1)
    assert "corrupt" in project.err
