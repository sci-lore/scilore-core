"""BibTeX export with stable citekeys (F27)."""

from __future__ import annotations


def _esc(s: str) -> str:
    return s.replace("{", "\\{").replace("}", "\\}").replace("&", "\\&").replace("%", "\\%")


def entry(ent: dict) -> str:
    d, ids = ent["data"], ent["identifiers"]
    venue = d.get("venue", "")
    arxiv_only = "arxiv" in ids and venue in ("", "arXiv")
    if arxiv_only:
        kind = "misc"
    elif d.get("crossref_type") == "proceedings-article" or any(
        w in venue.lower() for w in ("proceedings", "conference", "workshop", "neurips", "icml", "iclr", "acl", "emnlp")
    ):
        kind = "inproceedings"
    else:
        kind = "article"
    fields: list[tuple[str, str]] = [("title", "{" + _esc(ent["title"]) + "}")]
    if d.get("authors"):
        fields.append(("author", " and ".join(_esc(a) for a in d["authors"])))
    if d.get("year"):
        fields.append(("year", str(d["year"])))
    if venue and not arxiv_only:
        fields.append(("booktitle" if kind == "inproceedings" else "journal", _esc(venue)))
    if ids.get("doi") and not ids["doi"].startswith("10.48550/"):
        fields.append(("doi", ids["doi"]))
    if ids.get("arxiv"):
        fields += [("eprint", ids["arxiv"]), ("archivePrefix", "arXiv")]
        if d.get("arxiv_category"):
            fields.append(("primaryClass", d["arxiv_category"]))
    if d.get("url"):
        fields.append(("url", d["url"]))
    body = ",\n".join(f"  {k} = {{{v}}}" for k, v in fields)
    return f"@{kind}{{{ent['key']},\n{body}\n}}\n"


def export(entities: list[dict]) -> str:
    return "\n".join(entry(e) for e in entities if e["type"] == "paper")
