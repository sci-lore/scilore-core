"""Library location and settings (``scilore.toml`` at the root of a library folder)."""

from __future__ import annotations

import os
import tomllib
from dataclasses import dataclass, field
from pathlib import Path

CONFIG_NAME = "scilore.toml"
DEFAULT_HOME = Path.home() / "SciLore"

DEFAULT_CONFIG = """\
# SciLore library settings. Everything in this folder (SQLite index, Markdown notes, PDFs)
# is your knowledge base: back it up with git or Syncthing.

[library]
name = "{name}"

[network]
# Optional. Used for the Crossref polite pool and required by Unpaywall (open-access PDFs).
# email = "you@example.org"

[search]
# "none" = full-text (BM25) only. Install `scilore[semantic]` and set e.g.
# embedder = "fastembed:BAAI/bge-small-en-v1.5" for hybrid search.
embedder = "none"
"""


@dataclass
class Settings:
    root: Path
    name: str = "My library"
    email: str | None = None
    embedder: str = "none"
    extra: dict = field(default_factory=dict)

    @property
    def db_path(self) -> Path:
        return self.root / "scilore.db"

    @property
    def notes_dir(self) -> Path:
        return self.root / "notes"

    @property
    def pdf_dir(self) -> Path:
        return self.root / "pdfs"


def find_library_root(explicit: str | os.PathLike | None = None) -> Path:
    """Explicit path > $SCILORE_LIBRARY > nearest parent folder with scilore.toml > ~/SciLore."""
    if explicit:
        return Path(explicit).expanduser().resolve()
    env = os.environ.get("SCILORE_LIBRARY")
    if env:
        return Path(env).expanduser().resolve()
    cwd = Path.cwd().resolve()
    for p in (cwd, *cwd.parents):
        if (p / CONFIG_NAME).exists():
            return p
    return DEFAULT_HOME


def load_settings(root: Path) -> Settings:
    cfg_file = root / CONFIG_NAME
    data: dict = {}
    if cfg_file.exists():
        data = tomllib.loads(cfg_file.read_text(encoding="utf-8"))
    return Settings(
        root=root,
        name=data.get("library", {}).get("name", root.name),
        email=os.environ.get("SCILORE_EMAIL") or data.get("network", {}).get("email"),
        embedder=os.environ.get("SCILORE_EMBEDDER") or data.get("search", {}).get("embedder", "none"),
        extra=data,
    )


def write_default_config(root: Path, name: str) -> None:
    cfg = root / CONFIG_NAME
    if not cfg.exists():
        cfg.write_text(DEFAULT_CONFIG.format(name=name.replace('"', "'")), encoding="utf-8")
