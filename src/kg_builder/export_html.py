"""Write a graph as one web page that works without the application or the internet."""

import secrets
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, StrictUndefined
from markupsafe import Markup

from kg_builder.models import Graph

ASSETS = Path(__file__).parent / "assets"


def write_html(graph: Graph, path: Path) -> None:
    """Save the graph as an interactive page."""
    # autoescape turns characters such as < into harmless text wherever we insert values.
    templates = Environment(
        loader=FileSystemLoader(ASSETS), autoescape=True, undefined=StrictUndefined
    )
    page = templates.get_template("graph.html").render(
        data=_page_data(graph),
        summary=_summary(graph),
        # Markup means "trusted, do not escape": right for our library, never for source text.
        vis_network=Markup((ASSETS / "vis-network.min.js").read_text(encoding="utf-8")),
        nonce=secrets.token_urlsafe(16),
    )
    path.write_text(page, encoding="utf-8", newline="\n")


def _page_data(graph: Graph) -> dict:
    """Return the graph as plain data, with entities referred to by position."""
    position = {entity: index for index, entity in enumerate(graph.entities)}
    return {
        "entities": [{"name": entity.name, "type": entity.type} for entity in graph.entities],
        "relationships": [
            {
                "start": position[relationship.start],
                "type": relationship.type,
                "end": position[relationship.end],
                "evidence": [
                    {"quote": evidence.quote, "location": str(evidence.location)}
                    for evidence in relationship.evidence
                ],
            }
            for relationship in graph.relationships
        ],
    }


def _summary(graph: Graph) -> str:
    sources = {
        evidence.location.source
        for relationship in graph.relationships
        for evidence in relationship.evidence
    }
    return (
        f"From {_count(len(sources), 'source', 'sources')}: "
        f"{_count(len(graph.entities), 'entity', 'entities')} and "
        f"{_count(len(graph.relationships), 'relationship', 'relationships')}."
    )


def _count(number: int, one: str, many: str) -> str:
    return f"{number} {one if number == 1 else many}"
