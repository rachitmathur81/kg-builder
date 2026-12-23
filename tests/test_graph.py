from kg_builder.graph import build_graph
from kg_builder.models import Entity, Evidence, Location, Relationship

PAGE = Evidence("Ada founded Acme.", Location("report.pdf", "page", 1))
ROW = Evidence("founder: Ada; company: ACME", Location("firms.csv", "row", 2))


def link(start, type_, end, *evidence, start_type="Person", end_type="Company"):
    return Relationship(
        Entity(start, start_type), type_, Entity(end, end_type), evidence or (PAGE,)
    )


def names(graph):
    return [entity.name for entity in graph.entities]


def test_no_relationships_gives_an_empty_graph():
    graph = build_graph([])

    assert graph.entities == ()
    assert graph.relationships == ()


def test_same_entity_in_two_sources_is_one_node_traced_to_both():
    graph = build_graph(
        [link("Ada", "FOUNDED", "Acme", PAGE), link("ADA", "FOUNDED", " acme ", ROW)]
    )

    assert names(graph) == ["Ada", "Acme"]
    assert len(graph.relationships) == 1
    assert graph.relationships[0].evidence == (PAGE, ROW)


def test_extra_spaces_inside_a_name_are_ignored():
    graph = build_graph([link("Ada King", "FOUNDED", "Acme"), link("Ada  King", "OWNS", "Acme")])

    assert names(graph) == ["Ada King", "Acme"]


def test_different_names_are_not_merged():
    graph = build_graph(
        [
            link("Ada", "WORKS_FOR", "IBM"),
            link("Ada", "WORKS_FOR", "International Business Machines"),
        ]
    )

    assert names(graph) == ["Ada", "IBM", "International Business Machines"]


def test_most_frequent_type_wins():
    graph = build_graph(
        [
            link("Ada", "FOUNDED", "Acme", end_type="Place"),
            link("Ada", "OWNS", "Acme", end_type="Company"),
            link("Bob", "WORKS_FOR", "Acme", end_type="Company"),
        ]
    )

    assert graph.entities[1] == Entity("Acme", "Company")


def test_first_type_wins_a_tie():
    graph = build_graph(
        [
            link("Ada", "FOUNDED", "Acme", end_type="Place"),
            link("Ada", "OWNS", "Acme", end_type="Company"),
        ]
    )

    assert graph.entities[1] == Entity("Acme", "Place")


def test_edges_use_the_merged_entities():
    graph = build_graph(
        [
            link("Ada", "FOUNDED", "Acme", end_type="Company"),
            link("Bob", "WORKS_FOR", "ACME", end_type="Place"),
        ]
    )

    for relationship in graph.relationships:
        assert relationship.start in graph.entities
        assert relationship.end in graph.entities


def test_type_and_direction_keep_edges_apart():
    graph = build_graph(
        [link("Ada", "KNOWS", "Bob"), link("Bob", "KNOWS", "Ada"), link("Ada", "MANAGES", "Bob")]
    )

    assert len(graph.relationships) == 3


def test_repeated_evidence_is_kept_once():
    graph = build_graph([link("Ada", "FOUNDED", "Acme"), link("Ada", "FOUNDED", "Acme")])

    assert graph.relationships[0].evidence == (PAGE,)
