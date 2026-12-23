"""Run every step, from the sources to the saved files."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from kg_builder.batching import make_batches
from kg_builder.export_html import write_html
from kg_builder.export_ttl import write_ttl
from kg_builder.extractor import Extraction, extract
from kg_builder.graph import build_graph
from kg_builder.llm import AskLLM
from kg_builder.loaders import load_source
from kg_builder.models import FailedSource, Relationship, RunResult, SourceError

OUTPUT_ROOT = Path("output")
HTML_NAME = "graph.html"
TTL_NAME = "ontology.ttl"


@dataclass(frozen=True)
class Progress:
    """How far a run has got, for the user to see."""

    source: str
    message: str
    fraction: float  # of the whole run, from 0 to 1


Report = Callable[[Progress], None]


def run(
    sources: Sequence[str],
    ask: AskLLM,
    output_root: Path = OUTPUT_ROOT,
    report: Report = lambda progress: None,
) -> RunResult:
    """Build one graph from all sources. A source that fails does not stop the others."""
    sources = list(dict.fromkeys(source.strip() for source in sources))  # removes repeats
    relationships: list[Relationship] = []
    used: list[str] = []
    failed: list[FailedSource] = []
    dropped_count = 0

    for index, source in enumerate(sources):

        def report_source(message: str, done: float, source=source, index=index) -> None:
            report(Progress(source, message, (index + done) / len(sources)))

        try:
            extraction = _process(source, ask, relationships, report_source)
        except SourceError as error:
            failed.append(FailedSource(source, str(error)))
            report_source("Failed", 1)
        else:
            used.append(source)
            relationships.extend(extraction.relationships)
            dropped_count += extraction.dropped_count
            report_source("Done", 1)

    graph = build_graph(relationships)
    folder = None
    if graph.relationships:
        folder = _new_folder(output_root, datetime.now())
        write_html(graph, folder / HTML_NAME)
        write_ttl(graph, folder / TTL_NAME)
    return RunResult(
        output_folder=folder,
        sources_used=tuple(used),
        failed_sources=tuple(failed),
        entity_count=len(graph.entities),
        relationship_count=len(graph.relationships),
        dropped_count=dropped_count,
    )


def _process(
    source: str,
    ask: AskLLM,
    earlier: Sequence[Relationship],
    report: Callable[[str, float], None],
) -> Extraction:
    """Load one source and extract its relationships, batch by batch."""
    report("Reading", 0)
    batches = make_batches(load_source(source))
    found: list[Relationship] = []
    dropped_count = 0
    for number, batch in enumerate(batches, start=1):
        report(f"Finding relationships, part {number} of {len(batches)}", (number - 1) / len(batches))
        extraction = extract(batch, ask, [*earlier, *found])
        found.extend(extraction.relationships)
        dropped_count += extraction.dropped_count
    return Extraction(tuple(found), dropped_count)


def _new_folder(root: Path, now: datetime) -> Path:
    """Create a folder named after the time, never reusing an existing one."""
    name = now.strftime("%Y-%m-%d_%H-%M-%S")
    folder, attempt = root / name, 1
    while True:
        try:
            folder.mkdir(parents=True)
            return folder
        except FileExistsError:
            attempt += 1
            folder = root / f"{name}_{attempt}"
