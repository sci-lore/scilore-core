# Architecture (v0.1 PoC)

```
            ┌────────────┐  ┌────────────┐  ┌──────────────┐  ┌───────────────┐
 people ──▶ │ scilore    │  │ web UI     │  │ scilore-mcp  │  │ Telegram bot  │ ◀── agents
            │ CLI        │  │ (static)   │  │ (MCP stdio)  │  │ (later, F17)  │
            └─────┬──────┘  └─────┬──────┘  └──────┬───────┘  └───────┬───────┘
                  │         HTTP /api/*            │                  │
                  │         ┌─────┴──────┐         │                  │
                  │         │ FastAPI    │         │                  │
                  │         └─────┬──────┘         │                  │
                  ▼               ▼                ▼                  ▼
            ┌──────────────────────────────────────────────────────────────┐
            │ scilore (core library)                                       │
            │  store.Library   — entities, identifiers, links, notes,      │
            │                    journal + undo, agent "proposed" state    │
            │  ingest          — resolve → dedupe → enrich → PDF           │
            │  search          — FTS5 BM25 + dense vectors → RRF           │
            │  connectors/*    — arXiv, Crossref, Semantic Scholar,        │
            │                    Unpaywall, web page; plugins via          │
            │                    entry points `scilore.connectors`         │
            │  embeddings      — pluggable (`scilore.embedders`)           │
            └───────────────┬──────────────────────────────────────────────┘
                            ▼
            library folder: scilore.toml · scilore.db · notes/**/*.md · pdfs/*.pdf
```

## Rules

1. **All writes go through `store.Library`.** CLI, API and MCP never touch SQL. This is what makes the agent
   and the person see the same data and the same rules.
2. **Journal everything.** Each mutation stores before/after snapshots in `changes`; a `batch` groups the
   mutations of one user action / one MCP call; `undo(batch)` restores the snapshots in reverse order.
3. **Agents propose, people decide.** Actor `agent:*` ⇒ `review = proposed`, item stays in the Inbox even if
   the agent filed it into a project, until `accept`.
4. **Markdown is the source of truth for notes.** SQLite indexes them (FTS + `mentions` links from `[[key]]`).
   `reindex` re-reads files edited elsewhere (Obsidian, VS Code, git pull).
5. **Open relation vocabulary.** `links.type` is a string; `models.LINK_TYPES` is the recommended set.
   Typed data on links covers benchmark results (`evaluated_on` + `{metric, value}`).
6. **Multi-user ready schema.** Every table has `workspace_id`; v1 uses one workspace (`ws_default`).

## Data model

| table | purpose |
|---|---|
| `entities` | one row per paper / dataset / benchmark / code / project / idea / venue / person; type-specific fields in `data` JSON |
| `identifiers` | `(scheme, value) → entity` — doi, arxiv, s2, url, … (de-duplication, F3) |
| `links` | typed edges with optional JSON data |
| `changes` | journal with snapshots, actor, batch, reverted flag |
| `search_fts` | FTS5 (title, authors, abstract, tags, note) with porter stemming |
| `embeddings` | float32 vectors per entity + content hash (re-embedded only on change) |

## Ingest pipeline (`ingest.add_paper`)

1. `ids.parse_ref` → arXiv / DOI / URL (arXiv DOIs `10.48550/arXiv.*` become arXiv refs).
2. Already known by that identifier? → merge (new arXiv version, published venue, extra IDs) and return.
3. Resolve with the first connector that handles the scheme. A web page that exposes `citation_doi` /
   `citation_arxiv_id` is re-resolved through Crossref / arXiv for better metadata.
4. Enrich (Semantic Scholar) for cross-identifiers (arXiv ↔ DOI) and TLDR → second de-dup check.
5. Download an open-access PDF (arXiv, publisher `citation_pdf_url`, Unpaywall if an email is configured).
6. Create the entity (+ `in_project` link) in one journal batch.

## Not in the PoC yet (next steps, by spec priority)

* P1: HF Hub / GitHub enrichment (F14), Zotero import (F15), people + OpenAlex watch (F16), Telegram bot (F17),
  venue deadlines UI (F13), PDF full-text indexing.
* P2: graph view (F18), RAG chat over PDFs (F19), Docker image (F32), desktop wrapper.
* Storage layer abstraction for notes/PDFs (local folder now; Docker volume / S3 later).
