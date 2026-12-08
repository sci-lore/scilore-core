"""SQLite schema and migrations (PRAGMA user_version).

Every table carries ``workspace_id`` from the first migration so that multi-user /
shared libraries (F20) can be added later without rewriting data.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

MIGRATIONS: list[str] = [
    # 1 — initial schema
    """
    CREATE TABLE workspaces (
        id          TEXT PRIMARY KEY,
        name        TEXT NOT NULL,
        created_at  TEXT NOT NULL
    );

    CREATE TABLE entities (
        id           TEXT PRIMARY KEY,
        workspace_id TEXT NOT NULL REFERENCES workspaces(id),
        type         TEXT NOT NULL,
        key          TEXT NOT NULL,              -- citekey for papers, slug for others; = note filename
        title        TEXT NOT NULL,
        data         TEXT NOT NULL DEFAULT '{}', -- type-specific JSON (authors, abstract, url, dates...)
        tags         TEXT NOT NULL DEFAULT '[]',
        read_status  TEXT,                       -- to-read | reading | read | cited (papers)
        source       TEXT,                       -- where it came from (F24)
        inbox        INTEGER NOT NULL DEFAULT 1, -- F4
        review       TEXT NOT NULL DEFAULT 'accepted', -- accepted | proposed (F28)
        mine         INTEGER NOT NULL DEFAULT 0, -- F31
        pdf_path     TEXT,
        created_at   TEXT NOT NULL,
        updated_at   TEXT NOT NULL,
        created_by   TEXT NOT NULL DEFAULT 'user'
    );
    CREATE UNIQUE INDEX ux_entities_key ON entities(workspace_id, key);
    CREATE INDEX ix_entities_type ON entities(workspace_id, type);

    -- external IDs used for de-duplication (F3): doi, arxiv, openalex, s2, hf, github...
    CREATE TABLE identifiers (
        workspace_id TEXT NOT NULL,
        scheme       TEXT NOT NULL,
        value        TEXT NOT NULL,
        entity_id    TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
        PRIMARY KEY (workspace_id, scheme, value)
    );
    CREATE INDEX ix_identifiers_entity ON identifiers(entity_id);

    -- one table for every typed relation: new relation types need no migration
    CREATE TABLE links (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        workspace_id TEXT NOT NULL,
        from_id      TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
        to_id        TEXT NOT NULL REFERENCES entities(id) ON DELETE CASCADE,
        type         TEXT NOT NULL,
        data         TEXT NOT NULL DEFAULT '{}', -- e.g. {"metric": "nDCG@10", "value": 0.61} (F26)
        created_at   TEXT NOT NULL,
        created_by   TEXT NOT NULL DEFAULT 'user',
        UNIQUE (workspace_id, from_id, to_id, type)
    );
    CREATE INDEX ix_links_to ON links(to_id);

    -- change journal with undo (F28)
    CREATE TABLE changes (
        id           INTEGER PRIMARY KEY AUTOINCREMENT,
        workspace_id TEXT NOT NULL,
        batch        TEXT NOT NULL,
        ts           TEXT NOT NULL,
        actor        TEXT NOT NULL,
        op           TEXT NOT NULL,   -- create | update | delete | link | unlink | note
        target_kind  TEXT NOT NULL,   -- entity | link | note
        target_id    TEXT NOT NULL,
        summary      TEXT NOT NULL DEFAULT '',
        before       TEXT,            -- JSON snapshot or NULL
        after        TEXT,
        reverted     INTEGER NOT NULL DEFAULT 0
    );
    CREATE INDEX ix_changes_batch ON changes(batch);

    -- full-text index (BM25). Notes text comes from the .md files, which stay the source of truth.
    CREATE VIRTUAL TABLE search_fts USING fts5(
        entity_id UNINDEXED, title, authors, abstract, tags, note,
        tokenize = 'porter unicode61 remove_diacritics 2'
    );

    -- dense vectors for semantic search (filled only when an embedder is configured)
    CREATE TABLE embeddings (
        entity_id    TEXT PRIMARY KEY REFERENCES entities(id) ON DELETE CASCADE,
        model        TEXT NOT NULL,
        dim          INTEGER NOT NULL,
        vec          BLOB NOT NULL,
        content_hash TEXT NOT NULL
    );
    """,
]


def connect(path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    migrate(conn)
    return conn


def migrate(conn: sqlite3.Connection) -> None:
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    for i, sql in enumerate(MIGRATIONS[version:], start=version + 1):
        with conn:
            conn.executescript(sql)
            conn.execute(f"PRAGMA user_version = {i}")
