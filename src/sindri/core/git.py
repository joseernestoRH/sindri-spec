"""Small, read-mostly wrapper around git. Never uses a shell."""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Optional

from sindri.errors import SindriError


def output(root: Path, *args: str) -> Optional[str]:
    """Output of a git command, or None when git is missing or the command fails."""
    try:
        done = subprocess.run(["git", "-C", str(root), *args], capture_output=True,
                              text=True, timeout=30, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return done.stdout if done.returncode == 0 else None


def _git(root: Path, *args: str) -> Optional[str]:
    text = output(root, *args)
    return None if text is None else text.strip()


def is_repo(root: Path) -> bool:
    return _git(root, "rev-parse", "--is-inside-work-tree") == "true"


def current_branch(root: Path) -> Optional[str]:
    return _git(root, "symbolic-ref", "--short", "HEAD")


def branches(root: Path) -> list[str]:
    """Local and already-fetched remote branch names, without the remote prefix."""
    local = _git(root, "for-each-ref", "--format=%(refname:short)", "refs/heads") or ""
    remote = _git(root, "for-each-ref", "--format=%(refname:lstrip=3)", "refs/remotes") or ""
    return sorted({b for b in (local + "\n" + remote).splitlines() if b})


def create_branch(root: Path, name: str) -> None:
    if _git(root, "checkout", "-b", name) is None:
        raise SindriError(f"git could not create the branch '{name}'.",
                          "Check `git status`, or use --no-branch.")
