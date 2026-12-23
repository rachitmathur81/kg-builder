"""Merge the relationships from every source into one graph."""

from collections import Counter
from collections.abc import Iterable

from kg_builder.models import Entity, Evidence, Graph, Relationship


def build_graph(relationships: Iterable[Relationship]) -> Graph:
    """Merge entities with the same name, and relationships that say the same thing.

    Nodes and edges keep the order in which they were first seen.
    """
    relationships = list(relationships)
    entities = _merge_entities(relationships)

    evidence: dict[tuple[str, str, str], list[Evidence]] = {}
    for relationship in relationships:
        edge = (_key(relationship.start), relationship.type, _key(relationship.end))
        evidence.setdefault(edge, []).extend(relationship.evidence)

    return Graph(
        entities=tuple(entities.values()),
        relationships=tuple(
            Relationship(
                start=entities[start],
                type=type_,
                end=entities[end],
                evidence=tuple(dict.fromkeys(quotes)),  # removes repeats, keeps the order
            )
            for (start, type_, end), quotes in evidence.items()
        ),
    )


def _merge_entities(relationships: list[Relationship]) -> dict[str, Entity]:
    """Return one entity per name: first spelling seen, most frequent type."""
    names: dict[str, str] = {}
    types: dict[str, Counter[str]] = {}
    for relationship in relationships:
        for entity in (relationship.start, relationship.end):
            key = _key(entity)
            names.setdefault(key, entity.name)
            types.setdefault(key, Counter())[entity.type] += 1
    # On a tie, most_common returns the type that was seen first.
    return {key: Entity(name, types[key].most_common(1)[0][0]) for key, name in names.items()}


def _key(entity: Entity) -> str:
    """Names that differ only in case or spacing share a key."""
    return " ".join(entity.name.split()).casefold()
