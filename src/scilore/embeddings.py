"""Embedding models behind one small interface, so the English model used in v1 can be swapped
for a multilingual one (e.g. bge-m3) without touching the rest of the code.

Configure in scilore.toml: ``[search] embedder = "fastembed:BAAI/bge-small-en-v1.5"``.
Third-party embedders register under the ``scilore.embedders`` entry-point group.
"""

from __future__ import annotations

import array
import math
from importlib.metadata import entry_points
from typing import Protocol


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]: ...


class FastEmbedEmbedder:
    """ONNX models via `fastembed` (pip install 'scilore[semantic]'); runs fully offline after first download."""

    def __init__(self, model: str = "BAAI/bge-small-en-v1.5"):
        from fastembed import TextEmbedding  # optional dependency

        self.name = f"fastembed:{model}"
        self._model = TextEmbedding(model_name=model)

    def embed(self, texts: list[str]) -> list[list[float]]:
        return [normalize(list(map(float, v))) for v in self._model.embed(texts)]


def load_embedder(spec: str) -> Embedder:
    kind, _, arg = spec.partition(":")
    if kind == "fastembed":
        return FastEmbedEmbedder(arg or "BAAI/bge-small-en-v1.5")
    for ep in entry_points(group="scilore.embedders"):
        if ep.name == kind:
            return ep.load()(arg) if arg else ep.load()()
    raise ValueError(f"Unknown embedder {spec!r}")


def normalize(v: list[float]) -> list[float]:
    n = math.sqrt(sum(x * x for x in v)) or 1.0
    return [x / n for x in v]


def pack(v: list[float]) -> bytes:
    return array.array("f", v).tobytes()


def unpack(b: bytes) -> list[float]:
    a = array.array("f")
    a.frombytes(b)
    return a.tolist()
