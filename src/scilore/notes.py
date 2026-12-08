"""Markdown notes: the .md files are the source of truth, SQLite only indexes them.

Files live in ``<library>/notes/<folder>/<key>.md`` so that ``[[key]]`` wikilinks work
natively when the notes folder is opened as an Obsidian vault.
"""

from __future__ import annotations

import re
from pathlib import Path

FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n?", re.S)
WIKILINK = re.compile(r"\[\[([^\]|#]+)(?:#[^\]|]*)?(?:\|[^\]]*)?\]\]")


def split_frontmatter(text: str) -> tuple[dict[str, str], str]:
    m = FRONTMATTER.match(text)
    if not m:
        return {}, text
    meta: dict[str, str] = {}
    for line in m.group(1).splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            meta[k.strip()] = v.strip().strip('"')
    return meta, text[m.end():]


def render(entity: dict, body: str) -> str:
    title = entity["title"].replace('"', "'")
    head = f'---\nid: {entity["id"]}\ntype: {entity["type"]}\ntitle: "{title}"\n---\n'
    return head + body.lstrip("\n")


def wikilinks(body: str) -> list[str]:
    seen: list[str] = []
    for m in WIKILINK.finditer(body):
        target = m.group(1).strip()
        if target and target not in seen:
            seen.append(target)
    return seen


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8") if path.exists() else ""


def write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".md.tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)
