import pytest

from scilore.ids import citekey, normalize_doi, parse_ref


@pytest.mark.parametrize("text,scheme,value,version", [
    ("https://arxiv.org/abs/1706.03762v5", "arxiv", "1706.03762", 5),
    ("https://arxiv.org/pdf/2401.12345", "arxiv", "2401.12345", None),
    ("arXiv:2401.12345v2", "arxiv", "2401.12345", 2),
    ("2401.12345", "arxiv", "2401.12345", None),
    ("https://doi.org/10.48550/arXiv.2401.12345", "arxiv", "2401.12345", None),
    ("10.1145/3292500.3330701", "doi", "10.1145/3292500.3330701", None),
    ("https://doi.org/10.18653/V1/2020.ACL-MAIN.1.", "doi", "10.18653/v1/2020.acl-main.1", None),
    ("https://openreview.net/forum?id=abc", "url", "https://openreview.net/forum?id=abc", None),
])
def test_parse_ref(text, scheme, value, version):
    ref = parse_ref(text)
    assert (ref.scheme, ref.value, ref.version) == (scheme, value, version)


def test_parse_ref_rejects_garbage():
    with pytest.raises(ValueError):
        parse_ref("just some words")


def test_citekey():
    assert citekey(["Ashish Vaswani"], 2017, "Attention Is All You Need") == "vaswani2017attention"
    assert citekey(["Müller, Jörg"], 2020, "The Art of X") == "muller2020art"
    assert normalize_doi("DOI: 10.1000/ABC.") == "10.1000/abc"


def test_meta_tags_unquoted_any_order():
    from scilore.connectors.webpage import meta_tags

    page = ('<meta content="Jordan Meadows" name=citation_author><meta name="citation_author" content="A. Freitas">'
            "<meta property='og:title' content='X &amp; Y'>")
    m = meta_tags(page)
    assert m["citation_author"] == ["Jordan Meadows", "A. Freitas"] and m["og:title"] == ["X & Y"]
