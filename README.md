# SciLore core

[![PyPI](https://img.shields.io/pypi/v/scilore)](https://pypi.org/project/scilore/) [![Python](https://img.shields.io/pypi/pyversions/scilore)](https://pypi.org/project/scilore/) [![CI](https://github.com/sci-lore/scilore-core/actions/workflows/ci.yml/badge.svg)](https://github.com/sci-lore/scilore-core/actions/workflows/ci.yml)

Local-first knowledge base for researchers. Papers, datasets, benchmarks, code, projects, ideas, venues and
people are nodes of one graph with typed links and Markdown notes. This package is the **core**: the Python
library, the `scilore` CLI and the local HTTP API. The MCP server (`scilore-mcp`) and the web UI (`scilore-web`)
are thin layers over it, so people and agents see the same data and rules.

> Status: proof of concept (v0.1). Single user, localhost only, no auth.

## Install

```bash
pip install scilore               # or: uv tool install scilore
pip install "scilore[semantic]"   # optional: hybrid (BM25 + vector) search via fastembed
pip install scilore-mcp           # optional: MCP server for Claude and other agents (pulls in scilore)
```

The web UI is not a Python package: clone [scilore-web](https://github.com/sci-lore/scilore-web) and pass it
to `scilore serve --web-dir` (see below).

### Development

```bash
pip install -e ".[dev]"          # or: uv pip install -e ".[dev]"
pip install -e ".[semantic]"     # optional: hybrid (BM25 + vector) search via fastembed
```

## Quick start

```bash
scilore init ~/SciLore                     # creates scilore.toml, scilore.db, notes/, pdfs/
export SCILORE_LIBRARY=~/SciLore

scilore add https://arxiv.org/abs/1706.03762 -s "X post" -t transformers
scilore add 10.18653/v1/N19-1423            # DOI; the same paper via arXiv would be merged, not duplicated
scilore inbox
scilore new project "RAG distractors" -n "Goal: ..."
scilore file vaswani2017attention -p rag-distractors
scilore new benchmark MIRACL --url https://project-miracl.github.io
scilore link devlin2018bert evaluated_on miracl -d metric=nDCG@10 -d value=0.61
scilore note vaswani2017attention -a "Key idea, see [[devlin2018bert]]"   # [[links]] become graph edges
scilore search "retrieval benchmark distractors"
scilore export bibtex -p rag-distractors -o refs.bib
scilore log && scilore undo                 # journal + undo of the last batch
git clone https://github.com/sci-lore/scilore-web
scilore serve --web-dir scilore-web         # web UI + API on http://127.0.0.1:8765
```

## Library folder (one folder = whole knowledge base, F30)

```
~/SciLore/
  scilore.toml        settings (name, email for Crossref/Unpaywall, embedder)
  scilore.db          SQLite: entities, identifiers, links, change journal, FTS5 index, embeddings
  notes/<type>/<key>.md   Markdown notes = source of truth; open the folder as an Obsidian vault
  pdfs/<key>.pdf
```

`key` is the citekey for papers (`vaswani2017attention`) and a slug for everything else; it is also the
note filename, so `[[key]]` works in Obsidian too. After editing notes outside SciLore run `scilore reindex`.

## Design

* `store.Library` — the only place that writes. Every mutation is journaled with before/after snapshots;
  `undo` reverts a whole batch. Actors named `agent:*` create entities with `review = proposed` (F28).
* `links(from_id, to_id, type, data)` — one table for all relations, new types need no migration.
  Benchmark results are `evaluated_on` links with `{"metric", "value"}` data (F26).
* Every table has `workspace_id` from the first migration (multi-user later, F20).
* Search: FTS5 BM25 (title/authors/abstract/tags/notes) + optional dense vectors, fused with RRF.
* Connectors (`scilore.connectors`): `resolve` / `enrich` / `pdf_url`. Built-in: arXiv, Crossref,
  Semantic Scholar (cross-IDs, TLDR), Unpaywall, generic web page (`citation_*` meta). Third-party connectors
  register under the `scilore.connectors` entry point.

See `docs/ARCHITECTURE.md`.

## Tests

```bash
pytest -m "not network"   # offline
pytest -m network         # hits real arXiv/Crossref/S2
```
