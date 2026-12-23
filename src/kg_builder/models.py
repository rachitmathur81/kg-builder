"""The data that the pipeline steps pass to each other.

Objects are frozen (they cannot be changed after creation), so one step can
never quietly alter data that another step is using.
"""

from dataclasses import dataclass
from pathlib import Path
from typing import Literal


class SourceError(Exception):
    """A problem with one source, worded so that the user can act on it."""


def _require_text(value: str, field_name: str) -> None:
    if not value.strip():
        raise ValueError(f"{field_name} must not be empty")


@dataclass(frozen=True)
class Location:
    """Where a piece of text came from, e.g. page 3 of report.pdf."""

    source: str
    unit: Literal["page", "row", "chunk"]
    number: int

    def __post_init__(self) -> None:
        _require_text(self.source, "source")
        if self.number < 1:
            raise ValueError("number must be 1 or more")

    def __str__(self) -> str:
        return f"{self.source}, {self.unit} {self.number}"


@dataclass(frozen=True)
class Segment:
    """A piece of source text that keeps its location."""

    text: str
    location: Location

    def __post_init__(self) -> None:
        _require_text(self.text, "text")


@dataclass(frozen=True)
class Evidence:
    """The exact quote that supports a relationship, and where it is."""

    quote: str
    location: Location

    def __post_init__(self) -> None:
        _require_text(self.quote, "quote")


@dataclass(frozen=True)
class Entity:
    """A thing named in a source, shown as a node."""

    name: str
    type: str

    def __post_init__(self) -> None:
        _require_text(self.name, "name")
        _require_text(self.type, "type")


@dataclass(frozen=True)
class Relationship:
    """A typed link from one entity to another, shown as an edge."""

    start: Entity
    type: str
    end: Entity
    evidence: tuple[Evidence, ...]

    def __post_init__(self) -> None:
        _require_text(self.type, "type")
        if not self.evidence:
            raise ValueError("a relationship needs at least one piece of evidence")


@dataclass(frozen=True)
class Graph:
    """The merged entities and relationships from every source in a run."""

    entities: tuple[Entity, ...]
    relationships: tuple[Relationship, ...]


@dataclass(frozen=True)
class FailedSource:
    """A source that could not be used, and why."""

    source: str
    reason: str  # a full message that already names the source


@dataclass(frozen=True)
class RunResult:
    """What a run produced, for the summary shown to the user."""

    output_folder: Path | None  # None when no files were written
    sources_used: tuple[str, ...]
    failed_sources: tuple[FailedSource, ...]
    entity_count: int
    relationship_count: int
    dropped_count: int
