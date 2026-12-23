"""The automated acceptance checks from section 9 of docs/SPEC.md.

Each test runs the whole application as a user would, from the command line to
the saved files. Only the LLM and the internet are replaced.
"""

import json
import re

import pytest
import rdflib
from pdf_helper import write_pdf
from rdflib import OWL, RDF

from kg_builder import llm, loaders
from kg_builder.cli import main
from kg_builder.llm import FoundRelationship, Reply

URL = "https://example.com/news"
WEB_TEXT = "Tern Sensors supplies Acme. " + "The rest of this page is about the weather. " * 10

# What the fake LLM finds, if the quote is in the text it is given.
FACTS = {
    "Ada founded Acme.": ("Ada", "Person", "FOUNDED", "Acme", "Company"),
    "ACME is based in London.": ("ACME", "Company", "BASED_IN", "London", "Place"),
    "name: Bob; employer: Acme": ("Bob", "Person", "WORKS_FOR", "Acme", "Company"),
    "Tern Sensors supplies Acme.": ("Tern Sensors", "Company", "SUPPLIES", "Acme", "Company"),
}
INVENTED = ("Ada sold Acme to Bob.", ("Ada", "Person", "SOLD", "Acme", "Company"))


def fake_llm(prompt):
    facts = [(quote, fact) for quote, fact in FACTS.items() if quote in prompt]
    if "INVENT" in prompt:
        facts.append(INVENTED)
    return Reply(
        relationships=[
            FoundRelationship(
                start_name=start,
                start_type=start_type,
                relationship_type=type_,
                end_name=end,
                end_type=end_type,
                segment_number=1,
                quote=quote,
            )
            for quote, (start, start_type, type_, end, end_type) in facts
        ]
    )


@pytest.fixture(autouse=True)
def sources(tmp_path, monkeypatch):
    """One small example of each input type, in the folder the command runs in."""
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ANTHROPIC_API_KEY", "not-a-real-key")
    monkeypatch.delenv("KG_MODEL", raising=False)
    monkeypatch.setattr(llm, "connect", lambda config, instructions: fake_llm)
    page = f"<html><body><article><p>{WEB_TEXT}</p></article></body></html>"
    monkeypatch.setattr(loaders, "_download", lambda url: page.encode())

    (tmp_path / "notes.txt").write_text("Ada founded Acme.", encoding="utf-8")
    (tmp_path / "staff.csv").write_text("name,employer\nBob,Acme\n", encoding="utf-8")
    (tmp_path / "invented.txt").write_text("INVENT. Ada founded Acme.", encoding="utf-8")
    write_pdf(tmp_path, ["A cover page.", "ACME is based in London."])  # report.pdf
    return tmp_path


def results(folder):
    """Return the graph shown in graph.html, and the loaded ontology.ttl."""
    [run] = (folder / "output").iterdir()
    html = (run / "graph.html").read_text(encoding="utf-8")
    data = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.DOTALL)
    return json.loads(data[1]), rdflib.Graph().parse(run / "ontology.ttl")


ALL_SOURCES = ["notes.txt", "report.pdf", "staff.csv", URL]


@pytest.mark.parametrize("source", ALL_SOURCES)
def test_1_each_input_type_gives_both_files(sources, source):
    assert main([source]) == 0

    graph, ontology = results(sources)
    assert len(graph["relationships"]) == 1
    assert len(ontology) > 0


def test_2_shared_entity_is_one_node_traced_to_both_sources(sources):
    assert main(["notes.txt", "report.pdf"]) == 0

    graph, _ = results(sources)
    names = [entity["name"] for entity in graph["entities"]]
    assert names == ["Ada", "Acme", "London"]
    acme = names.index("Acme")
    locations = {
        evidence["location"]
        for link in graph["relationships"]
        if acme in (link["start"], link["end"])
        for evidence in link["evidence"]
    }
    assert locations == {"notes.txt, chunk 1", "report.pdf, page 2"}


def test_3_every_edge_has_a_real_quote_and_its_location(sources):
    assert main(ALL_SOURCES) == 0

    text_at = {
        "notes.txt, chunk 1": "Ada founded Acme.",
        "report.pdf, page 2": "ACME is based in London.",
        "staff.csv, row 2": "name: Bob; employer: Acme",
        f"{URL}, chunk 1": WEB_TEXT,
    }
    graph, _ = results(sources)
    assert len(graph["relationships"]) == 4
    for link in graph["relationships"]:
        assert link["evidence"]
        for evidence in link["evidence"]:
            assert evidence["quote"] in text_at[evidence["location"]]


def test_4_ontology_matches_the_graph(sources):
    assert main(ALL_SOURCES) == 0

    graph, ontology = results(sources)
    entities = {
        entity
        for class_ in ontology.subjects(RDF.type, OWL.Class)
        for entity in ontology.subjects(RDF.type, class_)
    }
    links = set(ontology.subjects(RDF.type, RDF.Statement))
    assert len(entities) == len(graph["entities"]) == 5
    assert len(links) == len(graph["relationships"]) == 4


def test_5_invented_quote_is_dropped_and_counted(sources, capsys):
    assert main(["invented.txt"]) == 0

    graph, _ = results(sources)
    assert [link["type"] for link in graph["relationships"]] == ["FOUNDED"]
    assert "Dropped:        1" in capsys.readouterr().out


def test_6_bad_source_is_reported_and_the_rest_is_written(sources, capsys):
    assert main(["notes.txt", "missing.pdf", "staff.csv"]) == 1

    graph, _ = results(sources)
    assert len(graph["relationships"]) == 2
    assert "missing.pdf: file not found" in capsys.readouterr().out
