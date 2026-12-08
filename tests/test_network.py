"""Real API smoke tests. Run with: pytest -m network"""
import pytest

from scilore import add_paper

pytestmark = pytest.mark.network


def test_arxiv_and_doi_merge(lib):
    r = add_paper(lib, "https://arxiv.org/abs/1810.04805", fetch_pdf=False)
    assert "BERT" in r.entity["title"]
    assert r.entity["key"] == "devlin2018bert"
