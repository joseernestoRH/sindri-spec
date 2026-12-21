import json
import os
import subprocess
from pathlib import Path

import pytest

from sindri.cli import main

EXAMPLES = Path(__file__).resolve().parent.parent / "examples"


class Project:
    """A temporary project driven through the real CLI entry point."""

    def __init__(self, root, capsys, monkeypatch):
        self.root, self._capsys, self._monkeypatch = root, capsys, monkeypatch
        self.cd(".")

    def cd(self, relative):
        self._monkeypatch.chdir(self.root / relative)

    def write(self, name, text=""):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def read(self, name):
        return (self.root / name).read_text(encoding="utf-8")

    def run(self, *args, code=0):
        self._capsys.readouterr()
        try:
            result = main(list(args))
        except SystemExit as exc:
            result = exc.code
        out = self._capsys.readouterr()
        self.err = out.err
        assert result == code, f"sindri {' '.join(args)} -> {result}\n{out.out}\n{out.err}"
        return out.out

    def json(self, *args, code=0):
        return json.loads(self.run(*args, "--json", code=code))

    def git(self, *args):
        subprocess.run(["git", *args], cwd=self.root, check=True, capture_output=True)

    def tree(self):
        return {str(p.relative_to(self.root)): p.read_bytes()
                for p in self.root.rglob("*") if p.is_file() and ".git/" not in str(p)}


@pytest.fixture
def project(tmp_path, capsys, monkeypatch):
    monkeypatch.delenv("SINDRI_FEATURE", raising=False)
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
    for role in ("AUTHOR", "COMMITTER"):
        monkeypatch.setenv(f"GIT_{role}_NAME", "Test")
        monkeypatch.setenv(f"GIT_{role}_EMAIL", "test@example.com")
    root = tmp_path / "my project"
    root.mkdir()
    return Project(root, capsys, monkeypatch)
