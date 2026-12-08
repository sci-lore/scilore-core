"""Hybrid search: BM25 over SQLite FTS5 + optional dense vectors, fused with Reciprocal Rank Fusion."""

from __future__ import annotations

import re
from typing import TYPE_CHECKING

from .embeddings import unpack

if TYPE_CHECKING:
    from .store import Library

RRF_K = 60


def fts_query(text: str, op: str = "OR") -> str:
    """Natural-language query -> FTS5 expression (prefix match for terms longer than 2 chars)."""
    terms = re.findall(r"\w+", text.lower(), flags=re.UNICODE)
    return f" {op} ".join(f'"{t}"*' if len(t) > 2 else f'"{t}"' for t in terms)


def _match(lib: Library, expr: str, limit: int) -> list[str]:
    rows = lib.conn.execute(
        # column weights: title, authors, abstract, tags, note
        "SELECT entity_id FROM search_fts WHERE search_fts MATCH ?"
        " ORDER BY bm25(search_fts, 10.0, 4.0, 2.0, 4.0, 1.5) LIMIT ?",
        (expr, limit),
    )
    return [r["entity_id"] for r in rows]


def bm25(lib: Library, query: str, limit: int, *, strict: bool = False) -> list[str]:
    """Documents containing all terms first; then (unless strict) those matching only some, for recall."""
    if not fts_query(query):
        return []
    ranked = _match(lib, fts_query(query, "AND"), limit)
    if not strict and len(ranked) < limit:
        seen = set(ranked)
        ranked += [i for i in _match(lib, fts_query(query, "OR"), limit) if i not in seen][: limit - len(ranked)]
    return ranked


def dense(lib: Library, query: str, limit: int) -> list[str]:
    emb = lib.embedder()
    if emb is None:
        return []
    q = emb.embed([query])[0]
    scored = []
    for r in lib.conn.execute("SELECT entity_id, vec FROM embeddings WHERE model=?", (emb.name,)):
        v = unpack(r["vec"])
        scored.append((sum(a * b for a, b in zip(q, v, strict=True)), r["entity_id"]))
    scored.sort(reverse=True)
    return [eid for _, eid in scored[:limit]]


def hybrid_search(lib: Library, query: str, *, limit: int = 20, types: list[str] | None = None,
                  explain: bool = False) -> list[dict]:
    pool = max(limit * 5, 50)
    rankings = {"bm25": bm25(lib, query, pool), "dense": dense(lib, query, pool)}
    scores: dict[str, float] = {}
    why: dict[str, dict] = {}
    for name, ranked in rankings.items():
        for rank, eid in enumerate(ranked, start=1):
            scores[eid] = scores.get(eid, 0.0) + 1.0 / (RRF_K + rank)
            why.setdefault(eid, {})[name] = rank
    out = []
    for eid in sorted(scores, key=scores.get, reverse=True):
        try:
            ent = lib.get(eid)
        except LookupError:
            continue
        if types and ent["type"] not in types:
            continue
        ent["score"] = round(scores[eid], 5)
        if explain:
            ent["ranks"] = why[eid]
        out.append(ent)
        if len(out) >= limit:
            break
    return out
