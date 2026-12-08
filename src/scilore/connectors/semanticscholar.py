"""Semantic Scholar: cross-identifiers (arXiv <-> DOI) for de-duplication, plus TLDR."""

from __future__ import annotations

import os

from ..ids import normalize_doi
from .base import Connector

FIELDS = "externalIds,tldr,venue,citationCount"


class SemanticScholarConnector(Connector):
    name = "semanticscholar"
    priority = 50

    def enrich(self, entity: dict) -> dict | None:
        ids = entity["identifiers"]
        if "arxiv" in ids:
            key = f"ARXIV:{ids['arxiv']}"
        elif "doi" in ids:
            key = f"DOI:{ids['doi']}"
        else:
            return None
        headers = {}
        if os.environ.get("S2_API_KEY"):
            headers["x-api-key"] = os.environ["S2_API_KEY"]
        r = self.http.get(f"https://api.semanticscholar.org/graph/v1/paper/{key}", params={"fields": FIELDS},
                          headers=headers)
        if r.status_code != 200:
            return None
        p = r.json()
        ext = p.get("externalIds") or {}
        found = {"s2": p.get("paperId")}
        if ext.get("DOI"):
            found["doi"] = normalize_doi(ext["DOI"])
        if ext.get("ArXiv"):
            found["arxiv"] = ext["ArXiv"].lower()
        data = {"citation_count": p.get("citationCount")}
        if p.get("tldr") and p["tldr"].get("text"):
            data["tldr"] = p["tldr"]["text"]
        if p.get("venue"):
            data["s2_venue"] = p["venue"]
        return {"identifiers": {k: v for k, v in found.items() if v}, "data": data}
