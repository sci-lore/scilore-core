"""Local HTTP API (FastAPI). Serves the web UI too when given its folder.

Binds to 127.0.0.1 by default: in v1 there is no auth, so it must not be exposed.
"""

from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, PlainTextResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import __version__, bibtex
from ..ingest import add_paper
from ..models import ENTITY_TYPES, HAS_SOURCE, LINK_TYPES, READ_STATUSES, TYPE_FIELDS, VENUE_DATES
from ..store import Library, NotFound


class AddPaperIn(BaseModel):
    ref: str
    source: str | None = None
    project: str | None = None
    tags: list[str] = []
    fetch_pdf: bool = True


class EntityIn(BaseModel):
    type: str
    title: str
    data: dict[str, Any] = {}
    tags: list[str] = []
    source: str | None = None
    note: str | None = None


class EntityPatch(BaseModel):
    title: str | None = None
    data: dict[str, Any] | None = None
    tags: list[str] | None = None
    read_status: str | None = None
    source: str | None = None
    inbox: bool | None = None
    review: str | None = None
    mine: bool | None = None


class NoteIn(BaseModel):
    text: str


class LinkIn(BaseModel):
    from_id: str
    to_id: str
    type: str = "related"
    data: dict[str, Any] | None = None


class UndoIn(BaseModel):
    batch: str | None = None


def create_app(library: Library, web_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="SciLore", version=__version__)
    lock = threading.RLock()  # one SQLite connection shared by worker threads

    @app.exception_handler(NotFound)
    async def _nf(_: Request, exc: NotFound):
        return JSONResponse({"detail": f"not found: {exc}"}, status_code=404)

    @app.exception_handler(ValueError)
    async def _ve(_: Request, exc: ValueError):
        return JSONResponse({"detail": str(exc)}, status_code=400)

    @app.get("/api/meta")
    def meta():
        with lock:
            return {
                "version": __version__, "library": str(library.root), "name": library.settings.name,
                "entity_types": ENTITY_TYPES, "link_types": LINK_TYPES, "read_statuses": READ_STATUSES,
                "venue_dates": VENUE_DATES, "type_fields": TYPE_FIELDS, "has_source": sorted(HAS_SOURCE),
                "stats": library.stats(),
                "semantic_search": library.settings.embedder != "none",
                "reading": len(library.list("paper", read_status="reading", limit=10_000)),
                "due_soon": len(library.upcoming(30)),
            }

    @app.get("/api/entities")
    def list_entities(type: str | None = None, inbox: bool | None = None, review: str | None = None,
                      tag: str | None = None, project: str | None = None, read_status: str | None = None,
                      limit: int = 200, offset: int = 0):
        with lock:
            return library.list(type, inbox=inbox, review=review, tag=tag, project=project,
                                read_status=read_status, limit=limit, offset=offset)

    @app.post("/api/entities")
    def create_entity(body: EntityIn):
        with lock, library.batch():
            e = library.create(body.type, body.title, data=body.data, tags=body.tags, source=body.source)
            if body.note:
                library.write_note(e["id"], body.note)
            return library.get(e["id"])

    @app.get("/api/entities/{ref}")
    def get_entity(ref: str):
        with lock:
            e = library.get(ref)
            return {**e, "links": library.links(e["id"]), "note": library.read_note(e["id"]),
                    "note_path": str(library.note_path(e))}

    @app.patch("/api/entities/{ref}")
    def patch_entity(ref: str, body: EntityPatch):
        with lock:
            return library.update(ref, **body.model_dump(exclude_none=True))

    @app.delete("/api/entities/{ref}")
    def delete_entity(ref: str):
        with lock:
            return library.delete(ref)

    @app.post("/api/entities/{ref}/accept")
    def accept_entity(ref: str):
        with lock:
            return library.accept(ref)

    @app.put("/api/entities/{ref}/note")
    def put_note(ref: str, body: NoteIn):
        with lock:
            return library.write_note(ref, body.text)

    @app.get("/api/entities/{ref}/pdf")
    def get_pdf(ref: str):
        with lock:
            e = library.get(ref)
        if not e.get("pdf_path"):
            raise HTTPException(404, "no PDF")
        path = (library.root / e["pdf_path"]).resolve()
        if library.root not in path.parents or not path.exists():
            raise HTTPException(404, "no PDF")
        return FileResponse(path, media_type="application/pdf")

    @app.post("/api/papers")
    def post_paper(body: AddPaperIn):
        # single-user v1: serialise writes (network included) on the shared SQLite connection
        try:
            with lock:
                res = add_paper(library, body.ref, source=body.source, project=body.project or None,
                                tags=body.tags, fetch_pdf=body.fetch_pdf)
        except LookupError as e:
            raise HTTPException(422, str(e)) from e
        return {"entity": res.entity, "created": res.created, "messages": res.messages}

    @app.post("/api/links")
    def post_link(body: LinkIn):
        with lock:
            return library.link(body.from_id, body.to_id, body.type, body.data)

    @app.delete("/api/links/{link_id}")
    def delete_link(link_id: int):
        with lock:
            return {"removed": library.unlink(link_id)}

    @app.get("/api/search")
    def search(q: str, type: list[str] | None = None, limit: int = 30):
        with lock:
            return library.search(q, limit=limit, types=type)

    @app.get("/api/upcoming")
    def upcoming(days: int = 120):
        with lock:
            return library.upcoming(days)

    @app.get("/api/changes")
    def changes(limit: int = 100):
        with lock:
            return library.changes(limit)

    @app.post("/api/undo")
    def undo(body: UndoIn):
        with lock:
            return {"reverted": len(library.undo(body.batch))}

    @app.post("/api/reindex")
    def reindex():
        with lock:
            return library.reindex()

    @app.get("/api/export/bibtex", response_class=PlainTextResponse)
    def export_bibtex(project: str | None = None, tag: str | None = None):
        with lock:
            return bibtex.export(library.list("paper", project=project, tag=tag, limit=100_000))

    if web_dir and Path(web_dir).is_dir():
        app.mount("/", StaticFiles(directory=web_dir, html=True), name="web")
    else:
        @app.get("/")
        def root():
            return {"scilore": __version__, "hint": "API only. Pass --web-dir or set SCILORE_WEB_DIR for the UI.",
                    "docs": "/docs"}

    return app
