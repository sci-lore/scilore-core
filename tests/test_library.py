from scilore import add_paper, bibtex


def test_add_dedupe_and_merge(lib, fake):
    r1 = add_paper(lib, "https://arxiv.org/abs/1706.03762", connectors=fake, fetch_pdf=False, source="X post")
    assert r1.created
    e = r1.entity
    assert e["key"] == "vaswani2017attention"
    assert e["inbox"] and e["read_status"] == "to-read" and e["source"] == "X post"
    assert e["identifiers"] == {"arxiv": "1706.03762", "doi": "10.5555/attention"}  # cross-id via enrich
    # same paper via DOI -> no duplicate, venue upgraded from arXiv to the published one
    r2 = add_paper(lib, "10.5555/attention", connectors=fake, fetch_pdf=False)
    assert not r2.created and r2.entity["id"] == e["id"]
    assert len(lib.list("paper")) == 1


def test_new_arxiv_version_updates_record(lib, fake):
    add_paper(lib, "1706.03762v1", connectors=fake, fetch_pdf=False)
    r = add_paper(lib, "1706.03762v7", connectors=fake, fetch_pdf=False)
    assert not r.created and r.entity["data"]["arxiv_version"] == 7


def test_project_filing_and_inbox(lib, fake):
    prj = lib.create("project", "RAG distractors")
    assert not prj["inbox"]
    p = add_paper(lib, "1706.03762", connectors=fake, fetch_pdf=False, project=prj["key"]).entity
    assert not p["inbox"]
    assert [x["id"] for x in lib.list(project=prj["id"])] == [p["id"]]
    assert lib.list(inbox=True) == []


def test_typed_links_with_results(lib, fake):
    p = add_paper(lib, "2104.08663", connectors=fake, fetch_pdf=False).entity
    b = lib.create("benchmark", "MIRACL", data={"url": "https://project-miracl.github.io"})
    l = lib.link(p["key"], b["key"], "evaluated_on", {"metric": "nDCG@10", "value": 0.61})
    assert l["data"]["value"] == 0.61
    links = lib.links(b["id"])
    assert links["incoming"][0]["entity"]["id"] == p["id"]


def test_notes_wikilinks_become_links(lib, fake):
    p = add_paper(lib, "1706.03762", connectors=fake, fetch_pdf=False).entity
    idea = lib.create("idea", "Distractor-aware reranking")
    res = lib.write_note(idea["id"], "Builds on [[vaswani2017attention]] and [[missing-thing]].")
    assert res["unresolved_links"] == ["missing-thing"]
    assert lib.note_path(idea).exists()
    assert lib.note_path(idea).read_text().startswith("---\nid: ")
    assert [l["entity"]["id"] for l in lib.links(idea["id"])["outgoing"]] == [p["id"]]
    # editing the file outside SciLore (Obsidian) + reindex removes the stale link
    path = lib.note_path(idea)
    path.write_text(path.read_text().replace("[[vaswani2017attention]]", "nothing"))
    lib.reindex()
    assert lib.links(idea["id"])["outgoing"] == []


def test_search_finds_notes_and_abstracts(lib, fake):
    add_paper(lib, "1706.03762", connectors=fake, fetch_pdf=False)
    beir = add_paper(lib, "2104.08663", connectors=fake, fetch_pdf=False).entity
    lib.write_note(beir["id"], "Great zero-shot retrieval suite; compare with MIRACL distractors.")
    assert lib.search("zero-shot retrieval")[0]["id"] == beir["id"]
    assert lib.search("miracl distractors")[0]["id"] == beir["id"]
    assert lib.search("recurrent transduction")[0]["key"] == "vaswani2017attention"


def test_agent_changes_are_proposed_and_undoable(lib, fake):
    agent = lib.as_actor("agent:claude")
    prj = lib.create("project", "Thesis")
    with agent.batch():
        p = add_paper(agent, "1706.03762", connectors=fake, fetch_pdf=False).entity
        agent.link(p["id"], prj["id"], "in_project")
        agent.write_note(p["id"], "Agent summary")
    assert p["review"] == "proposed"
    assert lib.list(review="proposed")[0]["id"] == p["id"]
    assert lib.get(p["id"])["inbox"]  # filed by an agent, but still waits in the Inbox
    assert not lib.accept(p["id"])["inbox"]
    assert any(c["actor"] == "agent:claude" for c in lib.changes())
    lib.undo()  # the accept
    lib.undo()  # reverts the whole agent batch
    assert lib.list("paper") == []
    assert lib.get(prj["id"])  # user's own project untouched


def test_delete_and_undo_restores_links(lib, fake):
    p = add_paper(lib, "1706.03762", connectors=fake, fetch_pdf=False).entity
    d = lib.create("dataset", "WMT14 En-De")
    lib.link(p["id"], d["id"], "uses")
    lib.delete(p["id"])
    assert lib.list("paper") == []
    lib.undo()
    assert lib.get(p["id"])["title"] == "Attention Is All You Need"
    assert lib.links(p["id"])["outgoing"][0]["entity"]["id"] == d["id"]


def test_bibtex(lib, fake):
    add_paper(lib, "2104.08663", connectors=fake, fetch_pdf=False)
    out = bibtex.export(lib.list("paper"))
    assert out.startswith("@misc{thakur2021beir,")
    assert "eprint = {2104.08663}" in out


def test_types_have_own_fields_and_inbox_defaults(lib):
    from scilore.models import ENTITY_TYPES, TYPE_FIELDS

    assert set(TYPE_FIELDS) == set(ENTITY_TYPES)
    prj = lib.create("project", "Thesis", data={"status": "active", "kind": "thesis"})
    idea = lib.create("idea", "Some idea", data={"stage": "raw"})
    ds = lib.create("dataset", "MS MARCO")
    assert not prj["inbox"] and not idea["inbox"] and ds["inbox"]
    assert lib.as_actor("agent:x").create("idea", "Agent idea")["inbox"]


def test_demo_seed_offline(tmp_path, monkeypatch):
    import httpx

    from scilore import demo

    def offline(*a, **k):
        raise httpx.ConnectError("offline")

    monkeypatch.setattr(demo, "add_paper", offline)
    lib, msgs = demo.create_demo_library(tmp_path / "demo", fetch_pdf=False)
    stats = lib.stats()
    types = ("paper", "dataset", "benchmark", "code", "project", "idea", "venue", "person")
    assert all(stats[t]["total"] >= 2 for t in types)
    assert stats["idea"]["proposed"] == 1 and stats["paper"]["proposed"] == 1
    assert lib.links("natural-questions")["incoming"]


def test_agent_undo_only_own_batches(lib):
    import pytest

    agent = lib.as_actor("agent:claude")
    lib.create("project", "Mine")
    agent.create("idea", "Agent idea")
    with pytest.raises(PermissionError):
        agent.undo(lib.changes()[-1]["batch"], only_actor="agent:claude")  # the user's batch
    assert len(agent.undo(only_actor="agent:claude")) == 1
    assert agent.undo(only_actor="agent:claude") == []
    assert lib.get("mine")


def test_upcoming(lib):
    from datetime import date, timedelta

    soon = (date.today() + timedelta(days=10)).isoformat()
    later = (date.today() + timedelta(days=400)).isoformat()
    lib.create("venue", "Conf", data={"deadline": soon, "event_start": later})
    lib.create("project", "P", data={"deadline": soon})
    rows = lib.upcoming(90)
    assert [r["what"] for r in rows] == ["deadline", "deadline"] and rows[0]["in_days"] == 10


def test_dedupe_by_title_when_ids_do_not_connect(lib):
    from scilore.connectors.base import Connector, PaperMeta

    class Two(Connector):
        name = "two"
        resolves = {"arxiv", "doi"}

        def resolve(self, ref):
            venue = "arXiv" if ref.scheme == "arxiv" else "EMNLP 2020"
            return PaperMeta(title="Dense Passage Retrieval for Open-Domain Question Answering",
                             authors=["Vladimir Karpukhin"], year=2020, venue=venue,
                             identifiers={ref.scheme: ref.value}, provider="arxiv" if ref.scheme == "arxiv" else "crossref")

    a = add_paper(lib, "2004.04906", connectors=[Two()], fetch_pdf=False).entity
    b = add_paper(lib, "10.18653/v1/2020.emnlp-main.550", connectors=[Two()], fetch_pdf=False)
    assert not b.created and b.entity["id"] == a["id"]
    assert b.entity["identifiers"]["doi"] == "10.18653/v1/2020.emnlp-main.550"
    assert b.entity["data"]["venue"] == "EMNLP 2020"
    # same title, different first author -> different paper
    assert lib.find_paper_by_title("Dense Passage Retrieval for Open-Domain Question Answering", ["Jane Smith"]) is None


def test_search_prefers_all_terms(lib):
    a = lib.create("idea", "Multilingual dense retrieval for Ukrainian")
    lib.create("idea", "Dense layers in CNNs")
    lib.create("idea", "Retrieval of things existing elsewhere")
    hits = lib.search("ukrainian dense retrieval")
    assert hits[0]["id"] == a["id"]
