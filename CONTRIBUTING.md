# Contributing to SciLore

Thanks for helping! SciLore is maintained by one core maintainer; students and contributors usually work on
**separate modules** (connectors, search quality, MCP scenarios, UI) so the core stays stable between semesters.

## Ground rules

* Tests and CI must pass before merge (`pytest -m "not network"`, `ruff check`).
* All writes go through `scilore.store.Library` — never write SQL from CLI / API / MCP / connectors.
* Don't break the library folder format (SQLite schema changes go through a new entry in `db.MIGRATIONS`).
* Network tests are marked `@pytest.mark.network` and are not run in CI.
* Commercial sources (Scopus, WoS) are optional connectors with the user's own key and must not cache their
  data in shared libraries or public dumps.

## Writing a connector (a good first project)

A connector lives in its own repo, e.g. `scilore-connector-openalex`:

```python
from scilore.connectors import Connector, PaperMeta
from scilore.ids import Ref

class OpenAlexConnector(Connector):
    name = "openalex"
    resolves = {"openalex"}          # schemes it can resolve (optional)
    priority = 40

    def resolve(self, ref: Ref) -> PaperMeta | None: ...
    def enrich(self, entity: dict) -> dict | None:   # {"identifiers": {...}, "data": {...}}
        ...
    def pdf_url(self, entity: dict) -> str | None: ...
```

```toml
# its pyproject.toml
[project.entry-points."scilore.connectors"]
openalex = "scilore_connector_openalex:OpenAlexConnector"
```

`pip install` it next to `scilore` and it is picked up automatically.

## Dev setup

```bash
python3.12 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
pytest -q -m "not network"
```
