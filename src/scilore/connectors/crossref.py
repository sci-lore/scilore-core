"""Crossref: metadata by DOI."""

from __future__ import annotations

import re

from ..ids import Ref
from .base import Connector, PaperMeta


def _strip_jats(text: str) -> str:
    text = re.sub(r"<jats:title>.*?</jats:title>", "", text or "", flags=re.S)
    return " ".join(re.sub(r"<[^>]+>", " ", text).split())


class CrossrefConnector(Connector):
    name = "crossref"
    resolves = {"doi"}
    priority = 20

    def resolve(self, ref: Ref) -> PaperMeta | None:
        if ref.scheme != "doi":
            return None
        params = {"mailto": self.email} if self.email else None
        r = self.http.get(f"https://api.crossref.org/works/{ref.value}", params=params)
        if r.status_code == 404:
            return None
        r.raise_for_status()
        m = r.json()["message"]
        authors = [
            " ".join(x for x in (a.get("given"), a.get("family")) if x) or a.get("name", "")
            for a in m.get("author", [])
        ]
        date = (m.get("published") or m.get("issued") or {}).get("date-parts", [[None]])[0]
        year = date[0] if date and date[0] else None
        venue = (m.get("container-title") or [""])[0] or (m.get("event") or {}).get("name", "")
        pdf = next(
            (l["URL"] for l in m.get("link", []) if l.get("content-type") == "application/pdf"), ""
        )
        return PaperMeta(
            title=" ".join((m.get("title") or ["Untitled"])[0].split()),
            authors=authors,
            abstract=_strip_jats(m.get("abstract", "")),
            year=year,
            venue=venue,
            url=m.get("URL", f"https://doi.org/{ref.value}"),
            published="-".join(f"{p:02d}" if i else str(p) for i, p in enumerate(date) if p) if date else "",
            pdf_url=pdf,
            identifiers={"doi": ref.value},
            extra={"publisher": m.get("publisher"), "crossref_type": m.get("type")},
            provider=self.name,
        )
