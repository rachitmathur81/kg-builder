"""Write a graph as an ontology file in Turtle format."""

from pathlib import Path
from urllib.parse import quote

import rdflib
from rdflib import OWL, RDF, RDFS, Literal, Namespace

from kg_builder.models import Graph

# Separate namespaces, so an entity and a type may share a name.
KG = Namespace("urn:kg-builder:vocabulary:")
ENTITY = Namespace("urn:kg-builder:entity:")
TYPE = Namespace("urn:kg-builder:type:")
RELATION = Namespace("urn:kg-builder:relation:")
STATEMENT = Namespace("urn:kg-builder:statement:")


def write_ttl(graph: Graph, path: Path) -> None:
    """Save the types, entities, relationships and evidence to a .ttl file."""
    _to_rdf(graph).serialize(destination=path, format="turtle", encoding="utf-8")


def _to_rdf(graph: Graph) -> rdflib.Graph:
    rdf = rdflib.Graph()
    prefixes = {"kg": KG, "entity": ENTITY, "type": TYPE, "rel": RELATION, "statement": STATEMENT}
    for prefix, namespace in prefixes.items():
        rdf.bind(prefix, namespace)

    for entity in graph.entities:
        node, type_ = ENTITY[_identifier(entity.name)], TYPE[_identifier(entity.type)]
        rdf.add((type_, RDF.type, OWL.Class))
        rdf.add((type_, RDFS.label, Literal(entity.type)))
        rdf.add((node, RDF.type, type_))
        rdf.add((node, RDFS.label, Literal(entity.name)))

    for number, relationship in enumerate(graph.relationships, start=1):
        start = ENTITY[_identifier(relationship.start.name)]
        relation = RELATION[quote(relationship.type, safe="")]
        end = ENTITY[_identifier(relationship.end.name)]
        rdf.add((relation, RDF.type, OWL.ObjectProperty))
        rdf.add((relation, RDFS.label, Literal(relationship.type)))
        rdf.add((start, relation, end))

        # A plain link cannot carry a quote, so a statement about the link does.
        statement = STATEMENT[str(number)]
        rdf.add((statement, RDF.type, RDF.Statement))
        rdf.add((statement, RDF.subject, start))
        rdf.add((statement, RDF.predicate, relation))
        rdf.add((statement, RDF.object, end))
        for position, evidence in enumerate(relationship.evidence, start=1):
            node = STATEMENT[f"{number}-evidence-{position}"]
            rdf.add((statement, KG.evidence, node))
            rdf.add((node, KG.quote, Literal(evidence.quote)))
            rdf.add((node, KG.location, Literal(str(evidence.location))))
    return rdf


def _identifier(name: str) -> str:
    """Turn a name into a safe identifier that no other name shares.

    Spaces become underscores, so real underscores are encoded to stay different.
    """
    return quote(name, safe="").replace("_", "%5F").replace("%20", "_")
