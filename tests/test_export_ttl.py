import pytest
import rdflib
from rdflib import OWL, RDF, RDFS, Literal

from kg_builder.export_ttl import ENTITY, KG, RELATION, TYPE, write_ttl
from kg_builder.graph import build_graph
from kg_builder.models import Entity, Evidence, Graph, Location, Relationship

PAGE = Evidence("Ada King founded Acme.", Location("report.pdf", "page", 1))
ROW = Evidence("founder: Ada King; firm: Acme", Location("firms.csv", "row", 2))
ADA = Entity("Ada King", "Person")
ACME = Entity("Acme", "Company")
LONDON = Entity("London", "Place")


@pytest.fixture
def save_and_load(tmp_path):
    """Write relationships to a file and read it back, as another program would."""

    def round_trip(*relationships):
        path = tmp_path / "ontology.ttl"
        write_ttl(build_graph(relationships), path)
        return rdflib.Graph().parse(path, format="turtle")

    return round_trip


def test_entities_have_a_type_and_a_label(save_and_load):
    rdf = save_and_load(Relationship(ADA, "FOUNDED", ACME, (PAGE,)))

    assert (ENTITY.Ada_King, RDF.type, TYPE.Person) in rdf
    assert (ENTITY.Ada_King, RDFS.label, Literal("Ada King")) in rdf
    assert (TYPE.Person, RDF.type, OWL.Class) in rdf


def test_relationships_are_direct_links(save_and_load):
    rdf = save_and_load(Relationship(ADA, "FOUNDED", ACME, (PAGE,)))

    assert (ENTITY.Ada_King, RELATION.FOUNDED, ENTITY.Acme) in rdf
    assert (RELATION.FOUNDED, RDF.type, OWL.ObjectProperty) in rdf


def test_every_quote_and_location_is_kept(save_and_load):
    rdf = save_and_load(Relationship(ADA, "FOUNDED", ACME, (PAGE, ROW)))

    [statement] = rdf.subjects(RDF.type, RDF.Statement)
    assert rdf.value(statement, RDF.subject) == ENTITY.Ada_King
    assert rdf.value(statement, RDF.predicate) == RELATION.FOUNDED
    assert rdf.value(statement, RDF.object) == ENTITY.Acme
    saved = {
        (str(rdf.value(node, KG.quote)), str(rdf.value(node, KG.location)))
        for node in rdf.objects(statement, KG.evidence)
    }
    assert saved == {
        ("Ada King founded Acme.", "report.pdf, page 1"),
        ("founder: Ada King; firm: Acme", "firms.csv, row 2"),
    }


def test_counts_match_the_graph(save_and_load):
    rdf = save_and_load(
        Relationship(ADA, "FOUNDED", ACME, (PAGE,)),
        Relationship(ADA, "OWNS", ACME, (PAGE,)),
        Relationship(ACME, "BASED_IN", LONDON, (PAGE,)),
    )

    classes = list(rdf.subjects(RDF.type, OWL.Class))
    entities = [node for class_ in classes for node in rdf.subjects(RDF.type, class_)]
    assert len(entities) == 3
    assert len(list(rdf.subjects(RDF.type, RDF.Statement))) == 3


@pytest.mark.parametrize(
    "name", ["Zoë Müller", 'The "Big" <Shop> & Co.', "a/b#c?d%20e", "back\\slash", "東京", "x_y z"]
)
def test_unusual_names_survive(save_and_load, name):
    rdf = save_and_load(Relationship(Entity(name, "Thing"), "NEAR", LONDON, (PAGE,)))

    assert (None, RDFS.label, Literal(name)) in rdf


def test_similar_names_stay_separate(save_and_load):
    similar = ["C", "C#", "C++", "a b", "a_b"]
    rdf = save_and_load(
        *[Relationship(Entity(name, "Thing"), "NEAR", LONDON, (PAGE,)) for name in similar]
    )

    assert len(list(rdf.subjects(RDF.type, TYPE.Thing))) == len(similar)


def test_quotes_with_special_characters_survive(save_and_load):
    text = 'She said "yes" \\ and\nleft. """ @en ^^'
    evidence = Evidence(text, PAGE.location)
    rdf = save_and_load(Relationship(ADA, "FOUNDED", ACME, (evidence,)))

    assert (None, KG.quote, Literal(text)) in rdf


def test_same_graph_gives_the_same_file(tmp_path):
    graph = Graph((ADA, ACME), (Relationship(ADA, "FOUNDED", ACME, (PAGE, ROW)),))
    first, second = tmp_path / "1.ttl", tmp_path / "2.ttl"

    write_ttl(graph, first)
    write_ttl(graph, second)

    assert first.read_bytes() == second.read_bytes()
