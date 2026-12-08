"""Demo content: a small, coherent research library (RAG / multilingual retrieval) with 2–4 items of every
entity type, typed links, notes, agent proposals and journal history. Used by `scilore demo`.

Papers are fetched from arXiv when the network is available (real metadata + PDFs); otherwise they are
created from the minimal metadata below. Venue dates and benchmark numbers marked `demo: true` are
placeholders for illustration — do not cite them.
"""

from __future__ import annotations

from pathlib import Path

import httpx

from .ids import citekey
from .ingest import add_paper
from .store import Library

PAPERS = [
    # ref, offline fallback metadata, user fields
    ("2005.11401", dict(title="Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks",
                        authors=["Patrick Lewis", "Ethan Perez", "Aleksandra Piktus"], year=2020),
     dict(source="classic, recommended by supervisor", read_status="read", tags=["rag", "foundational"],
          project="rag-distractors")),
    ("2104.08663", dict(title="BEIR: A Heterogenous Benchmark for Zero-shot Evaluation of Information Retrieval Models",
                        authors=["Nandan Thakur", "Nils Reimers", "Andreas Rücklé"], year=2021),
     dict(source="X post about zero-shot retrieval", read_status="reading", tags=["benchmark", "zero-shot"],
          project="rag-distractors")),
    ("2210.09984", dict(title="Making a MIRACL: Multilingual Information Retrieval Across a Continuum of Languages",
                        authors=["Xinyu Zhang", "Nandan Thakur", "Odunayo Ogundepo"], year=2022),
     dict(source="deep research 2026-12-03: multilingual retrieval", read_status="to-read",
          tags=["multilingual", "benchmark"], project="ukrainian-retrieval")),
]

AGENT_PAPER = ("2004.04906", dict(title="Dense Passage Retrieval for Open-Domain Question Answering",
                                  authors=["Vladimir Karpukhin", "Barlas Oğuz", "Sewon Min"], year=2020))

PROJECTS = [
    ("RAG distractors", ["paper"], dict(status="active", kind="paper",
                                         goal="Show how distractor passages hurt RAG; fix with a reranker",
                                         collaborators=["student A", "colleague B"]), """## Goal
Measure how *distractor passages* (relevant-looking but wrong) hurt RAG answers, and build a reranker that
filters them.

## Status
- [x] Literature: [[lewis2020retrieval]], [[thakur2021beir]]
- [ ] Build distractor set from [[natural-questions]]
- [ ] First experiments → target [[acl-2027]]

Related idea: [[distractor-aware-reranker]]"""),
    ("Ukrainian retrieval", ["thesis"], dict(status="planning", kind="supervision",
                                              goal="Master's thesis: retrieval for Ukrainian QA"), """Thesis I supervise.

Start from [[zhang2022making]] (MIRACL has no Ukrainian split) and [[mr-tydi]].
Tooling: [[castorini-pyserini]]. Idea: [[ukrainian-miracl-style-eval]]."""),
    ("AI course 2027", ["teaching"], dict(status="writing", kind="course", goal="Spring course, lab 4 = RAG pipeline",
                                          deadline="2026-12-15"), """Syllabus due mid-December.

Reading list: [[lewis2020retrieval]]; data: [[ms-marco]]; code: [[beir-cellar-beir]]."""),
]

DATASETS = [
    ("Natural Questions", dict(url="https://ai.google.com/research/NaturalQuestions",
                               hf_id="google-research-datasets/natural_questions", languages=["en"],
                               size="~307k training questions",
                               description="Open-domain QA from real Google search queries.")),
    ("MS MARCO", dict(url="https://microsoft.github.io/msmarco/", hf_id="microsoft/ms_marco", languages=["en"],
                      size="~8.8M passages", description="Passage ranking; standard training data for retrievers.")),
    ("Mr. TyDi", dict(url="https://github.com/castorini/mr.tydi", hf_id="castorini/mr-tydi",
                      languages=["ar", "bn", "en", "fi", "id", "ja", "ko", "ru", "sw", "te", "th"],
                      description="Multilingual dense retrieval data in 11 typologically diverse languages.")),
]

BENCHMARKS = [
    ("BEIR", dict(url="https://github.com/beir-cellar/beir", metrics=["nDCG@10"], tasks=["zero-shot retrieval"],
                  description="Heterogeneous zero-shot retrieval tasks (fact checking, QA, bio-medical, …).")),
    ("MIRACL", dict(url="https://project-miracl.github.io", metrics=["nDCG@10", "Recall@100"],
                    tasks=["monolingual retrieval"], description="Monolingual retrieval in 18 languages.")),
    ("KILT", dict(url="https://github.com/facebookresearch/KILT", metrics=["KILT-EM", "R-Precision"],
                  tasks=["QA", "fact checking", "entity linking", "dialogue"],
                  description="Knowledge-intensive tasks grounded in one Wikipedia snapshot.")),
]

CODE = [
    ("beir-cellar/beir", dict(url="https://github.com/beir-cellar/beir", language="Python"), "thakur2021beir"),
    ("castorini/pyserini", dict(url="https://github.com/castorini/pyserini", language="Python",
                                description="Reproducible sparse and dense retrieval baselines."), None),
    ("project-miracl/miracl", dict(url="https://github.com/project-miracl/miracl", language="Python"), "zhang2022making"),
]

# Dates are placeholders (demo: true) — real 2027 dates were not announced when this was written.
VENUES = [
    ("ACL 2027", dict(kind="conference", url="https://www.aclweb.org/", rank="CORE A*", deadline="2027-02-15",
                      notification="2027-05-15", camera_ready="2027-06-01", event_start="2027-07-26",
                      event_end="2027-07-31", demo=True)),
    ("SIGIR 2027", dict(kind="conference", url="https://sigir.org/", rank="CORE A*", abstract_deadline="2027-01-15",
                        deadline="2027-01-22", notification="2027-04-01", event_start="2027-07-12", demo=True)),
    ("JOSS", dict(kind="journal", url="https://joss.theoj.org/")),
]

PEOPLE = [
    ("Patrick Lewis", dict(role="author"), "lewis2020retrieval"),
    ("Nandan Thakur", dict(role="author", affiliation="University of Waterloo"), "thakur2021beir"),
    ("Jimmy Lin", dict(role="author", affiliation="University of Waterloo"), None),
]

IDEAS = [
    ("Distractor-aware reranker", "rag-distractors",
     dict(stage="exploring", effort="L", impact="high",
          question="Can a cross-encoder trained on mined distractors improve RAG answer accuracy?"),
     """Hard negatives: mine from [[natural-questions]] with BM25. Evaluate on [[beir]] subsets + our own
distractor set. Inspired by [[lewis2020retrieval]]."""),
    ("Ukrainian MIRACL-style eval", "ukrainian-retrieval",
     dict(stage="promising", effort="M", impact="medium",
          question="How well do multilingual retrievers work for Ukrainian with native relevance labels?"),
     """Recreate the [[miracl]] annotation protocol for Ukrainian Wikipedia, ~1k queries.
Could become a resource paper ([[sigir-2027]])."""),
    ("SciLore search benchmark", None,
     dict(stage="raw", effort="S", impact="medium",
          question="How well does a personal library find papers from 'remembered-by-heart' queries?"),
     """Success = target in top-5 for 8/10 queries (SciLore metric). Possible software paper → [[joss]]."""),
]


def _paper(lib: Library, ref: str, fallback: dict, msgs: list[str], **kw) -> dict:
    try:
        return add_paper(lib, ref, **kw).entity
    except (httpx.HTTPError, LookupError, OSError) as e:
        msgs.append(f"offline fallback for {ref}: {e.__class__.__name__}")
        ent = lib.create("paper", fallback["title"], data={**fallback, "url": f"https://arxiv.org/abs/{ref}"},
                         identifiers={"arxiv": ref}, source=kw.get("source"), tags=kw.get("tags"),
                         key=citekey(fallback["authors"], fallback["year"], fallback["title"]))
        if kw.get("project"):
            lib.link(ent["id"], kw["project"], "in_project")
        return ent


def seed(lib: Library, fetch_pdf: bool = True) -> list[str]:
    msgs: list[str] = []
    if lib.list(limit=1):
        raise ValueError(f"{lib.root} is not empty; the demo seeds only an empty library")

    # --- the person's own work ------------------------------------------------
    for title, tags, data, note in PROJECTS:
        p = lib.create("project", title, tags=tags, data=data)
        lib.write_note(p["id"], f"# {title}\n\n{note}\n")
    for title, data in DATASETS:
        lib.create("dataset", title, data=data, source="known resource")
    for title, data in BENCHMARKS:
        lib.create("benchmark", title, data=data, source="known resource")
    for title, data in VENUES:
        lib.create("venue", title, data=data, tags=["deadlines"] if "deadline" in data else [])

    papers = {}
    for ref, fallback, kw in PAPERS:
        e = _paper(lib, ref, fallback, msgs, fetch_pdf=fetch_pdf, source=kw["source"], tags=kw["tags"],
                   project=kw["project"])
        e = lib.update(e["id"], read_status=kw["read_status"])
        papers[ref] = e

    for title, data, paper_ref in CODE:
        c = lib.create("code", title, data=data, tags=["github"])
        if paper_ref:
            lib.link(c["id"], paper_ref, "implements")
    for name, data, paper_key in PEOPLE:
        p = lib.create("person", name, data=data)
        if paper_key:
            lib.link(paper_key, p["id"], "authored_by")

    for title, project, data, note in IDEAS:
        i = lib.create("idea", title, data=data)
        lib.write_note(i["id"], note)
        if project:
            lib.link(i["id"], project, "related")

    # --- typed relations ---------------------------------------------------------
    lewis, beir, miracl = (papers[r]["key"] for r in ("2005.11401", "2104.08663", "2210.09984"))
    lib.link(lewis, "natural-questions", "evaluated_on", {"metric": "Exact Match", "value": 44.5, "model": "RAG-Seq"})
    lib.link(lewis, "kilt", "evaluated_on", {"metric": "KILT-EM", "value": 0.4, "demo": True})
    lib.link(beir, "beir", "introduces")
    lib.link(miracl, "miracl", "introduces")
    lib.link(miracl, "mr-tydi", "uses")
    lib.link(beir, "ms-marco", "uses")
    lib.link("rag-distractors", "acl-2027", "target_venue")
    lib.link("ukrainian-retrieval", "sigir-2027", "target_venue")
    lib.link("ai-course-2027", lewis, "cites")
    lib.write_note(lewis, """## Key points
- Retriever (DPR) + generator (BART), marginalise over retrieved passages.
- RAG-Sequence vs RAG-Token.

## For my work
Baseline for [[rag-distractors]]; distractors are not studied here → our gap.
""")
    lib.write_note(beir, "Zero-shot evaluation suite. BM25 is a strong baseline; dense retrievers often fail "
                         "out of domain. Use for [[distractor-aware-reranker]].")
    # file reference entities so only papers / proposals stay in the Inbox
    for t in ("dataset", "benchmark", "code"):
        for e in lib.list(t, inbox=True, limit=500):
            lib.update(e["id"], inbox=False)

    # --- what an agent (Claude via MCP) would add after deep research ------------
    agent = lib.as_actor("agent:claude")
    with agent.batch():
        ref, fallback = AGENT_PAPER
        dpr = _paper(agent, ref, fallback, msgs, fetch_pdf=fetch_pdf, source="deep research 2026-12-07 (Claude)",
                     tags=["dense-retrieval"], project="rag-distractors")
        agent.link(dpr["id"], "natural-questions", "evaluated_on", {"metric": "Top-20 accuracy", "value": 78.4})
        agent.write_note(dpr["id"], "Agent summary: dual-encoder retriever used inside [[lewis2020retrieval]]. "
                                    "Relevant baseline for [[distractor-aware-reranker]].")
        idea = agent.create("idea", "LLM-judged distractor labels",
                            data={"stage": "raw", "effort": "M", "impact": "medium",
                                  "question": "Can an LLM judge label distractors as reliably as annotators?"})
        agent.write_note(idea["id"], "Use an LLM judge to label retrieved passages from [[ms-marco]] as "
                                     "answer-bearing / distractor; validate on 200 human labels.")
        agent.link(idea["id"], "rag-distractors", "related")
    return msgs


def create_demo_library(path: Path, fetch_pdf: bool = True) -> tuple[Library, list[str]]:
    lib = Library.init(path, "SciLore demo")
    return lib, seed(lib, fetch_pdf=fetch_pdf)
