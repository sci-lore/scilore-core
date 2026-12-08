"""Generic URL: read Highwire/Google Scholar ``citation_*`` meta tags most publishers and OpenReview expose."""

from __future__ import annotations

import html
import re

from ..ids import Ref, normalize_doi, parse_arxiv
from .base import Connector, PaperMeta

META_TAG = re.compile(r"<meta\b[^>]*>", re.I)
ATTR = re.compile(r"""([\w:.-]+)\s*=\s*(?:"([^"]*)"|'([^']*)'|([^\s>]+))""")


def meta_tags(page: str) -> dict[str, list[str]]:
    """``<meta name|property=... content=...>`` in any attribute order, quoted or not."""
    out: dict[str, list[str]] = {}
    for tag in META_TAG.findall(page):
        attrs = {m.group(1).lower(): next(g for g in m.groups()[1:] if g is not None) for m in ATTR.finditer(tag)}
        name = attrs.get("name") or attrs.get("property")
        if name and "content" in attrs:
            out.setdefault(name.lower(), []).append(html.unescape(attrs["content"]).strip())
    return out


class WebpageConnector(Connector):
    name = "webpage"
    resolves = {"url"}
    priority = 90

    def resolve(self, ref: Ref) -> PaperMeta | None:
        if ref.scheme != "url":
            return None
        r = self.http.get(ref.value)
        r.raise_for_status()
        page = r.text[:400_000]
        metas = meta_tags(page)

        def first(*keys: str) -> str:
            for k in keys:
                if metas.get(k):
                    return metas[k][0]
            return ""

        ids: dict[str, str] = {}
        doi = first("citation_doi", "dc.identifier", "prism.doi")
        if doi.lower().startswith(("10.", "doi:", "https://doi.org")):
            ids["doi"] = normalize_doi(doi)
        arxiv = first("citation_arxiv_id") or ""
        parsed = parse_arxiv(arxiv) if arxiv else None
        if parsed:
            ids["arxiv"] = parsed[0]
        title_tag = re.search(r"<title[^>]*>(.*?)</title>", page, re.S | re.I)
        title = first("citation_title", "dc.title", "og:title") or (
            html.unescape(" ".join(title_tag.group(1).split())) if title_tag else ref.value
        )
        date = first("citation_publication_date", "citation_date", "citation_online_date", "dc.date")
        year = re.search(r"(19|20)\d{2}", date)
        return PaperMeta(
            title=title,
            authors=metas.get("citation_author", []),
            abstract=first("citation_abstract", "dc.description", "description", "og:description"),
            year=int(year.group(0)) if year else None,
            venue=first("citation_conference_title", "citation_journal_title", "citation_publisher"),
            url=str(r.url),
            published=date,
            pdf_url=first("citation_pdf_url"),
            identifiers=ids,
            provider=self.name,
        )
