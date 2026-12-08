"""The Library: all reads and writes go through here, so CLI, API and MCP share one set of rules.

Every mutation is written to the ``changes`` journal with before/after snapshots and can be
undone per batch. Entities created by agents (actor ``agent:*``) start as ``proposed``.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import re
import sqlite3
import uuid
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from . import db, notes
from .config import Settings, find_library_root, load_settings, write_default_config
from .ids import new_id, slugify
from .models import ENTITY_TYPES, INBOX_BY_DEFAULT, NOTE_FOLDERS, READ_STATUSES, REVIEW_STATES

ENTITY_COLUMNS = (
    "id", "workspace_id", "type", "key", "title", "data", "tags", "read_status", "source",
    "inbox", "review", "mine", "pdf_path", "created_at", "updated_at", "created_by",
)
UPDATABLE = {"title", "data", "tags", "read_status", "source", "inbox", "review", "mine", "pdf_path"}


class NotFound(LookupError):
    pass


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Library:
    def __init__(self, settings: Settings, actor: str = "user", _conn: sqlite3.Connection | None = None):
        self.settings = settings
        self.root = settings.root
        self.actor = actor
        self.conn = _conn or db.connect(settings.db_path)
        self.workspace_id = self._ensure_workspace()
        self._batch: str | None = None
        self._embedder = None

    # --- lifecycle --------------------------------------------------------

    @classmethod
    def init(cls, root: str | Path, name: str | None = None) -> Library:
        root = Path(root).expanduser().resolve()
        root.mkdir(parents=True, exist_ok=True)
        (root / "notes").mkdir(exist_ok=True)
        (root / "pdfs").mkdir(exist_ok=True)
        write_default_config(root, name or root.name)
        return cls(load_settings(root))

    @classmethod
    def open(cls, root: str | Path | None = None, actor: str = "user") -> Library:
        path = find_library_root(root)
        if not (path / "scilore.toml").exists():
            raise FileNotFoundError(
                f"No SciLore library at {path}. Run `scilore init {path}` or set SCILORE_LIBRARY."
            )
        return cls(load_settings(path), actor=actor)

    def as_actor(self, actor: str) -> Library:
        """Same database connection, different author for the journal."""
        return Library(self.settings, actor=actor, _conn=self.conn)

    @property
    def is_agent(self) -> bool:
        return self.actor.startswith("agent")

    def _ensure_workspace(self) -> str:
        row = self.conn.execute("SELECT id FROM workspaces ORDER BY created_at LIMIT 1").fetchone()
        if row:
            return row["id"]
        ws = "ws_default"
        with self.conn:
            self.conn.execute(
                "INSERT INTO workspaces(id, name, created_at) VALUES (?,?,?)", (ws, self.settings.name, now())
            )
        return ws

    # --- journal ----------------------------------------------------------

    @contextlib.contextmanager
    def batch(self) -> Iterator[str]:
        """Group several changes so that one `undo` reverts them together."""
        if self._batch:
            yield self._batch
            return
        self._batch = uuid.uuid4().hex[:12]
        try:
            with self.conn:
                yield self._batch
        finally:
            self._batch = None

    def _log(self, op: str, kind: str, target: str, summary: str, before: Any, after: Any) -> None:
        self.conn.execute(
            "INSERT INTO changes(workspace_id,batch,ts,actor,op,target_kind,target_id,summary,before,after)"
            " VALUES (?,?,?,?,?,?,?,?,?,?)",
            (
                self.workspace_id, self._batch or uuid.uuid4().hex[:12], now(), self.actor, op, kind, target,
                summary[:300], None if before is None else json.dumps(before, ensure_ascii=False),
                None if after is None else json.dumps(after, ensure_ascii=False),
            ),
        )

    def changes(self, limit: int = 50, actor: str | None = None) -> list[dict]:
        sql = "SELECT id,batch,ts,actor,op,target_kind,target_id,summary,reverted FROM changes WHERE workspace_id=?"
        args: list[Any] = [self.workspace_id]
        if actor:
            sql += " AND actor LIKE ?"
            args.append(actor + "%")
        sql += " ORDER BY id DESC LIMIT ?"
        args.append(limit)
        return [dict(r) for r in self.conn.execute(sql, args)]

    def undo(self, batch: str | None = None, *, only_actor: str | None = None) -> list[dict]:
        """Revert a batch of changes (default: the latest batch not yet reverted).

        ``only_actor`` restricts undo to batches made entirely by that actor (agents may undo only their own work).
        """
        if batch is None:
            sql = "SELECT batch FROM changes WHERE workspace_id=? AND reverted=0 AND op!='undo'"
            args: list[Any] = [self.workspace_id]
            if only_actor:
                sql += " AND actor=?"
                args.append(only_actor)
            row = self.conn.execute(sql + " ORDER BY id DESC LIMIT 1", args).fetchone()
            if not row:
                return []
            batch = row["batch"]
        rows = self.conn.execute(
            "SELECT * FROM changes WHERE batch=? AND reverted=0 AND op!='undo' ORDER BY id DESC", (batch,)
        ).fetchall()
        if only_actor and any(r["actor"] != only_actor for r in rows):
            raise PermissionError(f"batch {batch} contains changes not made by {only_actor}")
        touched: set[str] = set()
        with self.batch():
            for ch in rows:
                before = json.loads(ch["before"]) if ch["before"] else None
                if ch["target_kind"] == "entity":
                    if before is None:
                        self._remove_entity_files_index(ch["target_id"])
                        self.conn.execute("DELETE FROM entities WHERE id=?", (ch["target_id"],))
                    else:
                        self._restore_entity(before)
                        touched.add(ch["target_id"])
                elif ch["target_kind"] == "link":
                    self.conn.execute("DELETE FROM links WHERE id=?", (int(ch["target_id"]),))
                    if before is not None:
                        self._insert_link_row(before)
                elif ch["target_kind"] == "note":
                    ent = self._row(ch["target_id"])
                    if ent:
                        path = self.note_path(ent)
                        if before is None:
                            path.unlink(missing_ok=True)
                        else:
                            notes.write(path, before)
                        touched.add(ch["target_id"])
                self.conn.execute("UPDATE changes SET reverted=1 WHERE id=?", (ch["id"],))
            self._log("undo", "batch", batch, f"undo {len(rows)} change(s)", None, None)
            for eid in touched:
                if self._row(eid):
                    self._index(eid)
        return [dict(r) for r in rows]

    # --- entities ---------------------------------------------------------

    def _row(self, entity_id: str) -> sqlite3.Row | None:
        return self.conn.execute("SELECT * FROM entities WHERE id=?", (entity_id,)).fetchone()

    def _snapshot(self, entity_id: str, with_links: bool = False) -> dict | None:
        row = self._row(entity_id)
        if not row:
            return None
        snap = {"row": dict(row)}
        snap["identifiers"] = [
            dict(r) for r in self.conn.execute(
                "SELECT scheme, value FROM identifiers WHERE entity_id=?", (entity_id,)
            )
        ]
        if with_links:
            snap["links"] = [
                dict(r) for r in self.conn.execute(
                    "SELECT * FROM links WHERE from_id=? OR to_id=?", (entity_id, entity_id)
                )
            ]
        return snap

    def _restore_entity(self, snap: dict) -> None:
        row = snap["row"]
        cols = ",".join(ENTITY_COLUMNS)
        marks = ",".join("?" for _ in ENTITY_COLUMNS)
        self.conn.execute(f"INSERT OR REPLACE INTO entities({cols}) VALUES ({marks})", [row[c] for c in ENTITY_COLUMNS])
        self.conn.execute("DELETE FROM identifiers WHERE entity_id=?", (row["id"],))
        for ident in snap.get("identifiers", []):
            self.conn.execute(
                "INSERT OR REPLACE INTO identifiers(workspace_id,scheme,value,entity_id) VALUES (?,?,?,?)",
                (row["workspace_id"], ident["scheme"], ident["value"], row["id"]),
            )
        for link in snap.get("links", []):
            if self._row(link["from_id"]) and self._row(link["to_id"]):
                self._insert_link_row(link)

    def _to_dict(self, row: sqlite3.Row) -> dict:
        d = dict(row)
        d["data"] = json.loads(d["data"])
        d["tags"] = json.loads(d["tags"])
        d["inbox"] = bool(d["inbox"])
        d["mine"] = bool(d["mine"])
        d.pop("workspace_id", None)
        d["identifiers"] = {
            r["scheme"]: r["value"]
            for r in self.conn.execute("SELECT scheme, value FROM identifiers WHERE entity_id=?", (d["id"],))
        }
        return d

    def _unique_key(self, base: str, exclude_id: str | None = None) -> str:
        key, n = base, 0
        while True:
            row = self.conn.execute(
                "SELECT id FROM entities WHERE workspace_id=? AND key=?", (self.workspace_id, key)
            ).fetchone()
            if not row or row["id"] == exclude_id:
                return key
            n += 1
            key = base + ("abcdefghijklmnopqrstuvwxyz"[n - 1] if n <= 26 else str(n))

    def create(
        self,
        type: str,
        title: str,
        *,
        data: dict | None = None,
        tags: list[str] | None = None,
        source: str | None = None,
        read_status: str | None = None,
        identifiers: dict[str, str] | None = None,
        key: str | None = None,
        mine: bool = False,
        inbox: bool | None = None,
    ) -> dict:
        if type not in ENTITY_TYPES:
            raise ValueError(f"Unknown entity type {type!r}; expected one of {ENTITY_TYPES}")
        if read_status and read_status not in READ_STATUSES:
            raise ValueError(f"read_status must be one of {READ_STATUSES}")
        title = (title or "").strip() or "Untitled"
        eid = new_id(type)
        ts = now()
        if inbox is None:  # things you find wait in the Inbox; things you create don't — unless an agent made them
            inbox = type in INBOX_BY_DEFAULT or self.is_agent
        if type == "paper" and read_status is None:
            read_status = "to-read"
        with self.batch():
            key = self._unique_key(key or slugify(title))
            self.conn.execute(
                "INSERT INTO entities(id,workspace_id,type,key,title,data,tags,read_status,source,inbox,review,mine,"
                "created_at,updated_at,created_by) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    eid, self.workspace_id, type, key, title, json.dumps(data or {}, ensure_ascii=False),
                    json.dumps(sorted(set(tags or []))), read_status, source, int(inbox),
                    "proposed" if self.is_agent else "accepted", int(mine), ts, ts, self.actor,
                ),
            )
            for scheme, value in (identifiers or {}).items():
                if value:
                    self._add_identifier(eid, scheme, value)
            self._log("create", "entity", eid, f"{type}: {title}", None, self._snapshot(eid))
            self._index(eid)
        return self.get(eid)

    def _add_identifier(self, entity_id: str, scheme: str, value: str) -> None:
        value = str(value).strip().lower() if scheme in ("doi", "arxiv") else str(value).strip()
        existing = self.find(scheme, value)
        if existing and existing["id"] != entity_id:
            raise ValueError(f"{scheme}:{value} already belongs to {existing['id']} ({existing['title']})")
        self.conn.execute(
            "INSERT OR IGNORE INTO identifiers(workspace_id,scheme,value,entity_id) VALUES (?,?,?,?)",
            (self.workspace_id, scheme, value, entity_id),
        )

    def add_identifiers(self, entity_id: str, identifiers: dict[str, str]) -> dict:
        with self.batch():
            before = self._snapshot(entity_id)
            for scheme, value in identifiers.items():
                if value:
                    self._add_identifier(entity_id, scheme, value)
            self._log("update", "entity", entity_id, f"identifiers {sorted(identifiers)}", before, self._snapshot(entity_id))
        return self.get(entity_id)

    def find(self, scheme: str, value: str) -> dict | None:
        value = str(value).strip().lower() if scheme in ("doi", "arxiv") else str(value).strip()
        row = self.conn.execute(
            "SELECT entity_id FROM identifiers WHERE workspace_id=? AND scheme=? AND value=?",
            (self.workspace_id, scheme, value),
        ).fetchone()
        return self.get(row["entity_id"]) if row else None

    def find_paper_by_title(self, title: str, authors: list[str] | None = None) -> dict | None:
        """Fallback de-duplication when identifiers don't connect (e.g. a preprint and its published DOI that no
        index cross-references): same normalised title and, when both are known, same first-author surname."""
        from .ids import ascii_fold

        def norm(t: str) -> str:
            return re.sub(r"[^a-z0-9]", "", ascii_fold(t).lower())

        def surname(a: list[str] | None) -> str:
            if not a:
                return ""
            first = a[0].strip()
            last = first.split(",")[0] if "," in first else (first.split() or [""])[-1]
            return norm(last)

        target = norm(title)
        if len(target) < 12:  # too generic to trust ("Introduction", "Editorial")
            return None
        for row in self.conn.execute(
            "SELECT id, title, data FROM entities WHERE workspace_id=? AND type='paper'", (self.workspace_id,)
        ):
            if norm(row["title"]) != target:
                continue
            theirs, ours = surname(json.loads(row["data"]).get("authors")), surname(authors)
            if theirs and ours and theirs != ours:
                continue
            return self.get(row["id"])
        return None

    def get(self, ref: str) -> dict:
        """Look up by ID, key/citekey, or ``scheme:value`` (e.g. ``doi:10.1145/...``, ``arxiv:1706.03762``)."""
        row = self._row(ref) or self.conn.execute(
            "SELECT * FROM entities WHERE workspace_id=? AND key=?", (self.workspace_id, ref)
        ).fetchone()
        if not row and ":" in ref:
            scheme, value = ref.split(":", 1)
            found = self.find(scheme, value)
            if found:
                return found
        if not row:
            raise NotFound(ref)
        return self._to_dict(row)

    def update(self, entity_id: str, **changes: Any) -> dict:
        entity_id = self.get(entity_id)["id"]
        unknown = set(changes) - UPDATABLE
        if unknown:
            raise ValueError(f"Cannot update fields {sorted(unknown)}; allowed: {sorted(UPDATABLE)}")
        if changes.get("read_status") not in (None, *READ_STATUSES):
            raise ValueError(f"read_status must be one of {READ_STATUSES}")
        if changes.get("review") not in (None, *REVIEW_STATES):
            raise ValueError(f"review must be one of {REVIEW_STATES}")
        with self.batch():
            before = self._snapshot(entity_id)
            current = self._to_dict(self._row(entity_id))
            sets: dict[str, Any] = {}
            for field, value in changes.items():
                if field == "data":
                    merged = dict(current["data"])
                    for k, v in (value or {}).items():
                        if v is None:
                            merged.pop(k, None)
                        else:
                            merged[k] = v
                    sets["data"] = json.dumps(merged, ensure_ascii=False)
                elif field == "tags":
                    sets["tags"] = json.dumps(sorted(set(value or [])))
                elif field in ("inbox", "mine"):
                    sets[field] = int(bool(value))
                else:
                    sets[field] = value
            sets["updated_at"] = now()
            self.conn.execute(
                f"UPDATE entities SET {', '.join(f'{k}=?' for k in sets)} WHERE id=?", [*sets.values(), entity_id]
            )
            summary = ", ".join(k for k in changes)
            self._log("update", "entity", entity_id, f"{current['title']}: {summary}", before, self._snapshot(entity_id))
            self._index(entity_id)
        return self.get(entity_id)

    def add_tags(self, entity_id: str, tags: list[str]) -> dict:
        ent = self.get(entity_id)
        return self.update(ent["id"], tags=[*ent["tags"], *tags])

    def accept(self, entity_id: str) -> dict:
        """Accept an agent proposal; if it is already filed into a project it also leaves the Inbox."""
        ent = self.get(entity_id)
        filed = self.conn.execute(
            "SELECT 1 FROM links WHERE from_id=? AND type='in_project' LIMIT 1", (ent["id"],)
        ).fetchone()
        return self.update(ent["id"], review="accepted", **({"inbox": False} if filed else {}))

    def delete(self, entity_id: str) -> dict:
        ent = self.get(entity_id)
        with self.batch():
            snap = self._snapshot(ent["id"], with_links=True)
            self._remove_entity_files_index(ent["id"])
            self.conn.execute("DELETE FROM entities WHERE id=?", (ent["id"],))
            self._log("delete", "entity", ent["id"], f"{ent['type']}: {ent['title']}", snap, None)
        return ent

    def _remove_entity_files_index(self, entity_id: str) -> None:
        self.conn.execute("DELETE FROM search_fts WHERE entity_id=?", (entity_id,))

    def list(
        self,
        type: str | None = None,
        *,
        inbox: bool | None = None,
        review: str | None = None,
        tag: str | None = None,
        project: str | None = None,
        read_status: str | None = None,
        mine: bool | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict]:
        sql = "SELECT e.* FROM entities e WHERE e.workspace_id=?"
        args: list[Any] = [self.workspace_id]
        if type:
            sql += " AND e.type=?"
            args.append(type)
        if inbox is not None:
            sql += " AND e.inbox=?"
            args.append(int(inbox))
        if review:
            sql += " AND e.review=?"
            args.append(review)
        if read_status:
            sql += " AND e.read_status=?"
            args.append(read_status)
        if mine is not None:
            sql += " AND e.mine=?"
            args.append(int(mine))
        if tag:
            sql += " AND EXISTS (SELECT 1 FROM json_each(e.tags) WHERE value=?)"
            args.append(tag)
        if project:
            pid = self.get(project)["id"]
            sql += " AND EXISTS (SELECT 1 FROM links l WHERE l.from_id=e.id AND l.to_id=? AND l.type='in_project')"
            args.append(pid)
        sql += " ORDER BY e.created_at DESC, e.id DESC LIMIT ? OFFSET ?"
        args += [limit, offset]
        return [self._to_dict(r) for r in self.conn.execute(sql, args)]

    def upcoming(self, days: int = 90, include_past_days: int = 0) -> list[dict]:
        """Dated milestones (venue deadlines, project deadlines) within the window, soonest first."""
        from datetime import date, timedelta

        from .models import VENUE_DATES

        today = date.today()
        lo, hi = today - timedelta(days=include_past_days), today + timedelta(days=days)
        out = []
        for e in self.list("venue", limit=10_000) + self.list("project", limit=10_000):
            keys = VENUE_DATES if e["type"] == "venue" else ("deadline",)
            for k in keys:
                v = e["data"].get(k)
                try:
                    d = date.fromisoformat(str(v)[:10]) if v else None
                except ValueError:
                    d = None
                if d and lo <= d <= hi:
                    out.append({"date": d.isoformat(), "in_days": (d - today).days, "what": k, "key": e["key"],
                                "type": e["type"], "title": e["title"], "placeholder": bool(e["data"].get("demo"))})
        return sorted(out, key=lambda x: x["date"])

    def stats(self) -> dict:
        rows = self.conn.execute(
            "SELECT type, COUNT(*) n, SUM(inbox) inbox, SUM(review='proposed') proposed FROM entities"
            " WHERE workspace_id=? GROUP BY type",
            (self.workspace_id,),
        )
        return {r["type"]: {"total": r["n"], "inbox": r["inbox"], "proposed": r["proposed"]} for r in rows}

    # --- links ------------------------------------------------------------

    def _insert_link_row(self, row: dict) -> None:
        self.conn.execute(
            "INSERT OR REPLACE INTO links(id,workspace_id,from_id,to_id,type,data,created_at,created_by)"
            " VALUES (?,?,?,?,?,?,?,?)",
            (row["id"], row["workspace_id"], row["from_id"], row["to_id"], row["type"], row["data"],
             row["created_at"], row["created_by"]),
        )

    def link(self, from_ref: str, to_ref: str, type: str = "related", data: dict | None = None) -> dict:
        src, dst = self.get(from_ref), self.get(to_ref)
        type = type.strip().lower().replace(" ", "_").replace("-", "_")
        if src["id"] == dst["id"]:
            raise ValueError("Cannot link an entity to itself")
        if type == "in_project" and dst["type"] != "project":
            raise ValueError("in_project links must point to a project")
        with self.batch():
            existing = self.conn.execute(
                "SELECT * FROM links WHERE workspace_id=? AND from_id=? AND to_id=? AND type=?",
                (self.workspace_id, src["id"], dst["id"], type),
            ).fetchone()
            payload = json.dumps(data or {}, ensure_ascii=False)
            if existing:
                if data is not None and existing["data"] != payload:
                    self.conn.execute("UPDATE links SET data=? WHERE id=?", (payload, existing["id"]))
                    self._log("link", "link", str(existing["id"]), f"{src['key']} -{type}-> {dst['key']}",
                              dict(existing), self._link_row(existing["id"]))
                link_id = existing["id"]
            else:
                cur = self.conn.execute(
                    "INSERT INTO links(workspace_id,from_id,to_id,type,data,created_at,created_by) VALUES (?,?,?,?,?,?,?)",
                    (self.workspace_id, src["id"], dst["id"], type, payload, now(), self.actor),
                )
                link_id = cur.lastrowid
                self._log("link", "link", str(link_id), f"{src['key']} -{type}-> {dst['key']}", None,
                          self._link_row(link_id))
            # agent proposals stay in the Inbox until a person accepts them (F28)
            if type == "in_project" and src["inbox"] and src["review"] != "proposed":
                self.update(src["id"], inbox=False)
        return self._link_dict(self._link_row(link_id))

    def _link_row(self, link_id: int) -> dict:
        return dict(self.conn.execute("SELECT * FROM links WHERE id=?", (link_id,)).fetchone())

    def _link_dict(self, row: dict) -> dict:
        d = dict(row)
        d["data"] = json.loads(d["data"])
        d.pop("workspace_id", None)
        return d

    def unlink(self, link_id: int | None = None, *, from_ref: str | None = None, to_ref: str | None = None,
               type: str | None = None) -> int:
        if link_id is not None:
            rows = self.conn.execute("SELECT * FROM links WHERE id=?", (link_id,)).fetchall()
        else:
            src, dst = self.get(from_ref), self.get(to_ref)
            sql, args = "SELECT * FROM links WHERE from_id=? AND to_id=?", [src["id"], dst["id"]]
            if type:
                sql += " AND type=?"
                args.append(type)
            rows = self.conn.execute(sql, args).fetchall()
        with self.batch():
            for r in rows:
                keys = {row["id"]: row["key"] for row in self.conn.execute(
                    "SELECT id, key FROM entities WHERE id IN (?, ?)", (r["from_id"], r["to_id"]))}
                summary = f"{keys.get(r['from_id'], r['from_id'])} -{r['type']}-> {keys.get(r['to_id'], r['to_id'])}"
                self.conn.execute("DELETE FROM links WHERE id=?", (r["id"],))
                self._log("unlink", "link", str(r["id"]), summary, dict(r), None)
        return len(rows)

    def links(self, ref: str) -> dict[str, list[dict]]:
        eid = self.get(ref)["id"]
        q = (
            "SELECT l.*, e.id AS other_id, e.type AS other_type, e.key AS other_key, e.title AS other_title"
            " FROM links l JOIN entities e ON e.id = l.{other} WHERE l.{me}=? ORDER BY l.type, e.title"
        )
        out = [self._other(r) for r in self.conn.execute(q.format(other="to_id", me="from_id"), (eid,))]
        inc = [self._other(r) for r in self.conn.execute(q.format(other="from_id", me="to_id"), (eid,))]
        return {"outgoing": out, "incoming": inc}

    def _other(self, r: sqlite3.Row) -> dict:
        return {
            "id": r["id"], "type": r["type"], "data": json.loads(r["data"]), "created_by": r["created_by"],
            "entity": {"id": r["other_id"], "type": r["other_type"], "key": r["other_key"], "title": r["other_title"]},
        }

    # --- notes ------------------------------------------------------------

    def note_path(self, entity: dict | sqlite3.Row) -> Path:
        return self.settings.notes_dir / NOTE_FOLDERS[entity["type"]] / f"{entity['key']}.md"

    def read_note(self, ref: str) -> str:
        """Note body without the frontmatter."""
        return notes.split_frontmatter(notes.read(self.note_path(self.get(ref))))[1]

    def write_note(self, ref: str, body: str, *, append: bool = False) -> dict:
        ent = self.get(ref)
        path = self.note_path(ent)
        old = notes.read(path)
        if append and old:
            body = notes.split_frontmatter(old)[1].rstrip("\n") + "\n\n" + body
        new = notes.render(ent, body)
        with self.batch():
            notes.write(path, new)
            self._log("note", "note", ent["id"], f"note: {ent['title']}", old or None, new)
            unresolved = self._sync_mentions(ent["id"], body)
            self.conn.execute("UPDATE entities SET updated_at=? WHERE id=?", (now(), ent["id"]))
            self._index(ent["id"])
        return {"path": str(path), "unresolved_links": unresolved}

    def _sync_mentions(self, entity_id: str, body: str) -> list[str]:
        targets, unresolved = set(), []
        for name in notes.wikilinks(body):
            try:
                t = self.get(name)
            except NotFound:
                unresolved.append(name)
                continue
            if t["id"] != entity_id:
                targets.add(t["id"])
        current = {
            r["to_id"]: r["id"]
            for r in self.conn.execute("SELECT id,to_id FROM links WHERE from_id=? AND type='mentions'", (entity_id,))
        }
        for to_id in targets - current.keys():
            self.link(entity_id, to_id, "mentions")
        for to_id in current.keys() - targets:
            self.unlink(current[to_id])
        return unresolved

    def reindex(self) -> dict:
        """Rebuild the search index from the DB and the .md files (e.g. after editing notes in Obsidian)."""
        n_notes, unresolved = 0, {}
        with self.batch():
            for row in self.conn.execute("SELECT id, type, key FROM entities WHERE workspace_id=?",
                                         (self.workspace_id,)).fetchall():
                path = self.note_path(row)
                if path.exists():
                    n_notes += 1
                    body = notes.split_frontmatter(notes.read(path))[1]
                    miss = self._sync_mentions(row["id"], body)
                    if miss:
                        unresolved[row["key"]] = miss
                self._index(row["id"])
        return {"notes": n_notes, "unresolved_links": unresolved}

    # --- search index -----------------------------------------------------

    def _index(self, entity_id: str) -> None:
        row = self._row(entity_id)
        self.conn.execute("DELETE FROM search_fts WHERE entity_id=?", (entity_id,))
        if not row:
            return
        data = json.loads(row["data"])
        authors = " ".join(data.get("authors", []))
        abstract = " ".join(str(data.get(k, "")) for k in ("abstract", "description", "venue", "tldr"))
        tags = " ".join(json.loads(row["tags"]))
        note = notes.split_frontmatter(notes.read(self.note_path(row)))[1]
        self.conn.execute(
            "INSERT INTO search_fts(entity_id,title,authors,abstract,tags,note) VALUES (?,?,?,?,?,?)",
            (entity_id, row["title"], authors, abstract, tags, note),
        )
        emb = self.embedder()
        if emb is not None:
            text = f"{row['title']}. {abstract}\n{note}"[:4000]
            h = hashlib.sha1(f"{emb.name}|{text}".encode()).hexdigest()
            cur = self.conn.execute("SELECT content_hash FROM embeddings WHERE entity_id=?", (entity_id,)).fetchone()
            if not cur or cur["content_hash"] != h:
                from .embeddings import pack

                vec = emb.embed([text])[0]
                self.conn.execute(
                    "INSERT OR REPLACE INTO embeddings(entity_id,model,dim,vec,content_hash) VALUES (?,?,?,?,?)",
                    (entity_id, emb.name, len(vec), pack(vec), h),
                )

    def embedder(self):
        if self._embedder is None and self.settings.embedder not in ("", "none"):
            from .embeddings import load_embedder

            self._embedder = load_embedder(self.settings.embedder)
        return self._embedder

    def search(self, query: str, **kw: Any) -> list[dict]:
        from .search import hybrid_search

        return hybrid_search(self, query, **kw)
