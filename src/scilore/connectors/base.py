"""Connector interface. A connector is one class with up to three capabilities:

* ``resolve(ref)``  — turn an identifier into paper metadata (arXiv, Crossref, ...)
* ``enrich(entity)`` — add identifiers/data to an existing entity (Semantic Scholar, HF Hub, GitHub, ...)
* ``watch(query)``  — yield new items for subscriptions (authors, venues) — reserved for v1.x

Third-party connectors (e.g. a student's ``scilore-connector-scopus`` repo) register via the
``scilore.connectors`` entry-point group and need no change in the core.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, ClassVar

import httpx

from ..ids import Ref

USER_AGENT = "SciLore/0.1 (+https://github.com/scilore; local-first research library)"


@dataclass
class PaperMeta:
    title: str
    authors: list[str] = field(default_factory=list)
    abstract: str = ""
    year: int | None = None
    venue: str = ""
    url: str = ""
    published: str = ""
    pdf_url: str = ""
    identifiers: dict[str, str] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)
    provider: str = ""

    def data(self) -> dict[str, Any]:
        d = {
            "authors": self.authors, "abstract": self.abstract, "year": self.year, "venue": self.venue,
            "url": self.url, "published": self.published, "pdf_url": self.pdf_url, **self.extra,
        }
        d["metadata_from"] = self.provider
        return {k: v for k, v in d.items() if v not in (None, "", [], {})}


class Connector:
    name: ClassVar[str] = "base"
    #: schemes this connector can resolve, e.g. {"arxiv"}
    resolves: ClassVar[set[str]] = set()
    #: lower runs first when several connectors resolve the same scheme
    priority: ClassVar[int] = 100

    def __init__(self, email: str | None = None, timeout: float = 20.0):
        self.email = email
        headers = {"User-Agent": USER_AGENT}
        self.http = httpx.Client(timeout=timeout, headers=headers, follow_redirects=True)

    def resolve(self, ref: Ref) -> PaperMeta | None:
        return None

    def enrich(self, entity: dict) -> dict[str, Any] | None:
        """Return ``{"identifiers": {...}, "data": {...}}`` to merge into the entity, or None."""
        return None

    def pdf_url(self, entity: dict) -> str | None:
        return None
