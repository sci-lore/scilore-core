"""SciLore — local-first knowledge base for researchers: papers, datasets, benchmarks, code,
projects, ideas and venues as nodes of one graph, with Markdown notes and an agent-first API."""

from .ingest import AddResult, add_paper, attach_pdf
from .store import Library, NotFound

__version__ = "0.1.0"
__all__ = ["Library", "NotFound", "add_paper", "attach_pdf", "AddResult", "__version__"]
