import pytest

from sindri.config import loader, profiles
from sindri.config.schema import DEFAULTS
from sindri.errors import ConfigError


def problems(text):
    with pytest.raises(ConfigError) as info:
        loader.parse(text)
    return str(info.value)


def test_minimal_config_gets_defaults(tmp_path):
    config = loader.resolve(loader.parse("version: 1\n"), tmp_path)
    assert config.get("project.name") == tmp_path.name
    assert config.get("paths.specs") == "specs"
    assert config.get("quality.require_tests") is True


def test_resolving_does_not_change_the_defaults(tmp_path):
    before = repr(DEFAULTS)
    loader.resolve(loader.parse("version: 1\nprofiles: [java-spring]\nrules: [x]\n"), tmp_path)
    assert repr(DEFAULTS) == before


@pytest.mark.parametrize("text, expected", [
    ("", "version: is required"),
    ("version: 2", "version: must be 1"),
    ("- a", "must be a mapping"),
    ("version: 1\nqualty: {}", "Did you mean 'quality'?"),
    ("version: 1\nquality: {require_tests: 'yes'}", "quality.require_tests: must be true or false"),
    ("version: 1\npaths: {specs: ../out}", "must not contain '..'"),
    ("version: 1\npaths: {specs: /etc}", "must be relative"),
    ("version: 1\npaths: {specs: 'C:\\x'}", "must be relative"),
    ("version: 1\ncommands: {test: 'a && b'}", "shell operator '&&'"),
    ("version: 1\ncommands: {test: 'a \"b'}", "cannot be parsed"),
    ("version: 1\nmodules: [{name: a}]", "modules[0].path: is required"),
    ("version: 1\nmodules: [{name: a, path: a}, {name: a, path: b}]", "'a' is repeated"),
    ("version: 1\nintegrations: {other: {enabled: true}}", "integrations.other: unknown option"),
    ("version: 1\na: [", "line 2"),
])
def test_invalid_config_is_explained(text, expected):
    assert expected in problems(text)


def test_every_problem_is_reported_at_once():
    text = problems("version: 1\nfoo: 1\nrules: 3\npaths: {docs: ''}")
    assert all(k in text for k in ("foo", "rules", "paths.docs"))


def test_yaml_tags_are_never_executed():
    problems("version: 1\nrules: !!python/object/apply:os.system ['echo hi']")


@pytest.mark.parametrize("name", sorted(profiles.profile_files(None)))
def test_builtin_profiles_resolve(name, tmp_path):
    config = loader.resolve({"version": 1, "profiles": [name]}, tmp_path)
    assert config.get("stack.languages")


@pytest.mark.parametrize("files, expected", [
    ({"pom.xml": "<a>spring-boot</a>"}, "java-spring"),
    ({"pom.xml": "<a>io.quarkus</a>"}, "java-quarkus"),
    ({"pom.xml": "<a/>"}, "java"),
    ({"go.mod": "module x"}, "go"),
    ({"pyproject.toml": ""}, "python"),
    ({"package.json": '{"dependencies": {"next": "15", "react": "19"}}', "tsconfig.json": "{}"},
     "nextjs typescript"),
    ({"package.json": '{"dependencies": {"@nestjs/core": "11"}}', "tsconfig.json": "{}"}, "nestjs"),
    ({"package.json": "{}", "angular.json": "{}", "tsconfig.json": "{}"}, "angular"),
    ({"package.json": "{}"}, "node"),
    ({"App.sln": ""}, "dotnet"),
])
def test_detection(files, expected, tmp_path):
    for name, text in files.items():
        (tmp_path / name).write_text(text)
    assert profiles.detect(tmp_path, tmp_path) == expected.split()


def test_new_technology_needs_no_core_change(tmp_path):
    folder = tmp_path / ".sindri" / "profiles"
    folder.mkdir(parents=True)
    (folder / "rust.yaml").write_text(
        "name: rust\ndescription: Rust\ndetect: [{if_file: Cargo.toml}]\n"
        "stack: {languages: [rust]}\ncommands: {test: cargo test}\n")
    (tmp_path / "Cargo.toml").write_text("")
    assert profiles.detect(tmp_path, tmp_path) == ["rust"]
    assert loader.resolve({"version": 1, "profiles": ["rust"]}, tmp_path).get("commands") == {
        "test": "cargo test"}


def test_profile_cycles_are_rejected(tmp_path):
    folder = tmp_path / ".sindri" / "profiles"
    folder.mkdir(parents=True)
    for name, parent in (("a", "b"), ("b", "a")):
        (folder / f"{name}.yaml").write_text(f"name: {name}\nextends: {parent}\n")
    with pytest.raises(Exception, match="in a loop"):
        loader.resolve({"version": 1, "profiles": ["a"]}, tmp_path)


def test_user_values_win_over_profiles(tmp_path):
    raw = loader.parse("version: 1\nprofiles: [go]\ncommands: {test: make test}\n"
                       "paths: {source: [app]}\nrules: [Mine]\n")
    config = loader.resolve(raw, tmp_path)
    assert config.get("commands.test") == "make test"
    assert config.get("paths.source") == ["app"]
    assert "Mine" in config.get("rules") and len(config.get("rules")) > 1


def test_modules_are_isolated(tmp_path):
    raw = loader.parse("version: 1\nmodules:\n- {name: api, path: apps/api, profiles: [java-spring]}\n"
                       "- {name: web, path: apps/web, profiles: [nextjs]}\n")
    config = loader.resolve(raw, tmp_path)
    assert config.module("api").data["stack"]["languages"] == ["java"]
    assert "java" not in config.module("web").data["stack"]["languages"]
    assert config.module_for("apps/web/src/a.ts").name == "web"
    assert config.module_for("apps/website/a.ts") is None


def test_shared_parent_does_not_undo_a_specific_profile(tmp_path):
    alone = loader.resolve({"version": 1, "profiles": ["nextjs"]}, tmp_path)
    both = loader.resolve({"version": 1, "profiles": ["nextjs", "typescript"]}, tmp_path)
    assert both.get("paths") == alone.get("paths")
