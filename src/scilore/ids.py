"""Identifiers: entity IDs, DOI / arXiv normalisation, keys (citekeys and slugs)."""

from __future__ import annotations

import re
import secrets
import time
import unicodedata
from dataclasses import dataclass

TYPE_PREFIX = {
    "paper": "pap",
    "dataset": "dat",
    "benchmark": "ben",
    "code": "cod",
    "project": "prj",
    "idea": "ide",
    "venue": "ven",
    "person": "per",
}


def new_id(entity_type: str) -> str:
    """Time-sortable, collision-safe ID such as ``pap_18f3a2b4c5d-9f2a1c``."""
    prefix = TYPE_PREFIX.get(entity_type, "ent")
    return f"{prefix}_{int(time.time() * 1000):x}-{secrets.token_hex(3)}"


# --- external identifiers -------------------------------------------------

_ARXIV_NEW = re.compile(r"(?<![\d.])(\d{4}\.\d{4,5})(?:v(\d+))?(?![\d])")
_ARXIV_OLD = re.compile(r"([a-z\-]+(?:\.[A-Z]{2})?/\d{7})(?:v(\d+))?")
_DOI = re.compile(r"(10\.\d{4,9}/[^\s\"<>]+)", re.I)
_ARXIV_DOI = re.compile(r"^10\.48550/arxiv\.(.+)$", re.I)


@dataclass(frozen=True)
class Ref:
    """A parsed user reference: what scheme it is and the normalised value."""

    scheme: str  # "arxiv" | "doi" | "url"
    value: str
    version: int | None = None


def normalize_doi(doi: str) -> str:
    doi = doi.strip()
    doi = re.sub(r"^(https?://)?(dx\.)?doi\.org/", "", doi, flags=re.I)
    doi = re.sub(r"^doi:\s*", "", doi, flags=re.I)
    return doi.rstrip(".,;)]}").lower()


def parse_arxiv(text: str) -> tuple[str, int | None] | None:
    m = _ARXIV_NEW.search(text) or _ARXIV_OLD.search(text)
    if not m:
        return None
    return m.group(1), int(m.group(2)) if m.group(2) else None


def parse_ref(text: str) -> Ref:
    """Turn whatever the user pasted (link, DOI, arXiv ID) into a Ref."""
    t = text.strip()
    low = t.lower()

    if "arxiv.org" in low or low.startswith("arxiv:") or re.fullmatch(r"\d{4}\.\d{4,5}(v\d+)?", t):
        parsed = parse_arxiv(t)
        if parsed:
            return Ref("arxiv", parsed[0], parsed[1])

    doi_match = _DOI.search(t)
    if doi_match and ("doi" in low or low.startswith("10.")):
        doi = normalize_doi(doi_match.group(1))
        arxiv_doi = _ARXIV_DOI.match(doi)
        if arxiv_doi:
            parsed = parse_arxiv(arxiv_doi.group(1))
            if parsed:
                return Ref("arxiv", parsed[0], parsed[1])
        return Ref("doi", doi)

    if low.startswith(("http://", "https://")):
        return Ref("url", t)
    raise ValueError(f"Cannot recognise reference: {text!r} (expected arXiv ID, DOI or URL)")


# --- keys -----------------------------------------------------------------

_STOP = {"a", "an", "the", "on", "of", "for", "in", "to", "and", "with", "towards", "toward", "is", "are", "via"}


def ascii_fold(text: str) -> str:
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()


def slugify(text: str, max_words: int = 6) -> str:
    words = re.findall(r"[a-z0-9]+", ascii_fold(text).lower())
    return "-".join(words[:max_words]) or "untitled"


def citekey(authors: list[str], year: int | str | None, title: str) -> str:
    """``vaswani2017attention``-style key, the same convention as Google Scholar / Better BibTeX."""
    last = ""
    if authors:
        first = authors[0].strip()
        last = first.split(",")[0] if "," in first else first.split()[-1] if first.split() else ""
    last = re.sub(r"[^a-z]", "", ascii_fold(last).lower()) or "anon"
    word = next(
        (w for w in re.findall(r"[a-z0-9]+", ascii_fold(title).lower()) if w not in _STOP),
        "untitled",
    )
    return f"{last}{year or ''}{word}"
