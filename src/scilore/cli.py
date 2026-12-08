"""`scilore` command line. A thin wrapper over the Library — no business logic lives here."""

from __future__ import annotations

import json
import os
import subprocess
from pathlib import Path

import typer

from . import bibtex
from .ingest import add_paper, attach_pdf
from .models import ENTITY_TYPES, LINK_TYPES, READ_STATUSES, TYPE_FIELDS
from .store import Library, NotFound

app = typer.Typer(
    no_args_is_help=True, add_completion=False, pretty_exceptions_enable=False,
    help="SciLore — your research knowledge base.",
)
export_app = typer.Typer(help="Export data.")
app.add_typer(export_app, name="export")

STATE: dict = {"library": None}


@app.callback()
def main(library: Path | None = typer.Option(None, "--library", "-L", envvar="SCILORE_LIBRARY",
                                                help="Library folder (default: nearest scilore.toml or ~/SciLore)")):
    STATE["library"] = library


def lib() -> Library:
    try:
        return Library.open(STATE["library"])
    except FileNotFoundError as e:
        typer.secho(str(e), fg="red", err=True)
        raise typer.Exit(1) from None


def _kv(pairs: list[str]) -> dict:
    out = {}
    for p in pairs:
        k, _, v = p.partition("=")
        try:
            out[k] = json.loads(v)
        except json.JSONDecodeError:
            out[k] = v
    return out


def _line(e: dict) -> str:
    flags = ""
    if e.get("inbox"):
        flags += "📥"
    if e.get("review") == "proposed":
        flags += "🤖"
    if e.get("pdf_path"):
        flags += "📄"
    d = e["data"]
    who = (d.get("authors") or [""])[0].split(" ")[-1]
    extra = f"{who} {d.get('year', '')}".strip()
    status = f"[{e['read_status']}]" if e.get("read_status") else ""
    tags = " ".join("#" + t for t in e["tags"])
    return f"{e['type'][:4]:4} {e['key']:<32} {e['title'][:70]:<70} {extra:<16} {status} {flags} {tags}".rstrip()


def _out(rows: list[dict], as_json: bool) -> None:
    if as_json:
        typer.echo(json.dumps(rows, ensure_ascii=False, indent=2))
    elif not rows:
        typer.echo("(nothing)")
    else:
        for r in rows:
            typer.echo(_line(r))


@app.command()
def init(path: Path = typer.Argument(Path.home() / "SciLore"), name: str = typer.Option(None, help="Library name")):
    """Create a new library folder (SQLite index + notes/ + pdfs/)."""
    library = Library.init(path, name)
    typer.secho(f"Library ready at {library.root}", fg="green")
    typer.echo(f"Tip: export SCILORE_LIBRARY={library.root}")


@app.command()
def add(
    refs: list[str] = typer.Argument(..., help="arXiv IDs/links, DOIs or URLs"),
    source: str = typer.Option(None, "--source", "-s", help="Where it came from, e.g. 'X post by @karpathy'"),
    project: str = typer.Option(None, "--project", "-p", help="Project key or ID"),
    tag: list[str] = typer.Option([], "--tag", "-t"),
    no_pdf: bool = typer.Option(False, "--no-pdf"),
):
    """Add papers: metadata and open-access PDF are fetched automatically; duplicates are merged."""
    library = lib()
    for ref in refs:
        try:
            res = add_paper(library, ref, source=source, project=project, tags=tag, fetch_pdf=not no_pdf)
        except (ValueError, LookupError) as e:
            typer.secho(f"✗ {ref}: {e}", fg="red")
            continue
        mark = typer.style("+ added", fg="green") if res.created else typer.style("= exists", fg="yellow")
        typer.echo(f"{mark}  {_line(res.entity)}")
        for m in res.messages:
            typer.echo(f"         {m}")


@app.command()
def new(
    type: str = typer.Argument(..., help=f"One of: {', '.join(t for t in ENTITY_TYPES if t != 'paper')}"),
    title: str = typer.Argument(...),
    tag: list[str] = typer.Option([], "--tag", "-t"),
    url: str = typer.Option(None, "--url"),
    data: list[str] = typer.Option([], "--data", "-d", help="key=value (JSON values allowed)"),
    note: str = typer.Option(None, "--note", "-n", help="Initial note text"),
):
    """Create a project, idea, dataset, benchmark, code repo, venue or person."""
    library = lib()
    payload = _kv(data)
    kinds = {f["key"]: f["kind"] for f in TYPE_FIELDS.get(type, [])}
    unknown = sorted(set(payload) - set(kinds))
    if unknown:
        typer.secho(f"note: {unknown} are not standard {type} fields ({', '.join(kinds)}); kept anyway", fg="yellow")
    for k, v in payload.items():
        if kinds.get(k) == "list" and isinstance(v, str):
            payload[k] = [x.strip() for x in v.split(",") if x.strip()]
    if url:
        payload["url"] = url
    e = library.create(type, title, data=payload, tags=tag)
    if note:
        library.write_note(e["id"], note)
    typer.echo(_line(e))


@app.command()
def fields(type: str = typer.Argument(None, help="Entity type; omit for all")):
    """Show the standard fields of each entity type (use them with `scilore new ... -d key=value`)."""
    for t, fs in TYPE_FIELDS.items():
        if type and t != type:
            continue
        typer.secho(t, bold=True)
        for f in fs:
            opts = f" [{' | '.join(f['options'])}]" if f["options"] else ""
            hint = f"  e.g. {f['hint']}" if f["hint"] else ""
            typer.echo(f"  {f['key']:<18} {f['kind']:<8} {f['label']}{opts}{hint}")


@app.command()
def demo(path: Path = typer.Argument(..., help="Folder for the demo library (must not exist or be empty)"),
         no_pdf: bool = typer.Option(False, "--no-pdf")):
    """Create a demo library: 2–4 items of every type, links, notes, agent proposals."""
    from .demo import create_demo_library

    library, msgs = create_demo_library(path, fetch_pdf=not no_pdf)
    for m in msgs:
        typer.echo(f"  {m}")
    typer.secho(f"Demo library at {library.root}", fg="green")
    typer.echo(json.dumps(library.stats(), indent=2))
    typer.echo(f"Try: scilore -L {library.root} serve --web-dir <path to scilore-web>")


@app.command("ls")
def ls(
    type: str = typer.Option(None, "--type", "-T"),
    tag: str = typer.Option(None, "--tag", "-t"),
    project: str = typer.Option(None, "--project", "-p"),
    status: str = typer.Option(None, "--status"),
    proposed: bool = typer.Option(False, "--proposed", help="Only items proposed by agents"),
    limit: int = typer.Option(50, "--limit", "-n"),
    as_json: bool = typer.Option(False, "--json"),
):
    """List entities."""
    _out(lib().list(type, tag=tag, project=project, read_status=status,
                    review="proposed" if proposed else None, limit=limit), as_json)


@app.command()
def inbox(as_json: bool = typer.Option(False, "--json")):
    """Everything not yet filed into a project."""
    _out(lib().list(inbox=True, limit=200), as_json)


@app.command()
def search(query: str, type: list[str] = typer.Option([], "--type", "-T"), limit: int = typer.Option(15, "-n"),
           explain: bool = typer.Option(False, "--explain"), as_json: bool = typer.Option(False, "--json")):
    """Hybrid search over titles, authors, abstracts, tags and notes."""
    rows = lib().search(query, limit=limit, types=type or None, explain=explain)
    if explain and not as_json:
        for r in rows:
            typer.echo(f"{r['score']:.4f} {r.get('ranks')}  {_line(r)}")
        return
    _out(rows, as_json)


@app.command()
def show(ref: str, as_json: bool = typer.Option(False, "--json")):
    """Show one entity with its links and note."""
    library = lib()
    try:
        e = library.get(ref)
    except NotFound:
        typer.secho(f"Not found: {ref}", fg="red")
        raise typer.Exit(1) from None
    links = library.links(e["id"])
    note = library.read_note(e["id"])
    if as_json:
        typer.echo(json.dumps({**e, "links": links, "note": note}, ensure_ascii=False, indent=2))
        return
    typer.secho(e["title"], bold=True)
    typer.echo(f"{e['type']} · key={e['key']} · id={e['id']} · review={e['review']} · inbox={e['inbox']}")
    for k in ("authors", "year", "venue", "url", "tldr"):
        if e["data"].get(k):
            v = e["data"][k]
            typer.echo(f"  {k}: {', '.join(v) if isinstance(v, list) else v}")
    if e["identifiers"]:
        typer.echo("  ids: " + ", ".join(f"{k}:{v}" for k, v in e["identifiers"].items()))
    for k in ("read_status", "source", "pdf_path"):
        if e.get(k):
            typer.echo(f"  {k}: {e[k]}")
    if e["tags"]:
        typer.echo("  tags: " + " ".join("#" + t for t in e["tags"]))
    for direction, arrow in (("outgoing", "→"), ("incoming", "←")):
        for l in links[direction]:
            extra = f" {l['data']}" if l["data"] else ""
            typer.echo(f"  {arrow} {l['type']:<13} {l['entity']['type']:<9} {l['entity']['key']}{extra}  (link {l['id']})")
    if note.strip():
        typer.echo("\n" + note.strip())
    typer.echo(f"\nnote file: {library.note_path(e)}")


@app.command()
def note(
    ref: str,
    append: str = typer.Option(None, "--append", "-a", help="Append text to the note"),
    set_from: Path = typer.Option(None, "--from-file", help="Replace the note with this file's contents"),
    edit: bool = typer.Option(False, "--edit", "-e", help="Open in $EDITOR"),
):
    """Print, append to, or edit an entity's Markdown note. [[key]] links become graph edges."""
    library = lib()
    e = library.get(ref)
    path = library.note_path(e)
    if append:
        res = library.write_note(e["id"], append, append=True)
    elif set_from:
        res = library.write_note(e["id"], set_from.read_text(encoding="utf-8"))
    elif edit:
        if not path.exists():
            library.write_note(e["id"], f"# {e['title']}\n\n")
        subprocess.call([os.environ.get("EDITOR", "vi"), str(path)])
        res = library.write_note(e["id"], library.read_note(e["id"]))
    else:
        typer.echo(library.read_note(e["id"]) or "(empty)")
        typer.echo(f"\n{path}")
        return
    typer.echo(f"saved {res['path']}")
    if res["unresolved_links"]:
        typer.secho(f"unresolved [[links]]: {', '.join(res['unresolved_links'])}", fg="yellow")


@app.command()
def link(
    src: str,
    type: str = typer.Argument(..., help=f"e.g. {', '.join(LINK_TYPES)}"),
    dst: str = typer.Argument(...),
    data: list[str] = typer.Option([], "--data", "-d", help="key=value, e.g. -d metric=nDCG@10 -d value=0.61"),
):
    """Create a typed link: scilore link <paper> evaluated_on <benchmark> -d metric=F1 -d value=71.2"""
    l = lib().link(src, dst, type, _kv(data) or None)
    typer.echo(f"link {l['id']}: {src} -{l['type']}-> {dst} {l['data'] or ''}")


@app.command()
def unlink(link_id: int):
    """Remove a link by its id (see `scilore show`)."""
    typer.echo(f"removed {lib().unlink(link_id)} link(s)")


@app.command()
def status(ref: str, value: str = typer.Argument(..., help=" | ".join(READ_STATUSES))):
    """Set reading status."""
    typer.echo(_line(lib().update(ref, read_status=value)))


@app.command()
def tag(ref: str, tags: list[str], remove: bool = typer.Option(False, "--remove", "-r")):
    """Add (or remove) tags."""
    library = lib()
    e = library.get(ref)
    new = [t for t in e["tags"] if t not in tags] if remove else [*e["tags"], *tags]
    typer.echo(_line(library.update(e["id"], tags=new)))


@app.command("file")
def file_(ref: str, project: str = typer.Option(None, "--project", "-p")):
    """Take an item out of the Inbox (optionally filing it into a project)."""
    library = lib()
    if project:
        library.link(ref, project, "in_project")
    typer.echo(_line(library.update(ref, inbox=False)))


@app.command()
def accept(refs: list[str]):
    """Accept items proposed by an agent."""
    library = lib()
    for r in refs:
        typer.echo(_line(library.accept(r)))


@app.command()
def rm(ref: str, yes: bool = typer.Option(False, "--yes", "-y")):
    """Delete an entity (undoable with `scilore undo`)."""
    library = lib()
    e = library.get(ref)
    if not yes and not typer.confirm(f"Delete {e['type']} '{e['title']}'?"):
        raise typer.Abort()
    library.delete(e["id"])
    typer.echo("deleted (undo with `scilore undo`)")


@app.command()
def attach(ref: str, pdf: Path):
    """Attach a PDF you downloaded yourself."""
    typer.echo(_line(attach_pdf(lib(), ref, str(pdf))))


@app.command()
def deadlines(days: int = typer.Option(120, "--days", "-d")):
    """Upcoming venue and project dates."""
    rows = lib().upcoming(days)
    if not rows:
        typer.echo(f"(nothing in the next {days} days)")
    for r in rows:
        flag = " (placeholder date)" if r["placeholder"] else ""
        color = "red" if r["in_days"] <= 14 else None
        typer.secho(f"{r['date']}  in {r['in_days']:>3} d  {r['what']:<18} {r['title']}{flag}", fg=color)


@app.command()
def log(limit: int = typer.Option(30, "-n"), actor: str = typer.Option(None, "--actor", help="e.g. agent")):
    """Change journal (who changed what)."""
    for c in reversed(lib().changes(limit, actor)):
        mark = " (reverted)" if c["reverted"] else ""
        typer.echo(f"{c['ts']}  {c['batch']}  {c['actor']:<14} {c['op']:<7} {c['summary']}{mark}")


@app.command()
def undo(batch: str = typer.Argument(None, help="Batch id from `scilore log` (default: latest)")):
    """Revert the latest batch of changes (or a given one)."""
    rows = lib().undo(batch)
    typer.echo(f"reverted {len(rows)} change(s)" if rows else "nothing to undo")


@app.command()
def reindex():
    """Rebuild the search index and [[links]] from notes (after editing .md files in Obsidian/VS Code)."""
    typer.echo(json.dumps(lib().reindex(), ensure_ascii=False))


@app.command()
def stats():
    """Counts per entity type."""
    typer.echo(json.dumps(lib().stats(), indent=2))


@export_app.command("bibtex")
def export_bibtex(project: str = typer.Option(None, "--project", "-p"), tag: str = typer.Option(None, "--tag", "-t"),
                  output: Path = typer.Option(None, "--output", "-o")):
    """Export papers to BibTeX."""
    text = bibtex.export(lib().list("paper", project=project, tag=tag, limit=100_000))
    if output:
        output.write_text(text, encoding="utf-8")
        typer.echo(f"wrote {output}")
    else:
        typer.echo(text)


@app.command()
def serve(host: str = "127.0.0.1", port: int = 8765,
          web_dir: Path = typer.Option(None, envvar="SCILORE_WEB_DIR", help="Folder with the web UI (scilore-web)")):
    """Run the local API (and web UI) at http://127.0.0.1:8765."""
    import uvicorn

    from .api.app import create_app

    library = lib()
    typer.echo(f"SciLore: library {library.root} → http://{host}:{port}")
    uvicorn.run(create_app(library, web_dir), host=host, port=port, log_level="warning")


def run() -> None:
    """Console entry point: user errors become one red line instead of a traceback."""
    try:
        app()
    except NotFound as e:
        typer.secho(f"Not found: {e} (use a key, an id, doi:..., or arxiv:...)", fg="red", err=True)
        raise SystemExit(1) from None
    except (ValueError, LookupError, FileNotFoundError) as e:
        typer.secho(str(e), fg="red", err=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    run()
