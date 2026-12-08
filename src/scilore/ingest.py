"""Adding papers by arXiv ID / DOI / URL: resolve, de-duplicate, enrich, fetch the PDF (F1–F3, F29)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

import httpx

from .connectors import Connector, PaperMeta, load_all
from .connectors.base import USER_AGENT
from .ids import Ref, citekey, parse_ref
from .store import Library

MAX_PDF_BYTES = 80 * 1024 * 1024


@dataclass
class AddResult:
    entity: dict
    created: bool
    messages: list[str] = field(default_factory=list)


def _resolve(ref: Ref, connectors: list[Connector], msgs: list[str]) -> PaperMeta | None:
    for c in connectors:
        if ref.scheme not in c.resolves:
            continue
        try:
            meta = c.resolve(ref)
        except httpx.HTTPError as e:
            msgs.append(f"{c.name}: {e.__class__.__name__}: {e}")
            continue
        if meta:
            return meta
    return None


def _existing(lib: Library, ids: dict[str, str]) -> dict | None:
    for scheme in ("arxiv", "doi", "s2", "url"):
        if ids.get(scheme):
            found = lib.find(scheme, ids[scheme])
            if found:
                return found
    return None


def _merge_into_existing(lib: Library, ent: dict, ids: dict[str, str], meta: PaperMeta | None,
                         msgs: list[str]) -> dict:
    """Same paper seen again (other identifier, newer arXiv version, published version of a preprint)."""
    new_ids = {k: v for k, v in ids.items() if k not in ent["identifiers"] and v}
    if new_ids:
        clash = [k for k, v in new_ids.items() if (o := lib.find(k, v)) and o["id"] != ent["id"]]
        for k in clash:
            msgs.append(f"{k}:{new_ids.pop(k)} belongs to another record — check for a duplicate")
        if new_ids:
            ent = lib.add_identifiers(ent["id"], new_ids)
            msgs.append("added " + ", ".join(f"{k}:{v}" for k, v in new_ids.items()))
    if meta:
        patch: dict = {}
        old_v, new_v = ent["data"].get("arxiv_version"), meta.extra.get("arxiv_version")
        if old_v and new_v and new_v > old_v:
            patch.update(arxiv_version=new_v, arxiv_updated=meta.extra.get("arxiv_updated"))
            msgs.append(f"arXiv version updated v{old_v} -> v{new_v}")
        # a preprint got published: prefer the real venue over "arXiv"
        if meta.provider != "arxiv" and meta.venue and ent["data"].get("venue", "arXiv") in ("arXiv", ""):
            patch.update(venue=meta.venue, year=meta.year or ent["data"].get("year"))
            msgs.append(f"venue updated to {meta.venue}")
        if patch:
            ent = lib.update(ent["id"], data=patch)
    return ent


def download_pdf(url: str, dest) -> bool:
    with httpx.Client(timeout=60, follow_redirects=True, headers={"User-Agent": USER_AGENT}) as http:
        with http.stream("GET", url) as r:
            if r.status_code != 200:
                return False
            chunks, size = [], 0
            for chunk in r.iter_bytes():
                size += len(chunk)
                if size > MAX_PDF_BYTES:
                    return False
                chunks.append(chunk)
    blob = b"".join(chunks)
    if not blob.startswith(b"%PDF"):
        return False
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(blob)
    return True


def add_paper(
    lib: Library,
    ref_text: str,
    *,
    source: str | None = None,
    project: str | None = None,
    tags: list[str] | None = None,
    fetch_pdf: bool = True,
    enrich: bool = True,
    connectors: list[Connector] | None = None,
) -> AddResult:
    msgs: list[str] = []
    ref = parse_ref(ref_text)
    conns = connectors if connectors is not None else load_all(lib.settings.email)
    ids: dict[str, str] = {ref.scheme: ref.value if ref.scheme != "url" else ref.value.split("#")[0]}

    ent = _existing(lib, ids)
    meta = None
    page_pdf = ""
    if not ent or ref.version:
        meta = _resolve(ref, conns, msgs)
        if meta and meta.provider == "webpage" and (meta.identifiers.get("arxiv") or meta.identifiers.get("doi")):
            # the page told us its real identifier: use the authoritative source for metadata
            better_ref = Ref("arxiv", meta.identifiers["arxiv"]) if meta.identifiers.get("arxiv") else Ref(
                "doi", meta.identifiers["doi"])
            page_meta = meta
            meta = _resolve(better_ref, conns, msgs) or page_meta
            meta.identifiers.setdefault("url", ids["url"])
            page_pdf = page_meta.pdf_url
    if meta:
        ids.update(meta.identifiers)

    if enrich and not ent:
        for c in conns:
            if type(c).enrich is Connector.enrich:
                continue
            try:
                extra = c.enrich({"identifiers": ids})
            except httpx.HTTPError as e:
                msgs.append(f"{c.name}: {e}")
                continue
            if extra:
                for k, v in extra.get("identifiers", {}).items():
                    ids.setdefault(k, v)
                if meta:
                    for k, v in extra.get("data", {}).items():
                        if v is not None:
                            meta.extra.setdefault(k, v)

    ent = ent or _existing(lib, ids)
    if not ent and meta and meta.title:
        ent = lib.find_paper_by_title(meta.title, meta.authors)
        if ent:
            msgs.append("matched an existing record by title and first author")
    if ent:
        with lib.batch():
            ent = _merge_into_existing(lib, ent, ids, meta, msgs)
            if tags:
                ent = lib.add_tags(ent["id"], tags)
            if project:
                lib.link(ent["id"], project, "in_project")
                ent = lib.get(ent["id"])
        return AddResult(ent, False, ["already in library", *msgs])

    if meta is None:
        if ref.scheme != "url":
            raise LookupError(f"Could not resolve {ref.scheme}:{ref.value}. " + "; ".join(msgs))
        meta = PaperMeta(title=ref.value, url=ref.value, provider="manual")
        msgs.append("no metadata found; saved the link only")

    key = lib._unique_key(citekey(meta.authors, meta.year, meta.title))
    pdf_rel = None
    if fetch_pdf:
        candidates = [u for u in (meta.pdf_url, page_pdf) if u]
        probe = {"identifiers": ids}
        for c in conns:
            try:
                u = c.pdf_url(probe)
            except httpx.HTTPError:
                u = None
            if u and u not in candidates:
                candidates.append(u)
        for url in candidates:
            try:
                if download_pdf(url, lib.settings.pdf_dir / f"{key}.pdf"):
                    pdf_rel = f"pdfs/{key}.pdf"
                    break
            except httpx.HTTPError as e:
                msgs.append(f"pdf: {e}")
        if not pdf_rel:
            msgs.append("no open-access PDF found; attach it manually")

    with lib.batch():
        ent = lib.create("paper", meta.title, data=meta.data(), identifiers=ids, key=key, source=source,
                         tags=tags)
        if pdf_rel:
            ent = lib.update(ent["id"], pdf_path=pdf_rel)
        if project:
            lib.link(ent["id"], project, "in_project")
            ent = lib.get(ent["id"])
    return AddResult(ent, True, msgs)


def attach_pdf(lib: Library, ref: str, file_path: str) -> dict:
    import shutil
    from pathlib import Path

    ent = lib.get(ref)
    src = Path(file_path).expanduser()
    if not src.read_bytes()[:4] == b"%PDF":
        raise ValueError(f"{src} is not a PDF")
    safe_key = re.sub(r"[^\w.-]", "_", ent["key"])
    dest = lib.settings.pdf_dir / f"{safe_key}.pdf"
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, dest)
    return lib.update(ent["id"], pdf_path=f"pdfs/{dest.name}")
