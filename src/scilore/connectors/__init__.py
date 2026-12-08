"""Connector registry: built-ins plus anything registered under the ``scilore.connectors`` entry point."""

from __future__ import annotations

from importlib.metadata import entry_points

from .arxiv import ArxivConnector
from .base import Connector, PaperMeta
from .crossref import CrossrefConnector
from .semanticscholar import SemanticScholarConnector
from .unpaywall import UnpaywallConnector
from .webpage import WebpageConnector

BUILTIN: list[type[Connector]] = [
    ArxivConnector, CrossrefConnector, SemanticScholarConnector, UnpaywallConnector, WebpageConnector,
]


def available() -> list[type[Connector]]:
    classes = list(BUILTIN)
    for ep in entry_points(group="scilore.connectors"):
        try:
            cls = ep.load()
        except Exception:  # a broken plugin must not break the core
            continue
        if isinstance(cls, type) and issubclass(cls, Connector):
            classes.append(cls)
    return sorted(classes, key=lambda c: c.priority)


def load_all(email: str | None = None, disabled: set[str] | None = None) -> list[Connector]:
    disabled = disabled or set()
    return [cls(email=email) for cls in available() if cls.name not in disabled]


__all__ = ["Connector", "PaperMeta", "available", "load_all"]
