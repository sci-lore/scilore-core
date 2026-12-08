import pytest

from scilore import Library
from scilore.connectors.base import Connector, PaperMeta


@pytest.fixture
def lib(tmp_path):
    return Library.init(tmp_path / "lib", "test")


class FakeConnector(Connector):
    """Offline stand-in for arXiv + Crossref + Semantic Scholar."""

    name = "fake"
    resolves = {"arxiv", "doi"}

    def resolve(self, ref):
        if ref.value in ("1706.03762", "10.5555/attention"):
            return PaperMeta(
                title="Attention Is All You Need",
                authors=["Ashish Vaswani", "Noam Shazeer"],
                abstract="The dominant sequence transduction models are based on recurrent networks.",
                year=2017,
                venue="arXiv" if ref.scheme == "arxiv" else "NeurIPS",
                identifiers={ref.scheme: ref.value},
                extra={"arxiv_version": ref.version or 5} if ref.scheme == "arxiv" else {},
                provider="arxiv" if ref.scheme == "arxiv" else "crossref",
            )
        if ref.value == "2104.08663":
            return PaperMeta(title="BEIR: A Heterogeneous Benchmark for Zero-shot Evaluation of Information Retrieval",
                             authors=["Nandan Thakur"], year=2021, abstract="Benchmark for retrieval models.",
                             identifiers={"arxiv": ref.value}, provider="arxiv")
        return None

    def enrich(self, entity):
        ids = entity["identifiers"]
        if ids.get("doi") == "10.5555/attention" or ids.get("arxiv") == "1706.03762":
            return {"identifiers": {"arxiv": "1706.03762", "doi": "10.5555/attention"}, "data": {"tldr": "Transformers."}}
        return None


@pytest.fixture
def fake():
    return [FakeConnector()]
