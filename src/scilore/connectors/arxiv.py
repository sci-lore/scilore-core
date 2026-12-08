"""arXiv API (Atom): metadata, versions, PDF."""

from __future__ import annotations

import xml.etree.ElementTree as ET

from ..ids import Ref, normalize_doi, parse_arxiv
from .base import Connector, PaperMeta

NS = {"a": "http://www.w3.org/2005/Atom", "arxiv": "http://arxiv.org/schemas/atom"}


def _clean(text: str | None) -> str:
    return " ".join((text or "").split())


class ArxivConnector(Connector):
    name = "arxiv"
    resolves = {"arxiv"}
    priority = 10

    def resolve(self, ref: Ref) -> PaperMeta | None:
        if ref.scheme != "arxiv":
            return None
        r = self.http.get("https://export.arxiv.org/api/query", params={"id_list": ref.value, "max_results": 1})
        r.raise_for_status()
        entry = ET.fromstring(r.text).find("a:entry", NS)
        if entry is None or entry.find("a:title", NS) is None:
            return None
        abs_url = _clean(entry.findtext("a:id", namespaces=NS))
        parsed = parse_arxiv(abs_url)
        version = parsed[1] if parsed else None
        published = _clean(entry.findtext("a:published", namespaces=NS))
        ids = {"arxiv": ref.value}
        doi = entry.findtext("arxiv:doi", namespaces=NS)
        if doi:
            ids["doi"] = normalize_doi(doi)
        pdf = next(
            (l.get("href") for l in entry.findall("a:link", NS) if l.get("title") == "pdf"),
            f"https://arxiv.org/pdf/{ref.value}",
        )
        cat = entry.find("arxiv:primary_category", NS)
        return PaperMeta(
            title=_clean(entry.findtext("a:title", namespaces=NS)),
            authors=[_clean(a.findtext("a:name", namespaces=NS)) for a in entry.findall("a:author", NS)],
            abstract=_clean(entry.findtext("a:summary", namespaces=NS)),
            year=int(published[:4]) if published else None,
            venue=_clean(entry.findtext("arxiv:journal_ref", namespaces=NS)) or "arXiv",
            url=f"https://arxiv.org/abs/{ref.value}",
            published=published[:10],
            pdf_url=pdf.replace("http://", "https://"),
            identifiers=ids,
            extra={
                "arxiv_version": version,
                "arxiv_updated": _clean(entry.findtext("a:updated", namespaces=NS))[:10],
                "arxiv_category": cat.get("term") if cat is not None else None,
            },
            provider=self.name,
        )

    def pdf_url(self, entity: dict) -> str | None:
        arxiv = entity["identifiers"].get("arxiv")
        return f"https://arxiv.org/pdf/{arxiv}" if arxiv else None
