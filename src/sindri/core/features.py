"""Features: one numbered directory under the specs path for each change."""
from __future__ import annotations

import os
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from sindri.config.loader import Config
from sindri.core import git, templates
from sindri.core.paths import STATE_DIR, atomic_write
from sindri.errors import SindriError

ID_RE = re.compile(r"^(\d{3,})-[a-z0-9]+(?:-[a-z0-9]+)*$")
STOP_WORDS = set("a an and the to for of in on at by with from is are be i we want need add "
                 "el la los las un una de del para por con en y que quiero agregar".split())


@dataclass
class Feature:
    id: str
    dir: Path

    def path(self, name: str) -> Path:
        return self.dir / name


def slugify(text: str, max_words: int = 4) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode().lower()
    words = re.findall(r"[a-z0-9]+", plain)
    kept = [w for w in words if w not in STOP_WORDS] or words
    return "-".join(kept[:max_words])[:60].strip("-")


def list_features(config: Config) -> list[Feature]:
    if not config.specs_dir.is_dir():
        return []
    dirs = [d for d in config.specs_dir.iterdir() if d.is_dir() and ID_RE.match(d.name)]
    return [Feature(d.name, d) for d in sorted(dirs, key=lambda d: (int(d.name.split("-")[0]), d.name))]


def get(config: Config, feature_id: str) -> Feature:
    """Find a feature by full id or by number."""
    features = list_features(config)
    if feature_id.isdigit():
        hits = [f for f in features if int(f.id.split("-")[0]) == int(feature_id)]
    else:
        hits = [f for f in features if f.id == feature_id]
    if len(hits) == 1:
        return hits[0]
    if hits:
        raise SindriError(f"Several features share the number {feature_id}: "
                          + ", ".join(f.id for f in hits), "Use the full feature id.")
    raise SindriError(f"Feature '{feature_id}' does not exist in {config.get('paths.specs')}/.",
                      "Run `sindri feature list` to see the available ones.")


def current(config: Config, explicit: Optional[str] = None) -> Feature:
    """Resolve the active feature: argument, SINDRI_FEATURE, git branch, last selected."""
    requested = explicit or os.environ.get("SINDRI_FEATURE")
    if requested:
        return get(config, requested)
    known = {f.id: f for f in list_features(config)}
    branch = git.current_branch(config.root)
    if branch in known:
        return known[branch]
    marker = _marker(config)
    selected = marker.read_text(encoding="utf-8").strip() if marker.is_file() else ""
    if selected in known:
        return known[selected]
    raise SindriError("There is no active feature.",
                      "Create one with `sindri feature new \"...\"` or pick one with "
                      "`sindri feature use <id>`.")


def select(config: Config, feature: Feature) -> None:
    atomic_write(_marker(config), feature.id + "\n")


def create(config: Config, description: str, name: Optional[str] = None,
           branch: Optional[bool] = None) -> tuple[Feature, bool]:
    """Create the directory and spec.md. Returns the feature and whether a branch was made."""
    if not description.strip():
        raise SindriError("Describe the feature in one sentence.")
    slug = slugify(name or description)
    if not slug:
        raise SindriError("The name needs at least one letter or number.", "Use --name.")
    in_repo = git.is_repo(config.root)
    taken = [f.id for f in list_features(config)] + (git.branches(config.root) if in_repo else [])
    numbers = [int(m.group(1)) for m in map(ID_RE.match, taken) if m]
    feature_id = f"{max(numbers, default=0) + 1:03d}-{slug}"
    feature = Feature(feature_id, config.specs_dir / feature_id)

    wants_branch = config.get("git.create_branch") if branch is None else branch
    made_branch = bool(wants_branch and in_repo)
    if made_branch:
        git.create_branch(config.root, feature_id)
    templates.create(config.root, feature.path("spec.md"), "spec.md",
                     {"feature_id": feature_id, "title": name or description.strip().splitlines()[0],
                      "input": description.strip()})
    select(config, feature)
    return feature, made_branch


def _marker(config: Config) -> Path:
    return config.root / STATE_DIR / "current"
