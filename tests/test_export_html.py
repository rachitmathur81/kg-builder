import json
import re

import pytest

from kg_builder.export_html import write_html
from kg_builder.graph import build_graph
from kg_builder.models import Entity, Evidence, Location, Relationship

ADA = Entity("Ada", "Person")
ACME = Entity("Acme", "Company")
PAGE = Evidence("Ada founded Acme.", Location("report.pdf", "page", 1))
ROW = Evidence("founder: Ada; firm: Acme", Location("firms.csv", "row", 2))


@pytest.fixture
def save(tmp_path):
    """Write relationships to a page and return its HTML."""

    def write_and_read(*relationships):
        path = tmp_path / "graph.html"
        write_html(build_graph(relationships), path)
        return path.read_text(encoding="utf-8")

    return write_and_read


def embedded_data(html):
    match = re.search(r'<script type="application/json" id="data">(.*?)</script>', html, re.DOTALL)
    return json.loads(match[1])


def test_page_holds_the_whole_graph(save):
    html = save(Relationship(ADA, "FOUNDED", ACME, (PAGE, ROW)))

    assert embedded_data(html) == {
        "entities": [{"name": "Ada", "type": "Person"}, {"name": "Acme", "type": "Company"}],
        "relationships": [
            {
                "start": 0,
                "type": "FOUNDED",
                "end": 1,
                "evidence": [
                    {"quote": "Ada founded Acme.", "location": "report.pdf, page 1"},
                    {"quote": "founder: Ada; firm: Acme", "location": "firms.csv, row 2"},
                ],
            }
        ],
    }


def test_summary_counts_sources_entities_and_relationships(save):
    html = save(Relationship(ADA, "FOUNDED", ACME, (PAGE, ROW)))

    assert "From 2 sources: 2 entities and 1 relationship." in html


def test_code_in_a_source_stays_text(save):
    attack = "</script><script>alert(1)</script><img src=x onerror=alert(1)>"
    evidence = Evidence(attack, Location(attack, "chunk", 1))
    html = save(Relationship(Entity(attack, attack), attack, ACME, (evidence,)))

    assert "<script>alert" not in html
    assert "<img" not in html
    assert embedded_data(html)["entities"][0]["name"] == attack  # still shown in full


def test_only_marked_scripts_may_run(save):
    html = save(Relationship(ADA, "FOUNDED", ACME, (PAGE,)))

    [nonce] = re.findall(r"script-src 'nonce-([\w-]+)'", html)
    assert html.count(f'<script nonce="{nonce}">') == 2
    assert "default-src 'none'" in html


def test_page_needs_nothing_from_the_internet(save):
    html = save(Relationship(ADA, "FOUNDED", ACME, (PAGE,)))

    assert not re.search(r'<(script|link|img|iframe)[^>]*\s(src|href)=', html)
    assert "@license" in html  # the drawing library is inside the page, with its licence


def test_accents_and_other_scripts_survive(save):
    html = save(Relationship(Entity("Zoë", "Person"), "LIVES_IN", Entity("東京", "Place"), (PAGE,)))

    assert [entity["name"] for entity in embedded_data(html)["entities"]] == ["Zoë", "東京"]
